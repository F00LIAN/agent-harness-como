# como

`como` is a terminal coding agent. You talk to it in the terminal; it can read and edit files, run commands, and keep a session going until the job is done.

This project runs locally. It uses a Python virtual environment and a `.env` file. Local tracing goes to Arize Phoenix in Docker. Local sandboxing also uses Docker. Session history is stored as JSONL under `.como/`. The same harness can also run as a Cloud Run job; see Sandboxing below.

## Startup Local Machine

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
# `como gui` starts and stops this collector for you. The REPL still expects it to be up.
docker run -d --name como-phoenix \
  -p 6006:6006 -p 4317:4317 \
  -e PHOENIX_ENABLE_AUTH=false \
  arizephoenix/phoenix:latest
# Phoenix UI: http://127.0.0.1:6006
# If Phoenix is not running, como still starts; tracing just stays off.

# 5. Optional: Docker sandbox
# Needed only when SANDBOX_MODE=docker. The default is SANDBOX_MODE=none.
# Full local Docker setup: see Sandboxing below.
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
como gui                       # browser console for self-hosted, Docker, and Cloud Run
SANDBOX_MODE=docker como --repo .
```

Inside the REPL, type a request and press Enter. `/quit` or Ctrl-D ends the session.

## Browser console

`como gui` starts a local page at `http://127.0.0.1:8765`. Pick where the task should run:

| Backend | What it talks to |
|---|---|
| Self-hosted | `como run` on this machine, host shell (`SANDBOX_MODE=none`) |
| Local Docker | `como run` with `SANDBOX_MODE=docker` and a Workspace clone |
| Cloud Run | the deployed `como-run` job, through `gcloud` |

The page shows each backend's readiness, a Model dropdown (Gemini only), a user dialog, and the Phoenix tracing UI. Job history lives under `.como/gui/jobs`. Cloud Run needs a working `gcloud` login. Docker needs a running daemon. The console binds localhost by default.

`como gui` also starts local Phoenix tracing in Docker (`como-phoenix` on port 6006). Ctrl-C or otherwise leaving the console stops that Phoenix container.

```bash
como gui
como gui --port 8765 --no-open
```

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

On a laptop, logs go to `.como/logs/como.log`. Sessions go to `.como/sessions/`. Cloud Run logging is covered in the Cloud Run section below.

## Memory and context

`como` keeps four things that are easy to confuse:

| Layer | Where it lives | What it holds | When the model sees it |
|---|---|---|---|
| Conversation history | RAM | Prompts, replies, tool calls, tool results | Every model request in the REPL session |
| Session log | `.como/sessions/*.jsonl` | The same messages, on disk | Only after `como --resume` |
| Project memory | `.como/MEMORY.md` | One dated sentence per finished session | Every run, in the instructions |
| Project rules | `AGENTS.md` files | Instructions you write | Every run, in the instructions |

The conversation history is the active, working memory. The other three are files.

### When things are written

This is when the interactive REPL writes. GUI tasks are covered below.

| Moment | Session log | `MEMORY.md` |
|---|---|---|
| A turn ends, crashes, or is aborted | New messages are appended | No change |
| Full compaction | A checkpoint (summary plus recent messages) is appended | No change |
| `/clear` | A clear marker is appended | A summary is appended, then the history is wiped |
| `/quit` or Ctrl-D | No further change | A summary is appended |

#### Example: when `MEMORY.md` is written

| Step | What you do | `MEMORY.md` |
|---|---|---|
| 1 | Start `como` | Read, not changed |
| 2 | "Add a `--verbose` flag to the CLI" | Not changed |
| 3 | "Now add a test for it" | Not changed |
| 4 | `/clear` | A line summarizing steps 2 and 3 is added |
| 5 | "Update the README for the flag" | Not changed |
| 6 | `/quit` | A line summarizing step 5 is added |

The file then ends with something like this (the wording comes from the model, so it will vary):

```text
- 2027-01-01: Added a --verbose flag to the CLI with a test.
- 2027-01-01: Documented the --verbose flag in the README.
```

Nothing is written between turns. If the process is killed at step 3, no line is added, but the session log still has the turns that had finished.

#### Interactive sessions, GUI tasks, and `como run`

`como run` takes one task, prints the answer, and exits. By default it does not write a session log or update `MEMORY.md`. With `--remember` it writes both when the task ends. The GUI passes this flag for Self-hosted and Local Docker tasks.

| | `como` | GUI: Self-hosted or Docker | GUI: Cloud Run | `como run` |
|---|---|---|---|---|
| Writes a session log | Yes | Yes | No | Only with `--remember` |
| Adds to `MEMORY.md` | Yes | Yes | No | Only with `--remember` |
| Can be continued with `--resume` | Yes | Yes | No | Only with `--remember` |

Each GUI task is its own session, so it adds its own line to `MEMORY.md` and its own log.

Cloud Run tasks are not remembered yet. The job's disk is discarded when it ends, so memory would have to live in durable storage such as a Cloud Storage bucket. An always-on instance would not solve this, because its local files are also lost when it restarts.

Other records, such as Phoenix traces, application logs, and GUI job history under `.como/gui/jobs`, are not loaded back as memory.

### Memory

When a session ends, a separate Gemini call reads your prompts and the replies, without tool output, and writes one sentence. `como` appends it to `.como/MEMORY.md` with the date:

```text
- 2027-01-01: Added memory and compaction notes to the README.
```

The next run reads the file into its instructions. Nothing is searched or retrieved: the model gets the whole file.

Without `GEMINI_API_KEY` the summary is skipped, even if another provider runs the session. A killed process or a failed call also leaves `MEMORY.md` unchanged.

### Memory with compression

`MEMORY.md` is capped at 200 lines and 25,000 bytes so it cannot take over the input window. The cap is applied in two steps:

1. **Trim.** After each new sentence is appended, the oldest lines are dropped until the file fits both limits. No model is involved.
2. **Compress.** If the file is then at 200 lines, a Gemini call merges duplicates, removes outdated or one-off notes, and rewrites it shorter. If that call fails, the trimmed file is kept.

Compression is triggered by the line count only. If lines average more than about 125 bytes, the byte limit trims the file before it reaches 200 lines, so compression never runs and old notes are simply dropped.

| Setting | Default | Effect |
|---|---|---|
| `MEMORY_MAX_LINES` | `200` | Line limit, and the compression trigger |
| `MEMORY_MAX_BYTES` | `25000` | Size limit |
| `MEMORY_COMPRESSION_ENABLED` | `true` | `false` trims only |

### What goes into a model request

1. The instructions, rebuilt each time: the base prompt, the active agent's prompt, `AGENTS.md` files from the filesystem root down to the launch directory, `.como/MEMORY.md`, and the skills catalog.
2. The conversation history.

Explore subagents get the same memory files but start with an empty conversation history.

### Resuming

`como --resume` loads the latest log, and `como --resume <session-id>` loads a named one. New turns go to a new file.

Known limitation: the new file does not copy the loaded history. Resuming that new file restores only the turns added after the first resume, unless a full compaction wrote a checkpoint into it. The older file is still on disk and can be resumed by its ID.

## Compaction

Compaction shrinks the conversation history so a long session still fits in the model's input window. It is separate from memory compression, which shrinks `MEMORY.md`.

After each turn, the REPL compares the input size reported by the provider with the model's window.

| | Microcompaction | Full compaction |
|---|---|---|
| Starts at | 60% of the window | 80% of the window |
| What it does | Replaces old tool output with a placeholder | Replaces older messages with a summary |
| Model call | No | Yes, to the active provider |
| Saved to the session log | No | Yes, as a checkpoint |

Both leave about the last 20,000 tokens untouched. Full compaction never separates a tool call from its result. Its summary has fixed headings: Goal, Constraints & Preferences, Progress, Key Decisions, Next Steps, and Critical Context. If the summary call fails, the history stays as it was.

`/compact` runs full compaction on demand. `como run` does not compact.

| Setting | Default | Effect |
|---|---|---|
| `COMPACTION_ENABLED` | `true` | `false` stops automatic compaction; `/compact` still works |
| `MICROCOMPACTION_RESERVE_FRACTION` | `0.40` | Share of the window still free when microcompaction starts |
| `COMPACTION_RESERVE_FRACTION` | `0.20` | Share of the window still free when full compaction starts |
| `COMPACTION_KEEP_RECENT_TOKENS` | `20000` | Recent history left untouched |
| `COMPACTION_CONTEXT_WINDOW_TOKENS` | detected | Overrides the window size |

When the window size is not set, `como` asks the provider, then checks a built-in table, then assumes 200,000 tokens.

## Skills

A skill is a saved set of instructions for a kind of task. Each one is a folder with a `SKILL.md` file:

```text
.como/skills/release-notes/
├── SKILL.md
└── scripts/          # optional bundled files
```

```markdown
---
name: release-notes
description: Write release notes from the commits since the last tag.
---

1. Find the last tag.
2. Read the commits since then.
3. Group them into features and fixes.
```

Only the name and description of each skill go into every request. The full instructions are loaded when needed, which keeps the context small:

- The model calls `skill("release-notes")` when the task matches the description.
- You type `/release-notes`, optionally followed by more detail. This also works in `como run`.

Loading a skill needs no approval. The commands and file changes it asks for still go through permissions.

`review-diff` and `commit` are built in. Project skills live one level under `.como/skills/`; folders nested deeper are not loaded. A project skill with the same name as a built-in replaces it, and a malformed one is skipped with a warning in the log. Files a skill creates go to `.como/outputs/` unless you name another place.

## Code intelligence (LSP)

`como` can ask a language server about your code. The default is `ty server`. `ty` is not listed in `requirements.txt`, so install it into the venv and keep the venv active when you start `como`:

```bash
pip install ty
```

It is used in two ways:

| Use | When it happens | What the model gets |
|---|---|---|
| `lsp` tool | The model chooses to call it | Definition, references, hover text, or diagnostics |
| Post-edit check | Automatically after `write` or `edit` on a `.py` file | Up to 10 errors, added to the tool result |

The server starts on first use, one per project root, and stops when the REPL exits. If it cannot start, the `lsp` tool tells the model to use `read` and `grep` instead, and the post-edit check stays silent. The failure is recorded in `.como/logs/como.log`.

Set `LSP_ENABLED=false` to turn both off, or `LSP_DIAGNOSTICS_ON_EDIT=false` to turn off only the post-edit check.

## Tracing

Tracing is the play-by-play of a turn. The session JSONL is the conversation notebook: what you typed and what `como` answered. Phoenix records the steps in between: each model call, each tool call, token counts, timing, and any exception.

That matters because a coding agent can fail in the middle of a turn. The terminal may only show a short error, or nothing at all after an interrupt. Open `http://127.0.0.1:6006` and inspect the `chat_turn` span to see which tool ran, how long the model took, and the traceback if the turn crashed or was cancelled.

Tracing is optional. If Phoenix is not running, `como` still starts and the REPL still writes its session log. Start Phoenix only when you want to watch or debug a run.

On Cloud Run the same exporter sends traces to the Phoenix service URL in `PHOENIX_COLLECTOR_ENDPOINT`. Open that URL after a job finishes and look for the headless run span.

## Sandboxing

Sandboxing is how `como` moves from a coding agent that runs a raw shell on your machine to one that works inside an isolated workspace. The tools stay the same. What changes is where those tools are allowed to touch files and processes.

### 1. Raw shell

The default is `SANDBOX_MODE=none`. `bash` and the file tools run on the host, in the directory where you started `como`. That is the raw shell: fast, simple, and the same as running the commands yourself.

Two guards still apply. Permissions ask before a write or a command unless a rule allows it. A timeout kills a process that runs too long. Those guards are policy. The process still sees your real project files, your home directory, and whatever the shell user can reach.

Use this mode for trusted local work.

### 2. Local Docker sandbox

Local Docker is the sandbox you run on your own machine. `como` still talks to you in the terminal. The agent's `bash`, `read`, `write`, `edit`, `glob`, and `grep` tools work inside one Docker container instead of on your real project tree.

#### What you need

Docker must be installed and the daemon must be running. Check that first:

```bash
docker info
```

If that command fails, start Docker and try again. `como` refuses `SANDBOX_MODE=docker` when the daemon is unreachable.

The default worker image is `python:3.12-slim-bookworm`. Docker pulls it on the first sandbox start. Override it with `SANDBOX_IMAGE` if you want a different image. The image must include `bash`.

#### Start a local Docker session

From the repo root, with the venv active:

```bash
# Work on a clone of this project
SANDBOX_MODE=docker como --repo .

# Same thing, with a fast local clone of a path on disk
SANDBOX_MODE=docker como --repo . --local

# Work on a remote repo
SANDBOX_MODE=docker como --repo https://github.com/OWNER/REPO

# Headless: one task, then exit
SANDBOX_MODE=docker como run --repo . "list the python files"
```

`--repo` is required only when you want a clone. Without it, `como` starts from an empty Workspace at `.como/sandbox`. You can also set `SANDBOX_MODE=docker` and `SANDBOX_REPO` in `.env`.

At launch you should see lines like:

```text
como - cloning . into the workspace…
como - starting docker sandbox (python:3.12-slim-bookworm)…
```

The clone line appears only when a repo was given and the Workspace is still empty. A Workspace that already has files is reused, so a later session continues the same tree.

#### What Docker is running

`como` starts one keeper container for the session:

```bash
docker run -d --rm \
  -v "$PWD/.como/sandbox:/workspace" \
  -w /workspace \
  python:3.12-slim-bookworm \
  sleep infinity
```

That container stays up until the session ends. Each `bash` call is a new `docker exec` into `/workspace`. `cd` and `export` last for that one command. Files written by `bash` are visible to `read`, and a file the agent deletes is gone from `glob`.

On the first start, `como` installs `git` and `gh` inside the container, because the slim image ships neither. That install needs network and can take a short while. If it fails, the session still runs; git commands inside the sandbox may then fail.

You can watch the keeper while a session is open:

```bash
docker ps
```

#### Where files live

Two directories matter, and they stay separate:

| Path | Role |
|---|---|
| `.como/sandbox` | The isolated Workspace. This is the tree the agent edits. Docker mounts it at `/workspace`. |
| `.como/sessions`, `.como/logs`, `.como/MEMORY.md`, `.como/skills` | Harness files. These stay in the directory where you launched `como`. |

Your original project files stay where they are. The agent works on the clone under `.como/sandbox`. Your `.env` stays on the host. The container does not receive the harness API keys.

#### Get the work back

When the session ends, or when you type `/ship` while idle, `como` can hand the Workspace back as a `como/<session-id>` branch. Those git commands run on the host against `.como/sandbox`. A failed push still leaves the branch on disk.

The sandbox receives a git token only when you set `SANDBOX_GIT_TOKEN`. Use a scoped, revocable token. Leave it unset when host-side hand-back is enough.

#### Stop

`/quit` or Ctrl-D tears the container down. If a container is still running after a crash:

```bash
docker ps
docker stop <container-id>
```

### 3. Serverless sandbox on Google Cloud Run

Cloud Run is the serverless step. The harness image runs as a Cloud Run **job** with sandboxes enabled. One execution is one headless `como run`: clone, work, print the answer, exit.

The laptop REPL stays on Docker. `SANDBOX_MODE=gcr` is for the process that is already running inside Cloud Run with `--sandbox-launcher`. Cloud Run sandboxes are a Preview feature.

#### What gets deployed

| Piece | Role |
|---|---|
| `Dockerfile` | Builds the `como` image. |
| `scripts/cloud-run-deploy.sh` | Pushes the image, stores secrets, starts Phoenix, creates the `como-run` job. |
| `scripts/cloud-run-execute.sh` | Runs one task on that job. |
| `como remote deploy\|run\|attempts\|logs` | The same deploy and execute steps from the `como` CLI, plus parallel attempts. |
| Cloud Run service `como-phoenix` | Phoenix UI and OTLP collector. |
| Cloud Run job `como-run` | The harness, with `SANDBOX_MODE=gcr` and this project's `SANDBOX_REPO`. |

Inside the job container the sandbox CLI lives at `/usr/local/gcp/bin/sandbox`. The session shape matches Docker:

1. Clone the repo into `.como/sandbox` on the job container.
2. Start one named sandbox and bind-mount that Workspace at `/workspace`.
3. Run each tool call with `sandbox exec`.
4. Hand back or leave the answer in the job logs, then delete the sandbox.

Cloud Run sandboxes start locked down. The harness environment, secrets, and the metadata server stay on the parent container. Outbound network stays off until `--allow-egress` is set. The host filesystem is read-only until `--write` is set. `como` sets both, and bind-mounts the Workspace.

The job clones `SANDBOX_REPO` on every execution. For this project that URL is `https://github.com/F00LIAN/agent-harness-como.git`, baked into the Cloud Run job at deploy. Pass `SANDBOX_REPO` on execute only when you want a different repo. Use a Git URL. `--repo .` on Cloud Run would clone the job container, which is the image, not your laptop tree.

Cloud Run disks die with the execution. The durable records are Cloud Logging, Phoenix traces, and a git branch when hand-back can push.

#### Process

1. Deploy Phoenix and the `como-run` job.
2. Execute one headless task.
3. Read the answer from the job logs.
4. Open Phoenix for the play-by-play.

You need `gcloud`, a project, billing, and a Gemini key. The first deploy enables Cloud Run, Artifact Registry, Secret Manager, and Cloud Build.

```bash
gcloud auth login
gcloud config set project eatery-c9660

export GEMINI_API_KEY=your-key
# Optional: scoped token if the sandbox itself must push
# export SANDBOX_GIT_TOKEN=ghp_...

./scripts/cloud-run-deploy.sh
```

The deploy script prints the Phoenix URL and the workspace repo. For this project Phoenix stays unauthenticated, matching local Docker. Keep that URL private.

Then run a task. The execute script waits for the job, then prints that execution's logs:

```bash
COMO_TASK='summarize what this project does in 5 bullets' \
  ./scripts/cloud-run-execute.sh
```

The agent's answer is the last block of those logs, just above `Container called exit(0).`

To read the same result again later:

```bash
gcloud run jobs executions list --job como-run --region us-central1

gcloud logging read \
  'resource.type=cloud_run_job AND resource.labels.job_name=como-run AND labels."run.googleapis.com/execution_name"=EXECUTION_NAME' \
  --order=asc \
  --limit 200
```

Replace `EXECUTION_NAME` with the id from the list, for example `como-run-ghrbm`.

Phoenix UI for this deploy: `https://como-phoenix-f7xerynilq-uc.a.run.app`

After a code change, run `./scripts/cloud-run-deploy.sh` again so the job picks up the new image.

#### Logs on Cloud Run

Keep laptop logs local. `.como/logs/como.log` is the right place while you develop on this machine.

On Cloud Run, keep a second copy on stdout. The job container disk is gone when the execution ends, so a file under `.como/logs` cannot be the record. Cloud Run already ships stdout and stderr to Cloud Logging. `como` turns that stdout copy on automatically when it sees `CLOUD_RUN_JOB` or `K_SERVICE`, and the image also sets `COMO_LOG_STDOUT=true`.

Phoenix stays the play-by-play. Cloud Logging stays the text log. Session JSONL stays a laptop REPL feature.

#### Later, for EDB Creative production

This repo is still a project. The same split holds in production, with tighter locks:

- Cloud Logging as the log store, with retention and alerts. Laptop files stay on developer machines.
- Phoenix with auth on, a persistent database such as Cloud SQL, and no public unauthenticated UI.
- Secret Manager for keys. Never bake `.env` into the image.
- A Git URL or Cloud Storage snapshot for the work product, because the job disk is ephemeral.

Do not leave production Phoenix on `--allow-unauthenticated`.

### What isolation buys

Permissions decide whether a tool may run. The sandbox decides where it runs. Use both. A sandbox with network and a broad git token can still push to GitHub, so give it a scoped, revocable token when it needs one. Leave `SANDBOX_GIT_TOKEN` unset when host-side hand-back is enough.

## Package map

See [`src/como/README.md`](src/como/README.md) for what each folder inside the `como` package does.
