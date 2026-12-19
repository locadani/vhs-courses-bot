terraform {
  required_version = ">= 1.11"

  # Kept in a bucket, so it survives Cloud Shell. Name it at init, see README.
  backend "gcs" {}

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.23"
    }
    archive = {
      source  = "hashicorp/archive"
      version = ">= 2.4"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}
