output "webhook_url" {
  value = google_cloudfunctions2_function.bot["webhook"].service_config[0].uri
}

output "daily_url" {
  value = google_cloudfunctions2_function.bot["daily"].service_config[0].uri
}
