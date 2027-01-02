"""Probe and describe the three GUI backends: self-hosted, Docker, Cloud Run."""

from __future__ import annotations

from collections.abc import Callable

from como.config.settings import Settings, settings
from como.gui.commands import run_command
from como.gui.types import BACKEND_LABELS, BackendId, BackendStatus

CommandRunner = Callable[..., object]


def _stdout(result: object) -> str:
    return str(getattr(result, "stdout", "") or "").strip()


def _stderr(result: object) -> str:
    return str(getattr(result, "stderr", "") or "").strip()


def _ok(result: object) -> bool:
    return int(getattr(result, "returncode", 1)) == 0


def provider_ready(cfg: Settings | None = None) -> tuple[bool, str]:
    """Presence check for the active LLM provider. Never inspects secret values."""
    cfg = cfg or settings
    provider = cfg.llm_provider
    if provider == "gemini":
        if cfg.gemini_api_key.get_secret_value():
            return True, f"Gemini · {cfg.gemini_model}"
        return False, "Set GEMINI_API_KEY in .env"
    if provider == "openrouter":
        if cfg.openrouter_api_key.get_secret_value():
            return True, f"OpenRouter · {cfg.openrouter_model}"
        return False, "Set OPENROUTER_API_KEY in .env"
    missing = [
        name
        for name, value in (
            ("MODAL_ENDPOINT_URL", cfg.modal_endpoint_url),
            ("MODAL_ENDPOINT_MODEL", cfg.modal_endpoint_model),
        )
        if not value
    ]
    if missing:
        return False, f"LLM_PROVIDER=modal needs {' and '.join(missing)}"
    return True, f"Self-hosted model · {cfg.modal_endpoint_model}"


def docker_available(runner: CommandRunner = run_command) -> tuple[bool, str]:
    """True when the local Docker daemon answers ``docker info``."""
    result = runner(["docker", "info"], timeout=5.0)
    if _ok(result):
        return True, "Docker daemon reachable"
    detail = _stderr(result) or "Docker daemon is not reachable"
    return False, detail.splitlines()[0]


def cloud_run_project(
    cfg: Settings | None = None, runner: CommandRunner = run_command
) -> str:
    """Configured Cloud Run project, else ``gcloud config get-value project``."""
    cfg = cfg or settings
    if cfg.cloud_run_project:
        return cfg.cloud_run_project
    result = runner(["gcloud", "config", "get-value", "project"], timeout=5.0)
    project = _stdout(result)
    if not _ok(result) or not project or project == "(unset)":
        return ""
    return project


def cloud_run_available(
    cfg: Settings | None = None, runner: CommandRunner = run_command
) -> tuple[bool, str, str | None]:
    """True when ``gcloud`` can describe the ``como-run`` job. Phoenix URL is optional."""
    cfg = cfg or settings
    project = cloud_run_project(cfg, runner)
    if not project:
        return (
            False,
            "gcloud project is unset — run gcloud auth login && gcloud config set project …",
            None,
        )
    describe = runner(
        [
            "gcloud",
            "run",
            "jobs",
            "describe",
            cfg.cloud_run_job,
            "--region",
            cfg.cloud_run_region,
            "--project",
            project,
            "--format",
            "value(metadata.name)",
        ],
        timeout=8.0,
    )
    if not _ok(describe):
        err = _stderr(describe) or _stdout(describe) or "Cloud Run job is not reachable"
        first = err.splitlines()[0]
        if "Reauthentication" in err or "auth login" in err:
            return False, "gcloud auth expired — run gcloud auth login", None
        return False, first, None
    phoenix = runner(
        [
            "gcloud",
            "run",
            "services",
            "describe",
            cfg.cloud_run_phoenix_service,
            "--region",
            cfg.cloud_run_region,
            "--project",
            project,
            "--format",
            "value(status.url)",
        ],
        timeout=8.0,
    )
    phoenix_url = _stdout(phoenix) if _ok(phoenix) else None
    return (
        True,
        f"{cfg.cloud_run_job} · {project} · {cfg.cloud_run_region}",
        phoenix_url or None,
    )


def probe_backend(
    backend_id: BackendId,
    cfg: Settings | None = None,
    runner: CommandRunner = run_command,
) -> BackendStatus:
    """Status of one backend. Job start uses this so a Cloud Run probe cannot stall Docker."""
    cfg = cfg or settings
    ready, provider_detail = provider_ready(cfg)
    local_phoenix = cfg.phoenix_collector_endpoint if cfg.tracing_enabled else None
    if backend_id == "self_hosted":
        return BackendStatus(
            id="self_hosted",
            label=BACKEND_LABELS["self_hosted"],
            available=ready,
            detail=provider_detail,
            phoenix_url=local_phoenix,
        )
    if backend_id == "docker":
        docker_ok, docker_detail = docker_available(runner)
        return BackendStatus(
            id="docker",
            label=BACKEND_LABELS["docker"],
            available=ready and docker_ok,
            detail=provider_detail if not ready else docker_detail,
            phoenix_url=local_phoenix,
        )
    cloud_ok, cloud_detail, cloud_phoenix = cloud_run_available(cfg, runner)
    return BackendStatus(
        id="cloud_run",
        label=BACKEND_LABELS["cloud_run"],
        available=cloud_ok,
        detail=cloud_detail,
        phoenix_url=cloud_phoenix,
    )


def probe_backends(
    cfg: Settings | None = None, runner: CommandRunner = run_command
) -> list[BackendStatus]:
    """Status of every backend the console offers, in display order."""
    return [
        probe_backend("self_hosted", cfg, runner),
        probe_backend("docker", cfg, runner),
        probe_backend("cloud_run", cfg, runner),
    ]
