"""Where a headless run gets its task: the CLI argument (ADR-0019 §4).

``como run`` takes the task on the command line. An optional ``--model`` is the Model Override
for that run. A missing or blank TASK is one friendly error line and a non-zero exit.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

NO_TASK_MESSAGE = 'como run needs a TASK to run: pass it as an argument (como run "<task>").'


class WorkerTaskInputError(RuntimeError):
    """No runnable task was given on the command line."""


def resolve_task_and_model(task: str | None, model: str | None) -> tuple[str, str | None]:
    """Return ``(task, model-override)`` for this headless run.

    ``task`` / ``model`` are the CLI argument and ``--model`` flag. A blank task raises
    :class:`WorkerTaskInputError` (one line, no traceback).
    """
    explicit_task = (task or "").strip()
    explicit_model = _clean_model_override(model)
    if not explicit_task:
        raise WorkerTaskInputError(NO_TASK_MESSAGE)
    logger.debug("task taken from the CLI argument (cli model=%r)", explicit_model)
    return explicit_task, explicit_model


def _clean_model_override(model: str | None) -> str | None:
    """A Model Override as ``None`` (use the configured model) or a non-blank model id."""
    cleaned = (model or "").strip()
    return cleaned or None
