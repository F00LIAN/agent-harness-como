"""Local evaluator ``como-connection-error``.

FAIL when the session ended on a provider or network connection error, so the task never
finished.

PASS when the session has no error, or failed for any other reason.

Missing evidence (no error and non-terminal status) stays unresolved: ``passed`` is ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_RESULT_NAME = "connection_error"
_MARKERS = (
    "ConnectionError",
    "ConnectError",
    "APIConnectionError",
    "connection error",
    "Failed to connect",
    "Temporary failure in name resolution",
)


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """One local evaluation verdict."""

    name: str
    passed: bool | None
    explanation: str
    score: bool | None = None
    value: str | None = None


def evaluate(session: Any, **params: Any) -> EvaluationResult:
    """Flag sessions that died on a connection error before finishing the task."""
    del params
    record = getattr(session, "session", session)
    error = str(getattr(record, "error", None) or (record.get("error") if isinstance(record, dict) else "") or "")
    status = str(getattr(record, "status", None) or (record.get("status") if isinstance(record, dict) else "") or "")

    if not error and status == "in_progress":
        return EvaluationResult(
            name=_RESULT_NAME,
            passed=None,
            value="unresolved",
            explanation="Session is non-terminal with no error; evidence missing.",
        )

    detected = any(marker.lower() in error.lower() for marker in _MARKERS)
    explanation = (
        "Terminal error is a connection failure: the task was cut off."
        if detected
        else "No connection-error cutoff: the session has no error or failed for another reason."
    )
    return EvaluationResult(
        name=_RESULT_NAME, score=detected, passed=not detected, explanation=explanation
    )
