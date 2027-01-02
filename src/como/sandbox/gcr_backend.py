"""The Cloud Run sandbox backend — fresh ``sandbox exec`` per call + pathlib file ops.

One named Cloud Run sandbox per session (``sandbox run <id> --detach``), with the host
Workspace bind-mounted at ``/workspace``. **Fresh-exec**: each command is a new
``sandbox exec`` (``cd`` / ``export`` do not persist; the filesystem does); on timeout
only the exec client dies — the sandbox and its filesystem survive. File ops are plain
:mod:`pathlib` on the **live bind mount** (always truthful, zero remote plumbing), so
``export`` is a no-op. A set ``SANDBOX_GIT_TOKEN`` is **direct-injected** into the
sandbox env as ``GITHUB_TOKEN`` (+ git's credential helper) — the same mechanism docker
uses (ADR-0016 §2); unset, the ``sandbox run`` is byte-identical to the no-token case.

The Cloud Run ``sandbox`` CLI is driven directly (no SDK). It is available only inside a
Cloud Run container deployed with ``--sandbox-launcher``. Fresh subprocesses per call
keep teardown loop-independent. No Cloud Run type leaks past this module: callers see
only :class:`~como.tools.exec.ExecResult` and
:class:`~como.sandbox.executor.FileStat`.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shlex
import shutil
import signal
import uuid
from pathlib import Path, PurePosixPath

from como.sandbox.executor import FileStat, WorkspaceEscape
from como.sandbox.workspace import (
    GIT_CREDENTIAL_HELPER,
    GIT_TOKEN_ENV,
    git_config_pairs,
    sandbox_git_token,
)
from como.tools.exec import ExecResult

logger = logging.getLogger(__name__)

# The sandbox-side Workspace: the bind-mount target and every command's working directory.
_WORKSPACE = "/workspace"

# Cloud Run injects the sandbox CLI here when the resource is deployed with --sandbox-launcher.
_SANDBOX_BIN = "/usr/local/gcp/bin/sandbox"

# Sandboxes inherit no host env, so PATH is empty unless we set it. ``bash``, ``find``, and
# ``apt-get`` are then unfindable even though the harness image ships them.
_SANDBOX_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

# Grace between SIGTERM and the SIGKILL escalation for a timed-out ``sandbox exec`` client.
_KILL_GRACE_S = 2.0

# Killed-by-signal sentinel for a timeout (mirrors ``LocalExecutor``).
_TIMEOUT_EXIT = -signal.SIGKILL

# Rendered when the sandbox CLI cannot even be spawned: a ``bash`` call surfaces a failure
# (125 = the generic "sandbox unavailable" code), never a crash.
_SANDBOX_LOST_EXIT = 125
_SANDBOX_LOST_NOTE = "The Cloud Run sandbox became unreachable — the session was lost."

# The slim Python base ships no git and no gh; both are installed once per session sandbox.
_GIT_INSTALL_CMD = (
    "apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates"
)
_GH_INSTALL_CMD = (
    "mkdir -p -m 755 /etc/apt/keyrings && "
    "curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg "
    "-o /etc/apt/keyrings/githubcli-archive-keyring.gpg && "
    "chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg && "
    'echo "deb [arch=$(dpkg --print-architecture) '
    "signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] "
    'https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list && '
    "apt-get update && apt-get install -y --no-install-recommends gh"
)
_GIT_INSTALL_TIMEOUT_S = 180.0


def sandbox_cli_path() -> str | None:
    """Absolute path of the Cloud Run ``sandbox`` CLI, or ``None`` when it is not available.

    Prefers the Cloud Run inject path, then ``sandbox`` on ``PATH``. Presence only — a
    missing binary means this process is not inside a ``--sandbox-launcher`` container.
    """
    injected = Path(_SANDBOX_BIN)
    if injected.is_file():
        return str(injected)
    return shutil.which("sandbox")


class GcrBackend:
    """Run commands + file ops in one Cloud Run sandbox, fresh-exec.

    Construction is **inert** — the named sandbox starts on :meth:`create` (lazily on the
    first ``run`` or eagerly via ``start``). Not safe for concurrent :meth:`exec` calls
    on one instance.
    """

    def __init__(self) -> None:
        self._sandbox_id: str | None = None
        # The resolved host Workspace bind-mounted at ``/workspace``; the base of every file op.
        self._workspace: Path | None = None

    # --- lifecycle ------------------------------------------------------------------------------

    async def create(self, workspace: Path) -> None:
        """Start the named sandbox, bind-mounting ``workspace`` at ``/workspace``.

        Idempotent. A failed ``sandbox run`` raises :class:`RuntimeError` (the executor
        renders it; the warm-up call site degrades to lazy). A set ``SANDBOX_GIT_TOKEN``
        is handed to the sandbox through the CLI client's own env, never through the argv.
        """
        if self._sandbox_id is not None:
            return
        cli = sandbox_cli_path()
        if cli is None:
            raise RuntimeError(
                "Cloud Run sandbox CLI is not available — run como on Cloud Run with "
                "--sandbox-launcher"
            )
        workspace = workspace.resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        self._workspace = workspace
        sandbox_id = f"como-{uuid.uuid4().hex[:12]}"
        proc = await asyncio.create_subprocess_exec(
            cli,
            *self._run_args(sandbox_id, workspace),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_run_env(),
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(
                f"sandbox run failed (exit {proc.returncode}): {_como(stderr or stdout).strip()}"
            )
        self._sandbox_id = sandbox_id
        logger.info("[sandbox] gcr start %s workspace=%s", sandbox_id, workspace)
        await self._install_git(sandbox_id)

    async def export(self) -> None:
        """No-op: the bind mount is live, so the host Workspace already IS the sandbox filesystem."""
        return None

    async def destroy(self) -> None:
        """Force-delete the session sandbox — ``sandbox delete --force`` (idempotent, best-effort)."""
        sandbox_id, self._sandbox_id = self._sandbox_id, None
        self._workspace = None
        if sandbox_id is None:
            return
        logger.info("[sandbox] gcr stop %s", sandbox_id)
        await _run_sandbox_quiet("delete", "--force", sandbox_id)

    # --- command exec ---------------------------------------------------------------------------

    async def exec(self, *args: str, timeout_s: float) -> ExecResult:
        """Run one fresh ``sandbox exec -w /workspace <id> -- <args>``; kill only it on timeout.

        Separate stdout/stderr (no merge). On timeout the ``sandbox exec`` **client**
        process group is killed (SIGTERM→SIGKILL) — the sandbox and its filesystem
        survive — and the partial output returns with ``timed_out=True``. A spawn
        :class:`OSError` renders the exit-125 failure (never-crash).
        """
        sandbox_id = self._sandbox_id
        cli = sandbox_cli_path()
        if sandbox_id is None or cli is None:
            return ExecResult(
                "",
                "the Cloud Run sandbox is not running",
                _SANDBOX_LOST_EXIT,
                timed_out=False,
                note=_SANDBOX_LOST_NOTE,
            )
        try:
            proc = await asyncio.create_subprocess_exec(
                cli,
                *self._exec_args(sandbox_id, args),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=_run_env(),
                start_new_session=True,
            )
        except OSError as exc:
            logger.warning("[sandbox] gcr exec could not spawn: %s", exc)
            return ExecResult(
                "", str(exc), _SANDBOX_LOST_EXIT, timed_out=False, note=_SANDBOX_LOST_NOTE
            )

        comm = asyncio.ensure_future(proc.communicate())
        done, _ = await asyncio.wait({comm}, timeout=timeout_s)
        if not done:
            stdout, stderr = await self._terminate(proc, comm)
            logger.debug(
                "[sandbox] $ %s timed out after %gs → exec killed (sandbox survives)",
                args,
                timeout_s,
            )
            return ExecResult(
                _como(stdout), _como(stderr), _TIMEOUT_EXIT, timed_out=True, note=""
            )
        stdout, stderr = await comm
        exit_code = proc.returncode if proc.returncode is not None else 0
        logger.debug("[sandbox] exec %s → exit=%d bytes=%d", " ".join(args), exit_code, len(stdout))
        return ExecResult(_como(stdout), _como(stderr), exit_code, timed_out=False, note="")

    @staticmethod
    async def _terminate(
        proc: asyncio.subprocess.Process, comm: asyncio.Future[tuple[bytes, bytes]]
    ) -> tuple[bytes, bytes]:
        """Kill the timed-out ``sandbox exec`` client's process group and drain its partial output."""
        _signal_group(proc, signal.SIGTERM)
        done, _ = await asyncio.wait({comm}, timeout=_KILL_GRACE_S)
        if not done:
            _signal_group(proc, signal.SIGKILL)
        return await comm

    # --- file ops (pathlib on the bind mount) ---------------------------------------------------

    async def read_bytes(self, rel: str) -> bytes:
        """Read the bytes of the logical Workspace path ``rel`` (straight off the mount)."""
        return self._path(rel).read_bytes()

    async def write_bytes(self, rel: str, data: bytes) -> None:
        """Write ``data`` to the logical Workspace path ``rel``, creating parent directories."""
        path = self._path(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def make_directory(self, rel: str) -> None:
        """Create the logical Workspace directory ``rel`` (parents included, idempotent)."""
        self._path(rel).mkdir(parents=True, exist_ok=True)

    async def stat(self, rel: str) -> FileStat | None:
        """Return the :class:`~como.sandbox.executor.FileStat` for ``rel``, or ``None`` if absent."""
        path = self._path(rel)
        try:
            st = path.stat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        return FileStat(path=rel, is_dir=path.is_dir(), size=st.st_size)

    async def list_dir(self, rel: str) -> list[FileStat]:
        """List ``rel``'s entries as :class:`~como.sandbox.executor.FileStat`s (logical paths, sorted)."""
        base = self._path(rel)
        prefix = PurePosixPath(rel) if rel else None
        entries: list[FileStat] = []
        for child in sorted(base.iterdir(), key=lambda p: p.name):
            st = child.stat()
            child_rel = str(prefix / child.name) if prefix is not None else child.name
            entries.append(FileStat(path=child_rel, is_dir=child.is_dir(), size=st.st_size))
        return entries

    async def remove(self, rel: str) -> None:
        """Remove the logical Workspace path ``rel`` — a file, or a directory tree (``rmtree``)."""
        path = self._path(rel)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)

    def _path(self, rel: str) -> Path:
        """Resolve a logical Workspace path ``rel`` to its **contained** host path on the bind mount.

        String math above the seam already rejects ``..`` / absolute escapes, but cannot see a
        **symlink**: the mount is shared with the parent container, so a symlink planted by
        sandboxed ``bash`` could be followed off the mount. Resolve physically and raise
        :class:`WorkspaceEscape` if the path lands outside the Workspace root.
        """
        if self._workspace is None:
            raise RuntimeError("GcrBackend file ops require a created workspace")
        resolved = (self._workspace / rel).resolve()
        if resolved != self._workspace and self._workspace not in resolved.parents:
            raise WorkspaceEscape(
                f"path {rel!r} escapes the workspace sandbox (resolves outside the bind mount)"
            )
        return resolved

    # --- sandbox CLI argv -----------------------------------------------------------------------

    def _run_args(self, sandbox_id: str, workspace: Path) -> list[str]:
        """Build the ``sandbox run`` argv for the keeper session.

        Detached, writable, with outbound network (git / apt / pip), Workspace bind-mounted
        at ``/workspace``. A set ``SANDBOX_GIT_TOKEN`` adds a **value-less** ``-e GITHUB_TOKEN``,
        filled from the client's env (:func:`_run_env`). Idle with no command so later
        ``sandbox exec`` calls reuse the same session.
        """
        args = [
            "run",
            sandbox_id,
            "--detach",
            "--write",
            "--allow-egress",
            "--mount",
            f"type=bind,src={workspace},dst={_WORKSPACE}",
            "-w",
            _WORKSPACE,
        ]
        args += _env_flags()
        return args

    def _exec_args(self, sandbox_id: str, args: tuple[str, ...]) -> list[str]:
        """Build the ``sandbox exec`` argv for one fresh command in ``/workspace``."""
        exec_args = [
            "exec",
            "--stdin=false",
            "-w",
            _WORKSPACE,
            *_env_flags(),
            sandbox_id,
            "--",
            *args,
        ]
        return exec_args

    async def _install_git(self, sandbox_id: str) -> None:
        """Best-effort install of git + gh, then git config, in the fresh sandbox."""
        cli = sandbox_cli_path()
        if cli is None:
            return
        try:
            proc = await asyncio.create_subprocess_exec(
                cli,
                "exec",
                "--stdin=false",
                *_env_flags(),
                sandbox_id,
                "--",
                "sh",
                "-c",
                _git_setup_command(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=_run_env(),
            )
        except OSError as exc:
            logger.warning(
                "[sandbox] git+gh install could not spawn: %s (continuing without them)", exc
            )
            return
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=_GIT_INSTALL_TIMEOUT_S)
        except TimeoutError:
            proc.kill()
            with contextlib.suppress(Exception):
                await proc.wait()
            logger.warning(
                "[sandbox] git+gh install timed out after %gs (continuing without them)",
                _GIT_INSTALL_TIMEOUT_S,
            )
            return
        if proc.returncode != 0:
            logger.warning(
                "[sandbox] git+gh install failed (exit %s; continuing without them): %s",
                proc.returncode,
                _como(stdout).strip()[-500:],
            )
            return
        logger.info("[sandbox] git + gh installed in sandbox %s", sandbox_id)


def _signal_group(process: asyncio.subprocess.Process, sig: signal.Signals) -> None:
    """Send ``sig`` to the ``sandbox exec`` client's whole process group; tolerate an already-dead one."""
    if process.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, sig)


async def _run_sandbox_quiet(*args: str) -> None:
    """Run ``sandbox <args>`` to completion, discarding output; swallow every failure (best-effort)."""
    cli = sandbox_cli_path()
    if cli is None:
        return
    with contextlib.suppress(Exception):
        proc = await asyncio.create_subprocess_exec(
            cli,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()


def _como(raw: bytes) -> str:
    """como captured subprocess bytes as UTF-8, replacing undecodable bytes (never crash)."""
    return raw.decode("utf-8", errors="replace")


def _env_flags() -> list[str]:
    """``-e`` flags every sandbox process needs: PATH, HOME, and the optional git token name."""
    flags = ["-e", f"PATH={_SANDBOX_PATH}", "-e", f"HOME={_WORKSPACE}"]
    if sandbox_git_token():
        flags += ["-e", GIT_TOKEN_ENV]
    return flags


def _run_env() -> dict[str, str] | None:
    """The env for the ``sandbox`` **client** process — the token's only carrier (ADR-0016 §2).

    ``None`` (inherit) when no ``SANDBOX_GIT_TOKEN`` is set. When one is set, the value
    rides here and the argv only names the var (``-e GITHUB_TOKEN``), so the token is
    never visible in a process listing nor in any argv a failure could render.
    """
    token = sandbox_git_token()
    if not token:
        return None
    return {**os.environ, GIT_TOKEN_ENV: token}


def _git_setup_command() -> str:
    """The ``sh -c`` line installing git + gh and (only on success) configuring git in the sandbox."""
    parts = [_GIT_INSTALL_CMD, _GH_INSTALL_CMD]
    parts += [
        f"git config --global {key} {shlex.quote(value)}" for key, value in git_config_pairs()
    ]
    if sandbox_git_token():
        parts.append(GIT_CREDENTIAL_HELPER)
    return " && ".join(parts)
