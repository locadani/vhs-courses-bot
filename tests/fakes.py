"""Test doubles that mimic the VHS site's real markup."""

NEXT = "ctl00$Content$ILDataGrid1$ctl01$ctl04"

ROW = dict(id="810039", number="CW208-003F", title="Keramik f\u00fcr Anf\u00e4nger/innen",
           district="Charlottenburg-Wilmersdorf", begins="04.01.2027\n14:00 Uhr", places="belegt")

FORM_PAGE = """<html><form method="post" action="./CourseSearch.aspx">
<input type="hidden" name="__VIEWSTATE" value="abc=" />
<input type="text" name="ctl00$Content$SimpleSearch1$SimpleSearchBox$txtSearchTerm" />
<input type="checkbox" name="district0" checked="checked" value="0" />
<input type="checkbox" name="district1" value="42" />
<input type="submit" name="ctl00$Content$btnSearch" value="Suchen" />
</form></html>"""

EMPTY_PAGE = "<html><span>Zu Ihrer Suche wurden keine Kurse gefunden.</span></html>"


def row(number_id):
    return dict(ROW, id=str(number_id))


def results_page(rows, hits, has_next):
    disabled, gif = ("", "arrow_right.gif") if has_next else ('disabled="disabled" ', "arrow_right_dis.gif")
    body = "".join(
        f'<tr class="{"DataGridItem" if i % 2 == 0 else "DataGridAlternatingItem"}">'
        f'<td class="DataGridItemDistrict">{r["district"]}</td>'
        f'<td class="DataGridItemCourseNumber">{r["number"]}</td>'
        f'<td class="DataGridItemCourseTitle"><a href="CourseDetail.aspx?id={r["id"]}">{r["title"]}</a></td>'
        f'<td class="DataGridItemCourseBegin">{r["begins"]}</td>'
        f'<td class="DataGridItemPlaces">{r["places"]}</td></tr>'
        for i, r in enumerate(rows))
    return (f'<html><input type="hidden" name="__VIEWSTATE" value="page" />'
            f'<span>Anzahl Treffer:  </span><span>{hits}</span>'
            f'<input type="image" name="{NEXT}" {disabled}class="DataGridPager" src="../Design/Pictures/grid/{gif}" />'
            f'<table>{body}</table></html>')


class FakeResponse:
    def __init__(self, text):
        self.text = text
        self.url = "https://www.vhsit.berlin.de/VHSKURSE/BusinessPages/CourseSearch.aspx"

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, pages):
        self.pages = list(pages)
        self.posts = []

    def get(self, url, **kwargs):
        return FakeResponse(FORM_PAGE)

    def post(self, url, data=None, **kwargs):
        self.posts.append(data)
        return FakeResponse(self.pages.pop(0))


class FakeTelegram:
    def __init__(self, failures=None):
        self.sent: list[tuple[int, str]] = []
        self.failures = failures or {}

    def send(self, chat_id, text):
        if chat_id in self.failures:
            raise self.failures[chat_id]
        self.sent.append((chat_id, text))

    def to(self, chat_id):
        return "\n\n".join(text for cid, text in self.sent if cid == chat_id)


def course(number_id):
    from vhsbot.site import Course
    return Course(str(number_id), f"N{number_id}", f"Title {number_id}", "Mitte", "04.01.2027 14:00 Uhr",
                  "belegt", f"https://example.test/{number_id}")


class FakeSearch:
    """keyword (lower case) -> list of ids, or an exception to raise."""

    def __init__(self, results):
        self.results = results
        self.calls = []

    def __call__(self, keyword):
        self.calls.append(keyword)
        value = self.results.get(keyword.lower(), [])
        if isinstance(value, Exception):
            raise value
        return [course(i) for i in value]
