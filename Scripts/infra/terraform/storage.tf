# Landing zone: immutable source files as retrieved (object versioning keeps every write).
resource "google_storage_bucket" "landing" {
  name                        = "${var.project_id}-${local.name}-landing"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = local.labels

  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      num_newer_versions = 3
      with_state         = "ARCHIVED"
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.enabled]
}

# Lakehouse: Bronze/Silver/Gold/ops Delta tables and generated reports.
resource "google_storage_bucket" "lakehouse" {
  name                        = "${var.project_id}-${local.name}-lakehouse"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = local.labels

  # Delta Lake keeps table history in _delta_log; old data files are removed by VACUUM,
  # so bucket versioning stays off to avoid paying for duplicate Parquet versions.
  versioning {
    enabled = false
  }

  depends_on = [google_project_service.enabled]
}

# Artifacts: PySpark entry point and the packaged retailiq library for Dataproc batches.
resource "google_storage_bucket" "artifacts" {
  name                        = "${var.project_id}-${local.name}-artifacts"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = local.labels

  lifecycle_rule {
    condition {
      age = 30
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.enabled]
}

resource "google_artifact_registry_repository" "images" {
  repository_id = local.name
  location      = var.region
  format        = "DOCKER"
  description   = "RetailIQ pipeline and dashboard images"
  labels        = local.labels

  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }

  depends_on = [google_project_service.enabled]
}
