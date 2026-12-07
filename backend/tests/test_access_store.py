"""The Allow list's Administrator role and the Access audit: migration 5 and the reads."""

import psycopg
import pytest
from conftest import database_url, make_store
from midas_web import store as store_module
from midas_web.store import SCHEMA_VERSION, AllowedUser, AuditEntry, ReportStore

SCHEMA_BEFORE_ROLES = 4
THREE = ("a@x.com", "b@x.com", "c@x.com")
ADD_ROW = "INSERT INTO access_audit (actor, action, target) VALUES ('cli', 'add', 'a@x.com')"


def schema_four(name: str) -> str:
    """A database as released before the Administrator role: schema 4 holding three users."""
    url = database_url(name)  # seeds the allow list, so the schema is current: start it over
    with psycopg.connect(url) as db:
        db.execute(
            "DROP TABLE IF EXISTS allowed_users, reports, watchlist, price_series,"
            " access_audit, schema_version"
        )
        db.execute("CREATE TABLE schema_version (version integer PRIMARY KEY)")
        for number, script in enumerate(store_module._MIGRATIONS[:SCHEMA_BEFORE_ROLES], start=1):
            db.execute(script)
            db.execute("INSERT INTO schema_version VALUES (%s)", (number,))
        for email in THREE:
            db.execute("INSERT INTO allowed_users (email) VALUES (%s)", (email,))
    return url


def audit_rows(url: str) -> list[tuple[object, ...]]:
    with psycopg.connect(url) as db:
        return db.execute("SELECT actor, action, target FROM access_audit ORDER BY id").fetchall()


def newest_version(url: str) -> tuple[object, ...] | None:
    with psycopg.connect(url) as db:
        return db.execute("SELECT max(version) FROM schema_version").fetchone()


def test_existing_users_keep_access_and_nobody_is_admin() -> None:
    url = schema_four("old")
    store = ReportStore(url)
    assert [store.role(email) for email in THREE] == [False, False, False]
    assert all(store.is_allowed(email) for email in THREE)
    assert store.users() == [AllowedUser(email, False) for email in THREE]
    assert store.allowed() == list(THREE)
    assert audit_rows(url) == []
    assert newest_version(url) == (SCHEMA_BEFORE_ROLES + 1,) == (SCHEMA_VERSION,)


def test_migration_leaves_everyone_non_admin() -> None:
    url = schema_four("old")
    ReportStore(url).open()
    with psycopg.connect(url) as db:
        row = db.execute("SELECT count(*) FILTER (WHERE is_admin), count(*) FROM allowed_users")
        assert row.fetchone() == (0, len(THREE))


def test_new_entries_default_to_non_admin() -> None:
    store = make_store("default")
    assert store.allow("new@x.com") is True
    assert store.role("new@x.com") is False
    assert AllowedUser("new@x.com", False) in store.users()


def test_role_is_none_off_the_list_and_true_for_an_administrator() -> None:
    store = make_store("default")
    store.open()
    with psycopg.connect(database_url("default")) as db:
        db.execute("UPDATE allowed_users SET is_admin = true WHERE email = 'a@x.com'")
    assert store.role("a@x.com") is True
    assert store.role("  B@X.com ") is False
    assert store.role("nobody@x.com") is None
    assert store.role("a@x.com\x00") is None
    assert store.users() == [AllowedUser("a@x.com", True), AllowedUser("b@x.com", False)]


def test_audit_entry_holds_what_happened() -> None:
    assert list(AuditEntry.__dataclass_fields__) == ["id", "actor", "action", "target", "at"]


@pytest.mark.parametrize(
    "statement",
    ["UPDATE access_audit SET actor = 'x'", "DELETE FROM access_audit", "TRUNCATE access_audit"],
)
def test_the_database_rejects_changes_to_an_audit_row(statement: str) -> None:
    make_store("default").open()
    url = database_url("default")
    with psycopg.connect(url) as db:
        db.execute(ADD_ROW)
    with psycopg.connect(url) as db, pytest.raises(psycopg.errors.RaiseException, match="insert"):
        db.execute(statement)
    assert audit_rows(url) == [("cli", "add", "a@x.com")]


def test_migration_reapplies_after_the_version_row_is_removed() -> None:
    url = database_url("default")
    store = make_store("default")
    store.open()
    store.close()
    with psycopg.connect(url) as db:
        db.execute("UPDATE allowed_users SET is_admin = true WHERE email = 'a@x.com'")
        db.execute(ADD_ROW)
        db.execute("DELETE FROM schema_version WHERE version = 5")
    again = ReportStore(url)
    again.open()
    assert again.role("a@x.com") is True  # the role and the audit survive the re-run
    assert audit_rows(url) == [("cli", "add", "a@x.com")]
    assert newest_version(url) == (5,)
    with psycopg.connect(url) as db, pytest.raises(psycopg.errors.RaiseException):
        db.execute("DELETE FROM access_audit")
