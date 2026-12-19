from fakes import FakeSearch, FakeTelegram
from vhsbot.check import check_user, daily_run
from vhsbot.site import SiteError, TooBroad
from vhsbot.store import Keyword, MemoryBlobs, Store, User
from vhsbot.telegram import Blocked

OWNER = 1


def kw(text, seen=(), baselined=True, last_hits=None):
    return Keyword(text, baselined, len(seen) if last_hits is None else last_hits, list(seen))


def make(*users):
    store = Store(MemoryBlobs())
    for number, (chat_id, keywords) in enumerate(users, 1):
        store.create_user(User(chat_id, number, "", f"u{chat_id}", None, "2026-12-19", keywords=keywords))
    return store


def test_announces_only_new():
    store, telegram = make((5, [kw("Keramik", ["1"])])), FakeTelegram()
    search = FakeSearch({"keramik": [1, 2]})
    check_user(5, store, telegram, search)
    text = telegram.to(5)
    assert '1 new course for "Keramik"' in text and "Title 2" in text and "Title 1" not in text
    assert "Mitte · starts 04.01.2027 14:00 Uhr\nfree places: belegt\nhttps://example.test/2" in text
    check_user(5, store, telegram, search)
    assert len(telegram.sent) == 1


def test_unbaselined_is_silent():
    store, telegram = make((5, [kw("Keramik", baselined=False)])), FakeTelegram()
    check_user(5, store, telegram, FakeSearch({"keramik": [1]}))
    keyword = store.get_user(5).keywords[0]
    assert telegram.sent == [] and keyword.baselined and keyword.seen == ["1"]


def test_course_under_two_keywords_once():
    store, telegram = make((5, [kw("Keramik"), kw("Ton")])), FakeTelegram()
    check_user(5, store, telegram, FakeSearch({"keramik": [7], "ton": [7]}))
    assert telegram.to(5).count("Title 7") == 1


def test_new_keyword_does_not_swallow():
    store, telegram = make((5, [kw("Keramik", ["1"]), kw("Ton", ["1", "2"])])), FakeTelegram()
    check_user(5, store, telegram, FakeSearch({"keramik": [1, 2], "ton": [1, 2]}))
    assert "Title 2" in telegram.to(5)


def test_failed_send_not_marked():
    store = make((5, [kw("Keramik", ["1"])]))
    try:
        check_user(5, store, FakeTelegram({5: RuntimeError("down")}), FakeSearch({"keramik": [1, 2]}))
    except RuntimeError:
        pass
    user = store.get_user(5)
    assert user.announced == [] and user.keywords[0].seen == ["1"]


def test_failed_search_reports():
    store, telegram = make((5, [kw("Geheim"), kw("Ton")])), FakeTelegram()
    daily_run(store, telegram, FakeSearch({"geheim": SiteError("x"), "ton": [3]}), OWNER)
    assert 'Could not check "Geheim"' in telegram.to(5) and "Title 3" in telegram.to(5)
    assert "1 person" in telegram.to(OWNER)
    assert "Geheim" not in telegram.to(OWNER)


def test_hits_drop_to_zero_reports():
    store, telegram = make((5, [kw("Keramik", ["1"], last_hits=5)])), FakeTelegram()
    check_user(5, store, telegram, FakeSearch({}))
    check_user(5, store, telegram, FakeSearch({}))
    assert len(telegram.sent) == 1 and "now matches none" in telegram.to(5)


def test_paused_skipped_in_daily():
    store, telegram = make((5, [kw("Keramik")])), FakeTelegram()
    store.update_user(5, lambda u: setattr(u, "paused", True))
    search = FakeSearch({"keramik": [1]})
    daily_run(store, telegram, search, OWNER)
    assert search.calls == [] and telegram.sent == []


def test_one_search_per_distinct_keyword():
    store = make((5, [kw("Keramik")]), (6, [kw("keramik")]))
    search = FakeSearch({"keramik": [1]})
    daily_run(store, FakeTelegram(), search, OWNER)
    assert len(search.calls) == 1


def test_blocked_pauses_user():
    store = make((5, [kw("Keramik")]))
    daily_run(store, FakeTelegram({5: Blocked()}), FakeSearch({"keramik": [1]}), OWNER)
    assert store.get_user(5).paused


def test_one_user_failing_does_not_stop_others():
    store = make((5, [kw("Keramik")]), (6, [kw("Keramik")]))
    telegram = FakeTelegram({5: RuntimeError("down")})
    daily_run(store, telegram, FakeSearch({"keramik": [1]}), OWNER)
    assert "Title 1" in telegram.to(6) and "1 person" in telegram.to(OWNER)


def test_reply_when_empty():
    store, telegram = make((5, [kw("Keramik", ["1"])])), FakeTelegram()
    check_user(5, store, telegram, FakeSearch({"keramik": [1]}), reply_when_empty=True)
    assert telegram.to(5) == "No new courses."


def test_removed_during_search_gets_nothing():
    store, telegram = make((5, [kw("Keramik")])), FakeTelegram()

    def search(keyword):
        store.delete_user(5)
        return FakeSearch({"keramik": [1]})(keyword)

    check_user(5, store, telegram, search)
    assert telegram.sent == [] and store.get_user(5) is None


def test_grown_too_broad_says_what_to_do():
    store, telegram = make((5, [kw("Kurs", ["1"])])), FakeTelegram()
    daily_run(store, telegram, FakeSearch({"kurs": TooBroad("900")}), OWNER)
    assert "more than 500 courses" in telegram.to(5) and "/edit Kurs ->" in telegram.to(5)
    assert "try again" not in telegram.to(5)
    assert telegram.to(OWNER) == ""
