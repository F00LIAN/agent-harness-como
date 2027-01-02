# Video editing harness draft

This document records how the current Como harness works, then drafts the skills a video-editing harness would need. The coding-agent skills (`commit`, `review-diff`, demo skills) are the current catalog. The skills below replace that catalog for the Instagram / brand / video reference workflow.

This is a draft. It does not change the running harness.

## 1. What the current harness is

Como is a terminal coding agent. One process owns:

- a model loop (Pydantic AI ReAct: model calls tools until it can answer)
- a tool registry (`read`, `write`, `edit`, `glob`, `grep`, `bash`, `web_fetch`, `todo_write`, `ask_user`, `lsp`, `agent`, `skill`)
- permissions (`allow` / `ask` / `deny`, modes `default` / `plan` / `edit` / `bypass`)
- optional sandboxing (`SANDBOX_MODE=none|docker|gcr`)
- memory, session logs, skills, and tracing

Two launch shapes exist:

| Shape | How it starts | Who talks to it |
|---|---|---|
| Headless | `como run "<task>"` | A script, a Cloud Run job, or another program |

The model never sees API keys. Settings load from process env, then `.env`, then defaults. Secrets stay `SecretStr`. Logs record names, never values.

### One turn

1. The user or job submits a task.
2. The harness starts a turn.
3. Instructions are assembled: base prompt, agent persona, memory, skills catalog.
4. The model either answers or requests a tool.
5. Permissions may ask the human. Headless runs use bypass and do not wait.
6. The tool runs. In a sandbox mode, file tools and `bash` run inside the Workspace.
7. The tool result goes back to the model. The loop continues until there is a final answer.
8. The REPL writes the turn to the session JSONL. Headless prints the answer on stdout.

### Skills format (current)

A skill is a directory with one `SKILL.md`:

```markdown
---
name: skill-name
description: One line the catalog shows every turn.
---

Full instructions the model loads on demand with skill("skill-name").
```

Rules:

- `name` and `description` are required YAML frontmatter.
- The directory name is cosmetic. The frontmatter `name` is the real id.
- Built-ins live in `src/como/skills/builtin/<name>/SKILL.md`.
- Project skills live in `.como/skills/<name>/SKILL.md` and override a built-in with the same name.
- Every turn injects only the catalog (`name` + `description`). The full body loads when the model calls `skill`.

Current coding skills: `commit`, `review-diff`, plus project demos under `.como/skills/`.

### Sandbox and Workspace

`SANDBOX_MODE` chooses where tools run:

| Mode | Where | Typical use |
|---|---|---|
| `none` | Host cwd | Trusted local coding |
| `docker` | Local container, Workspace bind-mounted at `/workspace` | Laptop REPL |
| `gcr` | Cloud Run sandbox CLI inside a `--sandbox-launcher` job | Serverless headless run |

In a sandbox mode, `--repo` / `SANDBOX_REPO` clones into `.como/sandbox`. Tool scope becomes that Workspace. Harness files stay in the launch directory (Harness Home): sessions, logs, `MEMORY.md`, skills, permissions.

Each `bash` call is a fresh exec. `cd` and `export` do not persist. The filesystem does.

Hand-back, when a repo was cloned, commits leftover Workspace work onto `como/<session-id>` and pushes host-side. The sandbox does not receive harness secrets. `SANDBOX_GIT_TOKEN` is optional and scoped.

## 2. How memory is stored

Local Como uses files. There is no database.

### Project memory

Injected into the prompt every turn from Harness Home:

1. Every `AGENTS.md` from the launch directory up to the filesystem root. Root-most first, nearest last.
2. `.como/MEMORY.md` last. This is the machine-written file.

`CLAUDE.md` is ignored. It only imports `AGENTS.md`.

On REPL quit, Ctrl-D, or `/clear`, Como summarizes the conversation into one sentence and appends:

```text
- YYYY-MM-DD: <one sentence>
```

The file is trimmed to 200 lines / 25,000 bytes. If it hits the line cap and compression is enabled, a second model call tries to merge bullets. Failure falls back to dropping the oldest lines.

Headless `como run` does not write `MEMORY.md`. Only the interactive REPL does.

### Session log

`.como/sessions/<timestamp>_<session-id>.jsonl`:

- line 0: session header (`session_id`, `cwd`, `created_at`)
- later lines: `messages`, `compaction`, or `clear`

`como --resume` replays this file. `como sessions` lists them. This is conversation continuity. `MEMORY.md` is the short leftover for later sessions.

On Cloud Run the container disk dies with the job. Session JSONL and `MEMORY.md` are laptop features unless they are copied off the machine. Durable Cloud Run records today are Cloud Logging, Phoenix traces, and a git branch when Hand-back can push.

## 3. How we call it on serverless Google Cloud

Cloud Run is the current serverless path. One job execution is one headless `como run`.

### Pieces

| Piece | Role |
|---|---|
| `Dockerfile` | Builds the Como image |
| `scripts/cloud-run-deploy.sh` | Builds, stores secrets, starts Phoenix, creates/updates job `como-run` |
| `scripts/cloud-run-execute.sh` | Starts one execution and prints that execution's logs |
| Cloud Run service `como-phoenix` | Phoenix UI and trace collector |
| Cloud Run job `como-run` | Harness with `SANDBOX_MODE=gcr` and `SANDBOX_REPO` |
| Secret Manager `gemini-api-key` | Gemini key mounted as `GEMINI_API_KEY` |

The job is deployed with `--sandbox-launcher`. Inside the container the sandbox CLI is `/usr/local/gcp/bin/sandbox`.

### Deploy

```bash
gcloud auth login
gcloud config set project <PROJECT_ID>
export GEMINI_API_KEY=...
./scripts/cloud-run-deploy.sh
```

Job env today:

```text
LLM_PROVIDER=gemini
SANDBOX_MODE=gcr
SANDBOX_REPO=https://github.com/F00LIAN/agent-harness-como.git
TRACING_ENABLED=true
PHOENIX_COLLECTOR_ENDPOINT=<phoenix url>
COMO_LOG_STDOUT=true
LOG_LEVEL=INFO
```

### Execute

```bash
COMO_TASK='list the python files' ./scripts/cloud-run-execute.sh
```

Optional: `SANDBOX_REPO='https://github.com/OWNER/REPO'`.

The entrypoint turns `COMO_TASK` into `como run --repo "$SANDBOX_REPO" "$COMO_TASK"`.

Inside the job:

1. Probe the model context window.
2. Clone `SANDBOX_REPO` into `/app/.como/sandbox`.
3. Start one named Cloud Run sandbox, bind-mount the Workspace at `/workspace`, allow write and egress.
4. Run tools with `sandbox exec`.
5. Print the answer, delete the sandbox, exit.

The execute script waits for the job, then dumps Cloud Logging `textPayload` lines. The agent answer is the last block above `Container called exit(0).`

### What this serverless path is good at today

- one isolated headless coding task
- clone a git repo, work, optionally hand back a branch
- logs and traces after the container is gone

### What it does not do yet

- read or write Google Cloud Storage
- accept browser uploads
- transcribe video
- generate caption or brand graphics
- keep a durable job record after the container dies

Those are the gaps the video harness has to close. Cloud Storage holds the media. The browser website is the client. Cloud Run jobs remain the disposable workers.

## 4. Target video harness

The product: given Instagram reference videos, branding references, and the user's own video, produce a reference guide and an edited video whose graphics follow the transcript.

### Inputs

| Input | Source | Role |
|---|---|---|
| User video | Browser upload to GCS | Footage to edit |
| Instagram reference videos | GCS, rights already granted | Style, pacing, caption language |
| Branding references | GCS: logos, palettes, fonts, guidelines | Hard constraints |
| Optional brief | Frontend form | Goal, platform, length, language |

### Outputs

| Output | Destination |
|---|---|
| Transcript with timestamps | GCS + job record |
| Style / brand reference guide | GCS markdown or JSON |
| Graphic assets (captions, lower-thirds, cards) | GCS |
| Preview video | GCS, played in the browser |
| Final export | GCS |

### Runtime shape

Keep the harness idea: a model loop, tools, skills, sandbox, one job at a time.

Change the Workspace from "git clone of a repo" to "one job's media directory":

1. Browser uploads to GCS with signed URLs.
2. Frontend creates a job and starts a Cloud Run job.
3. Worker downloads only that job's GCS prefix into the sandbox Workspace.
4. Skills run the pipeline.
5. Worker writes outputs back to the same GCS prefix.
6. Browser previews through signed URLs.
7. Container and sandbox are deleted. GCS keeps the record.

Isolation stays: one job, one Workspace, one GCS prefix, no other tenant's files, media tools inside the sandbox.

Suggested GCS layout:

```text
gs://<bucket>/jobs/<job-id>/
  inputs/user-video.mp4
  inputs/instagram/<n>.mp4
  inputs/brand/...
  work/transcript.json
  work/reference-guide.md
  work/graphics/...
  outputs/preview.mp4
  outputs/final.mp4
  job.json
```

### Tools the video harness needs

Coding tools stay useful for reading job files. Add media tools:

| Tool | Job |
|---|---|
| `gcs_list` / `gcs_get` / `gcs_put` | Job-scoped Cloud Storage I/O |
| `probe_media` | Duration, resolution, fps, audio presence |
| `transcribe` | Speech-to-text with word timestamps |
| `extract_frames` | Stills for vision analysis |
| `detect_shots` | Cut points |
| `render_graphics` | Caption / brand overlays from a timed plan |
| `compose_video` | Overlay graphics onto the user video |
| `export_video` | Platform encode (Reels / Stories / 9:16) |

`bash` can prototype FFmpeg. Product tools should wrap those commands so the model does not invent unsafe shell.

## 5. Draft skills for the video process

These replace the coding catalog for this product. Same `SKILL.md` format. Load order is the pipeline order. The orchestrator skill is the one a job should load first.

---

### `video-edit-job`

```markdown
---
name: video-edit-job
description: Run one video-edit job from GCS inputs to a reference guide, preview, and final export.
---

You are running one isolated video-edit job. The browser is the client. GCS is the record. The sandbox Workspace is scratch space for this job only.

## Inputs you must confirm

- Job id and GCS prefix `jobs/<job-id>/`
- User video at `inputs/user-video.mp4`
- Zero or more Instagram reference videos under `inputs/instagram/`
- Branding files under `inputs/brand/`
- Optional brief: platform, length, language, must-keep moments

If a required input is missing, stop and report the missing object. Do not invent media.

## Process

1. Load `ingest-job-media` and pull this job's inputs into the Workspace.
2. Load `analyze-brand-references` and write `work/brand-guide.md`.
3. Load `analyze-instagram-references` and write `work/instagram-style.md`.
4. Load `transcribe-user-video` and write `work/transcript.json`.
5. Load `write-reference-guide` and write `work/reference-guide.md`.
6. Load `plan-transcript-graphics` and write `work/edit-plan.json`.
7. Load `generate-transcript-graphics` and write assets under `work/graphics/`.
8. Load `compose-preview` and write `outputs/preview.mp4`.
9. If the brief asks for a revision, load `revise-edit` and repeat compose.
10. Load `export-final-video` and write `outputs/final.mp4`.
11. Upload every work and output object back to the job GCS prefix.
12. Write `job.json` with status, input list, output list, and any warnings.

## Rules

- Touch only this job's Workspace and GCS prefix.
- Keep faces and the product visible. Do not cover the speaker's mouth with captions.
- Brand rules win over Instagram style when they conflict.
- Transcript text must match the spoken words. Do not rewrite the user's speech unless the brief asks for copy edits.
- Leave a preview even if the final export fails.
```

---

### `ingest-job-media`

```markdown
---
name: ingest-job-media
description: Download one job's user video, Instagram references, and brand files from GCS into the sandbox Workspace.
---

Pull only `jobs/<job-id>/inputs/` into the Workspace.

## Steps

1. List the job prefix. Record every object path, size, and content type.
2. Download the user video to `inputs/user-video.mp4`.
3. Download Instagram references to `inputs/instagram/`.
4. Download brand files to `inputs/brand/`. Logos, palettes, fonts, PDFs, and guideline docs all count.
5. Probe each video: duration, width, height, fps, audio codec, file size.
6. Reject files that are not video, image, font, PDF, or plain text.
7. Write `work/ingest-manifest.json` with local paths and probe results.

## Rules

- Do not list or download any other job prefix.
- Do not transcode during ingest. Probe only.
- If the user video has no audio, mark transcription as blocked and continue visual analysis.
```

---

### `analyze-brand-references`

```markdown
---
name: analyze-brand-references
description: Read brand files and produce a hard brand guide for graphics, type, color, and logo use.
---

Brand files are constraints. Instagram references are inspiration. Brand wins on conflict.

## Steps

1. Inventory `inputs/brand/`.
2. Extract logo files, color values, font names, and written rules.
3. Note safe placement: logo corners, clear space, forbidden backgrounds.
4. Note caption rules if the brand specifies them: case, punctuation, max words on screen.
5. Write `work/brand-guide.md` with:
   - palette
   - type
   - logo usage
   - caption / graphic constraints
   - open questions

## Rules

- Quote written guidelines. Do not invent a brand voice.
- If no brand files exist, write a short guide that says brand was not provided and default to clean readable captions.
```

---

### `analyze-instagram-references`

```markdown
---
name: analyze-instagram-references
description: Analyze Instagram reference videos and extract caption style, pacing, and graphic patterns.
---

These videos are the style guide. Extract patterns. Do not copy another creator's footage into the user's video.

## Steps

1. Probe every file in `inputs/instagram/`.
2. Sample frames across each video, including moments with on-screen text.
3. Transcribe each reference if it has speech.
4. Record, per video and then as a combined pattern:
   - aspect ratio and typical length
   - caption position, size, color, animation
   - words per caption beat
   - cut frequency
   - recurring graphics: lower-thirds, titles, stickers, end cards
   - music vs speech balance
5. Write `work/instagram-style.md`.

## Rules

- Describe style. Do not reuse reference video frames in the user's export.
- If references disagree, list the majority pattern and the outliers.
- If no Instagram references exist, say so and fall back to the brand guide plus readable default captions.
```

---

### `transcribe-user-video`

```markdown
---
name: transcribe-user-video
description: Transcribe the user's video with timestamps and caption-sized phrases.
---

The transcript is the timing spine for graphics.

## Steps

1. Confirm the user video has audio. If not, write an empty transcript and stop this skill.
2. Transcribe with word-level or phrase-level timestamps.
3. Group words into caption beats: short phrases that can sit on screen together.
4. Mark silences, speaker changes, and low-confidence spans.
5. Write `work/transcript.json`:

```json
{
  "language": "en",
  "duration_s": 0,
  "segments": [
    {"start_s": 0.0, "end_s": 1.4, "text": "spoken words", "confidence": 0.0}
  ]
}
```

6. Write `work/transcript.txt` as a readable script with timestamps.

## Rules

- Keep the speaker's words. Fix only obvious transcription errors.
- Caption beats should be readable in one glance, usually under 8 words unless the brand guide says otherwise.
- Flag uncertain words instead of guessing a brand name or product name.
```

---

### `write-reference-guide`

```markdown
---
name: write-reference-guide
description: Combine brand rules, Instagram style, and the user transcript into one reference guide for the edit.
---

This guide is the human-readable plan the frontend can show before or beside the preview.

## Steps

1. Read `work/brand-guide.md`, `work/instagram-style.md`, and `work/transcript.txt`.
2. Write `work/reference-guide.md` with:
   - job goal and platform
   - brand constraints
   - Instagram style patterns to follow
   - transcript summary
   - graphic system: caption look, title card, lower-third, end card
   - timing notes: when text appears, how long it stays
   - risks: covered face, unreadable type, missing brand asset
3. Keep it short enough to review in the browser.

## Rules

- Brand constraints first, Instagram style second, defaults last.
- Every graphic recommendation must point at a transcript span or a named brand asset.
```

---

### `plan-transcript-graphics`

```markdown
---
name: plan-transcript-graphics
description: Turn the transcript and reference guide into a timed edit plan for on-screen graphics.
---

The edit plan is machine-readable. The renderer follows it. Do not skip this and jump to FFmpeg.

## Steps

1. Read the reference guide, transcript, and user-video probe.
2. Choose caption placement from the guide and from face-safe regions.
3. Create `work/edit-plan.json`:

```json
{
  "canvas": {"width": 1080, "height": 1920, "fps": 30},
  "overlays": [
    {
      "id": "cap-001",
      "kind": "caption",
      "start_s": 0.0,
      "end_s": 1.4,
      "text": "spoken words",
      "style": "brand-caption",
      "x": 0.5,
      "y": 0.78
    }
  ]
}
```

4. Add title, lower-third, or end-card overlays only when the guide calls for them.
5. Check that overlays do not overlap each other in time unless the guide wants stacked graphics.

## Rules

- One overlay, one job: caption, title, logo, or end card.
- Times must fall inside the user video duration.
- If a caption would cover the speaker's face, move it.
```

---

### `generate-transcript-graphics`

```markdown
---
name: generate-transcript-graphics
description: Render caption and brand graphic assets from the edit plan.
---

Generate the visual assets the compositor will place. Prefer deterministic templates over one-off image generation.

## Steps

1. Read `work/edit-plan.json` and `work/brand-guide.md`.
2. Load brand fonts, colors, and logo if present.
3. Render each overlay to `work/graphics/<id>.png` or a short transparent video if the style needs motion.
4. Write `work/graphics/manifest.json` mapping overlay id to file, size, and duration.
5. Spot-check a few frames for spelling, contrast, and clipping.

## Rules

- Caption text must match the edit plan exactly.
- Use brand colors and type when provided.
- Keep backgrounds transparent unless the guide asks for a caption bar.
- Do not generate a fake logo.
```

---

### `compose-preview`

```markdown
---
name: compose-preview
description: Overlay planned graphics onto the user video and write a browser preview.
---

The preview is the review artifact. It can be slightly smaller or faster to encode than the final export.

## Steps

1. Read the user video, edit plan, and graphics manifest.
2. Composite overlays at the planned times.
3. Keep the original audio unless the brief says otherwise.
4. Write `outputs/preview.mp4` in a browser-friendly MP4.
5. Extract 3 stills: start, middle, end. Save them under `outputs/stills/`.
6. Upload preview and stills to the job GCS prefix.

## Rules

- Do not re-time the user's cuts unless the brief asks for a recut.
- If composition fails, keep the transcript and reference guide uploaded anyway.
- Report overlay ids that failed to render.
```

---

### `revise-edit`

```markdown
---
name: revise-edit
description: Apply a human revision note to the edit plan, graphics, and preview.
---

The frontend may send a revision: move captions, change copy, restyle, or drop a graphic.

## Steps

1. Read the revision note and the current edit plan.
2. Change only what the note asks for.
3. Update `work/edit-plan.json`.
4. Re-run graphic generation for changed overlay ids only.
5. Recompose `outputs/preview.mp4`.
6. Append the revision to `job.json`.

## Rules

- Do not rewrite the transcript unless the note asks for a text fix.
- Brand constraints still win.
- Keep previous preview objects if the bucket is versioned; otherwise overwrite the preview path and record the revision number.
```

---

### `export-final-video`

```markdown
---
name: export-final-video
description: Encode the approved edit as the final platform video and upload it to GCS.
---

Run this after the preview is acceptable, or immediately if the brief says no review step.

## Steps

1. Confirm `outputs/preview.mp4` exists.
2. Encode `outputs/final.mp4` to the brief's platform preset. Default: 1080x1920, H.264, AAC, 9:16.
3. Probe the export: duration matches the user video, audio present, file plays.
4. Upload `outputs/final.mp4` and set `job.json` status to `exported`.
5. Return the GCS paths for preview, final, reference guide, and transcript.

## Rules

- Final export uses the same edit plan as the approved preview.
- Do not add new graphics at export time.
- If encode fails, leave status at `preview_ready` and report the error.
```

## 6. Suggested job status values

```text
queued
ingesting
analyzing
transcribing
planning
rendering_preview
preview_ready
revising
exporting
exported
failed
```

The frontend can poll `job.json`. The harness writes it. GCS holds it.

## 7. What this draft still needs from the product side

These do not block the skill draft. They block a working first job:

- GCS bucket name and job prefix convention
- frontend job-create payload and status polling contract
- transcription provider
- default export preset
- whether a human preview approval is required before final export
