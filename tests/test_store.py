from vhsbot.store import Conflict, Keyword, MemoryBlobs, Store, User


def user(**changes):
    data = dict(chat_id=5, number=1, label="Anna", name="Anna S", username=None, joined="2026-12-19",
                keywords=[Keyword("Keramik", True, 2, ["1", "2"])])
    return User(**{**data, **changes})


class Racing(MemoryBlobs):
    """Runs `race` once, just before the next write, as a second writer would."""
    race = None

    def write(self, name, data, generation):
        race, self.race = self.race, None
        if race:
            race()
        super().write(name, data, generation)


def test_user_roundtrip():
    store = Store(MemoryBlobs())
    store.create_user(user())
    assert store.get_user(5) == user()
    assert store.get_user(6) is None


def test_list_users_by_number():
    store = Store(MemoryBlobs())
    store.create_user(user(chat_id=1, number=2))
    store.create_user(user(chat_id=2, number=1))
    assert [u.number for u in store.list_users()] == [1, 2]


def test_update_retries_on_conflict():
    blobs = Racing()
    store = Store(blobs)
    store.create_user(user())
    blobs.race = lambda: store.update_user(5, lambda u: u.announced.append("other"))
    store.update_user(5, lambda u: u.announced.append("mine"))
    assert store.get_user(5).announced == ["other", "mine"]


def test_update_deleted_user():
    store = Store(MemoryBlobs())
    store.create_user(user())
    store.delete_user(5)
    assert store.update_user(5, lambda u: None) is None
    assert store.get_user(5) is None


def test_delete_during_update():
    blobs = Racing()
    store = Store(blobs)
    store.create_user(user())
    blobs.race = lambda: store.delete_user(5)
    assert store.update_user(5, lambda u: u.announced.append("x")) is None
    assert store.get_user(5) is None


def test_meta_default_and_update():
    store = Store(MemoryBlobs())
    assert store.get_meta().next_number == 1

    def take(meta):
        meta.next_number += 1
        return meta.next_number - 1

    assert store.update_meta(take) == 1
    assert store.get_meta().next_number == 2


def test_write_needs_matching_generation():
    blobs = MemoryBlobs()
    blobs.write("a", {}, 0)
    try:
        blobs.write("a", {}, 0)
    except Conflict:
        return
    raise AssertionError("expected Conflict")
