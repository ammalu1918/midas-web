"""The allow-list command: Administrators, refusals and the audit (actor "cli")."""

import psycopg
import pytest
from conftest import database_url, make_store
from midas_web.core import users

LAST_ADMIN = "There must be at least one administrator. (LAST_ADMIN)"
NOT_AN_EMAIL = "That is not an email address. (INVALID_EMAIL)"


def command(*args: str) -> int:
    return users.main(list(args), {"MIDAS_WEB_DATABASE_URL": database_url()})


def administrators(*emails: str) -> None:
    """Make exactly these listed people the Administrators, without going through the audit."""
    make_store("default").open()
    with psycopg.connect(database_url()) as db:
        db.execute("UPDATE allowed_users SET is_admin = (email = ANY(%s))", (list(emails),))


def roles() -> list[tuple[object, ...]]:
    with psycopg.connect(database_url()) as db:
        return db.execute("SELECT email, is_admin FROM allowed_users ORDER BY email").fetchall()


def audit() -> list[tuple[object, ...]]:
    with psycopg.connect(database_url()) as db:
        return db.execute("SELECT actor, action, target FROM access_audit ORDER BY id").fetchall()


def test_add_admin_lists_an_administrator_and_records_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert command("add", "--admin", " New@X.com ") == 0
    assert capsys.readouterr().out.strip() == "added"
    assert ("new@x.com", True) in roles()
    assert audit() == [("cli", "add", "new@x.com")]


def test_add_without_the_flag_lists_a_plain_user() -> None:
    assert command("add", "new@x.com") == 0
    assert ("new@x.com", False) in roles()
    assert audit() == [("cli", "add", "new@x.com")]


def test_grant_and_revoke_are_recorded(capsys: pytest.CaptureFixture[str]) -> None:
    administrators("a@x.com")
    assert command("grant-admin", "B@x.com") == 0
    assert command("revoke-admin", "b@x.com") == 0
    assert capsys.readouterr().out.split() == ["granted", "revoked"]
    assert roles() == [("a@x.com", True), ("b@x.com", False)]
    assert audit() == [("cli", "grant_admin", "b@x.com"), ("cli", "revoke_admin", "b@x.com")]


def test_granting_or_revoking_what_is_already_so_changes_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    administrators("a@x.com")
    assert command("grant-admin", "a@x.com") == 0
    assert command("revoke-admin", "b@x.com") == 0
    assert capsys.readouterr().out.split() == ["unchanged", "unchanged"]
    assert audit() == []


@pytest.mark.parametrize("args", [("revoke-admin", "a@x.com"), ("remove", "a@x.com")])
def test_the_only_administrator_cannot_be_demoted_or_removed(
    args: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    administrators("a@x.com")
    assert command(*args) == 1
    assert capsys.readouterr().err.strip() == LAST_ADMIN
    assert roles() == [("a@x.com", True), ("b@x.com", False)]
    assert audit() == []


def test_the_command_line_may_remove_either_of_two_administrators() -> None:
    administrators("a@x.com", "b@x.com")
    assert command("remove", "a@x.com") == 0  # no self-change rule: "cli" is nobody's address
    assert command("revoke-admin", "b@x.com") == 1  # now the only one
    assert audit() == [("cli", "remove", "a@x.com")]


def test_the_first_administrator_can_be_created_from_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert command("grant-admin", "a@x.com") == 0
    assert audit() == [("cli", "grant_admin", "a@x.com")]
    administrators()
    assert command("add", "--admin", "boss@x.com") == 0
    assert ("boss@x.com", True) in roles()
    capsys.readouterr()
    assert command("list") == 0
    assert capsys.readouterr().out.splitlines() == ["a@x.com", "b@x.com", "boss@x.com (admin)"]


def test_a_refused_add_prints_the_message_and_code_and_writes_no_audit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert command("add", "a@x.com") == 1
    assert capsys.readouterr().err.strip() == "already on the list (ALREADY_ON_LIST)"
    assert command("add", "--admin", "A@x.com") == 1  # the existing entry is left as it was
    capsys.readouterr()
    assert command("add", "not-an-address") == 2
    assert capsys.readouterr().err.strip() == NOT_AN_EMAIL
    assert command("add", "--admin", "") == 2
    assert roles() == [("a@x.com", False), ("b@x.com", False)]
    assert audit() == []


@pytest.mark.parametrize("name", ["remove", "grant-admin", "revoke-admin"])
def test_an_unknown_address_is_refused_without_audit(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert command(name, "nobody@x.com") == 1
    assert capsys.readouterr().err.strip() == "not on the list (NOT_FOUND)"
    assert audit() == []
