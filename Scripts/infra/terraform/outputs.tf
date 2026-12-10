output "landing_root" {
  description = "Landing zone URI (RETAILIQ_LANDING_ROOT)."
  value       = local.landing_root
}

output "lakehouse_root" {
  description = "Lakehouse URI (RETAILIQ_LAKEHOUSE_ROOT)."
  value       = local.lakehouse_root
}

output "reports_root" {
  description = "Generated reports URI (RETAILIQ_REPORTS_DIR)."
  value       = local.reports_root
}

output "artifacts_bucket" {
  description = "Bucket for Dataproc batch code."
  value       = google_storage_bucket.artifacts.name
}

output "artifact_registry" {
  description = "Docker repository URL."
  value       = local.registry_url
}

output "cloudsql_connection_name" {
  description = "Cloud SQL instance connection name (PROJECT:REGION:INSTANCE)."
  value       = google_sql_database_instance.oltp.connection_name
}

output "spark_service_account" {
  description = "Service account for Dataproc Serverless batches."
  value       = google_service_account.spark.email
}

output "spark_subnet" {
  description = "Subnet for Dataproc Serverless batches."
  value       = google_compute_subnetwork.spark.self_link
}

output "dashboard_url" {
  description = "Cloud Run dashboard URL (after deploy_services = true)."
  value       = var.deploy_services ? google_cloud_run_v2_service.dashboard[0].uri : null
}

output "pipeline_jobs" {
  description = "Cloud Run job names."
  value       = [for j in google_cloud_run_v2_job.pipeline : j.name]
}
