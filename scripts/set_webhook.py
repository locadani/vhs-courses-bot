"""Point Telegram at the deployed webhook function.

Usage: TELEGRAM_BOT_TOKEN=... WEBHOOK_SECRET=... python scripts/set_webhook.py <webhook_url>
"""
import os
import sys

import requests


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    token, secret = os.environ["TELEGRAM_BOT_TOKEN"].strip(), os.environ["WEBHOOK_SECRET"].strip()
    try:
        reply = requests.post(
            f"https://api.telegram.org/bot{token}/setWebhook",
            json={"url": argv[0], "secret_token": secret, "allowed_updates": ["message"]},
            timeout=30).json()
    except (requests.RequestException, ValueError) as error:
        print(f"Could not reach Telegram: {type(error).__name__}")  # the message would hold the token
        return 1
    print(reply.get("description", reply))
    return 0 if reply.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
