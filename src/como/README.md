# What is inside `como`?

`como` is a terminal coding agent: a Pydantic AI ReAct loop wrapped in a harness that manages tools, permissions, context, persistence, and isolation. You give it a task; the model reads and edits files, runs commands, fetches pages, and asks questions until it produces an answer.

The same `build_agent()` is driven three ways:

| Entry point | Behaviour |
|---|---|
| `como` | Interactive REPL. Streams output, asks before mutating actions, accepts input mid-turn. |
| `como run "task"` | Headless, one task, then exit. No approval prompts and no questions. |
| `como gui` | Local web console that launches `como run` locally, or a Cloud Run job. |

## How one turn works

1. `tui` reads a line and submits it to the `harness`.
2. `harness` takes a single-flight lock, so only one turn runs at a time.
3. `agent` builds the instructions (active persona, project memory, skills catalog) and sends the conversation to the model.
4. When the model requests a tool, `permissions` returns allow, ask, or deny.
5. `tools` executes it, on the host or inside the `sandbox`, and the result goes back to the model.
6. Steps 4–5 repeat until the model replies with text. Events stream to the screen throughout, and `context` appends the messages to the session log.

The history is carried into the next turn. It is compacted when it approaches the model's input window.

## Packages

### `agent`
The model loop and its wiring.

- `factory.py` builds the Pydantic AI agent. It is the provider seam: `LLM_PROVIDER` selects `gemini` (default), `openrouter`, or `modal` (an OpenAI-compatible endpoint). Everything else is provider-independent.
- `loop.py` drives `agent.iter()`, converts model and tool activity into events, routes gated calls through the permission gate, and resumes the run with the verdicts.
- `deps.py` defines `AgentDeps`, the object every tool receives: the tool working directory (`cwd`), the artifact root (`harness_home`), the event sink, the permission gate, and the callbacks for approvals and questions.
- `context_window.py` resolves the input-token window of the model actually in use, including a `--model` override. Compaction thresholds depend on it.

### `agents`
Personas, stored as Markdown files with YAML frontmatter (`name`, `description`, `tools`, `mode`, optional `allow`, `deny`, `subagent`) followed by the system prompt. A persona restricts which tools the model can see and sets the starting permission mode. It does not choose the model.

| Persona | Role | Notes |
|---|---|---|
| `build` | Implements changes | The default. Can write, edit, and run commands. |
| `plan` | Researches and proposes | Starts in `plan` mode. Has no write, edit, or bash tool. |
| `code-reviewer` | Reviews diffs | No write or edit tool. `git` commands are pre-approved. |
| `explore` | Read-only investigation | Subagent only, limited to `read`, `glob`, `grep`, `lsp`. |

Select one with `como --agent <name>` or `/agent <name>` in the REPL.

### `config`
One `Settings` object (pydantic-settings) for the whole program. Precedence is: arguments passed in code, then process environment, then `.env`, then defaults. Secrets are `SecretStr`, and placeholder values such as `your-key-here` are treated as unset, so startup fails with a clear message instead of a provider error later. `como_ENV` only changes names, such as the tracing project `como-<env>`. `.env.example` documents the variables.

### `context`
Conversation persistence and compaction.

- `session_log.py` writes an append-only JSONL file per session under `.como/sessions`. `como --resume` replays it, skipping damaged lines.
- `compaction.py` has two tiers. Microcompaction (no model call) starts at 60% of the input window and changes only the in-memory history. Full compaction starts at 80%, asks the model for a summary, and keeps roughly the last 20,000 tokens verbatim. Cuts never separate a tool call from its result.

`/compact` compacts on demand. `/clear` summarizes the conversation into memory and then wipes it.

### `entities`
Shared data models, so modules exchange typed objects rather than loose dictionaries: events, permission requests and decisions, tasks, agent definitions, and skill definitions. The event union in `events.py` is the contract between the loop and the renderer.

### `harness`
Turn lifecycle and input queueing, independent of both the model and the UI.

| Key | While a turn is running |
|---|---|
| Enter | **Steer:** the message is injected before the next model request. |
| Alt+Enter | **Follow-up:** the message runs once the agent would otherwise stop. |
| Esc | **Abort:** stops at the next safe boundary, never mid-tool, and keeps the history. |

`decisions.py` handles approvals and questions through the same input line: while one is pending, your next line answers it.

### `memory`
Project knowledge added to the instructions on every run. It collects `AGENTS.md` files from the working directory up to the filesystem root, then `.como/MEMORY.md`. More specific files come later so that they take precedence. When a session ends, one short model call appends a dated summary to `MEMORY.md`, which is capped at 200 lines and 25,000 bytes.

### `observability`
Tracing to Arize Phoenix, at `http://127.0.0.1:6006` by default (`PHOENIX_COLLECTOR_ENDPOINT`). Traces cover model requests and tool calls, tagged with git commit, model, sandbox mode, and environment. Token cost is recorded only when it is known or configured. If Phoenix is unreachable, one warning is logged and `como` runs without tracing.

### `permissions`
The policy that decides whether a tool call runs. It evaluates deny rules, then allow rules, then the current mode. It never prompts by itself.

| Mode | Read-only tools | `write` / `edit` | `bash` |
|---|---|---|---|
| `default` | allow | ask | ask |
| `edit` | allow | allow | ask |
| `plan` | allow | deny | deny |
| `bypass` | allow | allow | allow |

Rules look like `bash(git *)` or a bare tool name, and come from `.como/settings.json` and the active persona. Answering `a` at an approval prompt saves an allow rule. Shift+Tab cycles modes, and `/mode` sets one.

`como run`, and therefore every `como gui` job, uses `bypass`.

### `remote`
Launches headless runs on the Google Cloud Run job from your terminal, using your `gcloud` login. Each execution is one `como run` in the cloud.

| Command | What it does |
|---|---|
| `como remote deploy` | Runs `scripts/cloud-run-deploy.sh`: builds the image and creates or updates the job and the Phoenix service |
| `como remote run "task"` | Runs one task and prints the answer |
| `como remote attempts "task" --repo <url>` | Runs the same task several times in parallel |
| `como remote logs [execution]` | Prints an execution's logs, the latest by default |

`--model`, `--max-requests`, and `--repo` are passed to the execution as environment overrides, and `--detach` returns without waiting. `cloud_run.py` holds the `gcloud` calls, which `como gui` shares.

### `runtime`
The headless path behind `como run`. There is no terminal UI, `ask_user` returns "no user attached", and nothing pauses for approval.

- `--model` overrides the model for one run.
- `--repo` works on a clone inside the sandbox (requires a sandbox mode).
- `--max-requests` caps model requests.
- `--summary-json` writes the exit reason, token usage, cost, hand-back branch, and output as JSON.

### `sandbox`
Isolation for commands and file access, selected by `SANDBOX_MODE`.

| Mode | Where tools run |
|---|---|
| `none` (default) | Directly on the host, in the launch directory |
| `docker` | A local container with the workspace mounted at `/workspace` |
| `gcr` | A Cloud Run sandbox, available only inside a suitably deployed Cloud Run container |

Each command is a new process: files persist, but `cd` and `export` do not. The workspace is `.como/sandbox` on the host, optionally cloned from `--repo` or `SANDBOX_REPO`. Sessions, memory, skills, and permission rules stay with the launch directory.

With a repository, **hand-back** commits the result to a `como/<session-id>` branch and pushes it from the host side. It runs on REPL exit, on `/ship`, and at the end of `como run --repo`. If the push fails, the local branch remains. The sandbox receives a git credential only if you set `SANDBOX_GIT_TOKEN`, and processes inside can read it, so use a scoped, revocable token.

### `services`
Clients that `como` drives itself. The only one is `lsp`, a JSON-RPC client for a language server (`ty server` by default), started on first use. It provides definition, references, hover, and diagnostics to the `lsp` tool, and reports diagnostics after file edits. It is best-effort: if the server is unavailable, the model is told to use `read` or `grep`.

### `skills`
Reusable instructions, each a `<name>/SKILL.md` with `name` and `description` frontmatter. Only the names and descriptions go into the prompt; the full body is loaded when the model calls `skill`, or when you type `/<name>`.

Built-ins:

- `commit` — stage the appropriate changes and write a Conventional Commits message.
- `review-diff` — review the current diff without changing it.

Project skills go in `.como/skills/<name>/SKILL.md`. Discovery is one level deep, so skills in nested folders are not found. A project skill with the same name replaces the built-in.

### `tools`
The functions the model can call, declared once in `registry.py`.

| Tool | Purpose | Gate class |
|---|---|---|
| `read`, `glob`, `grep` | Read and search files | read-only |
| `write`, `edit` | Create or modify files | file edit |
| `bash` | Run a shell command (120 s maximum by default) | other |
| `web_fetch` | Fetch a URL as Markdown or text | read-only |
| `lsp` | Code intelligence | read-only |
| `todo_write` | Maintain an in-memory task list | read-only |
| `agent` | Run `explore` subagents in parallel (4 at a time by default) | read-only |
| `ask_user` | Ask you a free-form question | not gated |
| `enter_plan_mode`, `exit_plan_mode` | Switch into planning, and request approval to leave | not gated |
| `sleep` | Wait, up to 60 s by default | not gated |
| `skill` | Load a skill's instructions | not gated |

File tools cannot reach outside the working directory. Large output is truncated at 2,000 lines or 50 KB, and the full text is saved to a temporary file.

### `tui`
The terminal interface: `prompt_toolkit` for a persistent input line, Rich for append-only output above it. `app.py` runs the REPL and slash commands (`/agent`, `/mode`, `/compact`, `/clear`, `/ship`, `/quit`, `/<skill>`). `render.py` turns events into terminal output.

### `gui`
The browser console, a FastAPI server with static HTML and JavaScript, on `127.0.0.1:8765` by default. It runs tasks on three backends (self-hosted, local Docker, Cloud Run), streams job logs, keeps job history in `.como/gui/jobs`, and lists skills, tools, and personas. It starts the local Phoenix container on launch and stops it on exit.

## Top-level files

- `cli.py` — the Click command group: `como`, `run`, `gui`, `sessions`, `remote`. Checks configuration before starting.
- `logging.py` — writes logs to `.como/logs/como.log`, keeping the terminal clean. On Cloud Run it also writes to stdout so Cloud Logging retains them.
- `frontmatter.py` — splits YAML frontmatter from Markdown for personas and skills.
- `__main__.py` — enables `python -m como`.
- `__init__.py` — package marker and version.
