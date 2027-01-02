"""``como run --remember`` keeps the same session record and memory note as the REPL."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from como.config.settings import settings
from como.context.session_log import list_sessions, load_latest
from como.runtime import headless


@pytest.fixture
def memory_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """A headless run in ``tmp_path`` with no network; returns the patched memory write-back."""
    extract = AsyncMock()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "sandbox_mode", "none")
    monkeypatch.setattr(headless.observability, "init_tracing", lambda: None)
    monkeypatch.setattr(headless, "resolve_context_window", lambda model=None: 100_000)
    monkeypatch.setattr(headless, "_build_headless_agent", lambda model=None: Agent(TestModel()))
    monkeypatch.setattr(headless, "extract_on_exit", extract)
    return extract


def test_remember_writes_session_log_and_memory(tmp_path: Path, memory_call: AsyncMock) -> None:
    headless.run_headless_task("list the files", remember=True)

    sessions_dir = tmp_path / settings.sessions_dir
    assert len(list_sessions(sessions_dir)) == 1
    history = load_latest(sessions_dir)
    assert history
    memory_call.assert_awaited_once_with(history, tmp_path)


def test_plain_run_writes_neither(tmp_path: Path, memory_call: AsyncMock) -> None:
    headless.run_headless_task("list the files")

    assert not (tmp_path / settings.sessions_dir).exists()
    memory_call.assert_not_awaited()
