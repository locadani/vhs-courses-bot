locals {
  apis = [
    "artifactregistry", "billingbudgets", "cloudbuild", "cloudfunctions", "cloudresourcemanager",
    "cloudscheduler", "iam", "iamcredentials", "logging", "run", "secretmanager", "storage", "sts",
  ]
}

resource "google_project_service" "api" {
  for_each           = toset(local.apis)
  service            = "${each.key}.googleapis.com"
  disable_on_destroy = false
}

# --- storage ---

resource "google_storage_bucket" "state" {
  name                        = "${var.project_id}-vhs-bot-state"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true # `terraform destroy` removes everyone's data
  depends_on                  = [google_project_service.api]
}

resource "google_storage_bucket" "source" {
  name                        = "${var.project_id}-vhs-bot-source"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  depends_on                  = [google_project_service.api]
}

data "archive_file" "source" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/.build/source.zip"
  excludes    = ["__pycache__/**", "vhsbot/__pycache__/**"]
}

resource "google_storage_bucket_object" "source" {
  name   = "source-${data.archive_file.source.output_md5}.zip"
  bucket = google_storage_bucket.source.name
  source = data.archive_file.source.output_path
}

# --- build images: only the newest of each is kept, older builds are deleted ---

resource "google_artifact_registry_repository" "images" {
  repository_id          = "vhs-bot-images"
  location               = var.region
  format                 = "DOCKER"
  cleanup_policy_dry_run = false

  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      tag_state = "ANY"
    }
  }

  # A "keep" policy wins over "delete".
  cleanup_policies {
    id     = "keep-newest"
    action = "KEEP"
    most_recent_versions {
      keep_count = 1
    }
  }

  depends_on = [google_project_service.api]
}

# --- secrets (write-only: the values are not stored in Terraform state) ---

resource "google_secret_manager_secret" "bot_token" {
  secret_id = "vhs-bot-token"
  replication {
    auto {}
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_version" "bot_token" {
  secret                 = google_secret_manager_secret.bot_token.id
  secret_data_wo         = var.bot_token
  secret_data_wo_version = var.secret_version
}

resource "google_secret_manager_secret" "webhook_secret" {
  secret_id = "vhs-bot-webhook-secret"
  replication {
    auto {}
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_version" "webhook_secret" {
  secret                 = google_secret_manager_secret.webhook_secret.id
  secret_data_wo         = var.webhook_secret
  secret_data_wo_version = var.secret_version
}

# --- identities ---

resource "google_service_account" "build" {
  account_id = "vhs-bot-build"
  depends_on = [google_project_service.api]
}

resource "google_project_iam_member" "build" {
  project = var.project_id
  role    = "roles/cloudbuild.builds.builder"
  member  = "serviceAccount:${google_service_account.build.email}"
}

resource "google_service_account" "runtime" {
  account_id = "vhs-bot-runtime"
  depends_on = [google_project_service.api]
}

resource "google_storage_bucket_iam_member" "runtime_state" {
  bucket = google_storage_bucket.state.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each = {
    bot_token      = google_secret_manager_secret.bot_token.id
    webhook_secret = google_secret_manager_secret.webhook_secret.id
  }
  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_service_account" "scheduler" {
  account_id = "vhs-bot-scheduler"
  depends_on = [google_project_service.api]
}

# --- functions ---

locals {
  functions = {
    webhook = { timeout = 900, instances = 3 }
    daily   = { timeout = 1800, instances = 1 }
  }
}

resource "google_cloudfunctions2_function" "bot" {
  for_each = local.functions
  name     = "vhs-bot-${each.key}"
  location = var.region

  build_config {
    runtime           = "python312"
    entry_point       = each.key
    service_account   = google_service_account.build.id
    docker_repository = google_artifact_registry_repository.images.id
    source {
      storage_source {
        bucket = google_storage_bucket.source.name
        object = google_storage_bucket_object.source.name
      }
    }
  }

  service_config {
    service_account_email = google_service_account.runtime.email
    available_memory      = "512Mi"
    timeout_seconds       = each.value.timeout
    max_instance_count    = each.value.instances

    environment_variables = {
      BUCKET        = google_storage_bucket.state.name
      OWNER_CHAT_ID = tostring(var.owner_chat_id)
      BOT_USERNAME  = var.bot_username
    }

    secret_environment_variables {
      key        = "TELEGRAM_BOT_TOKEN"
      project_id = var.project_id
      secret     = google_secret_manager_secret.bot_token.secret_id
      version    = google_secret_manager_secret_version.bot_token.version
    }

    secret_environment_variables {
      key        = "WEBHOOK_SECRET"
      project_id = var.project_id
      secret     = google_secret_manager_secret.webhook_secret.secret_id
      version    = google_secret_manager_secret_version.webhook_secret.version
    }
  }

  # Terraform creates the functions; after that GitHub Actions deploys the code.
  lifecycle {
    ignore_changes = [build_config[0].source]
  }

  depends_on = [
    google_project_iam_member.build,
    google_secret_manager_secret_iam_member.runtime,
    google_storage_bucket_iam_member.runtime_state,
  ]
}

# Telegram cannot sign in to Google: the webhook is public and checks the secret header.
resource "google_cloud_run_v2_service_iam_member" "webhook_public" {
  name     = google_cloudfunctions2_function.bot["webhook"].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_service_iam_member" "daily_scheduler" {
  name     = google_cloudfunctions2_function.bot["daily"].name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

resource "google_cloud_scheduler_job" "daily" {
  name             = "vhs-bot-daily"
  region           = var.region
  schedule         = "0 8 * * *"
  time_zone        = "Europe/Berlin"
  attempt_deadline = "1800s"

  retry_config {
    retry_count = 0
  }

  http_target {
    http_method = "POST"
    uri         = google_cloudfunctions2_function.bot["daily"].service_config[0].uri
    oidc_token {
      service_account_email = google_service_account.scheduler.email
      audience              = google_cloudfunctions2_function.bot["daily"].service_config[0].uri
    }
  }
}
