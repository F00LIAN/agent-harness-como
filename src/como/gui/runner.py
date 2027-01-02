"""Execute one GUI job on self-hosted, Docker, or Cloud Run and record the outcome."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from como.gui.backends import cloud_run_project
from como.gui.commands import run_command
from como.gui.store import JobStore
from como.gui.types import JobRecord
from como.remote import cloud_run
from como.remote.cloud_run import execution_finished
from como.remote.cloud_run import extract_answer as extract_cloud_run_answer

logger = logging.getLogger(__name__)


def local_como_argv(job: JobRecord, summary_path: Path) -> list[str]:
    """``python -m como run`` argv for a self-hosted or Docker job."""
    argv = [sys.executable, "-m", "como", "run", "--summary-json", str(summary_path)]
    argv.append("--remember")  # a GUI task is remembered like a REPL session
    if job.model:
        argv.extend(["--model", job.model])
    if job.backend == "docker" and job.repo:
        argv.extend(["--repo", job.repo])
    argv.append(job.task)
    return argv


def local_como_env(
    job: JobRecord, base: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Child env: inherit the GUI process, then pin ``SANDBOX_MODE`` for this job."""
    env = dict(base if base is not None else os.environ)
    env["SANDBOX_MODE"] = "docker" if job.backend == "docker" else "none"
    env["PYDANTIC_AI_NO_BANNER"] = "1"
    return env


def cloud_run_env_vars(job: JobRecord) -> str:
    return cloud_run.env_overrides(job.task, repo=job.repo, model=job.model)


async def run_job(store: JobStore, job_id: str, *, cwd: Path) -> None:
    """Run ``job_id`` to completion and persist logs, answer, and status."""
    job = store.get(job_id)
    if job is None:
        logger.warning("gui job %s disappeared before start", job_id)
        return
    store.mark_running(job_id)
    store.append_log(job_id, f"starting {job.backend} job")
    try:
        if job.backend == "cloud_run":
            await _run_cloud_run(store, job, cwd=cwd)
        else:
            await _run_local(store, job, cwd=cwd)
    except Exception as exc:
        logger.exception("gui job %s failed", job_id)
        store.append_log(job_id, f"error: {exc}")
        store.mark_finished(job_id, status="failed", error=str(exc), exit_code=1)


async def _run_local(store: JobStore, job: JobRecord, *, cwd: Path) -> None:
    summary_path = store.root / f"{job.id}.summary.json"
    argv = local_como_argv(job, summary_path)
    env = local_como_env(job)
    store.append_log(job.id, " ".join(argv[:-1] + ["<task>"]))
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def _pump(stream: asyncio.StreamReader | None, *, is_stderr: bool) -> str:
        chunks: list[str] = []
        if stream is None:
            return ""
        while True:
            line = await stream.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace")
            chunks.append(text)
            store.append_log(job.id, text.rstrip("\n"))
        return "".join(chunks)

    stdout_task = asyncio.create_task(_pump(process.stdout, is_stderr=False))
    stderr_task = asyncio.create_task(_pump(process.stderr, is_stderr=True))
    stdout, _stderr = await asyncio.gather(stdout_task, stderr_task)
    exit_code = await process.wait()
    answer = stdout.strip()
    session_id = None
    handback = None
    if summary_path.is_file():
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            session_id = summary.get("session_id")
            handback_obj = summary.get("handback")
            if isinstance(handback_obj, dict):
                handback = handback_obj.get("branch")
            elif isinstance(handback_obj, str):
                handback = handback_obj
            if not answer:
                answer = str(summary.get("output") or "")
        except (OSError, json.JSONDecodeError):
            logger.debug("could not read summary for job %s", job.id, exc_info=True)
    if exit_code == 0:
        store.mark_finished(
            job.id,
            status="completed",
            answer=answer,
            exit_code=exit_code,
            session_id=session_id if isinstance(session_id, str) else None,
            handback=handback if isinstance(handback, str) else None,
        )
        return
    error = answer or f"como run exited {exit_code}"
    store.mark_finished(
        job.id,
        status="failed",
        answer=answer,
        error=error,
        exit_code=exit_code,
        session_id=session_id if isinstance(session_id, str) else None,
        handback=handback if isinstance(handback, str) else None,
    )


async def _run_cloud_run(store: JobStore, job: JobRecord, *, cwd: Path) -> None:
    project = await asyncio.to_thread(cloud_run_project)
    if not project:
        raise RuntimeError("gcloud project is unset")
    execution = await asyncio.to_thread(
        cloud_run.start_execution, cloud_run_env_vars(job), project=project
    )
    store.update(job.id, execution=execution)
    store.append_log(job.id, f"execution {execution}")

    logs = ""
    succeeded = False
    finished = False
    while not finished:
        described = await asyncio.to_thread(
            run_command,
            cloud_run.describe_argv(execution, project=project),
            timeout=20.0,
        )
        if described.returncode == 0 and described.stdout.strip():
            try:
                payload = json.loads(described.stdout)
            except json.JSONDecodeError:
                payload = {}
            if isinstance(payload, dict):
                finished, succeeded = execution_finished(payload)
        log_result = await asyncio.to_thread(
            run_command,
            cloud_run.logs_argv(execution, project=project),
            timeout=20.0,
        )
        if log_result.returncode == 0:
            fresh = log_result.stdout or ""
            if fresh != logs:
                logs = fresh
                store.log_path(job.id).write_text(logs, encoding="utf-8")
        if not finished:
            await asyncio.sleep(cloud_run.POLL_S)

    # Logging can lag the execution. Retry a few times if the dump is still empty.
    if not logs.strip():
        for _ in range(5):
            await asyncio.sleep(2.0)
            log_result = await asyncio.to_thread(
                run_command,
                cloud_run.logs_argv(execution, project=project),
                timeout=20.0,
            )
            if log_result.returncode == 0 and (log_result.stdout or "").strip():
                logs = log_result.stdout
                store.log_path(job.id).write_text(logs, encoding="utf-8")
                break

    answer = extract_cloud_run_answer(logs)
    if succeeded:
        store.mark_finished(
            job.id,
            status="completed",
            answer=answer,
            execution=execution,
            exit_code=0,
        )
        return
    store.mark_finished(
        job.id,
        status="failed",
        answer=answer,
        error="Cloud Run execution failed",
        execution=execution,
        exit_code=1,
    )
