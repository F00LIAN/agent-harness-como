"""Trace metadata — the fields a local Phoenix trace is filtered on.

:func:`trace_metadata` is a small mapping of plain strings; landing it on the trace is
:func:`como.observability.root_span`'s job, which sets each key as a span attribute. Four
fields: which build ran (``git_sha``), which model, which sandbox mode, which environment.

The sha is one ``git rev-parse`` per launch directory, cached: a run that is not launched from a
checkout gets ``"unknown"`` rather than a missing key, so a filter never has to special-case an
absent field.
"""

from __future__ import annotations

import logging
import subprocess
from functools import cache
from pathlib import Path

from como.config.settings import settings

logger = logging.getLogger(__name__)

# What a run outside a git checkout — or one where git is unavailable — reports as its build.
UNKNOWN_GIT_SHA = "unknown"

# A local ``rev-parse`` answers in milliseconds; the bound is only there so a wedged git (an NFS
# mount, a stale index lock) can never hold up the first span of a run.
_GIT_TIMEOUT_S = 5.0


@cache
def git_sha(cwd: str) -> str:
    """The HEAD sha of the repo ``cwd`` sits in, or :data:`UNKNOWN_GIT_SHA`.

    Cached per directory — the sha of a running process cannot change under it, and every root span
    of a REPL session would otherwise fork a subprocess. Keyed on the directory (a ``str``, so the
    cache key is hashable and a test's ``chdir`` cannot read a neighbour's answer) rather than on
    "the cwd", so the value is never resolved for one directory and reported for another.
    """
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        logger.debug("could not resolve the git sha of %s", cwd, exc_info=True)
        return UNKNOWN_GIT_SHA
    sha = completed.stdout.strip()
    return sha if completed.returncode == 0 and sha else UNKNOWN_GIT_SHA


def trace_metadata(model: str | None = None) -> dict[str, str]:
    """The join fields for one run's root span: build, model, sandbox mode, environment.

    ``model`` is THIS run's model (``como run --model <id>``); ``None`` reads the active
    provider's configured id, which is what the REPL uses.
    """
    return {
        "git_sha": git_sha(str(Path.cwd())),
        "model": model or settings.active_model,
        "sandbox_mode": settings.sandbox_mode,
        "como_env": settings.como_env,
    }
