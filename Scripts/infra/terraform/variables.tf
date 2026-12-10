variable "project_id" {
  description = "GCP project that hosts the RetailIQ Production Deployment Profile."
  type        = string
}

variable "region" {
  description = "Region for Cloud Run, Cloud SQL, Dataproc Serverless, Artifact Registry and buckets."
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Deployment environment label (e.g. prod, staging)."
  type        = string
  default     = "prod"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.environment))
    error_message = "environment must be lowercase alphanumeric/hyphen, 2-16 characters."
  }
}

variable "name_prefix" {
  description = "Prefix for resource names."
  type        = string
  default     = "retailiq"
}

variable "image_tag" {
  description = "Container image tag pushed by deploy.sh (git commit SHA)."
  type        = string
  default     = "latest"
}

variable "deploy_services" {
  description = "Create Cloud Run job/service resources. Set true only after images are pushed to Artifact Registry."
  type        = bool
  default     = false
}

variable "db_tier" {
  description = "Cloud SQL machine tier. db-g1-small suits the ~410k-row OLTP store; scale up for production volume."
  type        = string
  default     = "db-g1-small"
}

variable "db_disk_size_gb" {
  description = "Cloud SQL SSD size in GB (auto-resize enabled)."
  type        = number
  default     = 10
}

variable "db_deletion_protection" {
  description = "Protect the Cloud SQL instance from deletion. Disable explicitly before teardown."
  type        = bool
  default     = true
}

variable "dashboard_public" {
  description = "Allow unauthenticated access to the dashboard (allUsers run.invoker). Default: authenticated only."
  type        = bool
  default     = false
}

variable "dashboard_invokers" {
  description = "IAM members allowed to invoke the dashboard when it is not public (e.g. group:team@example.edu)."
  type        = list(string)
  default     = []
}

variable "billing_account_id" {
  description = "Billing account for the budget alert. Leave empty to skip creating a budget."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly budget amount (USD) for alerting."
  type        = number
  default     = 50
}

variable "labels" {
  description = "Additional labels applied to resources."
  type        = map(string)
  default     = {}
}
