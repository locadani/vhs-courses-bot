# Lets GitHub Actions deploy new code, without any stored key. Infrastructure is still
# changed only by `terraform apply`.

variable "github_repository" {
  type    = string
  default = "locadani/vhs-courses-bot"
}

variable "github_repository_id" {
  type        = string
  default     = "1503267295"
  description = "The id, not the name: a repository name can be registered again by someone else."
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-actions"
  display_name                       = "GitHub Actions OIDC"
  attribute_condition                = "assertion.repository_id == '${var.github_repository_id}'"

  attribute_mapping = {
    "google.subject"             = "assertion.sub"
    "attribute.repository_id"    = "assertion.repository_id"
    "attribute.job_workflow_ref" = "assertion.job_workflow_ref"
  }

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deploy" {
  account_id = "vhs-bot-deploy"
  depends_on = [google_project_service.api]
}

# Only deploy.yml on main may act as the deploy account.
resource "google_service_account_iam_member" "github_deploys" {
  service_account_id = google_service_account.deploy.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.job_workflow_ref/${var.github_repository}/.github/workflows/deploy.yml@refs/heads/main"
}

resource "google_project_iam_member" "deploy_functions" {
  project = var.project_id
  role    = "roles/cloudfunctions.developer"
  member  = google_service_account.deploy.member
}

# Updating a function means acting as the accounts that build and run it.
resource "google_service_account_iam_member" "deploy_acts_as" {
  for_each = {
    build   = google_service_account.build.name
    runtime = google_service_account.runtime.name
  }
  service_account_id = each.value
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deploy.member
}

output "wif_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "deploy_service_account" {
  value = google_service_account.deploy.email
}
