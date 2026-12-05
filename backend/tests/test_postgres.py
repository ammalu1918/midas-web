"""The allow list, its command, an unreachable database and the one-time import."""

import hashlib
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

import midas_web.store
import pytest
from conftest import Databases, database_url, make_store
from fastapi.testclient import TestClient
from legacy_sqlite import SCRIPTS
from midas_web import import_sqlite, users
from midas_web.config import Settings
from midas_web.jobs import JobService
from midas_web.main import create_app, create_app_from_env
from midas_web.store import ReportStore, StoreError, StoreUnavailable
from test_auth import ENV, FakeVerifier, start
from test_history import NOW, saved
from test_jobs import FakeClient
from test_reports_api import HEADERS, sign_in

CAROL = "carol@x.com"
GONE = "postgresql://midas:topsecret@127.0.0.1:1/midas"


def app(store: ReportStore) -> tuple[TestClient, FakeVerifier]:
    verifier = FakeVerifier()
    built = create_app(
        Settings.from_env(ENV), verifier=verifier, job_service=JobService(FakeClient(), store=store)
    )
    return TestClient(built, follow_redirects=False), verifier


def command(*args: str) -> int:
    return users.main(list(args), {"MIDAS_WEB_DATABASE_URL": database_url()})


def test_a_person_added_while_running_can_sign_in() -> None:
    client, verifier = app(make_store("default"))
    sign_in(client, verifier, CAROL)
    assert client.get("/api/me").status_code == 401
    assert command("add", " Carol@X.com ") == 0
    sign_in(client, verifier, CAROL)
    assert client.get("/api/me").json() == {"email": CAROL}


def test_a_removed_person_loses_access_on_the_next_request() -> None:
    client, verifier = app(make_store("default"))
    sign_in(client, verifier, "a@x.com")
    assert client.get("/api/me").status_code == 200
    assert command("remove", "A@x.com") == 0
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/reports").status_code == 401


def test_nobody_can_sign_in_with_an_empty_list() -> None:
    client, verifier = app(make_store("default"))
    for email in ("a@x.com", "b@x.com"):
        assert command("remove", email) == 0
    verifier.claims = {"email": "a@x.com", "email_verified": True}
    state = start(client)
    resp = client.get("/auth/callback", params={"code": "c", "state": state})
    assert resp.headers["location"].endswith("?error=not_allowed")


def test_the_command_lists_and_rejects_nonsense(capsys: pytest.CaptureFixture[str]) -> None:
    assert command("add", "not-an-address") == 2
    assert command("add", "a@x.com,evil@x.com") == 2
    assert command("remove", "nobody@x.com") == 1
    capsys.readouterr()
    assert command("list") == 0
    assert capsys.readouterr().out.split() == ["a@x.com", "b@x.com"]
    assert users.main(["list"], {}) == 2


def test_nobody_is_authorised_when_the_database_is_lost(caplog: pytest.LogCaptureFixture) -> None:
    class Losable(ReportStore):
        lost = False

        def is_allowed(self, email: str) -> bool:
            if self.lost:
                raise StoreUnavailable("The database is unavailable")
            return super().is_allowed(email)

    store = Losable(database_url())
    client, verifier = app(store)
    sign_in(client, verifier, "a@x.com")
    store.lost = True
    for path in ("/api/me", "/api/reports", "/api/watchlist", "/api/no-such-path"):
        resp = client.get(path)
        assert resp.status_code == 503, path
        assert resp.json()["error"]["code"] == "UNAVAILABLE"
    assert client.post("/api/reports/weekly", headers=HEADERS).status_code == 503
    assert client.get("/api/health").status_code == 200
    assert "a@x.com" not in caplog.text


def test_an_unreachable_database_stops_startup_without_showing_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in {**ENV, "MIDAS_WEB_DATABASE_URL": GONE}.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(StoreError) as exc:
        create_app_from_env()
    assert "topsecret" not in str(exc.value) and exc.value.__cause__ is None
    with pytest.raises(StoreError) as broken:
        ReportStore("not a url topsecret").open()
    assert "topsecret" not in str(broken.value)


def test_concurrent_additions_cannot_pass_the_watchlist_limit() -> None:
    store = make_store("default")
    for n in range(4):
        assert store.watch("a@x.com", f"S{n}", NOW, 5)
    gate = threading.Barrier(5)
    results: list[bool] = []

    def add(symbol: str) -> None:
        gate.wait()
        results.append(store.watch("a@x.com", symbol, NOW, 5))

    threads = [threading.Thread(target=add, args=(f"T{n}",)) for n in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False] * 4 + [True]
    assert len(store.watchlist("a@x.com")) == 5


def test_nul_characters_neither_lose_a_report_nor_break_a_request() -> None:
    store = make_store("default")
    store.save(saved("w", markdown="a\x00b"))
    kept = store.get_visible("w", "a@x.com")
    assert kept is not None and kept.markdown == "ab"
    client, verifier = app(store)
    sign_in(client, verifier, "a@x.com")
    assert client.get("/api/reports/w%00").status_code == 404


def old_database(path: Path) -> Path:
    with sqlite3.connect(path) as db:
        for script in SCRIPTS:
            db.executescript(script)
        db.execute("PRAGMA user_version = 5")
        db.execute(
            "INSERT INTO reports VALUES ('w1', 'weekly', 'a@x.com', NULL, '2026-11-30', ?, ?,"
            " '# w', '[]', 10, 1, '{\"names\": []}')",
            (NOW.isoformat(), NOW.isoformat()),
        )
        db.execute("INSERT INTO watchlist VALUES ('a@x.com', 'AAPL', ?)", (NOW.isoformat(),))
        db.execute(
            "INSERT INTO price_series VALUES ('AAPL', '2026-11-01', '2026-11-30', ?,"
            " '{\"2026-11-30\": 1.5}')",
            (NOW.isoformat(),),
        )
    return path


def test_the_import_copies_everything_and_leaves_the_file_alone(
    tmp_path: Path, databases: Databases
) -> None:
    source = old_database(tmp_path / "old.db")
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    env = {
        "MIDAS_WEB_DATABASE_URL": database_url(),
        "MIDAS_WEB_ALLOWED_EMAILS": "A@x.com, new@x.com",
    }
    assert import_sqlite.main([str(source)], env) == 0
    store = make_store("default")
    report = store.get_visible("w1", "a@x.com")
    assert report == saved("w1", owner="a@x.com", orders=[], shortlist=10, team=True,
                           record={"names": []}, markdown="# w")
    assert [s for s, _ in store.watchlist("a@x.com")] == ["AAPL"]
    series = store.price_series("AAPL")
    assert series is not None and series.closes == {date(2026, 11, 30): 1.5}
    assert store.allowed() == ["a@x.com", "b@x.com", "new@x.com"]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_the_import_refuses_a_database_that_holds_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = old_database(tmp_path / "old.db")
    store = make_store("default")
    store.watch("b@x.com", "MSFT", NOW, 5)
    env = {"MIDAS_WEB_DATABASE_URL": database_url(), "MIDAS_WEB_ALLOWED_EMAILS": "new@x.com"}
    assert import_sqlite.main([str(source)], env) == 1
    assert "already holds data" in capsys.readouterr().err
    assert store.get_visible("w1", "a@x.com") is None
    assert "new@x.com" not in store.allowed()
    assert import_sqlite.main([str(tmp_path / "missing.db")], env) == 1


def test_a_database_that_stops_answering_does_not_hold_the_caller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = make_store("default")
    store.open()
    monkeypatch.setattr(midas_web.store, "QUERY_SECONDS", 0.5)
    began = time.monotonic()
    with pytest.raises(StoreUnavailable), store._db() as db:
        db.execute("SELECT pg_sleep(30)")
    assert time.monotonic() - began < 5
    assert store.is_allowed("a@x.com")  # the pool recovers
