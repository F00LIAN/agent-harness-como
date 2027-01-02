"""Shared GUI types: backends, job records, and API payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

BackendId = Literal["self_hosted", "docker", "cloud_run"]
JobStatus = Literal["queued", "running", "completed", "failed"]

BACKEND_LABELS: dict[BackendId, str] = {
    "self_hosted": "Self-hosted",
    "docker": "Local Docker",
    "cloud_run": "Cloud Run",
}


class BackendStatus(BaseModel):
    """One runtime the console can send a task to."""

    id: BackendId
    label: str
    available: bool
    detail: str
    phoenix_url: str | None = None


class JobRecord(BaseModel):
    """One GUI-submitted run, persisted under ``.como/gui/jobs``."""

    id: str
    backend: BackendId
    task: str
    repo: str | None = None
    model: str | None = None
    status: JobStatus = "queued"
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    answer: str = ""
    error: str | None = None
    execution: str | None = None
    session_id: str | None = None
    handback: str | None = None
    exit_code: int | None = None


class CreateJobRequest(BaseModel):
    """POST ``/api/jobs`` body."""

    backend: BackendId
    task: str = Field(min_length=1)
    repo: str | None = None
    model: str | None = None
    provider: str | None = None


class ProviderOption(BaseModel):
    """One model provider the console can select. Today that is Gemini only."""

    id: str
    label: str
    model: str
    available: bool
    selected: bool
    detail: str


class PhoenixStatus(BaseModel):
    """Local or configured Phoenix collector state for the tracing pane."""

    url: str | None = None
    running: bool = False
    detail: str = ""


class SkillSummary(BaseModel):
    """One catalog skill for the GUI list: name plus a one-line description."""

    name: str
    description: str


class AgentSummary(BaseModel):
    """One built-in agent persona, listed beside the skills."""

    name: str
    description: str
    subagent: bool = False


class ToolSummary(BaseModel):
    """One registered tool for the GUI list: name plus a one-line description."""

    name: str
    description: str


class StatusResponse(BaseModel):
    """GET ``/api/status`` body."""

    backends: list[BackendStatus]
    phoenix_url: str | None = None
    providers: list[ProviderOption] = Field(default_factory=list)
    phoenix: PhoenixStatus = Field(default_factory=PhoenixStatus)
