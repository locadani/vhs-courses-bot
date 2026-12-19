"""Cloud Run function entry points: `webhook` (Telegram) and `daily` (Cloud Scheduler)."""
import hmac
import logging
import os
from datetime import datetime, timezone

import functions_framework

from vhsbot.check import daily_run
from vhsbot.commands import Sender, handle
from vhsbot.site import link_hits, search
from vhsbot.store import GcsBlobs, Store
from vhsbot.telegram import Telegram

REMEMBERED_UPDATES = 100


def deps():
    return (Store(GcsBlobs(os.environ["BUCKET"])),
            Telegram(os.environ["TELEGRAM_BOT_TOKEN"].strip()), search)


def _first_time(store, update_id) -> bool:
    def remember(meta):
        if update_id in meta.recent_updates:
            return False
        meta.recent_updates = (meta.recent_updates + [update_id])[-REMEMBERED_UPDATES:]
        return True

    return store.update_meta(remember)


@functions_framework.http
def webhook(request):
    given = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(given.encode(), os.environ["WEBHOOK_SECRET"].strip().encode()):
        return "forbidden", 403
    update = request.get_json(silent=True) or {}
    message = update.get("message") or {}
    chat, text = message.get("chat") or {}, message.get("text")
    if not text or chat.get("type") != "private":
        return "ok", 200

    store, telegram, find = deps()
    # Recorded before the work: Telegram redelivers while a slow command is still running.
    if not _first_time(store, update["update_id"]):
        return "ok", 200
    person = message.get("from") or {}
    sender = Sender(chat["id"], person.get("first_name", ""), person.get("last_name"), person.get("username"))
    try:
        handle(sender, text, store=store, telegram=telegram, search=find, link_hits=link_hits,
               owner_id=int(os.environ["OWNER_CHAT_ID"]), bot_username=os.environ["BOT_USERNAME"],
               now=datetime.now(timezone.utc))
    except Exception:
        logging.exception("command failed")
        try:
            if store.get_user(sender.chat_id):
                telegram.send(sender.chat_id, "Something went wrong. Please try again.")
        except Exception:
            logging.exception("could not report the failure")
    return "ok", 200


@functions_framework.http
def daily(request):
    store, telegram, find = deps()
    owner = int(os.environ["OWNER_CHAT_ID"])
    try:
        daily_run(store, telegram, find, owner)
    except Exception:
        logging.exception("daily run failed")
        telegram.send(owner, "The daily check failed. See the Cloud logs.")
        return "failed", 500
    return "ok", 200
