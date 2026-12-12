"""Every test gets its own PostgreSQL schemas, dropped afterwards. The tests fail, never skip,
without a server: start one with ``docker compose up -d --wait test-db``."""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import test_app_wiring
import test_auth
import test_health
from midas_web.core.store import ReportStore

SERVER = os.environ.get(
    "MIDAS_WEB_TEST_DATABASE_URL", "postgresql://midas:midas-test@127.0.0.1:5433/midas_test"
)
ALLOWED = ("a@x.com", "b@x.com")


class Databases:
    def __init__(self) -> None:
        self.run = f"t{uuid.uuid4().hex[:12]}"
        self.schemas: dict[str, str] = {}
        self.stores: list[ReportStore] = []

    def url(self, name: str = "default") -> str:
        """The same name is the same database within a test; it starts with the allow list."""
        if name not in self.schemas:
            schema = f"{self.run}_{len(self.schemas)}"
            with psycopg.connect(SERVER, connect_timeout=5) as db:
                db.execute(f"CREATE SCHEMA {schema}")
            self.schemas[name] = schema
            url = self._url(schema)
            store = ReportStore(url)
            store.open()  # creates the tables; the seeding below is not audited
            store.close()
            with psycopg.connect(url, connect_timeout=5) as db:
                for email in ALLOWED:
                    db.execute("INSERT INTO allowed_users (email) VALUES (%s)", (email,))
        return self._url(self.schemas[name])

    def _url(self, schema: str) -> str:
        join = "&" if "?" in SERVER else "?"
        return f"{SERVER}{join}options=-csearch_path%3D{schema}"

    def drop(self) -> None:
        for store in self.stores:
            store.close()
        with psycopg.connect(SERVER, connect_timeout=5) as db:
            for schema in self.schemas.values():
                db.execute(f"DROP SCHEMA {schema} CASCADE")


_current: list[Databases] = []


def database_url(name: Path | str = "default") -> str:
    return _current[-1].url(str(name))


def make_store(name: Path | str) -> ReportStore:
    return ReportStore(database_url(name))


@pytest.fixture(autouse=True)
def databases(monkeypatch: pytest.MonkeyPatch) -> Iterator[Databases]:
    made = Databases()
    _current.append(made)
    opened = ReportStore.__init__

    def tracked(self: ReportStore, url: str) -> None:
        opened(self, url)
        made.stores.append(self)  # so its connections are closed after the test

    monkeypatch.setattr(ReportStore, "__init__", tracked)
    for module in (test_app_wiring, test_auth, test_health):
        monkeypatch.setitem(module.ENV, "MIDAS_WEB_DATABASE_URL", made.url())
    try:
        yield made
    finally:
        _current.pop()
        made.drop()
