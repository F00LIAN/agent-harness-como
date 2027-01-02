"""Start and stop the local Phoenix Docker collector for the GUI process.

``como gui`` owns this lifecycle: start (or reuse) ``como-phoenix`` on launch, stop it
when the console exits or is cancelled. A non-local collector URL is left alone.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from urllib.error import URLError
from urllib.request import urlopen

from como.config.settings import settings
from como.gui.commands import run_command

logger = logging.getLogger(__name__)

CONTAINER_NAME = "como-phoenix"
IMAGE = "arizephoenix/phoenix:latest"
START_TIMEOUT_S = 30.0
POLL_S = 0.5


@dataclass(frozen=True, slots=True)
class PhoenixRuntime:
    """What the GUI started, and whether the collector answered."""

    url: str
    running: bool
    managed: bool
    detail: str


def is_local_collector(url: str | None = None) -> bool:
    """True when the configured collector is the laptop Phoenix process."""
    base = (url or settings.phoenix_collector_endpoint).lower()
    return "127.0.0.1" in base or "localhost" in base


def collector_url() -> str:
    return settings.phoenix_collector_endpoint.rstrip("/")


def phoenix_reachable(url: str | None = None, timeout: float = 1.5) -> bool:
    """True when the Phoenix UI answers."""
    target = (url or collector_url()).rstrip("/")
    try:
        with urlopen(target, timeout=timeout) as response:
            return 200 <= getattr(response, "status", 200) < 500
    except (URLError, OSError, TimeoutError, ValueError):
        return False


def _container_state() -> str:
    """``running``, ``exited``, or empty when the named container does not exist."""
    result = run_command(
        ["docker", "inspect", "-f", "{{.State.Status}}", CONTAINER_NAME],
        timeout=5.0,
    )
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def start_local_phoenix() -> PhoenixRuntime:
    """Ensure local Phoenix is up. Reuses a live collector; otherwise starts Docker."""
    url = collector_url()
    if not settings.tracing_enabled:
        return PhoenixRuntime(
            url=url, running=False, managed=False, detail="Tracing is disabled"
        )
    if not is_local_collector(url):
        running = phoenix_reachable(url)
        return PhoenixRuntime(
            url=url,
            running=running,
            managed=False,
            detail="Using the configured Phoenix collector"
            if running
            else "Phoenix collector is not reachable",
        )
    if phoenix_reachable(url):
        return PhoenixRuntime(
            url=url, running=True, managed=True, detail="Phoenix already running"
        )

    docker = run_command(["docker", "info"], timeout=5.0)
    if docker.returncode != 0:
        return PhoenixRuntime(
            url=url,
            running=False,
            managed=False,
            detail="Docker is not reachable, so Phoenix tracing stays off",
        )

    state = _container_state()
    if state == "running":
        started = _wait_until_reachable(url)
        return PhoenixRuntime(
            url=url,
            running=started,
            managed=True,
            detail="Phoenix already running"
            if started
            else "Phoenix container is up but the UI is not ready",
        )
    if state:
        start = run_command(["docker", "start", CONTAINER_NAME], timeout=20.0)
    else:
        start = run_command(
            [
                "docker",
                "run",
                "-d",
                "--name",
                CONTAINER_NAME,
                "-p",
                "6006:6006",
                "-p",
                "4317:4317",
                "-e",
                "PHOENIX_ENABLE_AUTH=false",
                IMAGE,
            ],
            timeout=60.0,
        )
    if start.returncode != 0:
        detail = (
            (start.stderr or start.stdout or "could not start Phoenix")
            .strip()
            .splitlines()[0]
        )
        logger.warning("gui phoenix start failed: %s", detail)
        return PhoenixRuntime(url=url, running=False, managed=False, detail=detail)

    ready = _wait_until_reachable(url)
    if ready:
        logger.info("gui phoenix tracing ready at %s", url)
        return PhoenixRuntime(
            url=url, running=True, managed=True, detail="Phoenix tracing on"
        )
    return PhoenixRuntime(
        url=url,
        running=False,
        managed=True,
        detail="Phoenix started but the UI did not become ready",
    )


def stop_local_phoenix() -> None:
    """Stop the local Phoenix container. Best-effort; never raises."""
    if not is_local_collector():
        return
    result = run_command(["docker", "stop", CONTAINER_NAME], timeout=20.0)
    if result.returncode == 0:
        logger.info("gui phoenix tracing stopped")
        return
    logger.debug(
        "gui phoenix stop skipped: %s", (result.stderr or result.stdout or "").strip()
    )


def _wait_until_reachable(url: str) -> bool:
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        if phoenix_reachable(url):
            return True
        time.sleep(POLL_S)
    return False
