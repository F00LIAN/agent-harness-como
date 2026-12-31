"""Observability — como's local Phoenix tracing surface.

On by default when a local Phoenix collector is reachable; a silent no-op otherwise, so como
still starts with no extra service. Re-exports the public surface so callers write
``observability.init_tracing()``. Importing this package is cheap and side-effect-free —
nothing is configured until :func:`init_tracing` runs.
"""

from __future__ import annotations

from como.observability.metadata import git_sha, trace_metadata
from como.observability.tracing import (
    init_tracing,
    is_tracing_active,
    record_output,
    reset_tracing,
    root_span,
)

__all__ = [
    "git_sha",
    "init_tracing",
    "is_tracing_active",
    "record_output",
    "reset_tracing",
    "root_span",
    "trace_metadata",
]
