"""Local Phoenix observability — the presence-based tracing init seam.

One :func:`init_tracing` wires the logfire integration + a settings-driven OTLP exporter to a
local Arize Phoenix collector, covering every pydantic-ai Agent in ONE global
``instrument_pydantic_ai`` call. Tracing is on by default and exports to
``PHOENIX_COLLECTOR_ENDPOINT`` (``http://127.0.0.1:6006``). If Phoenix is not reachable, init
logs one warning and stays a silent no-op so the REPL still starts. Export is configured
programmatically from settings, never via global ``OTEL_*`` env vars.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

import logfire
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

from como.config.settings import settings
from como.observability.cost import COST_ATTRIBUTE, span_cost_usd

logger = logging.getLogger(__name__)

# Idempotency flag: ``logfire.configure`` installs a PROCESS-GLOBAL TracerProvider, so a second
# configure would stack a second exporter. Cleared by :func:`reset_tracing` (test hermeticity).
_active = False

_HEALTH_TIMEOUT_S = 1.5
_REMOTE_HEALTH_TIMEOUT_S = 5.0


class CostAnnotatingExporter(SpanExporter):
    """Stamps ``gen_ai.usage.cost`` onto model spans on the way out.

    An EXPORTER wrapper, not a span processor, because a processor's ``on_end`` receives an immutable
    snapshot — the SDK builds a fresh :class:`ReadableSpan` at ``Span.end()``, so there is nothing
    left to mutate by then. Sitting in front of the OTLP exporter also means every model span is
    covered whatever produced it — streamed or not, main agent or subagent, REPL or headless flow —
    rather than only the call sites como remembers to annotate.

    Rewriting is skipped unless there is a cost to add, so a non-model span (a tool call, the root
    span) is forwarded as the very same object.
    """

    def __init__(self, wrapped: SpanExporter) -> None:
        self._wrapped = wrapped

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._wrapped.export([_with_cost(span) for span in spans])

    def shutdown(self) -> None:
        self._wrapped.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._wrapped.force_flush(timeout_millis)


def _with_cost(span: ReadableSpan) -> ReadableSpan:
    """``span`` plus a cost attribute, or ``span`` itself when it cannot be priced.

    A span already carrying :data:`COST_ATTRIBUTE` is left alone — whoever set it upstream is
    closer to the provider's own numbers than a rate table is.
    """
    attributes = span.attributes or {}
    if COST_ATTRIBUTE in attributes:
        return span
    cost = span_cost_usd(attributes)
    if cost is None:
        return span
    return ReadableSpan(
        name=span.name,
        context=span.get_span_context(),
        parent=span.parent,
        resource=span.resource,
        attributes={**attributes, COST_ATTRIBUTE: cost},
        events=span.events,
        links=span.links,
        kind=span.kind,
        status=span.status,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


def _collector_base() -> str:
    """Phoenix UI / collector base URL, with any ``/v1/traces`` suffix stripped."""
    base = settings.phoenix_collector_endpoint.rstrip("/")
    if base.endswith("/v1/traces"):
        return base[: -len("/v1/traces")]
    return base


def _traces_endpoint() -> str:
    """OTLP HTTP traces URL Phoenix listens on."""
    return f"{_collector_base()}/v1/traces"


def _health_timeout_s() -> float:
    """Loopback Phoenix stays on the short laptop timeout; a Cloud Run URL gets longer."""
    base = _collector_base()
    if "127.0.0.1" in base or "localhost" in base:
        return _HEALTH_TIMEOUT_S
    return _REMOTE_HEALTH_TIMEOUT_S


def _phoenix_reachable() -> bool:
    """True when the Phoenix UI answers. A down collector must not block startup."""
    try:
        with urlopen(_collector_base(), timeout=_health_timeout_s()) as response:
            return 200 <= getattr(response, "status", 200) < 500
    except (URLError, OSError, TimeoutError, ValueError):
        return False


def init_tracing() -> bool:
    """Configure local Phoenix tracing when enabled and the collector is up.

    Idempotent; returns whether tracing is active. ``TRACING_ENABLED=false`` builds nothing,
    emits no span, and mutates no ``os.environ``. A missing Phoenix process logs one warning
    and leaves como byte-identical. Logs one INFO line when it activates.
    """
    global _active
    if _active:
        # ``logfire.configure`` is process-global, so a repeat call must not re-configure.
        return True
    if not settings.tracing_enabled:
        return False
    if not _phoenix_reachable():
        logger.warning(
            "Phoenix is not reachable at %s — tracing off. Locally start it with "
            "`docker run --rm -p 6006:6006 -p 4317:4317 -e PHOENIX_ENABLE_AUTH=false "
            "arizephoenix/phoenix:latest`. On Cloud Run set PHOENIX_COLLECTOR_ENDPOINT "
            "to the Phoenix service URL.",
            _collector_base(),
        )
        return False
    exporter = OTLPSpanExporter(endpoint=_traces_endpoint())
    logfire.configure(
        send_to_logfire=False,
        # ``console=False`` is LOAD-BEARING, not tidiness: logfire's DEFAULT installs a
        # ``ShowParentsConsoleSpanExporter`` writing every span to STDOUT — the same stdout the TUI
        # pins its prompt over with ``patch_stdout()``. That flooded the REPL with a raw span trace
        # (timestamps, nesting, ``running tool: grep``), bypassing como's event bus and renderer
        # entirely. ``send_to_logfire=False`` only disables CLOUD egress; it does not touch this.
        # Phoenix export rides ``additional_span_processors`` below.
        console=False,
        service_name="como",
        additional_span_processors=[BatchSpanProcessor(CostAnnotatingExporter(exporter))],
    )
    logfire.instrument_pydantic_ai()
    _active = True
    logger.info(
        "Phoenix tracing active — project=%s collector=%s",
        settings.tracing_project_name,
        _traces_endpoint(),
    )
    return True


def is_tracing_active() -> bool:
    """Whether :func:`init_tracing` has configured tracing this process."""
    return _active


def root_span(
    name: str,
    *,
    thread_id: str | None = None,
    input: str | None = None,
    metadata: Mapping[str, str] | None = None,
) -> AbstractContextManager[Any]:
    """Open a root span named ``name`` when tracing is active, else a ``nullcontext``.

    ``thread_id`` is the como session id: the REPL's, or the fresh per-run id ``como run``
    mints. It is stored as ``session.id`` so Phoenix can group a conversation. ``input`` and
    the paired :func:`record_output` land on the root span. Call sites open this unconditionally.

    ``metadata`` (:func:`como.observability.trace_metadata`) is set key by key as ordinary span
    attributes (``git_sha``, ``model``, ``sandbox_mode``, ``como_env``).
    """
    if not _active:
        return nullcontext()
    attributes: dict[str, Any] = {}
    if thread_id:
        attributes["session.id"] = thread_id
        attributes["thread_id"] = thread_id
    if isinstance(input, str) and input:
        attributes["input"] = input
    attributes.update({key: value for key, value in (metadata or {}).items()})
    return logfire.span(name, **attributes)


def record_output(span: Any, output: object) -> None:
    """Set the ``output`` attribute on a root ``span``.

    The mirror of ``root_span``'s ``input``. A no-op when ``span`` is ``None`` (tracing off) or
    ``output`` is not non-empty text, so call sites invoke it unconditionally.
    """
    if span is None or not isinstance(output, str) or not output:
        return
    span.set_attribute("output", output)


def reset_tracing() -> None:
    """Clear the module flag so a later :func:`init_tracing` re-drives — test hermeticity.

    Only drops the ``_active`` flag; it does NOT tear down the process-global logfire TracerProvider
    a prior configure installed.
    """
    global _active
    _active = False
