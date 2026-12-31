"""The Headless Runtime — a plain ``asyncio.run`` around ``build_agent()`` for ``como run``.

One entrypoint, :func:`~como.runtime.headless.run_headless_task`: bypass permissions, ``ask_user``
as a no-op, the sandbox Workspace + host-side Hand-back, and local Phoenix tracing. The recording
seam returns the bare agent; session JSONL is the local record.
"""

from __future__ import annotations

from como.runtime.headless import RUN_SPAN_NAME, run_headless_task

__all__ = [
    "RUN_SPAN_NAME",
    "run_headless_task",
]
