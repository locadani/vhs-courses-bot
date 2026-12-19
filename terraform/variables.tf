variable "project_id" {
  type        = string
  description = "Google Cloud project with billing enabled."
}

variable "billing_account_id" {
  type        = string
  description = "Billing account of the project, XXXXXX-XXXXXX-XXXXXX."
}

variable "region" {
  type    = string
  default = "europe-west3"
}

variable "owner_chat_id" {
  type        = number
  description = "Your Telegram chat id."
}

variable "bot_username" {
  type        = string
  description = "Bot username without the @."

  validation {
    condition     = can(regex("^[A-Za-z0-9_]+$", var.bot_username))
    error_message = "Use the username without @ or spaces."
  }
}

variable "secret_version" {
  type        = number
  default     = 1
  description = "Raise this to write a new bot token or webhook secret."
}

variable "bot_token" {
  type      = string
  sensitive = true
  ephemeral = true
}

variable "webhook_secret" {
  type      = string
  sensitive = true
  ephemeral = true

  validation {
    condition     = can(regex("^[A-Za-z0-9_-]{16,256}$", var.webhook_secret))
    error_message = "Use 16 to 256 letters, digits, _ or -."
  }
}
