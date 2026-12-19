"""Chat commands and invites."""
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from .check import cached, check_user, course_block
from .site import SEARCH_URL, SiteError, TooBroad, is_searchable, link_url
from .store import Keyword, User

MAX_KEYWORDS = 10
MAX_LENGTH = 50
MAX_SHOWN = 5
INVITE_DAYS = 7
INVALID_INVITE = "This invite link is not valid."

HELP = """Commands:
/add <keyword> - follow a keyword
/list - your keywords, tap one to see its courses
/show <keyword> - the courses matching now
/edit <old> -> <new> - change a keyword
/remove <keyword> - delete a keyword
/check - check now
/pause and /resume - stop or restart the daily check
/stop - leave and delete your data
A course matches a keyword only if it contains all of its words."""

OWNER_HELP = """
/invite <name> - create an invite link
/users - who uses the bot
/kick <number> - remove someone"""


@dataclass(frozen=True)
class Sender:
    chat_id: int
    first_name: str
    last_name: str | None
    username: str | None


@dataclass
class Context:
    sender: Sender
    user: User
    store: object
    telegram: object
    search: object
    link_hits: object
    owner_id: int
    bot_username: str
    now: datetime

    def reply(self, text):
        self.telegram.send(self.sender.chat_id, text)

    def update(self, fn):
        return self.store.update_user(self.sender.chat_id, fn)

    @property
    def is_owner(self):
        return self.sender.chat_id == self.owner_id


def _take_number(meta):
    meta.next_number += 1
    return meta.next_number - 1


def _new_user(sender, number, label, now):
    name = " ".join(filter(None, [sender.first_name, sender.last_name]))
    return User(sender.chat_id, number, label, name, sender.username, now.date().isoformat())


def _describe(user):
    username = f"@{user.username}" if user.username else "no @name"
    return f"{user.number}. {user.label} · {user.name} · {username} · joined {user.joined}"


def _normalize(text):
    return " ".join(text.split())


def _find(user, text):
    wanted = _normalize(text).casefold()
    return next((k for k in user.keywords if k.text.casefold() == wanted), None)


def _unusable(text, command):
    """Why this text cannot be searched for, or None."""
    if not text:
        return f"Write the keyword after the command, for example: /{command} Keramik"
    if len(text) > MAX_LENGTH:
        return f"A keyword can have at most {MAX_LENGTH} characters."
    if not is_searchable(text):
        return "That keyword has characters the VHS site cannot search for."
    return None


def _problem(user, text, replacing=None):
    """Why this keyword cannot be saved, or None."""
    problem = _unusable(text, "add")
    if problem:
        return problem
    existing = _find(user, text)
    if existing and existing is not replacing:
        return f'You already follow "{existing.text}".'
    return None


def _listing(ctx, text, courses):
    """The courses themselves, or a link to them when there are many."""
    if len(courses) <= MAX_SHOWN:
        return "\n\n".join(course_block(c) for c in courses)
    intro = f"That is more than {MAX_SHOWN}, so here is the link instead."
    listed = ctx.link_hits(text)
    if not listed:
        return (f"{intro} The VHS site has no working direct link for this keyword, "
                f'so search for "{text}" here:\n{SEARCH_URL}')
    if listed < len(courses):
        intro += f" The VHS page behind it lists only {listed} of the {len(courses)}."
    return f"{intro}\n{link_url(text)}"


def _record(ctx, text, restore):
    """Note the current matches of a just-saved keyword, so only later ones are announced."""
    try:
        courses = ctx.search(text)
    except TooBroad:
        ctx.update(restore)
        ctx.reply(f'"{text}" is too broad: it matches too many courses. Try a more specific keyword.')
        return
    except SiteError:
        logging.exception("search failed")
        ctx.reply(f'Saved "{text}", but the VHS site cannot be searched right now. '
                  "I will record the current courses at the next check.")
        return

    def baseline(user):
        keyword = _find(user, text)
        if keyword:
            keyword.seen = [c.id for c in courses]
            keyword.last_hits = len(courses)
            keyword.baselined = True

    ctx.update(baseline)
    noun = "course matches" if len(courses) == 1 else "courses match"
    saved = f'Saved "{text}". {len(courses)} {noun} now. I will tell you about new ones.'
    ctx.reply(f"{saved}\n\n{_listing(ctx, text, courses)}" if courses else saved)


def _show(ctx, argument):
    text = _normalize(argument)
    problem = _unusable(text, "show")
    if problem:
        return ctx.reply(problem)
    try:
        courses = ctx.search(text)
    except TooBroad:
        return ctx.reply(f'"{text}" is too broad: it matches too many courses. Try a more specific keyword.')
    except SiteError:
        logging.exception("search failed")
        return ctx.reply("The VHS site cannot be searched right now. Please try again later.")
    if not courses:
        return ctx.reply(f'No courses match "{text}" now.')
    noun = "course matches" if len(courses) == 1 else "courses match"
    ctx.reply(f'{len(courses)} {noun} "{text}".\n\n{_listing(ctx, text, courses)}')


def _show_number(ctx, number):
    """/show_2 is what a tap in /list sends: Telegram makes only a bare command tappable."""
    keywords = {str(i): k.text for i, k in enumerate(ctx.user.keywords, 1)}
    if number not in keywords:
        return ctx.reply("There is no keyword with that number. See /list.")
    _show(ctx, keywords[number])


def _add(ctx, argument):
    text = _normalize(argument)
    problem = _problem(ctx.user, text)
    if problem is None and len(ctx.user.keywords) >= MAX_KEYWORDS:
        problem = f"You can follow at most {MAX_KEYWORDS} keywords. /remove one first."
    if problem:
        return ctx.reply(problem)
    ctx.update(lambda u: u.keywords.append(Keyword(text)))

    def restore(user):
        user.keywords = [k for k in user.keywords if k.text != text]

    _record(ctx, text, restore)


def _edit(ctx, argument):
    old_text, arrow, new_text = argument.partition("->")
    if not arrow:
        return ctx.reply("Use: /edit old keyword -> new keyword")
    old, text = _find(ctx.user, old_text), _normalize(new_text)
    if old is None:
        return ctx.reply(f'You have no keyword "{_normalize(old_text)}".')
    problem = _problem(ctx.user, text, replacing=old)
    if problem:
        return ctx.reply(problem)

    def swap(source, target):
        def apply(user):
            user.keywords = [target if k.text == source else k for k in user.keywords]
        return apply

    ctx.update(swap(old.text, Keyword(text)))
    _record(ctx, text, swap(text, old))


def _remove(ctx, argument):
    keyword = _find(ctx.user, argument)
    if keyword is None:
        return ctx.reply(f'You have no keyword "{_normalize(argument)}". See /list.')
    ctx.update(lambda u: setattr(u, "keywords", [k for k in u.keywords if k.text != keyword.text]))
    ctx.reply(f'Removed "{keyword.text}".')


def _list(ctx, argument):
    state = "paused" if ctx.user.paused else "running"
    words = "\n".join(f"- /show_{i} {k.text}" for i, k in enumerate(ctx.user.keywords, 1)) or "No keywords yet. Add one with /add."
    ctx.reply(f"{words}\n\nThe daily check is {state}.")


def _pause(ctx, argument):
    ctx.update(lambda u: setattr(u, "paused", True))
    ctx.reply("The daily check is paused. /resume restarts it.")


def _resume(ctx, argument):
    ctx.update(lambda u: setattr(u, "paused", False))
    ctx.reply("The daily check is running. It happens at 08:00 Berlin time.")


def _start(ctx, argument):
    ctx.update(lambda u: setattr(u, "paused", False))
    _help(ctx, argument)


def _help(ctx, argument):
    ctx.reply(HELP + (OWNER_HELP if ctx.is_owner else ""))


def _check(ctx, argument):
    check_user(ctx.sender.chat_id, ctx.store, ctx.telegram, cached(ctx.search), reply_when_empty=True)


def _stop(ctx, argument):
    ctx.store.delete_user(ctx.sender.chat_id)
    ctx.reply("Your data is deleted. You will not get any more messages.")


def _invite(ctx, argument):
    label = _normalize(argument)[:MAX_LENGTH]
    if not label:
        return ctx.reply("Give the invite a name, for example: /invite Anna")
    code = secrets.token_urlsafe(16)

    def add(meta):
        meta.invites = {c: i for c, i in meta.invites.items()
                        if datetime.fromisoformat(i["expires"]) > ctx.now}
        meta.invites[code] = {"label": label, "expires": (ctx.now + timedelta(days=INVITE_DAYS)).isoformat()}

    ctx.store.update_meta(add)
    ctx.reply(f"Invite for {label}. It works once, for {INVITE_DAYS} days:\n"
              f"https://t.me/{ctx.bot_username}?start={code}")


def _users(ctx, argument):
    ctx.reply("\n".join(_describe(u) for u in ctx.store.list_users()))


def _kick(ctx, argument):
    number = argument.strip()
    user = next((u for u in ctx.store.list_users() if str(u.number) == number), None)
    if user is None:
        return ctx.reply("Use /kick with a number from /users.")
    if user.chat_id == ctx.owner_id:
        return ctx.reply("You cannot kick yourself.")
    ctx.store.delete_user(user.chat_id)
    ctx.reply(f"Removed {user.label} ({user.name}).")


COMMANDS = {"add": _add, "edit": _edit, "remove": _remove, "list": _list, "pause": _pause,
            "resume": _resume, "start": _start, "help": _help, "check": _check, "stop": _stop,
            "show": _show}
OWNER_COMMANDS = {"invite": _invite, "users": _users, "kick": _kick}


def _join(ctx, code):
    """Redeem an invite. Strangers get no other reaction than this."""
    def redeem(meta):
        invite = meta.invites.pop(code, None)
        if invite is None or datetime.fromisoformat(invite["expires"]) <= ctx.now:
            return None
        return invite["label"], _take_number(meta)

    redeemed = ctx.store.update_meta(redeem)
    if redeemed is None:
        return ctx.reply(INVALID_INVITE)
    label, number = redeemed
    user = _new_user(ctx.sender, number, label, ctx.now)
    ctx.store.create_user(user)
    ctx.reply("Welcome! I tell you about new Berlin VHS courses.\n\n" + HELP)
    ctx.telegram.send(ctx.owner_id, "Someone joined:\n" + _describe(user))


def handle(sender, text, *, store, telegram, search, link_hits, owner_id, bot_username, now) -> None:
    head, argument = (text.split(maxsplit=1) + ["", ""])[:2]
    name, _, addressed = head.partition("@")
    command = name[1:].lower() if name.startswith("/") else None
    if addressed and addressed.lower() != bot_username.lower():
        return

    ctx = Context(sender, store.get_user(sender.chat_id), store, telegram, search, link_hits,
                  owner_id, bot_username, now)
    if ctx.user is None:
        if ctx.is_owner:
            ctx.user = _new_user(sender, store.update_meta(_take_number), "owner", now)
            store.create_user(ctx.user)
        elif command == "start" and argument:
            return _join(ctx, argument.strip())
        else:
            return

    if command in OWNER_COMMANDS:
        if not ctx.is_owner:
            return ctx.reply("Only the owner can do that.")
        return OWNER_COMMANDS[command](ctx, argument)
    if command in COMMANDS:
        return COMMANDS[command](ctx, argument)
    if command and command.startswith("show_"):
        return _show_number(ctx, command.removeprefix("show_"))
    ctx.reply("I don't know that. See /help.")
