# VHS Courses Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Telegram bot on Google Cloud that tells invited people about new Berlin VHS courses matching their keywords.

**Architecture:** Two Cloud Run functions share one Python package: `webhook` answers Telegram, `daily` is called by Cloud Scheduler. State is JSON objects in Cloud Storage, written with generation preconditions. Terraform creates everything.

**Tech Stack:** Python 3.12, functions-framework, requests, beautifulsoup4, google-cloud-storage, pytest; Terraform >= 1.11, google provider >= 6.23.

**Spec:** `docs/superpowers/specs/2026-12-19-vhs-courses-bot-design.md`

## Global Constraints

- Project root: `/Users/danielelocatelli/Documents/Projects/vhs-courses-bot`. All paths below are relative to it.
- Search URL: `https://www.vhsit.berlin.de/VHSKURSE/BusinessPages/CourseSearch.aspx`; form posts encoded `iso-8859-15`; 2 s pause before every request.
- Daily run at 08:00 `Europe/Berlin`. Region `europe-west3`.
- Limits: 10 keywords per person, 50 characters per keyword, 500 results per keyword, invite valid 7 days and single use, Telegram messages at most 4096 characters.
- Messages are plain text (no `parse_mode`): course titles contain `*` and `_`.
- Commands: `/add /list /edit /remove /pause /resume /start /help /check /stop`, owner only `/invite /users /kick`.
- Tests never touch the network or Google, except those marked `live` (excluded by default).
- Secrets never enter git or Terraform state.

## Prerequisites (owner, on the Mac)

`brew install python@3.12 terraform && brew install --cask google-cloud-sdk`. Python 3.12 is needed from Task 1; the others from Task 6.

## Review Focus

1. Keyword with umlauts (`Töpfern`) finds its courses; a character outside iso-8859-15 (emoji) is refused at `/add`. (Tasks 1, 4)
2. Paging stops early or the page layout changes: an error, never a shorter result treated as complete. (Task 1)
3. Very broad keyword (`a`): refused after the first page, not walked until timeout. (Tasks 1, 4)
4. Adding a keyword must not swallow a new course that an older keyword was about to announce. (Task 3)
5. `/stop` or `/kick` while a check is running: the person's data is not written back. (Task 2)

## File Structure

| File | Responsibility |
|---|---|
| `src/main.py` | HTTP entry points `webhook`, `daily`; wiring from environment |
| `src/vhsbot/site.py` | Search the VHS site, parse results |
| `src/vhsbot/store.py` | Data types and storage |
| `src/vhsbot/check.py` | Find new courses, daily run |
| `src/vhsbot/commands.py` | Chat commands, invites |
| `src/vhsbot/telegram.py` | Send messages |
| `src/requirements.txt` | Runtime dependencies (the four above) |
| `terraform/` | All Google resources |
| `scripts/set_webhook.py` | Point Telegram at the deployed function |

---

### Task 1: Search the VHS site

**Files:**
- Create: `src/vhsbot/__init__.py`, `src/vhsbot/site.py`, `src/requirements.txt`, `requirements-dev.txt`, `pyproject.toml`, `.gitignore`
- Test: `tests/test_site.py`, `tests/fakes.py`

**Interfaces:**
- Produces: `Course(id: str, number: str, title: str, district: str, begins: str, places: str, url: str)` (frozen dataclass); `search(keyword: str, session_factory=requests.Session, delay: float = 0.3) -> list[Course]`; `SiteError(Exception)`; `TooBroad(SiteError)`; `is_searchable(keyword: str) -> bool`.

- [ ] **Step 1: Set up.** `git init`; `pyproject.toml` sets pytest `pythonpath = ["src"]`, marker `live`, `addopts = "-m 'not live'"`. `.gitignore`: `.venv/ __pycache__/ .terraform/ *.tfstate* *.tfvars *.zip`. Create `.venv` with `python3.12`, install both requirements files.

- [ ] **Step 2: Write failing tests.** `tests/fakes.py` provides `results_page(rows, hits, has_next)` building HTML with the site's real markup: rows are `<tr class="DataGridItem">` / `DataGridAlternatingItem` with cells `DataGridItemDistrict`, `DataGridItemCourseNumber`, `DataGridItemCourseTitle` (holding `<a href="CourseDetail.aspx?id=N">`), `DataGridItemCourseBegin`, `DataGridItemPlaces`; the hit line is `Anzahl Treffer:  N`; the next button is `<input type="image" name="ctl00$Content$ILDataGrid1$ctl01$ctl04" class="DataGridPager" src="../Design/Pictures/grid/arrow_right.gif">`, carrying `disabled` and `arrow_right_dis.gif` on the last page. Also `FakeSession(pages)` recording posted bodies.

```python
def test_parses_row():
    c = run_search([results_page([ROW], hits=1, has_next=False)])[0]
    assert (c.id, c.number, c.title, c.district) == ("810039", "CW208-003F", "Keramik für Anfänger/innen", "Charlottenburg-Wilmersdorf")
    assert (c.begins, c.places) == ("04.01.2027 14:00 Uhr", "belegt")
    assert c.url == "https://www.vhsit.berlin.de/VHSKURSE/BusinessPages/CourseDetail.aspx?id=810039"

def test_walks_all_pages():            # 2 pages: all rows returned, in order
def test_umlaut_posted_as_latin():     # assert b"T%F6pfern" in session.posts[0]
def test_no_matches_is_empty():        # page containing "keine Kurse gefunden" -> []
def test_unknown_page_raises():        # "<html></html>" -> SiteError
def test_missing_rows_raises():        # hits=20, one row, no next button -> SiteError
def test_too_broad_stops_at_page_one():# hits=501 -> TooBroad, exactly 1 post
def test_is_searchable():              # "Töpfern" True, "pottery 🏺" False
@pytest.mark.live
def test_live_umlaut():                # assert len(search("Töpfern")) > 0
```

- [ ] **Step 3:** Run `pytest tests/test_site.py -v`. Expected: FAIL (no module `vhsbot.site`).
- [ ] **Step 4: Implement `site.py`.** GET the form; collect hidden and text inputs and checked checkboxes; add `ctl00$Content$SimpleSearch1$SimpleSearchBox$txtSearchTerm` and `ctl00$Content$btnSearch=Suchen`; POST to the response URL with `urlencode(..., encoding="iso-8859-15")` and a form content type. For the next page, post the fields again plus `<button name>.x=1` and `.y=1`. Decode with the response charset. Raise `SiteError` if the unique ids collected differ from the hit count, on HTTP or network errors, or past 50 pages.
- [ ] **Step 5:** Run `pytest -v` (PASS), then `pytest -m live -v` (PASS).
- [ ] **Step 6:** Commit `feat: search the VHS course site` (include the spec and this plan).

### Task 2: Storage

**Files:** Create `src/vhsbot/store.py`; Test `tests/test_store.py`

**Interfaces:**
- Produces:
  - `Keyword(text: str, baselined: bool = False, last_hits: int = 0, seen: list[str] = [])`
  - `User(chat_id: int, number: int, label: str, name: str, username: str | None, joined: str, paused: bool = False, keywords: list[Keyword] = [], announced: list[str] = [])`
  - `Meta(next_number: int = 1, invites: dict[str, dict] = {}, recent_updates: list[int] = [])`; an invite is `{"label": str, "expires": iso_str}`
  - `Store(blobs)`: `get_user(chat_id) -> User | None`, `list_users() -> list[User]` (by number), `create_user(user) -> None`, `update_user(chat_id, fn: Callable[[User], None]) -> User | None`, `delete_user(chat_id) -> None`, `get_meta() -> Meta`, `update_meta(fn: Callable[[Meta], T]) -> T`
  - `MemoryBlobs()` and `GcsBlobs(bucket_name)`, both with `read(name) -> tuple[dict, int] | None`, `write(name, data: dict, generation: int) -> None` (0 means "must not exist"; raises `Conflict`), `delete(name)`, `list(prefix) -> list[str]`

- [ ] **Step 1: Write failing tests** against `MemoryBlobs`.

```python
def test_user_roundtrip():             # create then get returns an equal User
def test_update_retries_on_conflict(): # blobs that raise Conflict once: both changes survive, fn applied to fresh data
def test_update_deleted_user():        # after delete_user, update_user returns None and get_user stays None
def test_delete_during_update():       # delete between read and write: returns None, nothing recreated
def test_meta_default_and_update():    # get_meta().next_number == 1; update_meta returns fn's value
```

- [ ] **Step 2:** Run `pytest tests/test_store.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Objects `users/<chat_id>.json` and `meta.json`; `update_*` retries up to 5 times. `GcsBlobs` uses `if_generation_match`.
- [ ] **Step 4:** Run `pytest -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: per-person storage`.

### Task 3: Finding and sending new courses

**Files:** Create `src/vhsbot/check.py`, `src/vhsbot/telegram.py`; Test `tests/test_check.py`, `tests/test_telegram.py`; extend `tests/fakes.py` with `FakeTelegram` (`sent: list[tuple[int, str]]`)

**Interfaces:**
- Consumes: `Course`, `SiteError`, `Store`, `User`.
- Produces: `Telegram(token, session=None).send(chat_id: int, text: str) -> None`; `Blocked(Exception)` on HTTP 403; `split_message(text: str, limit: int = 4096) -> list[str]`; `check_user(user_id: int, store, telegram, search, reply_when_empty: bool = False) -> list[str]` (keywords that failed); `daily_run(store, telegram, search, owner_id: int) -> None`; `cached(search) -> search` (one call per keyword, errors cached too).

Rules for `check_user`: for a keyword that is not `baselined`, record its ids in `seen`, announce nothing. Otherwise new = results − that keyword's `seen` − `announced`, each id listed under one keyword only. Send first; only then add ids to `seen` and `announced`, via `update_user`, skipping keywords removed meanwhile.

Message format, one block per course under `N new courses for "Keramik"`:

```
<title>
<district> · starts <begins>
free places: <places>
<url>
```

- [ ] **Step 1: Write failing tests.**

```python
def test_announces_only_new():              # seen=["1"], results 1,2 -> message has 2 only; second run sends nothing
def test_unbaselined_is_silent():
def test_course_under_two_keywords_once():
def test_new_keyword_does_not_swallow():    # "keramik" seen=["1"]; add "ton" baselined seen=["1","2"]; keramik results 1,2 -> 2 announced
def test_failed_send_not_marked():          # send raises -> announced and seen unchanged
def test_failed_search_reports():           # message to the user and to owner; other keywords still sent
def test_hits_drop_to_zero_reports():       # last_hits=5, results [] -> one warning, none on the next run
def test_paused_skipped_in_daily():
def test_one_search_per_distinct_keyword(): # two users, same keyword, search called once (case-insensitive)
def test_blocked_pauses_user():
def test_one_user_failing_does_not_stop_others():
def test_reply_when_empty():                # "No new courses."
def test_split_on_block_boundaries():       # every part <= 4096, parts joined by "\n\n" equal the input
def test_send_403_raises_blocked():
```

- [ ] **Step 2:** Run `pytest tests/test_check.py tests/test_telegram.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** both modules.
- [ ] **Step 4:** Run `pytest -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: detect and send new courses`.

### Task 4: Chat commands and invites

**Files:** Create `src/vhsbot/commands.py`; Test `tests/test_commands.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces: `Sender(chat_id: int, first_name: str, last_name: str | None, username: str | None)`; `handle(sender, text: str, *, store, telegram, search, owner_id: int, bot_username: str, now: datetime) -> None`.

Rules: the owner's record is created on their first message. Non-members get no reply to anything except `/start <valid code>`; an invalid or expired code gets "This invite link is not valid." Keywords are trimmed, inner spaces collapsed, compared case-insensitively. `/edit old -> new`. Commands may end in `@<bot_username>`. `/add` saves the keyword, then searches; `TooBroad` removes it again; another `SiteError` keeps it unbaselined and says it will be recorded at the next check. `/help` says all words of a keyword must match. Invite codes are `secrets.token_urlsafe(16)`; numbers come from `Meta.next_number`.

- [ ] **Step 1: Write failing tests.**

```python
def test_stranger_ignored():                  # "/list", "/start", "hi" -> nothing sent
def test_invite_join():                       # link "https://t.me/<bot>?start=<code>"; join creates user with label, owner told
def test_invite_single_use_and_expiry():      # reuse refused; now + 8 days refused
def test_invite_owner_only():                 # member: /invite /users /kick refused
def test_member_start_keeps_code():
def test_add_records_and_counts():            # seen filled, baselined True, reply contains the count, no courses listed
def test_add_rejects():                       # empty, 51 chars, duplicate "KERAMIK", 11th, emoji
def test_add_too_broad_removed():
def test_add_site_down_kept_unbaselined():
def test_list_edit_remove():
def test_pause_resume_start():
def test_check_works_while_paused():
def test_users_listing():                     # number, label, Telegram name, @username or "no @name", joined date
def test_kick_and_numbers_not_reused():       # kick 2, next join is 3; kicking the owner refused; bad number explained
def test_stop_deletes():
def test_keywords_private_between_users():    # A's /list never shows B's keyword
```

- [ ] **Step 2:** Run `pytest tests/test_commands.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `commands.py` (a dict from command name to handler).
- [ ] **Step 4:** Run `pytest -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: chat commands and invites`.

### Task 5: Entry points

**Files:** Create `src/main.py`; Test `tests/test_main.py`

**Interfaces:**
- Consumes: `handle`, `daily_run`, `Store`, `GcsBlobs`, `Telegram`, `search`.
- Produces: functions-framework targets `webhook(request)` and `daily(request)`. Environment: `BUCKET`, `OWNER_CHAT_ID`, `BOT_USERNAME`, `TELEGRAM_BOT_TOKEN`, `WEBHOOK_SECRET`.

- [ ] **Step 1: Write failing tests** (dependencies replaced through a `deps()` function).

```python
def test_bad_secret_is_403():            # header X-Telegram-Bot-Api-Secret-Token missing or wrong
def test_repeated_update_id_ignored():   # handled once; last 100 ids kept
def test_group_and_non_text_ignored():   # 200, handle not called
def test_handler_error_still_200():      # sender is a member -> gets "Something went wrong."; strangers get nothing
def test_daily_runs():                   # 200, daily_run called with owner id
def test_daily_crash_tells_owner():      # owner messaged, 500
```

- [ ] **Step 2:** Run `pytest tests/test_main.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Record the update id before handling. Compare secrets with `hmac.compare_digest`.
- [ ] **Step 4:** Run `pytest -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: HTTP entry points`.

### Task 6: Terraform and setup guide

**Files:** Create `terraform/{versions,variables,main,outputs}.tf`, `terraform/terraform.tfvars.example`, `scripts/set_webhook.py`, `README.md`

**Interfaces:**
- Consumes: entry points and environment names from Task 5.
- Produces: outputs `webhook_url`, `daily_url`.

- [ ] **Step 1: Write the Terraform.** Variables: `project_id`, `region` (default `europe-west3`), `owner_chat_id`, `bot_username`, `secret_version` (default 1), and `bot_token`, `webhook_secret` (both `sensitive` and `ephemeral`). Resources:
  - APIs: cloudfunctions, run, cloudbuild, artifactregistry, cloudscheduler, secretmanager, storage, iam, logging
  - state bucket (uniform access, public access prevented) and source bucket; `archive_file` of `src/` excluding `__pycache__`, object name containing its md5
  - two secrets, versions set with `secret_data_wo` and `secret_data_wo_version`; functions reference that version number
  - service accounts: build (`roles/cloudbuild.builds.builder`), runtime (`storage.objectAdmin` on the state bucket, `secretmanager.secretAccessor` on the two secrets), scheduler (`run.invoker` on `daily` only)
  - `google_cloudfunctions2_function` x2, `python312`: `webhook` (300 s, 512Mi, max 3 instances, `allUsers` as `run.invoker`), `daily` (1800 s, 512Mi, max 1 instance)
  - scheduler job `0 8 * * *`, `Europe/Berlin`, OIDC token, `attempt_deadline = "1800s"`, no retries
- [ ] **Step 2:** Run `terraform -chdir=terraform init && terraform -chdir=terraform fmt -check && terraform -chdir=terraform validate`. Expected: "Success! The configuration is valid." Commit `.terraform.lock.hcl` too.
- [ ] **Step 3: Write `set_webhook.py`.** Reads `TELEGRAM_BOT_TOKEN`, `WEBHOOK_SECRET`, takes the URL as argument, calls `setWebhook` with `secret_token`, `allowed_updates=["message"]`; prints Telegram's reply, exits non-zero unless `ok`. Never prints the token.
- [ ] **Step 4: Write `README.md`:** create the bot with @BotFather; get your chat id (message the bot, then call `getUpdates`, before the webhook is set); create the Google project with billing; `gcloud auth application-default login`; export `TF_VAR_bot_token` and `TF_VAR_webhook_secret` (`openssl rand -hex 32`); `terraform apply`; run `set_webhook.py`; test with `/add`, `/check`, `gcloud scheduler jobs run`; rotating a secret (raise `secret_version`); `terraform destroy`.
- [ ] **Step 5:** Run `pytest -v` (PASS). Commit `feat: terraform deployment and setup guide`.

`terraform apply` and `set_webhook.py` are the owner's to run: they create billable resources and need their credentials.
