---
name: demo-5-sandbox-feature-pr
description: Demo skill for the meta "como improves como" flow — launch como in a sandboxed clone of this repo, plan and build one small feature inside the Workspace, let Hand-back push the Session Branch, then open a draft PR against this repo.
---

The meta demo: **como improves como.** Run como inside an isolated sandbox Workspace that is
a clone of this repo, plan and implement one small self-contained feature there, and let the
harness ship the work back as a branch you turn into a draft PR.

Nothing the model does touches your host checkout — the Workspace is an isolated clone, and the
branch only lands on your host through Hand-back.

Sandbox modes in this project are `none` (host shell), `docker` (laptop), and `gcr` (Cloud Run).
The laptop REPL uses Docker. `SANDBOX_MODE=gcr` only works inside a Cloud Run job deployed with
`--sandbox-launcher`.

## 1. Launch como against a sandboxed clone of this repo (human step)

Sandbox mode is selected by the **`SANDBOX_MODE` environment variable** — it is an env var, not a
command-line flag; the repo to clone into the Workspace is the **`--repo`** flag. Launch the local
Docker rung (Docker must be running):

```
SANDBOX_MODE=docker como --repo https://github.com/F00LIAN/agent-harness-como.git
```

This clones the repo into the isolated Workspace (`/workspace` ≡ host `.como/sandbox`)
and drops you into the REPL, with `bash` and the file tools scoped to that clone.

To run the same demo on Google Cloud instead, do **not** set `SANDBOX_MODE=gcr` on the laptop.
Deploy the Cloud Run job, then execute one headless task. The job already sets
`SANDBOX_MODE=gcr` and clones `SANDBOX_REPO`:

```
./scripts/cloud-run-deploy.sh
COMO_TASK='plan and build one small feature from the demo-5-sandbox-feature-pr skill' \
  ./scripts/cloud-run-execute.sh
```

## 2. Plan the feature — in plan mode

If you are como reading this inside the Workspace, start here — step 1 is the human's launch
command, already done; do NOT try to run `como` yourself. Enter **plan mode** by calling
`enter_plan_mode` with **no arguments** (it takes none — you present the plan later, to
`exit_plan_mode`), explore the code read-only, then present a short plan before touching anything.
Pick ONE feature — small, self-contained, provable in a single session:

- One small pure helper (e.g. in `tools/` or `entities/`) with a focused unit test.
- A scoped docstring/README fix that resolves a real inaccuracy you found while exploring.
- One small CLI or sandbox improvement that is not already implemented, plus its unit test.

The plan should name the files to touch, the test that proves the feature, and nothing else.
Exit plan mode (`exit_plan_mode`) once the human approves it. On a headless Cloud Run run there
is no interactive approver — keep the plan short, then implement it.

## 3. Build it inside the Workspace

Implement the plan: edit, then run the suite inside the Workspace until it is green. This project
uses the standard library test runner, not `uv` or `make`:

```
python -m unittest discover -s tests -v
```

Keep the final green test output — it goes in the PR body. All of this happens on the sandboxed
clone.

## 4. Get the branch onto the remote

The branch has to be on `origin` before a PR can point at it. There are two ways it gets there —
know which one you are in:

- **Sandbox run (the intended demo, `SANDBOX_MODE=docker` on the laptop, or `SANDBOX_MODE=gcr`
  inside Cloud Run):** on the laptop, leave the REPL (exit, or `/ship` while idle). On Cloud Run,
  Hand-back runs when the headless `como run --repo` finishes. Hand-back secures the final
  Workspace onto a deterministic `como/<session-id>` **Session Branch**, auto-commits any
  uncommitted model work, and `git push`es it back to this repo with ambient host git credentials
  — every git command runs host-side, so no credential ever enters the sandbox. The friendly exit
  line names the branch it pushed. You do **not** push by hand in this path.

- **No sandbox, or your own feature branch:** if como is running straight on the host (no
  `SANDBOX_MODE`), there is no Hand-back — commit your work on a feature branch and push it
  yourself:

  ```
  git push -u origin <your-branch>
  ```

## 5. Open a draft PR against this repo

Turn the pushed branch into a draft PR with the `gh` CLI — `--head como/<session-id>` for the
Hand-back path, or `--head <your-branch>` for the manual path. Build the body with a heredoc so
newlines and backticks land literally (never hand-escape `\n` into `--body`):

~~~
gh pr create --draft \
  --repo F00LIAN/agent-harness-como \
  --head <branch> --title "<feature>" \
  --body "$(cat <<'EOF'
<what & why, 2-3 lines>

Test evidence:
```
<the green unittest summary line>
```

Built end-to-end inside a como sandbox Workspace (SANDBOX_MODE=docker) and shipped by Hand-back.
EOF
)"
~~~

Report the feature you built, the branch it landed on, and the draft-PR URL.
