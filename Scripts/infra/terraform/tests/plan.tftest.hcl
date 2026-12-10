# Credential-free plan tests (terraform test with mocked providers).
# They check the configuration's logic and security defaults without contacting Google Cloud.

mock_provider "google" {
  mock_data "google_project" {
    defaults = {
      number = "123456789012"
    }
  }
  mock_resource "google_sql_database_instance" {
    defaults = {
      connection_name = "test-project:us-central1:retailiq-prod-pg"
    }
  }
  mock_resource "google_service_account" {
    defaults = {
      email  = "sa@test-project.iam.gserviceaccount.com"
      member = "serviceAccount:sa@test-project.iam.gserviceaccount.com"
    }
  }
}

mock_provider "random" {}

variables {
  project_id = "test-project"
}

run "foundation_only_by_default" {
  command = plan

  assert {
    condition     = length(google_cloud_run_v2_job.pipeline) == 0 && length(google_cloud_run_v2_service.dashboard) == 0
    error_message = "Cloud Run resources must not be planned before images are pushed (deploy_services = false)."
  }

  assert {
    condition = alltrue([
      google_storage_bucket.landing.public_access_prevention == "enforced",
      google_storage_bucket.lakehouse.public_access_prevention == "enforced",
      google_storage_bucket.artifacts.public_access_prevention == "enforced",
    ])
    error_message = "All buckets must enforce public access prevention."
  }

  assert {
    condition     = google_storage_bucket.landing.versioning[0].enabled
    error_message = "The landing zone must keep object versions (raw data preservation)."
  }

  assert {
    condition     = google_sql_database_instance.oltp.database_version == "POSTGRES_17" && google_sql_database_instance.oltp.deletion_protection
    error_message = "Cloud SQL must run PostgreSQL 17 with deletion protection on by default."
  }

  assert {
    condition     = google_sql_database_instance.oltp.settings[0].ip_configuration[0].ssl_mode == "ENCRYPTED_ONLY" && length(google_sql_database_instance.oltp.settings[0].ip_configuration[0].authorized_networks) == 0
    error_message = "Cloud SQL must require encryption and expose no authorized networks."
  }

  assert {
    condition     = google_compute_subnetwork.spark.private_ip_google_access
    error_message = "Dataproc Serverless subnet needs Private Google Access."
  }

  assert {
    condition     = length(google_billing_budget.monthly) == 0
    error_message = "No budget is created without a billing account."
  }
}

run "services_after_images_are_pushed" {
  command = plan

  variables {
    deploy_services    = true
    image_tag          = "abc1234"
    dashboard_invokers = ["group:team@example.edu"]
  }

  assert {
    condition     = toset(keys(google_cloud_run_v2_job.pipeline)) == toset(["ingest", "eda", "verify"])
    error_message = "Expected ingest, eda and verify Cloud Run jobs."
  }

  assert {
    condition     = google_cloud_run_v2_job.pipeline["ingest"].template[0].template[0].containers[0].image == "us-central1-docker.pkg.dev/test-project/retailiq-prod/pipeline:abc1234"
    error_message = "Jobs must run the pipeline image for the pushed tag."
  }

  assert {
    condition     = google_cloud_run_v2_service.dashboard[0].template[0].scaling[0].min_instance_count == 0
    error_message = "The dashboard must scale to zero when idle."
  }

  assert {
    condition     = length(google_cloud_run_v2_service_iam_member.dashboard_public) == 0 && length(google_cloud_run_v2_service_iam_member.dashboard_invokers) == 1
    error_message = "The dashboard must stay private unless dashboard_public is set."
  }
}

run "public_dashboard_is_explicit_opt_in" {
  command = plan

  variables {
    deploy_services  = true
    dashboard_public = true
  }

  assert {
    condition     = google_cloud_run_v2_service_iam_member.dashboard_public[0].member == "allUsers"
    error_message = "dashboard_public = true grants allUsers run.invoker."
  }
}
