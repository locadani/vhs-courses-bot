"""Data types and storage: one JSON object per person, plus one for shared data."""
import copy
import json
from dataclasses import asdict, dataclass, field

RETRIES = 5
META = "meta.json"


class Conflict(Exception):
    """The object changed since it was read."""


@dataclass
class Keyword:
    text: str
    baselined: bool = False
    last_hits: int = 0
    seen: list[str] = field(default_factory=list)


@dataclass
class User:
    chat_id: int
    number: int
    label: str
    name: str
    username: str | None
    joined: str
    paused: bool = False
    keywords: list[Keyword] = field(default_factory=list)
    announced: list[str] = field(default_factory=list)


@dataclass
class Meta:
    next_number: int = 1
    invites: dict[str, dict] = field(default_factory=dict)
    recent_updates: list[int] = field(default_factory=list)


def _user(data: dict) -> User:
    return User(**{**data, "keywords": [Keyword(**k) for k in data["keywords"]]})


class MemoryBlobs:
    def __init__(self):
        self.objects: dict[str, tuple[dict, int]] = {}
        self._generation = 0

    def read(self, name):
        if name not in self.objects:
            return None
        data, generation = self.objects[name]
        return copy.deepcopy(data), generation

    def write(self, name, data, generation):
        current = self.objects[name][1] if name in self.objects else 0
        if current != generation:
            raise Conflict(name)
        self._generation += 1
        self.objects[name] = (copy.deepcopy(data), self._generation)

    def delete(self, name):
        self.objects.pop(name, None)

    def list(self, prefix):
        return [name for name in self.objects if name.startswith(prefix)]


class GcsBlobs:
    def __init__(self, bucket_name: str):
        from google.cloud import storage
        self.bucket = storage.Client().bucket(bucket_name)

    def read(self, name):
        from google.api_core.exceptions import NotFound, PreconditionFailed
        for _ in range(RETRIES):
            blob = self.bucket.get_blob(name)
            if blob is None:
                return None
            try:
                text = blob.download_as_bytes(if_generation_match=blob.generation)
            except (NotFound, PreconditionFailed):
                continue
            return json.loads(text), blob.generation
        raise Conflict(name)

    def write(self, name, data, generation):
        from google.api_core.exceptions import PreconditionFailed
        try:
            self.bucket.blob(name).upload_from_string(
                json.dumps(data, ensure_ascii=False), content_type="application/json",
                if_generation_match=generation)
        except PreconditionFailed as error:
            raise Conflict(name) from error

    def delete(self, name):
        from google.api_core.exceptions import NotFound
        try:
            self.bucket.blob(name).delete()
        except NotFound:
            pass

    def list(self, prefix):
        return [blob.name for blob in self.bucket.list_blobs(prefix=prefix)]


class Store:
    def __init__(self, blobs):
        self.blobs = blobs

    @staticmethod
    def _name(chat_id: int) -> str:
        return f"users/{chat_id}.json"

    def get_user(self, chat_id: int) -> User | None:
        found = self.blobs.read(self._name(chat_id))
        return _user(found[0]) if found else None

    def list_users(self) -> list[User]:
        found = (self.blobs.read(name) for name in self.blobs.list("users/"))
        return sorted((_user(f[0]) for f in found if f), key=lambda u: u.number)

    def create_user(self, user: User) -> None:
        self.blobs.write(self._name(user.chat_id), asdict(user), 0)

    def update_user(self, chat_id: int, fn) -> User | None:
        """Apply fn to fresh data. A deleted user stays deleted."""
        for _ in range(RETRIES):
            found = self.blobs.read(self._name(chat_id))
            if found is None:
                return None
            user = _user(found[0])
            fn(user)
            try:
                self.blobs.write(self._name(chat_id), asdict(user), found[1])
                return user
            except Conflict:
                continue
        raise Conflict(self._name(chat_id))

    def delete_user(self, chat_id: int) -> None:
        self.blobs.delete(self._name(chat_id))

    def get_meta(self) -> Meta:
        found = self.blobs.read(META)
        return Meta(**found[0]) if found else Meta()

    def update_meta(self, fn):
        for _ in range(RETRIES):
            found = self.blobs.read(META)
            meta, generation = (Meta(**found[0]), found[1]) if found else (Meta(), 0)
            result = fn(meta)
            try:
                self.blobs.write(META, asdict(meta), generation)
                return result
            except Conflict:
                continue
        raise Conflict(META)
