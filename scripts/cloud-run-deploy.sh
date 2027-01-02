#!/usr/bin/env bash
# Deploy Phoenix + the como Cloud Run job.
# Usage:
#   GEMINI_API_KEY=... ./scripts/cloud-run-deploy.sh
# Optional: PROJECT_ID REGION AR_REPO JOB_NAME PHOENIX_SERVICE SANDBOX_REPO
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-us-central1}"
AR_REPO="${AR_REPO:-como}"
JOB_NAME="${JOB_NAME:-como-run}"
PHOENIX_SERVICE="${PHOENIX_SERVICE:-como-phoenix}"
SANDBOX_REPO="${SANDBOX_REPO:-https://github.com/F00LIAN/agent-harness-como.git}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/como:latest"

if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "Set PROJECT_ID or run: gcloud config set project PROJECT_ID" >&2
  exit 1
fi

if [[ -z "${GEMINI_API_KEY:-}" ]]; then
  echo "Set GEMINI_API_KEY in the environment for this deploy." >&2
  exit 1
fi

echo "Project ${PROJECT_ID}  region ${REGION}"

gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  cloudbuild.googleapis.com \
  --project "${PROJECT_ID}"

if ! gcloud artifacts repositories describe "${AR_REPO}" \
  --location "${REGION}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --repository-format=docker \
    --location "${REGION}" \
    --project "${PROJECT_ID}"
fi

gcloud builds submit "${ROOT}" --tag "${IMAGE}" --project "${PROJECT_ID}"

ensure_secret() {
  local name="$1"
  local value="$2"
  if gcloud secrets describe "${name}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
    printf '%s' "${value}" | gcloud secrets versions add "${name}" --data-file=- --project "${PROJECT_ID}"
  else
    printf '%s' "${value}" | gcloud secrets create "${name}" --data-file=- --project "${PROJECT_ID}"
  fi
}

ensure_secret gemini-api-key "${GEMINI_API_KEY}"
if [[ -n "${SANDBOX_GIT_TOKEN:-}" ]]; then
  ensure_secret sandbox-git-token "${SANDBOX_GIT_TOKEN}"
fi

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
RUNTIME_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
gcloud secrets add-iam-policy-binding gemini-api-key \
  --member "serviceAccount:${RUNTIME_SA}" \
  --role roles/secretmanager.secretAccessor \
  --project "${PROJECT_ID}" >/dev/null
if [[ -n "${SANDBOX_GIT_TOKEN:-}" ]]; then
  gcloud secrets add-iam-policy-binding sandbox-git-token \
    --member "serviceAccount:${RUNTIME_SA}" \
    --role roles/secretmanager.secretAccessor \
    --project "${PROJECT_ID}" >/dev/null
fi

# Phoenix stays warm so a job can export traces without waiting on a cold start.
# Project default: auth off, matching local Docker Phoenix. Turn auth on before production.
gcloud run deploy "${PHOENIX_SERVICE}" \
  --image arizephoenix/phoenix:latest \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --port 6006 \
  --memory 2Gi \
  --cpu 1 \
  --min-instances 1 \
  --no-cpu-throttling \
  --allow-unauthenticated \
  --set-env-vars PHOENIX_ENABLE_AUTH=false,PHOENIX_PORT=6006

PHOENIX_URL="$(gcloud run services describe "${PHOENIX_SERVICE}" \
  --region "${REGION}" --project "${PROJECT_ID}" \
  --format='value(status.url)')"

JOB_SECRETS="GEMINI_API_KEY=gemini-api-key:latest"
if [[ -n "${SANDBOX_GIT_TOKEN:-}" ]]; then
  JOB_SECRETS="${JOB_SECRETS},SANDBOX_GIT_TOKEN=sandbox-git-token:latest"
fi

JOB_ENV="LLM_PROVIDER=gemini,SANDBOX_MODE=gcr,SANDBOX_REPO=${SANDBOX_REPO},TRACING_ENABLED=true,PHOENIX_COLLECTOR_ENDPOINT=${PHOENIX_URL},COMO_LOG_STDOUT=true,LOG_LEVEL=INFO"

if gcloud run jobs describe "${JOB_NAME}" --region "${REGION}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud beta run jobs update "${JOB_NAME}" \
    --image "${IMAGE}" \
    --region "${REGION}" \
    --project "${PROJECT_ID}" \
    --sandbox-launcher \
    --task-timeout=3600 \
    --memory 2Gi \
    --cpu 2 \
    --max-retries 0 \
    --set-secrets "${JOB_SECRETS}" \
    --set-env-vars "${JOB_ENV}"
else
  gcloud beta run jobs create "${JOB_NAME}" \
    --image "${IMAGE}" \
    --region "${REGION}" \
    --project "${PROJECT_ID}" \
    --sandbox-launcher \
    --task-timeout=3600 \
    --memory 2Gi \
    --cpu 2 \
    --max-retries 0 \
    --set-secrets "${JOB_SECRETS}" \
    --set-env-vars "${JOB_ENV}"
fi

echo
echo "Phoenix UI: ${PHOENIX_URL}"
echo "Workspace repo: ${SANDBOX_REPO}"
echo "Run a task:"
echo "  COMO_TASK='list the python files' ./scripts/cloud-run-execute.sh"
