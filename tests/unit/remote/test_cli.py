from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from como.remote import cli, cloud_run


def _fake_gcloud(calls: list[list[str]], *, succeeded: bool = True):
    def run(argv, timeout=None, env=None, cwd=None):
        calls.append(argv)
        if "execute" in argv:
            out = "como-run-abc\n"
        elif "describe" in argv:
            status = "True" if succeeded else "False"
            out = json.dumps(
                {"status": {"conditions": [{"type": "Completed", "status": status}]}}
            )
        else:
            out = "como: starting\npong\n"
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    return run


@pytest.fixture
def calls(monkeypatch) -> list[list[str]]:
    seen: list[list[str]] = []
    monkeypatch.setattr(cloud_run, "run_command", _fake_gcloud(seen))
    monkeypatch.setattr(cli, "cloud_run_project", lambda: "proj")
    return seen


def test_env_overrides_carry_run_settings() -> None:
    value = cloud_run.env_overrides("a, b", model="gemini-x", max_requests=5)
    assert value == "^|^COMO_TASK=a, b|GEMINI_MODEL=gemini-x|RUNTIME_MAX_REQUESTS=5"


def test_extract_answer_drops_sandbox_noise() -> None:
    logs = '[start] cwd=/app "sandbox run"\nE: setgroups failed\nError: cmd.Wait(exec) failed\npong\n'
    assert cloud_run.extract_answer(logs) == "pong"


def test_run_prints_answer(calls: list[list[str]]) -> None:
    result = CliRunner().invoke(cli.remote, ["run", "say pong"])
    assert result.exit_code == 0, result.output
    assert "pong" in result.stdout
    assert "^|^COMO_TASK=say pong" in calls[0]


def test_failed_execution_exits_nonzero(monkeypatch, calls: list[list[str]]) -> None:
    monkeypatch.setattr(cloud_run, "run_command", _fake_gcloud(calls, succeeded=False))
    assert CliRunner().invoke(cli.remote, ["run", "x"]).exit_code == 1


def test_attempts_start_separate_executions(calls: list[list[str]]) -> None:
    result = CliRunner().invoke(
        cli.remote,
        [
            "attempts",
            "x",
            "--repo",
            "https://example.com/r.git",
            "--attempts",
            "2",
            "--detach",
        ],
    )
    assert result.exit_code == 0, result.output
    assert sum("execute" in argv for argv in calls) == 2


def test_local_repo_path_is_rejected(calls: list[list[str]]) -> None:
    result = CliRunner().invoke(cli.remote, ["run", "x", "--repo", "."])
    assert result.exit_code == 2
    assert not calls
