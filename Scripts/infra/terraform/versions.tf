terraform {
  required_version = ">= 1.9.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }

  # Remote state in a GCS bucket created by `Scripts/infra/gcp/deploy.sh bootstrap`.
  # Supply the bucket at init time: terraform init -backend-config="bucket=<state-bucket>"
  backend "gcs" {
    prefix = "retailiq/terraform"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}
