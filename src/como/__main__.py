"""``python -m como`` entrypoint.

Thin by design: bootstrap logging, then hand off to the Click group in :mod:`como.cli`.
``init_logger()`` runs at module level before any other project import (the entrypoint convention).

The installed ``como`` script is the user-facing entrypoint; this module is what lets a CHILD
process reach the same cli through the parent's own interpreter — a Benchmark Trial launches
``[sys.executable, "-m", "como", "run", …]`` so the subprocess is guaranteed to run the harness's
venv rather than whatever ``como`` happens to be first on ``$PATH`` (ADR-0022 §1).
"""

from __future__ import annotations

from como.logging import init_logger

init_logger()

from como.cli import cli  # noqa: E402  (intentional post-logger import)

if __name__ == "__main__":
    cli()
