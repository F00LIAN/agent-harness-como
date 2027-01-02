"""Subprocess helpers for GUI probes and job launches.

The GUI talks to Docker, ``gcloud``, and ``como run`` through argv lists, never a
shell string. Tests replace :func:`run_command` with a fake.
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Mapping, Sequence

logger = logging.getLogger(__name__)

PROBE_TIMEOUT_S = 8.0


def run_command(
    argv: Sequence[str],
    *,
    timeout: float | None = PROBE_TIMEOUT_S,
    env: Mapping[str, str] | None = None,
    cwd: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``argv`` and return the completed process; never raises on a non-zero exit.

    A missing binary or a timeout becomes a completed process with returncode 127 / 124
    and the error text on stderr, so callers can show one status line.
    """
    try:
        return subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=dict(env) if env is not None else None,
            cwd=cwd,
            check=False,
        )
    except FileNotFoundError:
        logger.debug("command not found: %s", argv[0] if argv else "")
        return subprocess.CompletedProcess(list(argv), 127, "", f"{argv[0]}: not found")
    except subprocess.TimeoutExpired:
        logger.debug("command timed out: %s", argv)
        return subprocess.CompletedProcess(list(argv), 124, "", f"{argv[0]}: timed out")
