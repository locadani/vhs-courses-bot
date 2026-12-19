# Emails the billing admins at 50%, 90% and 100% of the amount. It does not stop the spending.

# The budget API refuses a person's own credentials unless a project is named for the request.
provider "google" {
  alias                 = "billing"
  billing_project       = var.project_id
  user_project_override = true
}

data "google_project" "this" {}

resource "google_billing_budget" "monthly" {
  provider        = google.billing
  billing_account = var.billing_account_id
  display_name    = "vhs-bot monthly"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      currency_code = "EUR"
      units         = "1"
    }
  }

  dynamic "threshold_rules" {
    for_each = [0.5, 0.9, 1.0]
    content {
      threshold_percent = threshold_rules.value
    }
  }

  depends_on = [google_project_service.api]
}
