import pytest
import requests

from fakes import EMPTY_PAGE, NEXT, ROW, FakeResponse, FakeSession, results_page, row
from vhsbot.site import SEARCH_URL, SiteError, TooBroad, is_searchable, link_hits, link_url, search


def run_search(pages, keyword="Keramik"):
    session = FakeSession(pages)
    return search(keyword, session_factory=lambda: session, delay=0), session


def test_parses_row():
    c = run_search([results_page([ROW], hits=1, has_next=False)])[0][0]
    assert (c.id, c.number, c.title, c.district) == (
        "810039", "CW208-003F", "Keramik für Anfänger/innen", "Charlottenburg-Wilmersdorf")
    assert (c.begins, c.places) == ("04.01.2027 14:00 Uhr", "belegt")
    assert c.url == "https://www.vhsit.berlin.de/VHSKURSE/BusinessPages/CourseDetail.aspx?id=810039"


def test_walks_all_pages():
    courses, session = run_search([
        results_page([row(1), row(2)], hits=3, has_next=True),
        results_page([row(3)], hits=3, has_next=False)])
    assert [c.id for c in courses] == ["1", "2", "3"]
    assert NEXT.replace("$", "%24").encode() + b".x=1" in session.posts[1]


def test_posts_form_fields():
    _, session = run_search([results_page([ROW], hits=1, has_next=False)])
    body = session.posts[0]
    assert b"__VIEWSTATE=abc%3D" in body
    assert b"district0=0" in body and b"district1" not in body
    assert b"btnSearch=Suchen" in body


def test_umlaut_posted_as_latin():
    _, session = run_search([EMPTY_PAGE], keyword="Töpfern")
    assert b"T%F6pfern" in session.posts[0]


def test_no_matches_is_empty():
    assert run_search([EMPTY_PAGE])[0] == []


def test_unknown_page_raises():
    with pytest.raises(SiteError):
        run_search(["<html></html>"])


def test_missing_rows_raises():
    with pytest.raises(SiteError):
        run_search([results_page([ROW], hits=20, has_next=False)])


def test_network_error_raises():
    class Broken:
        def get(self, *args, **kwargs):
            raise requests.ConnectionError("down")

    with pytest.raises(SiteError):
        search("Keramik", session_factory=Broken, delay=0)


def test_too_broad_stops_at_page_one():
    session = FakeSession([results_page([ROW], hits=501, has_next=True)])
    with pytest.raises(TooBroad):
        search("a", session_factory=lambda: session, delay=0)
    assert len(session.posts) == 1


def test_is_searchable():
    assert is_searchable("Töpfern")
    assert not is_searchable("pottery \U0001F3FA")


@pytest.mark.live
def test_live_umlaut():
    assert len(search("Töpfern")) > 0


def test_waits_two_seconds_before_every_request(monkeypatch):
    pauses = []
    monkeypatch.setattr("vhsbot.site.time.sleep", pauses.append)
    session = FakeSession([
        results_page([row(1)], hits=2, has_next=True),
        results_page([row(2)], hits=2, has_next=False)])
    search("Keramik", session_factory=lambda: session)
    assert pauses == [2, 2, 2]  # form, search, next page


class LinkSession:
    def __init__(self, page):
        self.page = page

    def get(self, url, **kwargs):
        if isinstance(self.page, Exception):
            raise self.page
        return FakeResponse(self.page)


def test_link_url_encodes_as_latin():
    assert link_url("Töpfern kurs") == SEARCH_URL + "?direkt=1&stichw=T%F6pfern+kurs"


@pytest.mark.parametrize("page, hits", [
    (results_page([ROW], hits=12, has_next=False), 12),
    (EMPTY_PAGE, None),
    (requests.ConnectionError("down"), None)])
def test_link_hits(page, hits):
    assert link_hits("Ton", session_factory=lambda: LinkSession(page), delay=0) == hits
