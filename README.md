# VHS courses bot

A Telegram bot that tells you and people you invite about new Berlin VHS courses matching your keywords.
It checks daily at 08:00 Berlin time. Design: `docs/superpowers/specs/`.

## Commands

`/add <keyword>`, `/list`, `/show <keyword>`, `/edit <old> -> <new>`, `/remove <keyword>`, `/check`, `/pause`, `/resume`, `/stop`.
`/add` and `/show` list up to 5 matching courses, and link to the VHS site if there are more.
Owner only: `/invite <name>`, `/users`, `/kick <number>`.

## Develop

    brew install python@3.12
    python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
    .venv/bin/pytest            # no network
    .venv/bin/pytest -m live    # searches the real VHS site

## Deploy (all in Google Cloud Shell)

Nothing is installed on your computer. In https://console.cloud.google.com create a project,
link a billing account to it, and open **Cloud Shell** (the `>_` button at the top).

1. Choose your project and get the code:

       gcloud config set project <project id>
       git clone https://github.com/locadani/vhs-courses-bot.git && cd vhs-courses-bot

   This repository is public. Your bot name, chat id and project id go only in
   `terraform/terraform.tfvars`, which Git ignores. The token and webhook secret are never
   written to a file.

2. Install Terraform into your home folder, which Cloud Shell keeps between sessions:

       V=1.17.3; Z=terraform_${V}_linux_amd64.zip; U=https://releases.hashicorp.com/terraform/$V
       (cd /tmp && curl -sO $U/$Z && curl -s $U/terraform_${V}_SHA256SUMS | grep " $Z$" | sha256sum -c - \
         && mkdir -p ~/bin && unzip -o $Z terraform -d ~/bin)
       export PATH="$HOME/bin:$PATH"

3. In Telegram, create a bot with `@BotFather` (`/newbot`). Note the token and the bot username.
4. Enter the token and make a webhook secret (they are not saved to history):

       read -rsp "Bot token: " TF_VAR_bot_token; export TF_VAR_bot_token; echo
       export TF_VAR_webhook_secret=$(openssl rand -hex 32)

5. Get your chat id: send your bot any message, then run this and read `message.chat.id`.
   It only works before the webhook is set (step 7).

       curl -s "https://api.telegram.org/bot$TF_VAR_bot_token/getUpdates"

6. Deploy. The first two commands are only needed once:

       P=$(gcloud config get-value project)
       gcloud storage buckets create gs://$P-vhs-bot-tfstate --location=europe-west3 \
         --uniform-bucket-level-access --public-access-prevention
       cp terraform/terraform.tfvars.example terraform/terraform.tfvars   # then fill it in
       terraform -chdir=terraform init -backend-config="bucket=$P-vhs-bot-tfstate"
       terraform -chdir=terraform apply

   `billing_account_id` is under Billing, then Account management. `apply` also creates a 1 €
   monthly budget for this project, which needs Billing Account Administrator or Costs Manager
   on that account, and an account in EUR. It emails alerts at 50%, 90% and 100%; it does not
   stop the spending.

   A first apply in a new project can fail while new permissions or APIs are still
   spreading. Wait a few minutes and apply again.

7. Connect Telegram to the function (same session as step 4):

       curl -s "https://api.telegram.org/bot$TF_VAR_bot_token/setWebhook" \
         -d url="$(terraform -chdir=terraform output -raw webhook_url)" \
         -d secret_token="$TF_VAR_webhook_secret" \
         -d 'allowed_updates=["message"]'

   It should answer `"ok":true`.

8. Send your bot `/start`, `/add Keramik`, `/check`. To try the daily job now:

       gcloud scheduler jobs run vhs-bot-daily --location europe-west3

   A quiet run sends nothing. Logs: Cloud Run, then the `vhs-bot-daily` service.

## Automatic deployment

`main` is protected: push a branch, open a pull request and merge it once the checks pass.
A merge that changes `src/` runs the tests again and then updates the code of both functions.
If a test fails, nothing is deployed. GitHub signs in to Google without any stored key, and only
`deploy.yml` on `main` is trusted.

Set it up once:

1. In Cloud Shell:

       cd ~/vhs-courses-bot && git pull
       terraform -chdir=terraform apply
       terraform -chdir=terraform output

2. In GitHub: repository **Settings, Secrets and variables, Actions, New repository secret**.
   Add these three (values without quotes):

   | Name | Value |
   |---|---|
   | `GCP_PROJECT_ID` | your project id |
   | `GCP_WIF_PROVIDER` | the `wif_provider` output |
   | `GCP_DEPLOY_SA` | the `deploy_service_account` output |

3. In the **Actions** tab, open **Deploy** and choose **Run workflow**.

Keep two-factor login on for GitHub: whoever can push to `main` can change what the bot runs.

## Later

- **Old builds** are deleted automatically, keeping the newest of each. Google runs the cleanup
  in the background, so it can take a day or so.
- **Change code:** merge a pull request into `main`. GitHub Actions runs the tests and, if they pass, deploys
  (see below).
- **Change infrastructure:** in Cloud Shell, `git pull` and run `terraform apply`. It asks for the
  token and secret if they are not in the shell; unless `secret_version` changes, what you enter
  is not written.
- **New token or secret:** export both, raise `secret_version` in `terraform.tfvars`, apply,
  then repeat step 7.
- **Terraform's storage bucket** is not removed by `destroy`; delete it in the console.
- **Remove everything:** `terraform -chdir=terraform destroy`. This also deletes everyone's data.
  If it asks for the token and secret, enter any token and any 16 or more letters as the secret.
