"""FastAPI app for the local harness console."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from como.agents.loader import load_builtin_agents
from como.config.settings import settings
from como.gui.backends import probe_backend, probe_backends, provider_ready
from como.gui.phoenix import collector_url, is_local_collector, phoenix_reachable
from como.gui.runner import run_job
from como.gui.store import JobStore
from como.gui.types import (
    AgentSummary,
    CreateJobRequest,
    JobRecord,
    PhoenixStatus,
    ProviderOption,
    SkillSummary,
    StatusResponse,
    ToolSummary,
)
from como.skills.loader import load_skills

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def jobs_dir(cwd: Path | None = None) -> Path:
    """``.como/gui/jobs`` under the GUI launch directory."""
    home = cwd or Path.cwd()
    return home / settings.como_dir / "gui" / "jobs"


def create_app(*, cwd: Path | None = None, store: JobStore | None = None) -> FastAPI:
    """Build the console app. ``store`` is a test seam."""
    launch_cwd = (cwd or Path.cwd()).resolve()
    job_store = store or JobStore(jobs_dir(launch_cwd))
    running: dict[str, asyncio.Task[None]] = {}

    app = FastAPI(title="como", docs_url=None, redoc_url=None)
    app.state.cwd = launch_cwd
    app.state.store = job_store
    app.state.running = running

    @app.get("/api/status", response_model=StatusResponse)
    async def status() -> StatusResponse:
        backends = await asyncio.to_thread(probe_backends)
        phoenix = next((b.phoenix_url for b in backends if b.id == "self_hosted"), None)
        cloud_phoenix = next(
            (b.phoenix_url for b in backends if b.id == "cloud_run"), None
        )
        url = (
            collector_url()
            if is_local_collector()
            else (cloud_phoenix or phoenix or collector_url())
        )
        running = await asyncio.to_thread(phoenix_reachable, url)
        ready, detail = provider_ready()
        providers = [
            ProviderOption(
                id="gemini",
                label="Gemini",
                model=settings.gemini_model,
                available=ready and settings.llm_provider == "gemini",
                selected=True,
                detail=detail
                if settings.llm_provider == "gemini"
                else "This console currently offers Gemini only",
            )
        ]
        return StatusResponse(
            backends=backends,
            phoenix_url=url if running else (cloud_phoenix or phoenix),
            providers=providers,
            phoenix=PhoenixStatus(
                url=url,
                running=running,
                detail="Phoenix tracing on" if running else "Phoenix tracing is off",
            ),
        )

    @app.get("/api/skills", response_model=list[SkillSummary])
    async def list_skills() -> list[SkillSummary]:
        skills = await asyncio.to_thread(load_skills, launch_cwd)
        return [
            SkillSummary(
                name=skill.name,
                description=" ".join(skill.description.split()),
            )
            for skill in sorted(skills.values(), key=lambda item: item.name)
        ]

    @app.get("/api/agents", response_model=list[AgentSummary])
    async def list_agents() -> list[AgentSummary]:
        agents = await asyncio.to_thread(load_builtin_agents)
        return [
            AgentSummary(
                name=agent.name,
                description=" ".join(agent.description.split()),
                subagent=agent.subagent,
            )
            for agent in sorted(agents.values(), key=lambda item: item.name)
        ]

    @app.get("/api/tools", response_model=list[ToolSummary])
    async def list_tools() -> list[ToolSummary]:
        from como.tools.registry import TOOL_SPECS

        rows: list[ToolSummary] = []
        for spec in TOOL_SPECS:
            doc = (spec.func.__doc__ or spec.name).strip().splitlines()[0]
            # Docstrings carry reST backticks and ADR references meant for developers.
            doc = re.sub(r"\s*\(ADR-[^)]*\)|;\s*ADR-[^.]*|``", "", doc)
            rows.append(ToolSummary(name=spec.name, description=" ".join(doc.split())))
        return rows

    @app.get("/api/jobs", response_model=list[JobRecord])
    async def list_jobs() -> list[JobRecord]:
        return job_store.list_jobs()

    @app.get("/api/jobs/{job_id}", response_model=JobRecord)
    async def get_job(job_id: str) -> JobRecord:
        job = job_store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        return job

    @app.get("/api/jobs/{job_id}/log")
    async def get_log(job_id: str) -> dict[str, str]:
        if job_store.get(job_id) is None:
            raise HTTPException(status_code=404, detail="job not found")
        return {"log": job_store.read_log(job_id)}

    @app.post("/api/jobs", response_model=JobRecord)
    async def create_job(body: CreateJobRequest) -> JobRecord:
        task = body.task.strip()
        if not task:
            raise HTTPException(status_code=400, detail="task is required")
        backend = await asyncio.to_thread(probe_backend, body.backend)
        if not backend.available:
            raise HTTPException(status_code=409, detail=backend.detail)
        if body.backend == "cloud_run" and "|" in task:
            raise HTTPException(
                status_code=400, detail="Cloud Run tasks cannot contain '|'"
            )
        if body.backend == "cloud_run" and task.startswith("/"):
            skills = await asyncio.to_thread(load_skills, launch_cwd)
            if task[1:].split(" ")[0].split("\n")[0] in skills:
                raise HTTPException(
                    status_code=400,
                    detail="Skill commands run on Self-hosted or Local Docker only; "
                    "the Cloud Run image does not include them.",
                )
        provider = (body.provider or "gemini").strip().lower()
        if provider != "gemini":
            raise HTTPException(
                status_code=400, detail="This console currently offers Gemini only"
            )
        repo = (body.repo or "").strip() or None
        if body.backend == "docker" and repo is None:
            repo = settings.sandbox_repo or "."
        if body.backend == "self_hosted":
            repo = None
        job = job_store.create(
            backend=body.backend,
            task=task,
            repo=repo,
            model=body.model,
        )
        running[job.id] = asyncio.create_task(
            run_job(job_store, job.id, cwd=launch_cwd)
        )
        return job

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str) -> StreamingResponse:
        if job_store.get(job_id) is None:
            raise HTTPException(status_code=404, detail="job not found")

        async def stream() -> AsyncIterator[str]:
            last_log = ""
            last_status = ""
            while True:
                job = job_store.get(job_id)
                if job is None:
                    yield "event: error\ndata: job not found\n\n"
                    return
                log = job_store.read_log(job_id)
                if log != last_log or job.status != last_status:
                    last_log = log
                    last_status = job.status
                    payload = job.model_dump_json()
                    yield f"event: job\ndata: {payload}\n\n"
                    yield f"event: log\ndata: {_sse_data(log)}\n\n"
                if job.status in {"completed", "failed"}:
                    yield "event: done\ndata: {}\n\n"
                    return
                await asyncio.sleep(0.25)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def _sse_data(text: str) -> str:
    """Encode a log blob as one SSE data field (newlines become extra data lines)."""
    if not text:
        return ""
    return "\ndata: ".join(text.splitlines())
