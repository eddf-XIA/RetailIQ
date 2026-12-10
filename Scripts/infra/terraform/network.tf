# Dataproc Serverless runs in a VPC subnet that must have Private Google Access (to reach
# GCS and Google APIs without external IPs) and must allow ingress between its own nodes.
resource "google_compute_network" "vpc" {
  name                    = "${local.name}-vpc"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.enabled]
}

resource "google_compute_subnetwork" "spark" {
  name                     = "${local.name}-spark"
  network                  = google_compute_network.vpc.id
  region                   = var.region
  ip_cidr_range            = "10.20.0.0/22"
  private_ip_google_access = true
}

resource "google_compute_firewall" "spark_internal" {
  name      = "${local.name}-spark-internal"
  network   = google_compute_network.vpc.name
  direction = "INGRESS"
  priority  = 1000

  allow {
    protocol = "all"
  }

  source_ranges = [google_compute_subnetwork.spark.ip_cidr_range]
  description   = "Dataproc Serverless driver/executor traffic within the Spark subnet"
}
