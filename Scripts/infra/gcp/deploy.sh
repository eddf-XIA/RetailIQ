#!/usr/bin/env bash
# RetailIQ Production Deployment Profile on Google Cloud.
#
#   cp Scripts/infra/gcp/deploy.env.example Scripts/infra/gcp/deploy.env   # fill in project values
#   bash Scripts/infra/gcp/deploy.sh <command>             # DRY RUN by default: prints every command
#   DRY_RUN=0 bash Scripts/infra/gcp/deploy.sh <command>   # executes (creates billable resources)
#
# Commands (run in this order for a first deployment; `all` chains them):
#   bootstrap   create the Terraform state bucket
#   infra       terraform apply: buckets, Cloud SQL, Artifact Registry, Secret Manager, VPC, IAM
#   build       Cloud Build: build and push pipeline + dashboard images (tag = git SHA)
#   services    terraform apply with deploy_services=true: Cloud Run jobs and dashboard service
#   ingest      Cloud Run job: Mendeley API -> GCS landing, profiling, Cloud SQL load
#   lakehouse   Dataproc Serverless batch: Bronze/Silver/Gold, forecasting, reconciliation
#   post        Cloud Run jobs: EDA report, then independent verification
#   all         infra build services ingest lakehouse post
#   status      show outputs, job executions and recent batches
#   teardown    terraform destroy (asks for confirmation; disable db_deletion_protection first)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../../.." && pwd)"
TF_DIR="${ROOT}/Scripts/infra/terraform"
ENV_FILE="${RETAILIQ_DEPLOY_ENV:-${HERE}/deploy.env}"
DRY_RUN="${DRY_RUN:-1}"

if [[ -f "${ENV_FILE}" ]]; then
  # shellcheck source=/dev/null
  source "${ENV_FILE}"
fi
: "${PROJECT_ID:?Set PROJECT_ID in ${ENV_FILE}}"
REGION="${REGION:-us-central1}"
ENVIRONMENT="${ENVIRONMENT:-prod}"
NAME="retailiq-${ENVIRONMENT}"
STATE_BUCKET="${STATE_BUCKET:-${PROJECT_ID}-retailiq-tfstate}"
IMAGE_TAG="${IMAGE_TAG:-$(git -C "${ROOT}" rev-parse --short=12 HEAD 2>/dev/null || echo latest)}"
DATAPROC_RUNTIME="${DATAPROC_RUNTIME:-4.0}"
DATAPROC_TIER="${DATAPROC_TIER:-standard}"

run() {
  printf '+ %s\n' "$*"
  if [[ "${DRY_RUN}" == "0" ]]; then
    "$@"
  fi
}

tf() {
  run terraform -chdir="${TF_DIR}" "$@"
}

tf_vars=(-var "project_id=${PROJECT_ID}" -var "region=${REGION}" -var "environment=${ENVIRONMENT}"
  -var "image_tag=${IMAGE_TAG}")

cmd_bootstrap() {
  run gcloud storage buckets create "gs://${STATE_BUCKET}" --project "${PROJECT_ID}" --location "${REGION}" \
    --uniform-bucket-level-access --public-access-prevention
  run gcloud storage buckets update "gs://${STATE_BUCKET}" --versioning
}

cmd_infra() {
  tf init -input=false -backend-config="bucket=${STATE_BUCKET}"
  tf apply -input=false "${tf_vars[@]}" -var "deploy_services=false"
}

cmd_build() {
  run gcloud builds submit "${ROOT}" --project "${PROJECT_ID}" --region "${REGION}" \
    --config "${HERE}/cloudbuild.yaml" \
    --substitutions "_REGISTRY=${REGION}-docker.pkg.dev/${PROJECT_ID}/${NAME},_TAG=${IMAGE_TAG}"
}

cmd_services() {
  tf apply -input=false "${tf_vars[@]}" -var "deploy_services=true"
}

cmd_ingest() {
  run gcloud run jobs execute "${NAME}-ingest" --project "${PROJECT_ID}" --region "${REGION}" --wait
}

tf_output() {
  if [[ "${DRY_RUN}" == "0" ]]; then
    terraform -chdir="${TF_DIR}" output -raw "$1"
  else
    echo "<terraform output $1>"
  fi
}

cmd_lakehouse() {
  local artifacts lakehouse landing reports sa subnet package batch
  artifacts="$(tf_output artifacts_bucket)"
  lakehouse="$(tf_output lakehouse_root)"
  landing="$(tf_output landing_root)"
  reports="$(tf_output reports_root)"
  sa="$(tf_output spark_service_account)"
  subnet="$(tf_output spark_subnet)"
  package="$(mktemp -d)/retailiq.zip"
  batch="retailiq-lakehouse-$(date -u +%Y%m%d-%H%M%S)"

  # Package the retailiq library (pure Python) for --py-files.
  run python3 -c "import shutil, sys; shutil.make_archive(sys.argv[1][:-4], 'zip', sys.argv[2], 'retailiq')" \
    "${package}" "${ROOT}/Scripts"
  run gcloud storage cp "${package}" "${HERE}/dataproc_main.py" "gs://${artifacts}/dataproc/${IMAGE_TAG}/"

  run gcloud dataproc batches submit pyspark "gs://${artifacts}/dataproc/${IMAGE_TAG}/dataproc_main.py" \
    --project "${PROJECT_ID}" --region "${REGION}" --batch "${batch}" \
    --version "${DATAPROC_RUNTIME}" --service-account "${sa}" --subnet "${subnet}" \
    --py-files "gs://${artifacts}/dataproc/${IMAGE_TAG}/retailiq.zip" \
    --labels "app=retailiq,environment=${ENVIRONMENT}" \
    --ttl 2h \
    --properties "dataproc.tier=${DATAPROC_TIER},spark.sql.extensions=io.delta.sql.DeltaSparkSessionExtension,spark.sql.catalog.spark_catalog=org.apache.spark.sql.delta.catalog.DeltaCatalog,spark.sql.session.timeZone=UTC" \
    -- \
    --env "RETAILIQ_SPARK_MANAGED=1" \
    --env "RETAILIQ_LANDING_ROOT=${landing}" \
    --env "RETAILIQ_LAKEHOUSE_ROOT=${lakehouse}" \
    --env "RETAILIQ_REPORTS_DIR=${reports}" \
    --env "RETAILIQ_DATA_ROOT=/tmp/retailiq" \
    --steps "lakehouse,forecast,reconcile"
}

cmd_post() {
  run gcloud run jobs execute "${NAME}-eda" --project "${PROJECT_ID}" --region "${REGION}" --wait
  run gcloud run jobs execute "${NAME}-verify" --project "${PROJECT_ID}" --region "${REGION}" --wait
}

cmd_status() {
  tf output
  run gcloud run jobs executions list --project "${PROJECT_ID}" --region "${REGION}" --limit 10
  run gcloud dataproc batches list --project "${PROJECT_ID}" --region "${REGION}" --limit 5
}

cmd_teardown() {
  if [[ "${DRY_RUN}" == "0" ]]; then
    read -r -p "Destroy all RetailIQ resources in ${PROJECT_ID}? Type the project id to confirm: " answer
    [[ "${answer}" == "${PROJECT_ID}" ]] || { echo "Aborted."; exit 1; }
  fi
  tf destroy -input=false "${tf_vars[@]}" -var "deploy_services=true"
}

main() {
  local command="${1:-}"
  [[ "${DRY_RUN}" == "0" ]] || echo "DRY RUN (set DRY_RUN=0 to execute). Project ${PROJECT_ID}, region ${REGION}, tag ${IMAGE_TAG}"
  case "${command}" in
    bootstrap | infra | build | services | ingest | lakehouse | post | status | teardown) "cmd_${command}" ;;
    all)
      cmd_infra
      cmd_build
      cmd_services
      cmd_ingest
      cmd_lakehouse
      cmd_post
      ;;
    *)
      sed -n '2,22p' "${BASH_SOURCE[0]}"
      exit 2
      ;;
  esac
}

main "$@"
