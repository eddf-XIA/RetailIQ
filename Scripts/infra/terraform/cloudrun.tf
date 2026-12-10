# Cloud Run resources are created only after deploy.sh has pushed the images
# (var.deploy_services = true), because Cloud Run validates that the image exists.

locals {
  pipeline_env = {
    RETAILIQ_SOURCE_MODE      = "remote"
    RETAILIQ_DATA_ROOT        = "/tmp/retailiq"
    RETAILIQ_LANDING_ROOT     = local.landing_root
    RETAILIQ_LAKEHOUSE_ROOT   = local.lakehouse_root
    RETAILIQ_REPORTS_DIR      = local.reports_root
    RETAILIQ_LOG_DIR          = "/tmp/retailiq/logs"
    RETAILIQ_PG_HOST          = "/cloudsql/${google_sql_database_instance.oltp.connection_name}"
    RETAILIQ_PG_PORT          = "5432"
    RETAILIQ_PG_DATABASE      = google_sql_database.retailiq.name
    RETAILIQ_PG_USER          = google_sql_user.retailiq.name
    RETAILIQ_PG_PASSWORD_FILE = "/secrets/db/password"
    RETAILIQ_PG_SSLMODE       = "disable" # the Cloud SQL connector socket is already encrypted
  }

  pipeline_jobs = {
    ingest = { args = ["run", "--steps", "acquire,profile,oltp"], command = [] }
    eda    = { args = ["run", "--steps", "eda"], command = [] }
    verify = { args = [], command = ["python", "-m", "verification.verify_all"] }
  }
}

resource "google_cloud_run_v2_job" "pipeline" {
  for_each = var.deploy_services ? local.pipeline_jobs : {}

  name                = "${local.name}-${each.key}"
  location            = var.region
  deletion_protection = false
  labels              = local.labels

  template {
    task_count = 1
    template {
      service_account = google_service_account.pipeline.email
      timeout         = "3600s"
      max_retries     = 1

      containers {
        image   = local.pipeline_image
        command = each.value.command
        args    = each.value.args

        resources {
          limits = {
            cpu    = "2"
            memory = "8Gi"
          }
        }

        dynamic "env" {
          for_each = local.pipeline_env
          content {
            name  = env.key
            value = env.value
          }
        }

        volume_mounts {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }
        volume_mounts {
          name       = "db-secret"
          mount_path = "/secrets/db"
        }
      }

      volumes {
        name = "cloudsql"
        cloud_sql_instance {
          instances = [google_sql_database_instance.oltp.connection_name]
        }
      }
      volumes {
        name = "db-secret"
        secret {
          secret = google_secret_manager_secret.db_password.secret_id
          items {
            version = "latest"
            path    = "password"
          }
        }
      }
    }
  }

  depends_on = [
    google_secret_manager_secret_version.db_password,
    google_secret_manager_secret_iam_member.pipeline_db_password,
    google_project_iam_member.pipeline_sql_client,
  ]
}

resource "google_cloud_run_v2_service" "dashboard" {
  count = var.deploy_services ? 1 : 0

  name                = "${local.name}-dashboard"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  labels              = local.labels

  template {
    service_account                  = google_service_account.dashboard.email
    max_instance_request_concurrency = 40
    timeout                          = "300s"

    scaling {
      min_instance_count = 0 # scale to zero when idle (no idle cost)
      max_instance_count = 3
    }

    containers {
      image = local.dashboard_image
      ports {
        container_port = 8080
      }
      env {
        name  = "RETAILIQ_LAKEHOUSE_ROOT"
        value = local.lakehouse_root
      }
      resources {
        limits = {
          cpu    = "1"
          memory = "2Gi"
        }
        cpu_idle = true
      }
      startup_probe {
        http_get {
          path = "/_stcore/health"
        }
        initial_delay_seconds = 5
        period_seconds        = 5
        failure_threshold     = 24
      }
      liveness_probe {
        http_get {
          path = "/_stcore/health"
        }
        period_seconds = 30
      }
    }
  }

  depends_on = [google_storage_bucket_iam_member.dashboard_lakehouse]
}

resource "google_cloud_run_v2_service_iam_member" "dashboard_public" {
  count    = var.deploy_services && var.dashboard_public ? 1 : 0
  name     = google_cloud_run_v2_service.dashboard[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_service_iam_member" "dashboard_invokers" {
  for_each = var.deploy_services && !var.dashboard_public ? toset(var.dashboard_invokers) : toset([])
  name     = google_cloud_run_v2_service.dashboard[0].name
  location = var.region
  role     = "roles/run.invoker"
  member   = each.value
}
