"""Search the Berlin VHS course site."""
import re
import time
from dataclasses import dataclass
from urllib.parse import urlencode, urljoin

import requests
from bs4 import BeautifulSoup

SEARCH_URL = "https://www.vhsit.berlin.de/VHSKURSE/BusinessPages/CourseSearch.aspx"
ENCODING = "iso-8859-15"  # the site finds nothing for umlauts sent as UTF-8
MAX_RESULTS = 500
MAX_PAGES = 50
DELAY = 2  # seconds before every request, to go easy on the VHS server
TERM_FIELD = "ctl00$Content$SimpleSearch1$SimpleSearchBox$txtSearchTerm"
SEARCH_BUTTON = "ctl00$Content$btnSearch"


class SiteError(Exception):
    """The site could not be searched completely."""


class TooBroad(SiteError):
    """The keyword matches more than MAX_RESULTS courses."""


@dataclass(frozen=True)
class Course:
    id: str
    number: str
    title: str
    district: str
    begins: str
    places: str
    url: str


def is_searchable(keyword: str) -> bool:
    try:
        keyword.encode(ENCODING)
    except UnicodeEncodeError:
        return False
    return True


def link_url(keyword: str) -> str:
    """The site's only address for a search. It can list fewer courses than the form, or none."""
    return f"{SEARCH_URL}?{urlencode({'direkt': 1, 'stichw': keyword}, encoding=ENCODING)}"


def _hits(text: str) -> int | None:
    match = re.search(r"Anzahl Treffer:\s*(\d+)", text)
    return int(match.group(1)) if match else None


def _form_fields(page: BeautifulSoup) -> dict[str, str]:
    fields = {}
    for tag in page.find_all("input"):
        name, kind = tag.get("name"), tag.get("type", "text").lower()
        if not name or kind in ("submit", "button", "image"):
            continue
        if kind in ("checkbox", "radio") and not tag.has_attr("checked"):
            continue
        fields[name] = tag.get("value", "on" if kind == "checkbox" else "")
    return fields


def _post(session, url: str, fields: dict[str, str]):
    response = session.post(
        url, data=urlencode(fields, encoding=ENCODING).encode("ascii"),
        headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=60)
    response.raise_for_status()
    return response


def _cell(row, name: str) -> str:
    cell = row.find("td", class_=f"DataGridItem{name}")
    if cell is None:
        raise SiteError(f"result row has no {name} column")
    return " ".join(cell.get_text().split())


def _courses(page: BeautifulSoup, base_url: str) -> list[Course]:
    courses = []
    for row in page.find_all("tr", class_=["DataGridItem", "DataGridAlternatingItem"]):
        link = row.find("a", href=re.compile(r"CourseDetail\.aspx\?id=\d+"))
        if link is None:
            raise SiteError("result row has no course link")
        courses.append(Course(
            id=re.search(r"id=(\d+)", link["href"]).group(1),
            number=_cell(row, "CourseNumber"), title=_cell(row, "CourseTitle"),
            district=_cell(row, "District"), begins=_cell(row, "CourseBegin"),
            places=_cell(row, "Places"), url=urljoin(base_url, link["href"])))
    return courses


def _next_button(page: BeautifulSoup) -> str | None:
    for tag in page.find_all("input", type="image", src=re.compile(r"arrow_right\.gif$")):
        if not tag.has_attr("disabled"):
            return tag["name"]
    return None


def _search(session, keyword: str, delay: float) -> list[Course]:
    time.sleep(delay)  # also separates one keyword from the next
    response = session.get(SEARCH_URL, timeout=60)
    response.raise_for_status()
    fields = _form_fields(BeautifulSoup(response.text, "html.parser"))
    fields[TERM_FIELD] = keyword
    fields[SEARCH_BUTTON] = "Suchen"
    time.sleep(delay)
    response = _post(session, response.url, fields)
    page = BeautifulSoup(response.text, "html.parser")

    text = page.get_text(" ")
    hits = _hits(text)
    if hits is None:
        if "keine Kurse gefunden" in text:
            return []
        raise SiteError("unexpected page: no hit count")
    if hits > MAX_RESULTS:
        raise TooBroad(f"{hits} results")

    found: dict[str, Course] = {}
    for _ in range(MAX_PAGES):
        found.update((c.id, c) for c in _courses(page, response.url))
        button = _next_button(page)
        if button is None:
            break
        fields = _form_fields(page)
        fields[f"{button}.x"] = fields[f"{button}.y"] = "1"
        time.sleep(delay)
        response = _post(session, response.url, fields)
        page = BeautifulSoup(response.text, "html.parser")
    if len(found) != hits:
        raise SiteError(f"got {len(found)} of {hits} courses")
    return list(found.values())


def search(keyword: str, session_factory=requests.Session, delay: float = DELAY) -> list[Course]:
    try:
        return _search(session_factory(), keyword, delay)
    except requests.RequestException as error:
        raise SiteError(str(error)) from error


def link_hits(keyword: str, session_factory=requests.Session, delay: float = DELAY) -> int | None:
    """How many courses link_url lists, or None if it shows no result list."""
    time.sleep(delay)
    try:
        response = session_factory().get(link_url(keyword), timeout=60)
        response.raise_for_status()
    except requests.RequestException:
        return None
    return _hits(BeautifulSoup(response.text, "html.parser").get_text(" "))
