"""Launch the local GUI with uvicorn, with Phoenix tracing tied to the process."""

from __future__ import annotations

import logging
import threading
import webbrowser
from pathlib import Path

import uvicorn

from como.gui.app import create_app
from como.gui.phoenix import start_local_phoenix, stop_local_phoenix

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def serve(
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    open_browser: bool = True,
    cwd: Path | None = None,
) -> None:
    """Serve the console until interrupted. Starts Phoenix first and stops it on exit."""
    phoenix = start_local_phoenix()
    app = create_app(cwd=cwd or Path.cwd())
    url = f"http://{host}:{port}"
    logger.info("como gui listening on %s", url)
    if phoenix.running:
        logger.info("como gui phoenix at %s", phoenix.url)
    else:
        logger.warning("como gui phoenix: %s", phoenix.detail)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        stop_local_phoenix()
