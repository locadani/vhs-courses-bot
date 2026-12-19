"""Find new courses and send them."""
import logging

from .site import MAX_RESULTS, SiteError, TooBroad
from .telegram import Blocked


def cached(search):
    """Search each distinct keyword once, remembering failures too."""
    results = {}

    def run(keyword):
        key = keyword.casefold()
        if key not in results:
            try:
                results[key] = search(keyword)
            except SiteError as error:
                results[key] = error
        if isinstance(results[key], SiteError):
            raise results[key]
        return results[key]

    return run


def course_block(course) -> str:
    return (f"{course.title}\n{course.district} · starts {course.begins}\n"
            f"free places: {course.places}\n{course.url}")


def check_user(user_id, store, telegram, search, reply_when_empty=False) -> list[str]:
    """Check one person's keywords. Returns the keywords that could not be checked."""
    user = store.get_user(user_id)
    if user is None:
        return []
    blocks, warnings, failed, found = [], [], [], {}
    claimed = set(user.announced)
    new_ids = []
    for keyword in user.keywords:
        try:
            courses = search(keyword.text)
        except TooBroad:  # retrying cannot help; only the person can, by narrowing it
            warnings.append(f'"{keyword.text}" now matches more than {MAX_RESULTS} courses, so I cannot '
                            f'check it. Narrow it with /edit {keyword.text} -> a more specific keyword.')
            continue
        except SiteError:
            logging.exception("search failed")
            failed.append(keyword.text)
            warnings.append(f'Could not check "{keyword.text}". I will try again at the next check.')
            continue
        found[keyword.text] = [c.id for c in courses]
        if not keyword.baselined:
            continue
        if keyword.last_hits and not courses:
            warnings.append(f'"{keyword.text}" used to match courses and now matches none. '
                            "The site may have changed.")
        new = [c for c in courses if c.id not in keyword.seen and c.id not in claimed]
        if new:
            claimed.update(c.id for c in new)
            new_ids += [c.id for c in new]
            noun = "course" if len(new) == 1 else "courses"
            blocks.append(f'{len(new)} new {noun} for "{keyword.text}"')
            blocks += [course_block(c) for c in new]

    if store.get_user(user_id) is None:  # left or was removed while we searched
        return []
    message = "\n\n".join(blocks + warnings)
    if not message and reply_when_empty:
        message = "No new courses." if user.keywords else "You have no keywords yet. Add one with /add."
    if message:
        telegram.send(user_id, message)  # record only what was actually sent

    def record(fresh):
        fresh.announced += [i for i in new_ids if i not in fresh.announced]
        for keyword in fresh.keywords:
            if keyword.text in found:
                ids = found[keyword.text]
                keyword.seen += [i for i in ids if i not in keyword.seen]
                keyword.last_hits = len(ids)
                keyword.baselined = True

    store.update_user(user_id, record)
    return failed


def daily_run(store, telegram, search, owner_id) -> None:
    search = cached(search)
    troubled = 0
    for user in store.list_users():
        if user.paused:
            continue
        try:
            if check_user(user.chat_id, store, telegram, search):
                troubled += 1
        except Blocked:
            store.update_user(user.chat_id, lambda u: setattr(u, "paused", True))
        except Exception:
            logging.exception("check failed")
            troubled += 1
    if troubled:
        # No names or keywords: they are private, also towards the owner.
        who = "1 person" if troubled == 1 else f"{troubled} people"
        telegram.send(owner_id, f"The check had errors for {who}. See the Cloud logs.")
