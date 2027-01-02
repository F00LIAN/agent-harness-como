#!/usr/bin/env bash
# Execute one headless como task on the deployed Cloud Run job.
# Usage:
#   COMO_TASK='list the python files' ./scripts/cloud-run-execute.sh
# Optional override: SANDBOX_REPO='https://github.com/OWNER/REPO'
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-us-central1}"
JOB_NAME="${JOB_NAME:-como-run}"

if [[ -z "${COMO_TASK:-}" ]]; then
  echo "Set COMO_TASK to the headless task text." >&2
  exit 1
fi

# ``^|^`` lets COMO_TASK contain commas. A ``|`` in the task text still needs a YAML override.
ENV_VARS="^|^COMO_TASK=${COMO_TASK}"
if [[ -n "${SANDBOX_REPO:-}" ]]; then
  ENV_VARS="${ENV_VARS}|SANDBOX_REPO=${SANDBOX_REPO}"
fi

gcloud run jobs execute "${JOB_NAME}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --update-env-vars "${ENV_VARS}" \
  --wait

EXECUTION="$(gcloud run jobs executions list \
  --job "${JOB_NAME}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --limit 1 \
  --format='value(metadata.name)')"

echo
echo "Result for ${EXECUTION}:"
# Cloud Logging can lag a few seconds behind job completion.
for _ in 1 2 3 4 5; do
  LOGS="$(gcloud logging read \
    "resource.type=cloud_run_job AND resource.labels.job_name=${JOB_NAME} AND labels.\"run.googleapis.com/execution_name\"=${EXECUTION}" \
    --project "${PROJECT_ID}" \
    --order=asc \
    --limit 200 \
    --format='value(textPayload)')"
  if [[ -n "${LOGS}" ]]; then
    printf '%s\n' "${LOGS}"
    break
  fi
  sleep 2
done

echo
echo "Phoenix: $(gcloud run services describe como-phoenix --region "${REGION}" --project "${PROJECT_ID}" --format='value(status.url)')"
