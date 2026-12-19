# VHS course bot

A Telegram bot that tells you and people you invite about new Berlin VHS courses matching your keywords.
It checks daily at 08:00 Berlin time. Design: `docs/superpowers/specs/`.

## Commands

`/add <keyword>`, `/list`, `/edit <old> -> <new>`, `/remove <keyword>`, `/check`, `/pause`, `/resume`, `/stop`.
Owner only: `/invite <name>`, `/users`, `/kick <number>`.

## Develop

    brew install python@3.12
    python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
    .venv/bin/pytest            # no network
    .venv/bin/pytest -m live    # searches the real VHS site

## Deploy

1. Install the tools. Homebrew's plain `terraform` is too old, so use HashiCorp's:

       brew tap hashicorp/tap && brew install hashicorp/tap/terraform
       brew install --cask google-cloud-sdk
       brew install python@3.12
       python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

2. In Telegram, create a bot with `@BotFather` (`/newbot`). Note the token and the bot username.
3. Put the token and a new webhook secret in your shell, without saving them to history:

       read -rs "TF_VAR_bot_token?Bot token: "; export TF_VAR_bot_token; echo
       export TF_VAR_webhook_secret=$(openssl rand -hex 32)

4. Get your chat id: send your bot any message, then run this and read `message.chat.id`.
   It only works before the webhook is set (step 7).

       curl -s "https://api.telegram.org/bot$TF_VAR_bot_token/getUpdates"

5. Create a Google Cloud project, link a billing account to it, and sign in:

       gcloud auth login
       gcloud auth application-default login
       gcloud auth application-default set-quota-project <project id>

6. Deploy:

       cp terraform/terraform.tfvars.example terraform/terraform.tfvars   # then fill it in
       terraform -chdir=terraform init
       terraform -chdir=terraform apply

   A first apply in a new project can fail while new permissions or APIs are still
   spreading. Wait a few minutes and apply again.

7. Connect Telegram to the function (same shell as step 3):

       TELEGRAM_BOT_TOKEN=$TF_VAR_bot_token WEBHOOK_SECRET=$TF_VAR_webhook_secret \
         .venv/bin/python scripts/set_webhook.py "$(terraform -chdir=terraform output -raw webhook_url)"

8. Send your bot `/start`, `/add Keramik`, `/check`. To try the daily job now:

       gcloud scheduler jobs run vhs-bot-daily --location europe-west3 --project <project id>

   A quiet run sends nothing. Logs: Cloud Run, then the `vhs-bot-daily` service.

## Later

- **Old builds** are deleted automatically, keeping the newest of each. Google runs the cleanup
  in the background, so it can take a day or so.
- **Change code:** run `terraform apply` again. It asks for the token and secret if they are not
  in the shell; unless `secret_version` changes, what you enter is not written.
- **New token or secret:** export both, raise `secret_version` in `terraform.tfvars`, apply,
  then repeat step 7.
- **Remove everything:** `terraform -chdir=terraform destroy`. This also deletes everyone's data.
  If it asks for the token and secret, enter any token and any 16 or more letters as the secret.
