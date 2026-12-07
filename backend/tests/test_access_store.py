"""The Allow list's Administrator role and the Access audit: migration 5 and the reads."""

import threading
from collections.abc import Callable

import psycopg
import pytest
from conftest import database_url, make_store
from midas_web import store as store_module
from midas_web.store import (
    SCHEMA_VERSION,
    AccessError,
    AllowedUser,
    AuditEntry,
    ReportStore,
)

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
    assert store.add_user("new@x.com", actor="cli") == AllowedUser("new@x.com", False)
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
    assert store.role("\ud800@x.com") is None
    assert store.role("a" * 300 + "@x.com") is None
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


def administrators(url: str, *emails: str) -> None:
    """Make exactly these listed people the Administrators, without going through the audit."""
    with psycopg.connect(url) as db:
        db.execute("UPDATE allowed_users SET is_admin = (email = ANY(%s))", (list(emails),))


def listed(url: str) -> list[tuple[object, ...]]:
    with psycopg.connect(url) as db:
        return db.execute("SELECT email, is_admin FROM allowed_users ORDER BY email").fetchall()


def refusal(call: Callable[[], object]) -> str:
    """The code of the AccessError the call raises."""
    with pytest.raises(AccessError) as caught:
        call()
    return caught.value.code


def test_access_error_is_a_store_error_with_a_code_and_message() -> None:
    error = AccessError("LAST_ADMIN", "There must be at least one administrator.")
    assert isinstance(error, store_module.StoreError)
    assert (error.code, error.message) == ("LAST_ADMIN", "There must be at least one administrator.")
    assert str(error) == error.message


def test_add_user_lists_a_new_person_and_records_it() -> None:
    url = database_url("default")
    store = make_store("default")
    assert store.add_user("  New@X.com ", actor="a@x.com") == AllowedUser("new@x.com", False)
    assert store.role("new@x.com") is False
    assert audit_rows(url) == [("a@x.com", "add", "new@x.com")]
    with psycopg.connect(url) as db:
        row = db.execute("SELECT at FROM access_audit").fetchone()
    assert row is not None and row[0] is not None


def test_add_user_can_make_an_administrator() -> None:
    store = make_store("default")
    assert store.add_user("boss@x.com", is_admin=True, actor="cli") == AllowedUser("boss@x.com", True)
    assert store.role("boss@x.com") is True


def test_first_administrator_is_allowed_by_grant_or_by_adding() -> None:
    url = database_url("default")
    store = make_store("default")
    assert store.set_admin("a@x.com", True, actor="cli") == (AllowedUser("a@x.com", True), True)
    administrators(url)
    assert store.add_user("c@x.com", is_admin=True, actor="cli").is_admin is True
    assert [row for row in listed(url) if row[1]] == [("c@x.com", True)]
    assert audit_rows(url) == [("cli", "grant_admin", "a@x.com"), ("cli", "add", "c@x.com")]


def test_two_administrators_to_one_is_allowed() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com", "b@x.com")
    assert store.set_admin("b@x.com", False, actor="a@x.com") == (AllowedUser("b@x.com", False), True)
    administrators(url, "a@x.com", "b@x.com")
    assert store.remove_user("b@x.com", actor="a@x.com") == AllowedUser("b@x.com", True)
    assert [row for row in listed(url) if row[1]] == [("a@x.com", True)]


def test_the_last_administrator_cannot_be_removed_or_revoked() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com")
    before = listed(url)
    assert refusal(lambda: store.remove_user("a@x.com", actor="cli")) == "LAST_ADMIN"
    assert refusal(lambda: store.set_admin("a@x.com", False, actor="cli")) == "LAST_ADMIN"
    assert refusal(lambda: store.remove_user("A@x.com", actor="b@x.com")) == "LAST_ADMIN"
    assert listed(url) == before
    assert audit_rows(url) == []


def test_removing_a_non_administrator_is_not_blocked_by_the_guard() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com")
    assert store.remove_user("b@x.com", actor="a@x.com").email == "b@x.com"


def test_a_sole_administrator_removing_themselves_gets_self_change_first() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com")
    assert refusal(lambda: store.remove_user("a@x.com", actor="a@x.com")) == "SELF_CHANGE"
    assert refusal(lambda: store.set_admin("a@x.com", False, actor="a@x.com")) == "SELF_CHANGE"
    assert store.role("a@x.com") is True
    assert audit_rows(url) == []


def test_the_self_guard_ignores_case_and_surrounding_space() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com", "b@x.com")
    assert refusal(lambda: store.remove_user(" A@X.com", actor="a@x.com")) == "SELF_CHANGE"
    assert refusal(lambda: store.remove_user("a@x.com", actor="A@X.COM")) == "SELF_CHANGE"
    assert refusal(lambda: store.set_admin("A@x.com", False, actor="a@X.com")) == "SELF_CHANGE"
    assert refusal(lambda: store.remove_user("nobody@x.com", actor="nobody@x.com")) == "SELF_CHANGE"
    assert audit_rows(url) == []


def test_a_person_setting_their_own_role_to_the_value_held_is_unchanged() -> None:
    store = make_store("default")
    store.set_admin("a@x.com", True, actor="cli")
    assert store.set_admin("a@x.com", True, actor="a@x.com") == (AllowedUser("a@x.com", True), False)


def test_adding_someone_already_listed_is_refused_and_changes_nothing() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com")
    for email in ("b@x.com", "B@X.COM", " b@x.com "):
        assert refusal(lambda email=email: store.add_user(email, is_admin=True, actor="cli")) == (
            "ALREADY_ON_LIST"
        )
    assert refusal(lambda: store.add_user("A@x.com", actor="cli")) == "ALREADY_ON_LIST"
    assert listed(url) == [("a@x.com", True), ("b@x.com", False)]
    assert audit_rows(url) == []


@pytest.mark.parametrize("email", ["", "  ", "nobody", "a@", "@x.com", "a@b@c", "a b@x.com", "a@x.com\x00", "\ud800@x.com"])
def test_adding_an_invalid_email_is_refused_without_an_entry(email: str) -> None:
    url = database_url("default")
    store = make_store("default")
    assert refusal(lambda: store.add_user(email, actor="cli")) == "INVALID_EMAIL"
    assert listed(url) == [("a@x.com", False), ("b@x.com", False)]
    assert audit_rows(url) == []


def test_an_address_over_254_characters_is_refused_and_one_of_254_is_stored() -> None:
    url = database_url("default")
    store = make_store("default")
    too_long = "a" * 243 + "@example.com"
    assert len(too_long) == 255
    assert refusal(lambda: store.add_user(too_long, actor="cli")) == "INVALID_EMAIL"
    assert listed(url) == [("a@x.com", False), ("b@x.com", False)]
    assert audit_rows(url) == []
    longest = "a" * 242 + "@example.com"
    assert len(longest) == 254
    assert store.add_user(longest, actor="cli") == AllowedUser(longest, False)
    assert (longest, False) in listed(url)


@pytest.mark.parametrize(
    "email", ["nobody@x.com", "NOBODY@x.com", "not an email", "a@x.com\x00", "", "\ud800@x.com", "a" * 300 + "@x.com"]
)
def test_changing_an_unknown_address_is_not_found(email: str) -> None:
    url = database_url("default")
    store = make_store("default")
    assert refusal(lambda: store.remove_user(email, actor="cli")) == "NOT_FOUND"
    assert refusal(lambda: store.set_admin(email, True, actor="cli")) == "NOT_FOUND"
    assert refusal(lambda: store.set_admin(email, False, actor="cli")) == "NOT_FOUND"
    assert audit_rows(url) == []


def test_setting_the_value_already_held_changes_nothing_and_is_not_recorded() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com", "b@x.com")
    assert store.set_admin("a@x.com", True, actor="cli") == (AllowedUser("a@x.com", True), False)
    store.remove_user("b@x.com", actor="cli")
    store.add_user("c@x.com", actor="cli")
    assert store.set_admin("c@x.com", False, actor="cli") == (AllowedUser("c@x.com", False), False)
    assert audit_rows(url) == [("cli", "remove", "b@x.com"), ("cli", "add", "c@x.com")]


def test_revoking_a_non_administrator_is_unchanged_not_last_admin() -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com")
    assert store.set_admin("b@x.com", False, actor="a@x.com") == (AllowedUser("b@x.com", False), False)


def test_each_action_is_recorded_with_actor_target_and_time() -> None:
    url = database_url("default")
    store = make_store("default")
    store.add_user("boss@x.com", is_admin=True, actor="cli")
    store.add_user("c@x.com", is_admin=True, actor="boss@x.com")
    store.add_user("d@x.com", actor="Boss@X.com")
    store.remove_user("b@x.com", actor="boss@x.com")
    store.set_admin("a@x.com", True, actor="boss@x.com")
    store.set_admin("c@x.com", False, actor="boss@x.com")
    assert audit_rows(url) == [
        ("cli", "add", "boss@x.com"),
        ("boss@x.com", "add", "c@x.com"),
        ("boss@x.com", "add", "d@x.com"),
        ("boss@x.com", "remove", "b@x.com"),
        ("boss@x.com", "grant_admin", "a@x.com"),
        ("boss@x.com", "revoke_admin", "c@x.com"),
    ]
    with psycopg.connect(url) as db:
        times = [row[0] for row in db.execute("SELECT at FROM access_audit ORDER BY id")]
    assert times == sorted(times) and len(set(times)) == len(times)


def test_the_audit_outlives_a_removal() -> None:
    url = database_url("default")
    store = make_store("default")
    store.add_user("gone@x.com", actor="cli")
    store.remove_user("gone@x.com", actor="a@x.com")
    store.remove_user("a@x.com", actor="cli")
    assert audit_rows(url) == [
        ("cli", "add", "gone@x.com"),
        ("a@x.com", "remove", "gone@x.com"),
        ("cli", "remove", "a@x.com"),
    ]


@pytest.mark.parametrize("change", ["add", "remove", "grant", "revoke"])
def test_a_failing_audit_write_undoes_the_change(change: str) -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com", "b@x.com")
    store.open()
    with psycopg.connect(url) as db:
        db.execute("INSERT INTO allowed_users (email) VALUES ('c@x.com')")
        db.execute(
            "CREATE FUNCTION audit_refuses() RETURNS trigger AS $$"
            " BEGIN RAISE EXCEPTION 'audit refused'; END $$ LANGUAGE plpgsql"
        )
        db.execute(
            "CREATE TRIGGER audit_refuses_insert BEFORE INSERT ON access_audit"
            " FOR EACH ROW EXECUTE FUNCTION audit_refuses()"
        )
    before = listed(url)
    calls = {
        "add": lambda: store.add_user("new@x.com", actor="cli"),
        "remove": lambda: store.remove_user("b@x.com", actor="cli"),
        "grant": lambda: store.set_admin("c@x.com", True, actor="cli"),
        "revoke": lambda: store.set_admin("b@x.com", False, actor="cli"),
    }
    with pytest.raises(psycopg.errors.RaiseException, match="audit refused"):
        calls[change]()
    assert listed(url) == before
    assert audit_rows(url) == []


def test_a_removed_persons_reports_and_watchlist_are_kept_and_return_on_re_adding() -> None:
    url = database_url("default")
    store = make_store("default")
    store.open()
    with psycopg.connect(url) as db:
        db.execute(
            "INSERT INTO reports (id, kind, owner, symbol, created_at, completed_at, markdown)"
            " VALUES ('r1', 'ticker', 'b@x.com', 'AAPL', now(), now(), 'text')"
        )
        db.execute("INSERT INTO watchlist VALUES ('b@x.com', 'AAPL', now())")
    store.remove_user("b@x.com", actor="a@x.com")
    assert store.role("b@x.com") is None
    with psycopg.connect(url) as db:
        assert db.execute("SELECT count(*) FROM reports WHERE owner = 'b@x.com'").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM watchlist WHERE owner = 'b@x.com'").fetchone() == (1,)
    store.add_user("b@x.com", actor="a@x.com")
    assert [symbol for symbol, _ in store.watchlist("b@x.com")] == ["AAPL"]
    assert [report.id for report in store.list_visible("b@x.com")] == ["r1"]


@pytest.mark.parametrize("attempt", range(5))
def test_two_administrators_demoting_each_other_at_once_leave_one(attempt: int) -> None:
    url = database_url("default")
    store = make_store("default")
    administrators(url, "a@x.com", "b@x.com")
    store.open()
    start = threading.Barrier(2)
    results: dict[str, str] = {}

    def demote(actor: str, target: str, remove: bool) -> None:
        start.wait()
        try:
            if remove:
                store.remove_user(target, actor=actor)
            else:
                store.set_admin(target, False, actor=actor)
            results[actor] = "done"
        except AccessError as error:
            results[actor] = error.code

    threads = [
        threading.Thread(target=demote, args=("a@x.com", "b@x.com", attempt % 2 == 0)),
        threading.Thread(target=demote, args=("b@x.com", "a@x.com", attempt % 2 == 1)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results.values()) == ["LAST_ADMIN", "done"]
    assert len([row for row in listed(url) if row[1]]) == 1
    assert len(audit_rows(url)) == 1


def test_recent_audit_is_the_fifty_newest_entries_newest_first() -> None:
    url = database_url("default")
    store = make_store("default")
    with psycopg.connect(url) as db:
        db.execute(
            "INSERT INTO access_audit (actor, action, target)"
            " SELECT 'cli', 'add', 'p' || n || '@x.com' FROM generate_series(1, 60) AS n"
        )
    entries = store.recent_audit()
    assert [entry.target for entry in entries] == [f"p{n}@x.com" for n in range(60, 10, -1)]
    assert all(isinstance(entry, AuditEntry) and entry.actor == "cli" for entry in entries)
    assert [entry.at for entry in entries] == sorted((entry.at for entry in entries), reverse=True)
    assert [entry.target for entry in store.recent_audit(limit=3)] == [
        "p60@x.com",
        "p59@x.com",
        "p58@x.com",
    ]


def test_recent_audit_breaks_a_tie_in_time_by_the_newer_entry() -> None:
    url = database_url("default")
    store = make_store("default")
    with psycopg.connect(url) as db:
        db.execute(
            "INSERT INTO access_audit (at, actor, action, target)"
            " SELECT '2026-01-01T00:00:00Z', 'cli', 'add', 'p' || n || '@x.com'"
            " FROM generate_series(1, 5) AS n"
        )
    assert [entry.target for entry in store.recent_audit()] == [
        f"p{n}@x.com" for n in range(5, 0, -1)
    ]


def test_recent_audit_is_empty_when_nothing_was_changed() -> None:
    assert make_store("default").recent_audit() == []
