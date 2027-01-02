"""Drive the deployed Cloud Run job through ``gcloud``; shared by ``como remote`` and the GUI.

One execution is one headless ``como run``. Per-execution settings travel as env-var overrides,
which ``docker/entrypoint.sh`` and ``Settings`` read inside the container.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping

from como.config.settings import settings
from como.gui.commands import run_command

POLL_S = 3.0
LOG_LIMIT = 400
# Give up after this many status checks in a row fail (expired login, network down).
MAX_STATUS_FAILURES = 10


def env_overrides(
    task: str,
    *,
    repo: str | None = None,
    model: str | None = None,
    max_requests: int | None = None,
) -> str:
    """``gcloud --update-env-vars`` value. ``^|^`` keeps commas inside the task."""
    values = {"COMO_TASK": task}
    if repo:
        values["SANDBOX_REPO"] = repo
    if model:
        values["GEMINI_MODEL"] = model
    if max_requests:
        values["RUNTIME_MAX_REQUESTS"] = str(max_requests)
    if any("|" in value for value in values.values()):
        raise ValueError("Cloud Run tasks cannot contain '|'")
    return "^|^" + "|".join(f"{name}={value}" for name, value in values.items())


def _location(project: str) -> list[str]:
    return ["--region", settings.cloud_run_region, "--project", project]


def execute_argv(overrides: str, *, project: str) -> list[str]:
    """Start one execution and return immediately (``--async``)."""
    return [
        "gcloud",
        "run",
        "jobs",
        "execute",
        settings.cloud_run_job,
        *_location(project),
        "--update-env-vars",
        overrides,
        "--async",
        "--format",
        "value(metadata.name)",
    ]


def describe_argv(execution: str, *, project: str) -> list[str]:
    return [
        "gcloud",
        "run",
        "jobs",
        "executions",
        "describe",
        execution,
        *_location(project),
        "--format",
        "json",
    ]


def latest_execution_argv(*, project: str) -> list[str]:
    return [
        "gcloud",
        "run",
        "jobs",
        "executions",
        "list",
        "--job",
        settings.cloud_run_job,
        *_location(project),
        "--limit",
        "1",
        "--format",
        "value(metadata.name)",
    ]


def logs_argv(execution: str, *, project: str) -> list[str]:
    query = (
        "resource.type=cloud_run_job AND "
        f"resource.labels.job_name={settings.cloud_run_job} AND "
        f'labels."run.googleapis.com/execution_name"={execution}'
    )
    return [
        "gcloud",
        "logging",
        "read",
        query,
        "--project",
        project,
        "--order",
        "asc",
        "--limit",
        str(LOG_LIMIT),
        "--freshness",
        "30d",
        "--format",
        "value(textPayload)",
    ]


def extract_answer(logs: str) -> str:
    """Best-effort answer: the last non-empty block that is not a harness log line."""
    kept: list[str] = []
    for line in logs.splitlines():
        stripped = line.strip()
        if not stripped:
            if kept:
                kept.append("")
            continue
        if stripped.startswith("Container called exit"):
            break
        if _looks_like_log_line(stripped):
            continue
        kept.append(line.rstrip())
    return "\n".join(kept).strip()


def _looks_like_log_line(line: str) -> bool:
    # The last three prefixes are what the Cloud Run ``sandbox`` CLI and apt print.
    noise = (
        "como:",
        "[sandbox]",
        "[handback]",
        "[start]",
        "[end]",
        "E: ",
        "Error: cmd.Wait",
    )
    if line.startswith(noise):
        return True
    # ``2026-12-31 11:10:50,738 INFO ...``
    if len(line) <= 24 or not line[0:4].isdigit():
        return False
    head = line[:36]
    return any(f" {level} " in head for level in ("INFO", "WARNING", "ERROR", "DEBUG"))


def execution_finished(payload: Mapping[str, object]) -> tuple[bool, bool]:
    """Return ``(finished, succeeded)`` from an executions describe JSON object."""
    status = payload.get("status")
    if not isinstance(status, dict):
        return False, False
    conditions = status.get("conditions")
    if isinstance(conditions, list):
        for condition in conditions:
            if not isinstance(condition, dict):
                continue
            if condition.get("type") == "Completed":
                state = str(condition.get("status", "")).lower()
                if state == "true":
                    return True, True
                if state == "false":
                    return True, False
    succeeded = status.get("succeededCount")
    failed = status.get("failedCount")
    if succeeded or failed:
        return True, bool(succeeded) and not failed
    return False, False


def start_execution(overrides: str, *, project: str) -> str:
    """Start one execution and return its name."""
    started = run_command(execute_argv(overrides, project=project), timeout=60.0)
    if started.returncode != 0:
        detail = (started.stderr or started.stdout or "gcloud execute failed").strip()
        raise RuntimeError(detail.splitlines()[0])
    name = (started.stdout or "").strip()
    if not name:
        listed = run_command(latest_execution_argv(project=project), timeout=20.0)
        name = (listed.stdout or "").strip()
    if not name:
        raise RuntimeError("Cloud Run started, but the execution name was empty")
    return name


def wait_for_execution(execution: str, *, project: str) -> bool:
    """Block until ``execution`` finishes; return whether it succeeded."""
    failures = 0
    while True:
        described = run_command(describe_argv(execution, project=project), timeout=20.0)
        if described.returncode == 0:
            failures = 0
            finished, succeeded = execution_finished(
                json.loads(described.stdout or "{}")
            )
            if finished:
                return succeeded
        else:
            failures += 1
            if failures >= MAX_STATUS_FAILURES:
                detail = (described.stderr or "no error output").strip()
                raise RuntimeError(
                    f"cannot read execution {execution}: {detail.splitlines()[0]}"
                )
        time.sleep(POLL_S)


def read_logs(execution: str, *, project: str, attempts: int = 5) -> str:
    """The execution's log text, retrying because Cloud Logging lags behind the job."""
    for attempt in range(attempts):
        result = run_command(logs_argv(execution, project=project), timeout=30.0)
        if result.returncode == 0 and (result.stdout or "").strip():
            return result.stdout
        if attempt + 1 < attempts:
            time.sleep(2.0)
    return ""
