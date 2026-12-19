# VHS courses bot: design

## Intent
Learn about new Berlin VHS courses matching chosen keywords without checking the site by hand.
A Telegram bot, run by the owner and shared with invited people, sends each person a message when new courses appear and lets them manage their own keywords and pause or resume their search.

## Goals
- A daily automatic check of https://www.vhsit.berlin.de/VHSKURSE/BusinessPages/CourseSearch.aspx
- Create, list, change and delete keywords from Telegram
- Start and pause the search from Telegram
- Invited people use the same bot from their own Telegram account, with no setup of their own

## Non-goals (proposed)
Booking courses, open sign-up, district or date filters, alerts when a full course gets a free place.

## Anti-goals (proposed)
- Silence that looks like "no new courses" when the check is actually broken
- The same course announced again and again
- Hundreds of old courses sent when a keyword is added

## Approaches
1. **Google Cloud function, timer, one state file in Cloud Storage (chosen).** Runs where wanted. Needs a billing account.
2. **GitHub Actions with the state in the repository.** Less setup, but not on Google, scheduled runs can start late, and it cannot answer chat messages promptly.

A send-only bot was also considered. A two-way bot was chosen for keyword management and pause/resume.

Access: an invite link was chosen over open sign-up (strangers could use up quota and add load on the VHS site) and over approving each request (owner has to act every time).

Data source: the live search page (proposed). The official feed (`/VHSKURSE/OpenData/Kurse.json`, about 75 MB) needs no result paging, but the copy checked on 2026-12-19 was last updated on 12-15.

Existing projects (benji2667/VHS-Scraper, chrisport/berlin-vhs-explorer) were looked at; the owner wants their own.

## What the site does (checked 2026-12-19)
- ASP.NET form. A plain HTTP GET, then a POST of the hidden fields plus
  `ctl00$Content$SimpleSearch1$SimpleSearchBox$txtSearchTerm` and `ctl00$Content$btnSearch`, returns `CourseList.aspx`. No browser needed.
- "Keramik" gave 262 hits on 27 pages. Each row links to `CourseDetail.aspx?id=N`.
- No publication date was seen in the result list, one detail page or the search form.
- A detail page declares `iso-8859-15`; decode using the declared charset.
- Paging works by posting the "next" image button: 262 unique courses over 27 pages (checked 2026-12-19).
- Form posts must be encoded as `iso-8859-15`. As UTF-8, "Töpfern" returns nothing; encoded correctly it returns 35.
- The link form `?direkt=1&stichw=` returns 23 fewer "Keramik" results than the form, so the form is used.
- No matches: the page says "keine Kurse gefunden".

## Commands
| Command | Effect |
|---|---|
| `/add <keyword>` | Save it, record current matches without announcing them, reply with the count and the courses (see below) |
| `/list` | Keywords, each with a tappable `/show_<n>`, and whether the search is running or paused |
| `/show <keyword>` | Courses matching now; records nothing. `/show_<n>` shows the n-th keyword of `/list` |
| `/edit <old> -> <new>` | Replace a keyword; the new one is recorded like `/add` |
| `/remove <keyword>` | Delete it |
| `/pause`, `/resume` | Stop or restart your own daily check, for all your keywords |
| `/start`, `/help` | Show commands; `/start` also resumes. `/start <code>` redeems an invite |
| `/check` | Check now, even when paused; reply even if nothing is new |
| `/stop` | Leave and delete your data |
| `/invite <label>` | Owner only: create a one-time link `t.me/<bot>?start=<code>` |
| `/users` | Owner only: list members with number, invite label, Telegram name, @username if they have one, and join date |
| `/kick <number>` | Owner only: remove a member and delete their data |

## Behaviour (proposed)
- Keywords, pause state and seen courses are per person. Nobody sees another person's keywords, the owner included, through the bot.
- The owner is told when someone joins, with the same details as `/users`. A member's number never changes or gets reused.
- Only the owner invites. A link works once and expires after 7 days.
- Up to 10 keywords per person.
- `/add`, `/edit` and `/show` list up to 5 courses. With more, they link to `?direkt=1&stichw=`. That page can list fewer courses than the form or none (seen 2026-12-19 with "Töpfern"), so the bot checks it first and says so, or links the search page.
- Each distinct keyword is searched once per daily run, however many follow it.
- If someone has blocked the bot, their search is paused.
- Daily at 08:00 Europe/Berlin.
- One message per check with new courses, grouped by keyword: title, district, start date and time, free places, link. Split at Telegram's 4096-character limit.
- Nothing new: no message.
- A course matching several keywords is announced once.
- Courses published during a pause are announced at the first check after resuming, if still listed.
- A failed check sends an error message to those affected and to the owner. A keyword that drops from some hits to none is reported too.

## How it is built (builder's calls unless noted)
- Python. Two Cloud Run functions: `webhook` (Telegram messages) and `daily` (called by Cloud Scheduler, authenticated only).
- State in Cloud Storage: one JSON file per person (name, paused flag, keywords with whether their first recording succeeded and last hit count, each keyword's seen course ids, announced course ids), plus one for invites and recent Telegram update ids.
- Both functions write these files, so writes use Cloud Storage generation preconditions and retry.
- A course is marked seen only after its message is sent.
- `/add` and `/check` can be slow. Allow a 900 s timeout and record the update id before working, so Telegram's retries are ignored.
- A keyword whose first recording failed is recorded silently at the next check.
- Only the owner's chat id (set at deploy) and invited members are answered, in private chats only. The webhook checks Telegram's secret token header. Bot token and secret live in Secret Manager.
- Fetch result pages one at a time, waiting 2 seconds before every request.
- Tests: parsing against saved pages, invites and access, separation between people, command handling and new-course detection with the site and Telegram faked.
- Deployed with Terraform (owner's choice). Bot token and webhook secret are passed as write-only values, so they are not stored in Terraform state.
- A keyword with more than 500 results is refused as too broad.
- A README with the setup steps (bot creation, Google project, deploy).

## Left to the builder
Code layout, libraries, message wording.
