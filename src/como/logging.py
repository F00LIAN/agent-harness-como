"""Logging bootstrap.

``init_logger()`` is called at module level in every entrypoint **before any other project
import**, so even third-party import-time log lines use the project formatter. INFO+ goes to a
file under the nearest ``.como/`` at or above the cwd (``<harness home>/.como/logs/como.log``).
The REPL stays the user surface, so the laptop path never writes logs to the terminal.
On Cloud Run the container disk dies with the job, so the same lines also go to stdout and
Cloud Logging becomes the durable record. ``COMO_LOG_STDOUT=true`` forces that stdout copy.
Config comes from env vars, not ``como.config.settings`` (importing settings would run project
code before logging is configured): ``LOG_LEVEL`` sets the root level; ``COMO_LOG_FILE``
overrides the path, and the **empty string** disables file logging entirely (used by the test
suite so it never writes a log file into the repo).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

_INITIALIZED = False

# The Harness Home directory name, and the log file inside it; overridable via ``COMO_LOG_FILE``.
_HARNESS_HOME_DIR = ".como"
_LOG_FILE_RELATIVE = Path("logs") / "como.log"


def _default_log_file() -> Path:
    """``<harness home>/.como/logs/como.log`` — the NEAREST existing ``.como``, walking up.

    Not simply ``./.como/logs/…``: a relative path is resolved against whatever cwd the process
    happens to have, and como processes do start below the project root — the skill outputs
    default sends work-product to ``.como/outputs/``, so a script run from there minted a nested
    ``.como/outputs/.como/logs/como.log`` instead of appending to the project's one log.
    Walking up anchors the log to the same Harness Home the rest of the harness artifacts use.

    Falls back to ``./.como`` when no ancestor has one — the first run in a fresh project, which
    is exactly where creating it IS correct.
    """
    cwd = Path.cwd()
    for directory in (cwd, *cwd.parents):
        if (directory / _HARNESS_HOME_DIR).is_dir():
            return directory / _HARNESS_HOME_DIR / _LOG_FILE_RELATIVE
    return Path(_HARNESS_HOME_DIR) / _LOG_FILE_RELATIVE


_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _on_cloud_run() -> bool:
    """True inside a Cloud Run service or job — those runtimes inject these names."""
    return bool(os.environ.get("CLOUD_RUN_JOB") or os.environ.get("K_SERVICE"))


def _stdout_logging_enabled() -> bool:
    """Copy logs to stdout on Cloud Run, or when ``COMO_LOG_STDOUT`` is truthy."""
    flag = os.environ.get("COMO_LOG_STDOUT", "").strip().lower()
    if flag in {"1", "true", "yes"}:
        return True
    if flag in {"0", "false", "no"}:
        return False
    return _on_cloud_run()


def _resolve_log_handler() -> logging.Handler:
    """Build the file handler, or a NullHandler when ``COMO_LOG_FILE=""``.

    The parent directory is created up-front so the lazy (``delay=True``) open never fails on
    first write.
    """
    configured = os.environ.get("COMO_LOG_FILE")
    if configured == "":
        return logging.NullHandler()

    path = Path(configured) if configured else _default_log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    return handler


def _resolve_log_handlers() -> list[logging.Handler]:
    """File handler, plus stdout when Cloud Logging is the durable store."""
    handlers: list[logging.Handler] = [_resolve_log_handler()]
    if _stdout_logging_enabled():
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter(_LOG_FORMAT))
        handlers.append(stream)
    return handlers


def init_logger(level: str | None = None) -> None:
    """Configure root logging once, writing INFO+ to a file (and stdout on Cloud Run).

    Idempotent: subsequent calls are no-ops, so importing several entrypoints in one process does
    not stack handlers. Pass ``level`` to override the ``LOG_LEVEL`` env var (default ``INFO``).
    """
    global _INITIALIZED
    if _INITIALIZED:
        return
    resolved = (level or os.environ.get("LOG_LEVEL", "INFO")).upper()
    logging.basicConfig(
        level=resolved,
        handlers=_resolve_log_handlers(),
        force=True,
    )
    _INITIALIZED = True
