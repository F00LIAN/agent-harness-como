#!/bin/sh
# Cloud Run job entrypoint. Explicit args win; otherwise COMO_TASK (+ optional SANDBOX_REPO)
# becomes ``como run``. The laptop REPL is unchanged — this file is only the image entrypoint.
set -eu

if [ "$#" -gt 0 ]; then
  exec como "$@"
fi

if [ -n "${COMO_TASK:-}" ]; then
  if [ -n "${SANDBOX_REPO:-}" ]; then
    exec como run --repo "$SANDBOX_REPO" "$COMO_TASK"
  fi
  exec como run "$COMO_TASK"
fi

exec como --help
