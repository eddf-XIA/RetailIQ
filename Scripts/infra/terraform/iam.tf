# Least-privilege service accounts: one per workload.

resource "google_service_account" "pipeline" {
  account_id   = "${local.name}-pipeline"
  display_name = "RetailIQ pipeline jobs (ingestion, OLTP load, EDA, verification)"
}

resource "google_service_account" "spark" {
  account_id   = "${local.name}-spark"
  display_name = "RetailIQ Dataproc Serverless Spark batches"
}

resource "google_service_account" "dashboard" {
  account_id   = "${local.name}-dashboard"
  display_name = "RetailIQ Streamlit dashboard (read-only Gold access)"
}

# --- Pipeline jobs: write landing, read/write reports, read Lakehouse, Cloud SQL client, read DB secret.
resource "google_storage_bucket_iam_member" "pipeline_landing" {
  bucket = google_storage_bucket.landing.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.pipeline.member
}

resource "google_storage_bucket_iam_member" "pipeline_lakehouse" {
  bucket = google_storage_bucket.lakehouse.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.pipeline.member
}

resource "google_project_iam_member" "pipeline_sql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = google_service_account.pipeline.member
}

resource "google_secret_manager_secret_iam_member" "pipeline_db_password" {
  secret_id = google_secret_manager_secret.db_password.id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.pipeline.member
}

# --- Spark batches: Dataproc worker, read landing + artifacts, read/write Lakehouse.
resource "google_project_iam_member" "spark_worker" {
  project = var.project_id
  role    = "roles/dataproc.worker"
  member  = google_service_account.spark.member
}

resource "google_storage_bucket_iam_member" "spark_landing" {
  bucket = google_storage_bucket.landing.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.spark.member
}

resource "google_storage_bucket_iam_member" "spark_lakehouse" {
  bucket = google_storage_bucket.lakehouse.name
  role   = "roles/storage.objectAdmin"
  member = google_service_account.spark.member
}

resource "google_storage_bucket_iam_member" "spark_artifacts" {
  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.spark.member
}

# --- Dashboard: read-only access to the Lakehouse bucket.
resource "google_storage_bucket_iam_member" "dashboard_lakehouse" {
  bucket = google_storage_bucket.lakehouse.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.dashboard.member
}

# All workloads write structured logs.
resource "google_project_iam_member" "log_writer" {
  for_each = {
    pipeline  = google_service_account.pipeline.member
    spark     = google_service_account.spark.member
    dashboard = google_service_account.dashboard.member
  }
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = each.value
}
