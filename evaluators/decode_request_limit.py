"""Local evaluator ``decode-request-limit``.

FAIL when the session ended on pydantic-ai's request limit: the agent stopped mid-task with
``UsageLimitExceeded`` ("The next request would exceed the request_limit of N"), so the task
was never finished.

PASS when the session has no error, or failed for any other reason.

Missing evidence (no error and non-terminal status) stays unresolved: ``passed`` is ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_RESULT_NAME = "request_limit_cutoff"
_MARKERS = ("UsageLimitExceeded", "exceed the request_limit")


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """One local evaluation verdict."""

    name: str
    passed: bool | None
    explanation: str
    score: bool | None = None
    value: str | None = None


def evaluate(session: Any, **params: Any) -> EvaluationResult:
    """Flag sessions cut off by the request limit before finishing the task."""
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

    detected = any(marker in error for marker in _MARKERS)
    explanation = (
        "Terminal error is the request limit (UsageLimitExceeded): the task was cut off."
        if detected
        else "No request-limit cutoff: the session has no error or failed for another reason."
    )
    return EvaluationResult(
        name=_RESULT_NAME, score=detected, passed=not detected, explanation=explanation
    )
