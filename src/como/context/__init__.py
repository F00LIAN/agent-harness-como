"""Context engineering: conversation persistence + compaction (ADR-0002 §9, ADR-0006).

:mod:`como.context.session_log` is the replayable JSONL log ``como --resume`` seeds from;
:mod:`decode.context.compaction` owns the compaction primitives.
"""

from __future__ import annotations

from como.context.session_log import (
    SessionLog,
    SessionSummary,
    list_sessions,
    load,
    load_latest,
    resolve_session,
)

__all__ = [
    "SessionLog",
    "SessionSummary",
    "list_sessions",
    "load",
    "load_latest",
    "resolve_session",
]