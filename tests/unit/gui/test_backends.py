"""Unit tests for GUI backend probes and Cloud Run helpers."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path

from como.config.settings import Settings
from como.gui.backends import (
    cloud_run_available,
    docker_available,
    probe_backends,
    provider_ready,
)
from como.gui.runner import (
    cloud_run_env_vars,
    execution_finished,
    extract_cloud_run_answer,
    local_como_argv,
    local_como_env,
)
from como.gui.types import JobRecord


def _result(
    code: int, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["cmd"], code, stdout, stderr)


def test_provider_ready_gemini() -> None:
    cfg = Settings(llm_provider="gemini", gemini_api_key="abc")
    ok, detail = provider_ready(cfg)
    assert ok is True
    assert "Gemini" in detail


def test_provider_ready_missing_key() -> None:
    cfg = Settings(llm_provider="gemini", gemini_api_key="")
    ok, detail = provider_ready(cfg)
    assert ok is False
    assert "GEMINI_API_KEY" in detail


def test_docker_available_uses_runner() -> None:
    ok, detail = docker_available(lambda *args, **kwargs: _result(0))
    assert ok is True
    assert "reachable" in detail


def test_cloud_run_auth_expired() -> None:
    def runner(
        argv: list[str], timeout: float | None = None
    ) -> subprocess.CompletedProcess[str]:
        if argv[:3] == ["gcloud", "config", "get-value"]:
            return _result(0, "eatery-c9660\n")
        return _result(
            1,
            "",
            "Reauthentication failed. cannot prompt\nPlease run gcloud auth login",
        )

    cfg = Settings(cloud_run_project="")
    ok, detail, phoenix = cloud_run_available(cfg, runner)
    assert ok is False
    assert "gcloud auth login" in detail
    assert phoenix is None


def test_probe_backends_marks_docker_unavailable_without_provider() -> None:
    cfg = Settings(llm_provider="gemini", gemini_api_key="")

    def runner(
        argv: list[str], timeout: float | None = None
    ) -> subprocess.CompletedProcess[str]:
        return _result(0, "ok\n")

    rows = probe_backends(cfg, runner)
    by_id = {row.id: row for row in rows}
    assert by_id["self_hosted"].available is False
    assert by_id["docker"].available is False
    assert "GEMINI_API_KEY" in by_id["docker"].detail


def test_cloud_run_env_vars_rejects_pipe() -> None:
    job = JobRecord(
        id="abc",
        backend="cloud_run",
        task="echo a|b",
        created_at=datetime.now(UTC),
    )
    try:
        cloud_run_env_vars(job)
    except ValueError as exc:
        assert "|" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_extract_cloud_run_answer_skips_log_lines() -> None:
    logs = (
        "2026-12-31 11:10:50,738 INFO httpx: GET\n"
        "como: starting\n"
        "pong\n"
        "Container called exit(0)."
    )
    assert extract_cloud_run_answer(logs) == "pong"


def test_execution_finished_completed_true() -> None:
    finished, succeeded = execution_finished(
        {"status": {"conditions": [{"type": "Completed", "status": "True"}]}}
    )
    assert finished is True
    assert succeeded is True


def test_local_como_argv_docker_includes_repo(tmp_path: Path) -> None:
    job = JobRecord(
        id="abc",
        backend="docker",
        task="list files",
        repo=".",
        model="gemini-3.8-flash",
        created_at=datetime.now(UTC),
    )
    argv = local_como_argv(job, tmp_path / "summary.json")
    assert argv[-1] == "list files"
    assert "--remember" in argv
    assert "--repo" in argv
    assert "--model" in argv
    env = local_como_env(job, {"PATH": "/bin"})
    assert env["SANDBOX_MODE"] == "docker"


def test_local_como_env_self_hosted() -> None:
    job = JobRecord(
        id="abc",
        backend="self_hosted",
        task="list files",
        created_at=datetime.now(UTC),
    )
    env = local_como_env(job, {"PATH": "/bin"})
    assert env["SANDBOX_MODE"] == "none"
