"""Unit tests for GUI Phoenix start/stop helpers."""

from __future__ import annotations

import subprocess

from como.gui.phoenix import start_local_phoenix, stop_local_phoenix


def _result(
    code: int, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["cmd"], code, stdout, stderr)


def test_start_reuses_reachable_collector(monkeypatch) -> None:
    monkeypatch.setattr(
        "como.gui.phoenix.phoenix_reachable", lambda url=None, timeout=1.5: True
    )
    runtime = start_local_phoenix()
    assert runtime.running is True
    assert runtime.managed is True


def test_start_runs_existing_container(monkeypatch) -> None:
    calls: list[list[str]] = []

    def runner(argv, timeout=None, env=None, cwd=None):
        calls.append(list(argv))
        if argv[:2] == ["docker", "info"]:
            return _result(0)
        if argv[:2] == ["docker", "inspect"]:
            return _result(0, "exited\n")
        if argv[:2] == ["docker", "start"]:
            return _result(0, "como-phoenix\n")
        return _result(1, "", "unexpected")

    monkeypatch.setattr(
        "como.gui.phoenix.phoenix_reachable", lambda url=None, timeout=1.5: False
    )
    monkeypatch.setattr("como.gui.phoenix.run_command", runner)
    monkeypatch.setattr("como.gui.phoenix._wait_until_reachable", lambda url: True)
    runtime = start_local_phoenix()
    assert runtime.running is True
    assert ["docker", "start", "como-phoenix"] in calls


def test_stop_issues_docker_stop(monkeypatch) -> None:
    calls: list[list[str]] = []

    def runner(argv, timeout=None, env=None, cwd=None):
        calls.append(list(argv))
        return _result(0)

    monkeypatch.setattr("como.gui.phoenix.run_command", runner)
    stop_local_phoenix()
    assert calls == [["docker", "stop", "como-phoenix"]]
