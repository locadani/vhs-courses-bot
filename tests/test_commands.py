from datetime import datetime, timedelta, timezone

import pytest

from fakes import FakeSearch, FakeTelegram
from vhsbot.commands import Sender, handle
from vhsbot.site import SEARCH_URL, SiteError, TooBroad
from vhsbot.store import MemoryBlobs, Store

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
OWNER = Sender(1, "Owner", None, "boss")
ANNA = Sender(5, "Anna", "Schmidt", "annas")
MAX = Sender(6, "Max", None, None)


class Bot:
    def __init__(self, results=None):
        self.store = Store(MemoryBlobs())
        self.telegram = FakeTelegram()
        self.search = FakeSearch(results or {})
        self.links = {}  # keyword -> courses the site's link lists

    def say(self, sender, text, now=NOW):
        """Handle one message and return what the sender got back."""
        start = len(self.telegram.sent)
        handle(sender, text, store=self.store, telegram=self.telegram, search=self.search,
               link_hits=self.links.get, owner_id=OWNER.chat_id, bot_username="vhs_bot", now=now)
        return "\n".join(t for cid, t in self.telegram.sent[start:] if cid == sender.chat_id)

    def invite(self, label="Anna"):
        reply = self.say(OWNER, f"/invite {label}")
        return reply.split("?start=")[1].split()[0]

    def join(self, sender, label="Anna"):
        return self.say(sender, f"/start {self.invite(label)}")

    def keywords(self, sender):
        return [k.text for k in self.store.get_user(sender.chat_id).keywords]


@pytest.mark.parametrize("text", ["/list", "/start", "hi", "/add x", "/help"])
def test_stranger_ignored(text):
    bot = Bot()
    bot.say(ANNA, text)
    assert bot.telegram.sent == [] and bot.store.get_user(ANNA.chat_id) is None


def test_invite_join():
    bot = Bot()
    assert "https://t.me/vhs_bot?start=" in bot.say(OWNER, "/invite Anna")
    bot.join(ANNA)
    user = bot.store.get_user(ANNA.chat_id)
    assert (user.label, user.name, user.username, user.joined) == ("Anna", "Anna Schmidt", "annas", "2026-12-19")
    assert "Anna Schmidt" in bot.telegram.to(OWNER.chat_id) and "@annas" in bot.telegram.to(OWNER.chat_id)


def test_invite_single_use_and_expiry():
    bot = Bot()
    code = bot.invite()
    bot.say(ANNA, f"/start {code}")
    assert bot.say(MAX, f"/start {code}") == "This invite link is not valid."
    late = bot.invite("Max")
    assert bot.say(MAX, f"/start {late}", now=NOW + timedelta(days=8)) == "This invite link is not valid."
    assert bot.store.get_user(MAX.chat_id) is None


def test_invite_owner_only():
    bot = Bot()
    bot.join(ANNA)
    for text in ("/invite x", "/users", "/kick 1"):
        assert bot.say(ANNA, text) == "Only the owner can do that."
    assert bot.store.get_user(OWNER.chat_id) is not None


def test_member_start_keeps_code():
    bot = Bot()
    bot.join(ANNA)
    code = bot.invite("Max")
    bot.say(ANNA, f"/start {code}")
    bot.say(MAX, f"/start {code}")
    assert bot.store.get_user(MAX.chat_id) is not None


def test_add_records_and_counts():
    bot = Bot({"keramik": [1, 2]})
    reply = bot.say(OWNER, "/add  Keramik ")
    keyword = bot.store.get_user(OWNER.chat_id).keywords[0]
    assert (keyword.text, keyword.seen, keyword.baselined, keyword.last_hits) == ("Keramik", ["1", "2"], True, 2)
    assert "2 courses" in reply and "Title 1" in reply and "https://example.test/2" in reply


@pytest.mark.parametrize("keyword", ["", "x" * 51, "KERAMIK", "pottery \U0001F3FA"])
def test_add_rejects(keyword):
    bot = Bot()
    bot.say(OWNER, "/add keramik")
    assert bot.say(OWNER, f"/add {keyword}")
    assert bot.keywords(OWNER) == ["keramik"]


def test_add_limit_of_ten():
    bot = Bot()
    for number in range(11):
        bot.say(OWNER, f"/add word{number}")
    assert len(bot.keywords(OWNER)) == 10


def test_add_too_broad_removed():
    bot = Bot({"a": TooBroad("900")})
    assert "too broad" in bot.say(OWNER, "/add a")
    assert bot.keywords(OWNER) == []


def test_add_site_down_kept_unbaselined():
    bot = Bot({"ton": SiteError("down")})
    assert "next check" in bot.say(OWNER, "/add Ton")
    assert bot.store.get_user(OWNER.chat_id).keywords[0].baselined is False


def test_list_edit_remove():
    bot = Bot({"ton": [1]})
    bot.say(OWNER, "/add Keramik")
    bot.say(OWNER, "/edit keramik -> Ton")
    assert bot.keywords(OWNER) == ["Ton"]
    assert bot.store.get_user(OWNER.chat_id).keywords[0].seen == ["1"]
    assert "Ton" in bot.say(OWNER, "/list@vhs_bot")
    bot.say(OWNER, "/remove TON")
    assert bot.keywords(OWNER) == []
    assert "no keyword" in bot.say(OWNER, "/remove Ton")


def test_edit_to_bad_keyword_keeps_old():
    bot = Bot({"a": TooBroad("900")})
    bot.say(OWNER, "/add Keramik")
    bot.say(OWNER, "/edit Keramik -> a")
    assert bot.keywords(OWNER) == ["Keramik"]


def test_pause_resume_start():
    bot = Bot()
    paused = lambda: bot.store.get_user(OWNER.chat_id).paused
    bot.say(OWNER, "/pause")
    assert paused() and "paused" in bot.say(OWNER, "/list")
    bot.say(OWNER, "/resume")
    assert not paused()
    bot.say(OWNER, "/pause")
    bot.say(OWNER, "/start")
    assert not paused()


def test_check_works_while_paused():
    bot = Bot()
    bot.say(OWNER, "/add Keramik")
    bot.say(OWNER, "/pause")
    bot.search.results["keramik"] = [9]
    assert "Title 9" in bot.say(OWNER, "/check")


def test_users_listing():
    bot = Bot()
    bot.join(ANNA)
    bot.join(MAX, "flatmate")
    listing = bot.say(OWNER, "/users")
    assert "2. Anna · Anna Schmidt · @annas · joined 2026-12-19" in listing
    assert "3. flatmate · Max · no @name · joined 2026-12-19" in listing


def test_kick_and_numbers_not_reused():
    bot = Bot()
    bot.join(ANNA)  # owner is 1, Anna 2
    bot.say(OWNER, "/kick 2")
    assert bot.store.get_user(ANNA.chat_id) is None
    bot.join(MAX, "Max")
    assert bot.store.get_user(MAX.chat_id).number == 3
    assert "yourself" in bot.say(OWNER, "/kick 1")
    assert "/users" in bot.say(OWNER, "/kick two") and "/users" in bot.say(OWNER, "/kick 99")


def test_stop_deletes():
    bot = Bot()
    bot.join(ANNA)
    bot.say(ANNA, "/stop")
    assert bot.store.get_user(ANNA.chat_id) is None
    assert bot.say(ANNA, "/list") == ""


def test_keywords_private_between_users():
    bot = Bot()
    bot.join(ANNA)
    bot.say(ANNA, "/add Geheim")
    assert "Geheim" not in bot.say(OWNER, "/list")
    assert "Geheim" not in bot.say(OWNER, "/users")


def test_help_and_unknown():
    bot = Bot()
    assert "all of its words" in bot.say(OWNER, "/help")
    assert "/help" in bot.say(OWNER, "what?")


def test_add_shows_up_to_five_courses():
    bot = Bot({"ton": [1, 2, 3, 4, 5]})
    reply = bot.say(OWNER, "/add Ton")
    assert all(f"https://example.test/{n}" in reply for n in range(1, 6))
    assert "direkt=1" not in reply


def test_add_more_than_five_links_instead():
    bot = Bot({"ton": [1, 2, 3, 4, 5, 6]})
    bot.links["Ton"] = 6
    reply = bot.say(OWNER, "/add Ton")
    assert "6 courses match" in reply and "more than 5" in reply
    assert "?direkt=1&stichw=Ton" in reply
    assert "Title" not in reply and "only" not in reply


def test_link_listing_fewer_courses_says_so():
    bot = Bot({"ton": [1, 2, 3, 4, 5, 6]})
    bot.links["Ton"] = 4
    assert "only 4 of the 6" in bot.say(OWNER, "/add Ton")


def test_broken_link_points_to_search_page():
    bot = Bot({"ton": [1, 2, 3, 4, 5, 6]})
    reply = bot.say(OWNER, "/add Ton")
    assert SEARCH_URL in reply and "direkt" not in reply and 'search for "Ton"' in reply


def test_show_lists_without_marking_seen():
    bot = Bot({"ton": [1]})
    bot.say(OWNER, "/add Ton")
    bot.search.results["ton"] = [1, 2]
    reply = bot.say(OWNER, "/show  ton")
    assert '2 courses match "ton"' in reply and "Title 2" in reply
    assert bot.store.get_user(OWNER.chat_id).keywords[0].seen == ["1"]


def test_show_more_than_five_links():
    bot = Bot({"ton": [1, 2, 3, 4, 5, 6]})
    bot.links["ton"] = 6
    reply = bot.say(OWNER, "/show ton")
    assert "?direkt=1&stichw=ton" in reply and "Title" not in reply


@pytest.mark.parametrize("results, expected", [
    ([], "No courses match"), (TooBroad("900"), "too broad"), (SiteError("down"), "cannot be searched")])
def test_show_without_courses(results, expected):
    assert expected in Bot({"ton": results}).say(OWNER, "/show Ton")


@pytest.mark.parametrize("text", ["/show", "/show " + "x" * 51, "/show pottery \U0001F3FA"])
def test_show_rejects(text):
    bot = Bot()
    assert bot.say(OWNER, text)
    assert bot.search.calls == []


def test_list_entries_are_tappable():
    bot = Bot({"töpfern kurs": [7]})
    bot.say(OWNER, "/add Keramik")
    bot.say(OWNER, "/add Töpfern Kurs")
    listing = bot.say(OWNER, "/list")
    assert "/show_1 Keramik" in listing and "/show_2 Töpfern Kurs" in listing
    assert "Title 7" in bot.say(OWNER, "/show_2")
    assert "Title 7" in bot.say(OWNER, "/show_2@vhs_bot")


@pytest.mark.parametrize("text", ["/show_0", "/show_3", "/show_x"])
def test_show_unknown_number(text):
    bot = Bot()
    bot.say(OWNER, "/add Keramik")
    assert "/list" in bot.say(OWNER, text) or "/help" in bot.say(OWNER, text)
