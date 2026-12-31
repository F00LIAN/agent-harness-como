"""Local recording seam — session JSONL is the record; no third-party session store.

The REPL and headless runner call :func:`wrap_for_recording` unconditionally. Local runs return
the same agent and no notice. Helper names stay so existing call sites keep importing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic_ai.agent import AbstractAgent

_REASON_MAX_CHARS = 200


class RecordingUnavailableError(RuntimeError):
    """Kept for call-site compatibility. Local runs never raise this."""


def is_worker_task() -> bool:
    """Local runs are never a remote Worker Task."""
    return False


def recording_is_configured() -> bool:
    """Local runs do not wrap the agent in a remote recorder."""
    return False


def is_recording_failure(error: BaseException) -> bool:
    """Local runs have no remote recording stack to classify."""
    del error
    return False


def worker_session_failure(error: BaseException) -> RecordingUnavailableError:
    """Kept for call-site compatibility."""
    return RecordingUnavailableError(one_line(error))


def one_line(error: BaseException) -> str:
    """``error`` as a single short line: the cause, never a traceback."""
    text = " ".join(f"{type(error).__name__}: {error}".split())
    return text if len(text) <= _REASON_MAX_CHARS else f"{text[:_REASON_MAX_CHARS]}…"


async def wrap_for_recording[DepsT, OutputT](
    agent: AbstractAgent[DepsT, OutputT], *, session_name: str | None = None
) -> tuple[AbstractAgent[DepsT, OutputT], str | None]:
    """Return ``agent`` unchanged. ``session_name`` is unused; the session log is the record."""
    del session_name
    return agent, None
