# RetailIQ Data Platform - Cloud Deployment Configuration (Google Cloud)
#
#   Cloud Storage         landing zone (raw, versioned) + Lakehouse (Delta tables, reports) + artifacts
#   Cloud SQL (PG 17)     normalized OLTP store, reached through the Cloud SQL connector
#   Dataproc Serverless   Spark 4.2 / Delta 4.4 Medallion, forecasting and reconciliation (runtime 4.0)
#   Cloud Run jobs        ingestion + profiling + OLTP load; EDA; independent verification
#   Cloud Run service     Streamlit dashboard reading Gold Delta tables from GCS
#   Artifact Registry     container images; Secret Manager: database password; IAM: least-privilege SAs

locals {
  name = "${var.name_prefix}-${var.environment}"
  labels = merge({
    app         = "retailiq"
    environment = var.environment
    managed-by  = "terraform"
  }, var.labels)

  registry_url    = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
  pipeline_image  = "${local.registry_url}/pipeline:${var.image_tag}"
  dashboard_image = "${local.registry_url}/dashboard:${var.image_tag}"

  lakehouse_root = "gs://${google_storage_bucket.lakehouse.name}/lakehouse"
  reports_root   = "gs://${google_storage_bucket.lakehouse.name}/reports"
  landing_root   = "gs://${google_storage_bucket.landing.name}/landing"

  services = [
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "compute.googleapis.com",
    "dataproc.googleapis.com",
    "iam.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
    "storage.googleapis.com",
  ]
}

resource "google_project_service" "enabled" {
  for_each           = toset(local.services)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}
