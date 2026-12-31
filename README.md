# como

`como` is a terminal coding agent. You talk to it in the terminal; it can read and edit files, run commands, and keep a session going until the job is done.

This project runs locally. It uses a Python virtual environment and a `.env` file. Local tracing goes to Arize Phoenix in Docker. Local sandboxing also uses Docker. Session history is stored as JSONL under `.como/`.

## Startup

From the repo root:

```bash
# 1. Create and activate a virtual environment (once, then every new shell)
python3 -m venv .venv
source .venv/bin/activate

# 2. Install the package and its dependencies
pip install -r requirements.txt
pip install -e .

# 3. Create your local config
cp .env.example .env
# Edit .env and set GEMINI_API_KEY. Leave LLM_PROVIDER=gemini unless you are switching providers.

# 4. Optional: start local Phoenix tracing
# Auth must be off for local OTLP export.
docker run -d --name como-phoenix \
  -p 6006:6006 -p 4317:4317 \
  -e PHOENIX_ENABLE_AUTH=false \
  arizephoenix/phoenix:latest
# Phoenix UI: http://127.0.0.1:6006
# If Phoenix is not running, como still starts; tracing just stays off.

# 5. Optional: Docker sandbox
# Needed only when SANDBOX_MODE=docker. The default is SANDBOX_MODE=none.
docker info

# 6. Start the interactive agent
como
```

Useful variants after the venv is active:

```bash
como --resume                  # continue the latest session
como --resume <session-id>     # continue a named session
como sessions                  # list sessions in this directory
como run "list the python files"
SANDBOX_MODE=docker como --repo .
```

Inside the REPL, type a request and press Enter. `/quit` or Ctrl-D ends the session.

## Shutdown

```bash
# 1. Leave the REPL
# Type /quit, or press Ctrl-D. como writes session memory and tears down any sandbox it started.

# 2. Stop local Phoenix, if you started it
docker stop como-phoenix
docker rm como-phoenix

# 3. Leave the virtual environment
deactivate
```

If a Docker sandbox container is still running after a crash, stop it with `docker ps` and `docker stop <container-id>`.

## Config

Copy `.env.example` to `.env`. The default provider is Gemini. Tracing is on when Phoenix is reachable at `PHOENIX_COLLECTOR_ENDPOINT` (default `http://127.0.0.1:6006`).

Logs go to `.como/logs/como.log`. Sessions go to `.como/sessions/`.

## Package map

See [`src/como/README.md`](src/como/README.md) for what each folder inside the `como` package does.
