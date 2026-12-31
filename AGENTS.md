# como

**como** — terminal **coding agent** ("agentic harness") built step by step as an educational open-source course (Apache-2.0). Single Python package `como` (Python 3.12+, `cli-tool-python` shape): Click entrypoint launches a TUI (`prompt_toolkit` input + `Rich` output — a module *inside* the package, not a separate service); Pydantic-AI ReAct loop drives file/bash/web/MCP tools; pluggable inference (Gemini / OpenRouter / Modal); local + remote sandboxing; local Phoenix tracing; session JSONL as the local record. Depth references name **squid scaffold specs** (in `iusztinpaul/squid` plugin, not this repo) — read via plugin cache; package depth: `python-backend` + `cli-tool-python`.

# Project Structure

Target tree. Create `src/` subpackages **at their step** — never pre-create empty packages. `tests/` mirrors `src/` 1:1. Only `config/`, `entities/`, `logging.py` foundational from day one.

```
.
├── AGENTS.md / CLAUDE.md          # this memory file (+ Claude Code import)
├── pyproject.toml                 # uv + hatchling; deps grow per step
├── Makefile                       # install / test / lint / format / pre-commit / build / ci
├── .pre-commit-config.yaml        # format + lint (commit) · unit tests (push)
├── .env.example                   # config & secrets surface
├── docs/
│   ├── adr/                       # Architecture Decision Records (Nygard)
│   └── glossary.md                # ubiquitous language
├── tasks/                         # file-based tracker — one md per task
├── tests/{unit,integration}/      # unit mirrors src/ 1:1; integration touches real infra
└── src/como/
    ├── __init__.py
    ├── logging.py                 # init_logger() — module-level in every entrypoint
    ├── cli.py                     # Click entrypoint → launches the TUI        [bootstrap]
    ├── config/settings.py         # pydantic-settings; module-level `settings` singleton
    ├── entities/                  # shared models: Message, Conversation, ToolCall, Task…
    ├── tui/                       # input: prompt_toolkit · output: Rich (answers stream as in-process async events)
    ├── harness/                   # message Queue + Priority Gate around the loop
    ├── agent/                     # Pydantic-AI ReAct loop (LLM ⇄ Tools)
    ├── agents/                    # agents catalog: Build/Plan/Code-Reviewer (primary) + Explore (subagent, spawned via the agent tool)
    ├── tools/                     # file I/O, Bash, web, tasks, MCP factory, skill dispatcher, LSP, AskUser
    ├── permissions/               # allow/ask/deny · modes (default/plan/edit/bypass) · settings.json
    ├── sandbox/                   # Bash execution seam — none (host) / docker (local) / modal (remote)
    ├── services/lsp/              # LSP Service — hand-rolled stdio client; FIRST concrete services/ entry (ADR-0007)
    ├── services/                  # services interface: LLM gateway, memory, MCP servers land here later
    ├── runtime/                   # plain headless `como run` + the Recording Seam (ADR-0019)
    ├── remote/                    # `como remote …`: the Modal Headless App + its launcher (ADR-0020)
    ├── context/                   # context engineering: compaction + conversation log (JSONL)
    ├── memory/                    # AGENTS.md / MEMORY.md loading
    └── observability/             # local Phoenix tracing
```

Conventions: async I/O for network/DB, sync for CPU; shared models in `entities/`, narrow types in `<module>/types.py`; operator scripts in `scripts/`; CLI entrypoint in `pyproject.toml` `[project.scripts]` (`como = "como.cli:cli"`). **Every entrypoint module calls `init_logger()` at module level before any project import.**

# Tech Stack

venv + `.env`, `ruff`, `pytest`. **Python 3.12+.** Install with `pip install -r requirements.txt` and `pip install -e .`.

| Layer | Choice | Notes |
|---|---|---|
| Package/deps | venv + pip (+ `hatchling` build) | `requirements.txt` / `pyproject.toml`; `pip install -e .` installs. |
| Lint/format | `ruff` | One config block in `pyproject.toml`; format + check separate passes. |
| Test | `pytest` (+ `asyncio`, `mock`) | `filterwarnings=["error"]`. |
| CLI / TUI | `click` · `prompt_toolkit` · `rich` | Thin Click wrapper; logic in pure functions. |
| Agent loop | `pydantic-ai` | ReAct loop (LLM ⇄ tools). |
| MCP | `fastmcp` | MCP tool factory + servers. |
| Code intelligence | `ty` (stdio LSP server) | `lsp` tool + post-edit diagnostics over hand-rolled stdio client; swappable (`pylsp`), dev-group, pre-1.0, best-effort (ADR-0007). |
| Inference | `google-genai` (Gemini) · OpenRouter · Modal | One **LLM Gateway**; OpenRouter OpenAI-compatible. |
| Observability | local Arize Phoenix | OTLP to `http://127.0.0.1:6006`; no account. |
| Sandbox / serving | Docker (local) · `modal` (remote) — one `run` seam by `SANDBOX_MODE` | Executors: `none` (host, default) / `docker` / `modal`; docker via CLI (no SDK). gVisor/Kata free daemon-config upgrades; Firecracker non-goal (ADR-0011). Modal also **hosts the harness**: `como-headless` (remote `como run` + N attempts + a `nightly` cron + a proxy-authed `webhook` — the app lives in `como/remote/`, launched from `como remote …`, ADR-0020 Amendment §10) — in-app image, no server (ADR-0020). |
| Recording | local session JSONL | **Recording Seam** (`runtime/recording.py`) returns the bare agent. Session logs under `.como/sessions` are the record. |
| Datastore | SQLite | Conversation log JSONL today; compaction on it (ADR-0006). SQLite = deferred persistent-store option. |

## Docs & external services

`context7` MCP server (when connected) for authoritative tech-stack usage; else web search. `llms.txt` links = *indexes* — fetch index, then only needed pages; never whole `llms-full.txt` unless truly required.

- **Pydantic AI:** https://pydantic.dev/docs/ai/llms.txt — append `.md` to any doc page for raw markdown (e.g. `.../agents/index.md`).
- **Modal:** https://modal.com/llms.txt — full: https://modal.com/llms-full.txt (large).
- **OpenRouter:** https://openrouter.ai/docs/llms.txt
- **Phoenix:** https://docs.arize.com/phoenix — local tracing UI at `http://127.0.0.1:6006`.

Infra access **CLI-only** (no web UIs) — reproducible, spot-checkable:

- **Git / GitHub:** `git`; `gh` for PRs, issues, Actions logs.
- **Gemini** — primary LLM API via `google-genai` SDK; `GEMINI_API_KEY` (no CLI).
- **OpenRouter** — OpenAI-compatible inference; `openrouter` CLI.
- **Modal** — remote sandbox, open-model serving/inference, and the Modal Headless App (`como.remote.app`, driven by `como remote deploy|run|attempts|logs`); `modal run` / `modal deploy` / `modal secret create` / `modal app logs|stop` / `modal token set`. Runbook: [`running_the_code/04_deploy.md`](running_the_code/04_deploy.md).
- **Phoenix** — local LLM tracing; Docker on ports 6006/4317 with `PHOENIX_ENABLE_AUTH=false`.
- **Project MCP servers:** *AGENT: fill in any MCP server this project's code talks to and the config it needs.*

## Running commands

Activate `.venv`, then run `como` from the repo root. Startup and shutdown live in [`README.md`](README.md).

**Manual QA order:** `format-fix → lint-fix → format-check → lint-check → pre-commit → unit-tests`.

**Evals** (ADR-0017 as rebuilt by ADR-0022; never in `make ci`): `make eval-benchmark` (19 Terminal-Bench-layout tasks, one Trial = one `como run` subprocess graded host-side by `tests/test.sh` → `reward.txt`; `--trials/--threads/--difficulty/--job-name/--model`) + `make eval-regression-dataset` (21 tiered behavior cases + mined ones, deterministic metrics, gate 0.8 tool discipline / 0.7 judges) + `make eval-regression-suite` (same cases, an LLM judge over each case's English assertion, pass bar 0.8), Need the provider key; full map in [`running_the_code/05_evals.md`](running_the_code/05_evals.md).

**Deps & env vars.** Runtime: add the package to `requirements.txt` / `pyproject.toml` and `pip install` it. New env vars → `.env.example` + `config/settings.py`; never read `os.environ` deep in call sites.

# Key Principles

- Remove instructions over adding; minimum words that achieve the goal.
- New memory rule → concise why + good/bad examples. Good: "a 200-token chunk size", "sub-100ms latency". Bad: "a powerful architecture", "a robust pipeline".
- **Step by step.** Teaching codebase — simplest readable thing beats clever or speculative. One concept per step; no abstraction without a second concrete caller.
- **Infrastructure imported, not abstracted.** Call `modal` / `opik` / `pydantic-ai` / `sqlite3` directly; interface only when a real second implementation arrives (e.g. local-vs-remote sandbox seam).
- **Datetimes timezone-aware (UTC)** — reject naive `datetime` at every boundary. Type-annotate everything, incl. `-> None`. Library code never `print()`s — logger only; user-facing CLI output via `click.echo` / `rich`.

# Developing New Features & Bug Fixes

**squid** agent team (`iusztinpaul/squid` plugin). Trivial edits: direct chat. Groomed task(s): **`/implement-task`**. Whole feature: **`/plan`** then **`/implement-night`** (standalone: **`/review`** / **`/review-ci`**). Per-role rules ship with plugin.

| Role | Responsibility |
|---|---|
| Product Architect (PA) | Grooms feature into Tasks Plan; ADRs + glossary; user-POV acceptance. |
| Software Engineer | Code + tests; commits each task after Tester passes. |
| Tester | Full suite + e2e adversarial QA. |
| PR Reviewer | Diff review — correctness, simplicity, tests, standards, docs. |
| On-Call | Watches CI; diagnoses failures, hands fix tasks to SWE. |

```
/plan  →  approved Tasks Plan (+ optional ADR) + branch
/implement-night:  /implement-task → /review → /review-ci  →  human squash-merges
```

Pipelines enforce discipline: TDD-first, branch off active branch, e2e before hand-off, regression-test-first for bugs, format/lint/unit cadence.

**Tracker:** `TRACKER_MODE: file`. One `tasks/<NNN>-<slug>.md` per task: `status:` frontmatter (`pending` → `in-progress` → `done`) + append-only `## Log`. See [`tasks/README.md`](tasks/README.md).

Invariants agents can't infer:

- **A sandbox mode = one isolated Workspace behind one seam.** `bash` + file/search tools dispatch by **Sandbox Mode** (`none` / `docker` / `modal`) through ONE `SandboxExecutor` (`sandbox/executor.py`, a `tools/exec.py::CommandExecutor`) over a thin `SandboxBackend` seam — `DockerBackend` (local) + `ModalBackend` (remote), both **fresh-exec** (each exec = new process: `cd` / `export` do NOT persist across calls; filesystem does). `/workspace` ≡ host `.como/sandbox` (`settings.sandbox_workspace_dir`) ≡ `git clone` of `--repo`/`SANDBOX_REPO` (else empty scratch). File tools hit the sandbox filesystem *through* the seam, no host mirror: docker = pathlib on bind mount, modal = `SandboxFilesystem` API + remote `find`/`grep` (rejected mtime-delta mirror can't propagate a remote `rm` → `read`/`glob` would lie). `none` byte-identical to host (`LocalExecutor`, direct pathlib, `deps.cwd == launch cwd`). No Docker/Modal types leak upward — callers see only `ExecResult` + `FileStat`. Firecracker non-goal; gVisor/Kata zero-code daemon upgrades (ADR-0012 supersedes ADR-0011 §2,3; ADR-0011 §1,5-7 + isolation table retained).
- **Harness artifacts anchor to launch cwd; only tool scope moves into Workspace.** Sandbox mode: `deps.cwd` (file/search + `bash` scope) = Workspace; every harness artifact (`.como/sessions`, `.como/MEMORY.md`, logs, `.como/skills`, `.como/settings.json` permissions) anchors to launch cwd via `AgentDeps.harness_home` (**Harness Home**). Skills catalog/dispatcher + memory injection read `harness_home`; file/search tools + `bash` read `deps.cwd`. `none`: `harness_home == deps.cwd == launch cwd`. Good: session log header records Harness Home → `--resume` finds it. Bad: session log under `deps.cwd` — ships into user's branch, vanishes with sandbox (ADR-0012 §6).
- **Workspace ships back as git branch, host-side only.** **Hand-back** (`sandbox/handback.py`): secures final Workspace onto deterministic `como/<session-id>` **Session Branch** (auto-commits uncommitted model work; model's own commits never rewritten), `git push origin` — `--repo <URL>` → remote, `--repo <local path>` → local source repo — with **ambient host git creds**. Every git command runs host-side against `.como/sandbox`; **hand-back puts no credential in the sandbox** — the property stands on its own, and holds whether or not `SANDBOX_GIT_TOKEN` is set (ADR-0016 §4). Local branch survives a failed push (friendly line names it + location). Triggers: **REPL exit**, idle-only **`/ship`**, **headless `como run --repo` completion** (host-side, in the runner process — the "inside the flow" constraint died with the flow, ADR-0019 §1). Skips: no-repo / non-git / unchanged-vs-cloned-HEAD (ADR-0012 §8).
- **Secrets never reach the model's context; the sandbox gets exactly what the user hands it, no more** (ADR-0016 — supersedes ADR-0011 §6 + ADR-0012 §10; the **Credential Proxy is deleted**, clean break, no shim). Two halves, both true in *every* mode: (a) **context** — `Settings` is never serialised into a prompt, secrets are `SecretStr`, log lines carry names never values; (b) **sandbox** — the **Worker** holds only the opt-in credential the user gives it: today `SANDBOX_GIT_TOKEN` and nothing else, direct-injected as `GITHUB_TOKEN` in **BOTH** backends (docker: value-less `-e GITHUB_TOKEN`, so the token never sits in a host-visible argv; modal: `modal.Secret`) + a git credential-helper (`x-access-token:$GITHUB_TOKEN`) so `git push` over HTTPS works and `gh` authenticates off it. **A sandboxed process CAN read `$GITHUB_TOKEN`** — hand it a **scoped, revocable** PAT. The harness's own config surface (a laptop's `.env`, a container's Modal Secret) is never poured into a worker env. Good: `SANDBOX_GIT_TOKEN` unset → sandbox holds no credential at all, host-side Hand-back still ships the branch. Bad: a deployment's whole Secret poured into the Worker env "so the tools just work".
- **One config surface, ONE source chain; `como_ENV` is a NAMING suffix** (ADR-0021, supersedes ADR-0015 §§1-3,5,7 + ADR-0020 §11 — the **Environment Bucket is deleted**, `make sync-secrets` with it, clean break, no shim). `Settings` reads `init > process env > .env > defaults` at EVERY environment; the store feeding it is the platform's own (a laptop's `.env`, a container's Modal Secret). `como_ENV` changes only names — `como-sandbox-<env>`, tracing project `como-<env>`, and the Modal app + its Secret, `como-headless-<env>`. One environment = one deployment = one Secret, which carries CREDENTIALS ONLY and is that container's whole config surface. The environment is BAKED into the image at deploy (`como_ENV=prod como remote deploy`, passed explicitly to the `modal deploy` subprocess since a `.env` value never reaches `os.environ`); a Secret that carries a contradicting `como_ENV` is refused at startup, an unknown one fails on the laptop. Good: `como_ENV=prod como remote logs` tails `como-headless-prod`.
- **Recording is local.** ONE **Recording Seam** (`runtime/recording.py`) returns the bare agent. Session JSONL under `.como/sessions` is the record for REPL and `como run` alike.

# Testing E2E

Manual e2e QA playbook — what to type at each surface and what "working" looks like (chat, gated read/write, bash, todo, web_fetch, ask_user, lsp, agent subagents, docker/modal sandboxing, headless `como run`, model override, mid-turn steer/abort, persistence/memory, `/ship`, sandbox git token) → skill **manual-e2e-qa**. Automated M1 proof: capstone [`tests/integration/test_milestone1_capstone.py`](tests/integration/test_milestone1_capstone.py) through real `build_agent()` + `Runner` with only the network boundary swapped — run `make integration-tests` or `make ci`.

# Local session record

Sessions are JSONL files under `.como/sessions`. `como sessions` lists them; `como --resume` continues one. Local Phoenix tracing is optional and independent of the session log.

# Documentation Conventions

- **ADRs** at [`docs/adr/`](docs/adr/) — `NNNN-kebab-title.md`, Nygard template (Status / Context / Decision / Consequences). Every non-obvious architectural choice ships one. squid spec: `adr`.
- **Glossary** at [`docs/glossary.md`](docs/glossary.md) — one canonical name per domain concept (Harness, Agent Loop, Priority Gate, Sandbox, Compaction, Subagent…), identical in code / docs / specs / conversation; update in the same PR that introduces or renames one. squid spec: `ubiquitous-language`.