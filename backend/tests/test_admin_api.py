"""Administrator role on every request, /api/me is_admin, and the read-only admin endpoints."""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from conftest import database_url, make_store
from fastapi.testclient import TestClient
from httpx import Response
from midas_web.core import users
from midas_web.core.config import Settings
from midas_web.core.store import AccessError, ReportStore
from midas_web.main import create_app, create_app_from_env
from midas_web.reporting.jobs import JobService
from test_auth import ENV, FakeVerifier
from test_history import NOW, saved
from test_jobs import FakeClient
from test_reports_api import HEADERS, sign_in

ADMIN = "a@x.com"
PLAIN = "b@x.com"
JSON = {"Content-Type": "application/json"}


def set_role(email: str, is_admin: bool) -> None:
    """Change the role with plain SQL, as another process would (no audit entry)."""
    with psycopg.connect(database_url(), connect_timeout=5) as db:
        db.execute("UPDATE allowed_users SET is_admin = %s WHERE email = %s", (is_admin, email))


def api(admin: bool = True) -> tuple[TestClient, FakeVerifier, ReportStore]:
    store = make_store("default")
    if admin:
        set_role(ADMIN, True)
    verifier = FakeVerifier()
    app = create_app(
        Settings.from_env(ENV), verifier=verifier, job_service=JobService(FakeClient(), store=store)
    )
    return TestClient(app, follow_redirects=False), verifier, store


def test_me_reports_an_administrator() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    resp = client.get("/api/me")
    assert resp.status_code == 200
    assert resp.json() == {"email": ADMIN, "is_admin": True}


def test_me_reports_a_non_administrator() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, PLAIN)
    resp = client.get("/api/me")
    assert resp.status_code == 200
    assert resp.json() == {"email": PLAIN, "is_admin": False}


def test_me_without_a_session_has_no_is_admin() -> None:
    client, _, _ = api()
    resp = client.get("/api/me")
    assert resp.status_code == 401
    assert "is_admin" not in resp.text


@pytest.mark.parametrize("path", ["/api/admin/users", "/api/admin/audit"])
def test_unauthenticated_is_401(path: str) -> None:
    client, _, _ = api()
    resp = client.get(path)
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"


@pytest.mark.parametrize("path", ["/api/admin/users", "/api/admin/audit"])
def test_a_non_administrator_gets_403_and_stays_signed_in(path: str) -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, PLAIN)
    resp = client.get(path)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"
    assert "users" not in resp.json() and "entries" not in resp.json()
    assert client.get("/api/me").status_code == 200


def test_an_administrator_lists_everyone() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    resp = client.get("/api/admin/users")
    assert resp.status_code == 200
    assert resp.json() == {
        "users": [{"email": ADMIN, "is_admin": True}, {"email": PLAIN, "is_admin": False}]
    }


def test_a_revoked_administrator_is_refused_without_signing_in_again() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    assert client.get("/api/admin/users").status_code == 200
    set_role(ADMIN, False)
    resp = client.get("/api/admin/users")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"
    me = client.get("/api/me")
    assert me.status_code == 200 and me.json()["is_admin"] is False


def test_a_granted_user_is_admitted_without_signing_in_again() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, PLAIN)
    assert client.get("/api/admin/users").status_code == 403
    set_role(PLAIN, True)
    assert client.get("/api/admin/users").status_code == 200
    assert client.get("/api/me").json()["is_admin"] is True


def test_the_audit_is_empty_at_first() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    resp = client.get("/api/admin/audit")
    assert resp.status_code == 200
    assert resp.json() == {"entries": []}


def test_the_audit_shows_the_50_newest_first() -> None:
    client, verifier, _ = api()
    with psycopg.connect(database_url(), connect_timeout=5) as db:
        for n in range(60):
            db.execute(
                "INSERT INTO access_audit (actor, action, target) VALUES ('cli', 'add', %s)",
                (f"u{n}@x.com",),
            )
    sign_in(client, verifier, ADMIN)
    resp = client.get("/api/admin/audit")
    assert resp.status_code == 200
    entries = resp.json()["entries"]
    assert len(entries) == 50
    assert [e["target"] for e in entries] == [f"u{n}@x.com" for n in range(59, 9, -1)]
    assert set(entries[0]) == {"id", "actor", "action", "target", "at"}
    assert entries[0]["actor"] == "cli" and entries[0]["action"] == "add"
    assert entries[0]["at"]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_the_audit_cannot_be_written(method: str) -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    resp = client.request(method, "/api/admin/audit", headers=HEADERS)
    assert resp.status_code == 405
    assert client.get("/api/admin/audit").json() == {"entries": []}


def test_existing_users_keep_access_and_nobody_is_an_administrator() -> None:
    client, verifier, store = api(admin=False)
    with psycopg.connect(database_url(), connect_timeout=5) as db:
        db.execute("INSERT INTO allowed_users (email) VALUES ('c@x.com')")
    for email in (ADMIN, PLAIN, "c@x.com"):
        sign_in(client, verifier, email)
        me = client.get("/api/me")
        assert me.status_code == 200 and me.json()["is_admin"] is False
        resp = client.get("/api/admin/users")
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN"
    assert [u.is_admin for u in store.users()] == [False, False, False]
    assert store.recent_audit() == []


def emails(store: ReportStore) -> list[str]:
    return [u.email for u in store.users()]


def test_add_normalises_the_address_and_the_person_can_sign_in() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post("/api/admin/users", json={"email": "  New@X.com "}, headers=HEADERS)
    assert resp.status_code == 201
    assert resp.json() == {"email": "new@x.com", "is_admin": False}
    assert "new@x.com" in emails(store)
    sign_in(client, verifier, "new@x.com")
    me = client.get("/api/me")
    assert me.status_code == 200 and me.json() == {"email": "new@x.com", "is_admin": False}


def test_add_as_administrator_shows_in_me() -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post(
        "/api/admin/users", json={"email": "boss@x.com", "is_admin": True}, headers=HEADERS
    )
    assert resp.status_code == 201
    assert resp.json() == {"email": "boss@x.com", "is_admin": True}
    sign_in(client, verifier, "boss@x.com")
    assert client.get("/api/me").json() == {"email": "boss@x.com", "is_admin": True}


@pytest.mark.parametrize("email", [PLAIN, "B@X.com", " b@x.COM "])
def test_add_an_address_already_on_the_list_is_409(email: str) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post("/api/admin/users", json={"email": email, "is_admin": True}, headers=HEADERS)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "ALREADY_ON_LIST"
    assert [(u.email, u.is_admin) for u in store.users()] == [(ADMIN, True), (PLAIN, False)]
    assert store.recent_audit() == []


@pytest.mark.parametrize("email", ["", "   ", "not-an-email", "a@", "@x.com", "a b@x.com", "a\x00@x.com"])
def test_add_an_invalid_email_is_422_and_writes_nothing(email: str) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post("/api/admin/users", json={"email": email}, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert emails(store) == [ADMIN, PLAIN]
    assert store.recent_audit() == []


def lenient(client: TestClient) -> TestClient:
    """The same session, but a server error comes back as a 500 response instead of raising."""
    return TestClient(
        client.app, follow_redirects=False, raise_server_exceptions=False, cookies=client.cookies
    )


def test_an_unstorable_email_is_a_422_not_a_server_error() -> None:
    email = "\ud800@x.com"  # a lone surrogate cannot be encoded for PostgreSQL
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    before = store.users()
    resp = lenient(client).post(
        "/api/admin/users", content=json.dumps({"email": email}), headers={**HEADERS, **JSON}
    )
    assert resp.status_code == 422, (resp.status_code, resp.text[:120])
    assert store.users() == before


def test_an_address_over_254_characters_is_422_and_writes_nothing() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = lenient(client).post(
        "/api/admin/users", json={"email": "a" * 243 + "@example.com"}, headers=HEADERS
    )
    assert len("a" * 243 + "@example.com") == 255
    assert resp.status_code == 422, (resp.status_code, resp.text[:120])
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert emails(store) == [ADMIN, PLAIN]
    assert store.recent_audit() == []


def test_an_address_of_254_characters_is_accepted() -> None:
    email = "a" * 242 + "@example.com"
    assert len(email) == 254
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = lenient(client).post("/api/admin/users", json={"email": email}, headers=HEADERS)
    assert resp.status_code == 201, (resp.status_code, resp.text[:120])
    assert emails(store) == [ADMIN, email, PLAIN]


@pytest.mark.parametrize("body", [{}, {"email": 5}, {"email": "n@x.com", "is_admin": "maybe"}])
def test_add_with_a_malformed_body_is_422(body: dict[str, object]) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post("/api/admin/users", json=body, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert emails(store) == [ADMIN, PLAIN]


@pytest.mark.parametrize("value", ["yes", "true", 1])
def test_add_requires_a_real_boolean_for_is_admin(value: object) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post(
        "/api/admin/users", json={"email": "n@x.com", "is_admin": value}, headers=HEADERS
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert emails(store) == [ADMIN, PLAIN]
    assert store.recent_audit() == []


_BODY_ENDPOINTS = [("post", "/api/admin/users"), ("put", f"/api/admin/users/{PLAIN}/admin")]
_MALFORMED = {"Content-Type": "application/json"}


@pytest.mark.parametrize(("method", "path"), _BODY_ENDPOINTS)
def test_signed_out_caller_with_a_malformed_body_gets_401_not_422(method: str, path: str) -> None:
    client, _, _ = api()
    resp = getattr(client, method)(path, content="{not json", headers={**HEADERS, **_MALFORMED})
    assert resp.status_code == 401, resp.text


@pytest.mark.parametrize(("method", "path"), _BODY_ENDPOINTS)
def test_non_administrator_with_a_malformed_body_gets_403_not_422(method: str, path: str) -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, PLAIN)
    resp = getattr(client, method)(path, content="{not json", headers={**HEADERS, **_MALFORMED})
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.parametrize(("method", "path"), _BODY_ENDPOINTS)
def test_signed_out_caller_without_the_csrf_header_gets_401(method: str, path: str) -> None:
    client, _, _ = api()
    resp = getattr(client, method)(path, json={"email": "n@x.com", "is_admin": True})
    assert resp.status_code == 401, resp.text


@pytest.mark.parametrize(("method", "path"), _BODY_ENDPOINTS)
def test_non_administrator_without_the_csrf_header_gets_forbidden_not_csrf(
    method: str, path: str
) -> None:
    client, verifier, _ = api()
    sign_in(client, verifier, PLAIN)
    resp = getattr(client, method)(path, json={"email": "n@x.com", "is_admin": True})
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"]["code"] == "FORBIDDEN"


def test_a_non_administrator_cannot_add() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, PLAIN)
    resp = client.post("/api/admin/users", json={"email": "n@x.com"}, headers=HEADERS)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"
    assert emails(store) == [ADMIN, PLAIN]
    assert store.recent_audit() == []
    assert client.get("/api/me").status_code == 200


def test_add_without_a_session_is_401() -> None:
    client, _, store = api()
    resp = client.post("/api/admin/users", json={"email": "n@x.com"}, headers=HEADERS)
    assert resp.status_code == 401
    assert emails(store) == [ADMIN, PLAIN]


def test_add_without_the_csrf_header_is_403_csrf() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post("/api/admin/users", json={"email": "n@x.com"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "CSRF"
    assert emails(store) == [ADMIN, PLAIN]
    assert store.recent_audit() == []


def test_add_is_audited_with_the_session_email_as_actor() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    client.post("/api/admin/users", json={"email": "New@X.com"}, headers=HEADERS)
    [entry] = store.recent_audit()
    assert (entry.actor, entry.action, entry.target) == (ADMIN, "add", "new@x.com")
    shown = client.get("/api/admin/audit").json()["entries"]
    assert [(e["actor"], e["action"], e["target"]) for e in shown] == [(ADMIN, "add", "new@x.com")]


def other_client(client: TestClient) -> TestClient:
    """A second browser talking to the same app."""
    return TestClient(client.app, follow_redirects=False)


def roles(store: ReportStore) -> list[tuple[str, bool]]:
    return [(u.email, u.is_admin) for u in store.users()]


def add_plain_users(*addresses: str, admin: bool = False) -> None:
    with psycopg.connect(database_url(), connect_timeout=5) as db:
        for address in addresses:
            db.execute(
                "INSERT INTO allowed_users (email, is_admin) VALUES (%s, %s)", (address, admin)
            )


def test_removal_ends_access_on_the_next_request() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    person = other_client(client)
    sign_in(person, verifier, PLAIN)
    assert person.get("/api/me").status_code == 200
    resp = client.delete(f"/api/admin/users/{PLAIN}", headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"email": PLAIN}
    assert emails(store) == [ADMIN]
    assert person.get("/api/me").status_code == 401
    assert person.get("/api/reports").status_code == 401


def test_removing_an_unknown_address_is_404_and_not_audited() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.delete("/api/admin/users/nobody@x.com", headers=HEADERS)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"
    assert emails(store) == [ADMIN, PLAIN]
    assert store.recent_audit() == []


def test_removal_matches_the_address_without_regard_to_case() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.delete("/api/admin/users/B@X.com", headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"email": PLAIN}
    assert emails(store) == [ADMIN]


def test_an_address_with_a_slash_can_be_removed() -> None:
    client, verifier, store = api()
    add_plain_users("a/b@x.com")
    sign_in(client, verifier, ADMIN)
    resp = client.delete("/api/admin/users/a%2Fb@x.com", headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"email": "a/b@x.com"}
    assert emails(store) == [ADMIN, PLAIN]


def test_grant_shows_in_me_on_the_next_request() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    person = other_client(client)
    sign_in(person, verifier, PLAIN)
    resp = client.put(f"/api/admin/users/{PLAIN}/admin", json={"is_admin": True}, headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"email": PLAIN, "is_admin": True}
    assert person.get("/api/me").json() == {"email": PLAIN, "is_admin": True}
    assert person.get("/api/admin/users").status_code == 200
    assert roles(store) == [(ADMIN, True), (PLAIN, True)]


def test_revoke_ends_the_admin_page_for_that_person() -> None:
    client, verifier, _ = api()
    set_role(PLAIN, True)
    sign_in(client, verifier, ADMIN)
    person = other_client(client)
    sign_in(person, verifier, PLAIN)
    assert person.get("/api/admin/users").status_code == 200
    resp = client.put(f"/api/admin/users/{PLAIN}/admin", json={"is_admin": False}, headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"email": PLAIN, "is_admin": False}
    forbidden = person.get("/api/admin/users")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"
    assert person.get("/api/me").status_code == 200


@pytest.mark.parametrize(("target", "value"), [(PLAIN, False), (ADMIN, True)])
def test_an_unchanged_value_is_200_and_not_audited(target: str, value: bool) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.put(f"/api/admin/users/{target}/admin", json={"is_admin": value}, headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"email": target, "is_admin": value}
    assert roles(store) == [(ADMIN, True), (PLAIN, False)]
    assert store.recent_audit() == []


def test_setting_the_role_of_an_unknown_address_is_404() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    for value in (True, False):
        resp = client.put(
            "/api/admin/users/nobody@x.com/admin", json={"is_admin": value}, headers=HEADERS
        )
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOT_FOUND"
    assert store.recent_audit() == []


@pytest.mark.parametrize("value", ["true", "false", 1, 0, None, "yes", [True]])
def test_the_role_must_be_a_real_boolean(value: object) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.put(f"/api/admin/users/{PLAIN}/admin", json={"is_admin": value}, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert roles(store) == [(ADMIN, True), (PLAIN, False)]
    assert store.recent_audit() == []


def test_the_role_body_is_required() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.put(f"/api/admin/users/{PLAIN}/admin", json={}, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert roles(store) == [(ADMIN, True), (PLAIN, False)]


def test_self_removal_is_refused_even_with_another_administrator() -> None:
    client, verifier, store = api()
    set_role(PLAIN, True)
    sign_in(client, verifier, ADMIN)
    resp = client.delete(f"/api/admin/users/{ADMIN}", headers=HEADERS)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "SELF_CHANGE"
    assert roles(store) == [(ADMIN, True), (PLAIN, True)]
    assert store.recent_audit() == []
    assert client.get("/api/me").status_code == 200


def test_self_demotion_is_refused_even_with_another_administrator() -> None:
    client, verifier, store = api()
    set_role(PLAIN, True)
    sign_in(client, verifier, ADMIN)
    resp = client.put(f"/api/admin/users/{ADMIN}/admin", json={"is_admin": False}, headers=HEADERS)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "SELF_CHANGE"
    assert roles(store) == [(ADMIN, True), (PLAIN, True)]
    assert store.recent_audit() == []
    assert client.get("/api/admin/users").status_code == 200


def test_the_self_guard_ignores_letter_case() -> None:
    client, verifier, store = api()
    set_role(PLAIN, True)
    sign_in(client, verifier, ADMIN)
    removal = client.delete("/api/admin/users/A@X.COM", headers=HEADERS)
    assert removal.status_code == 409
    assert removal.json()["error"]["code"] == "SELF_CHANGE"
    demotion = client.put("/api/admin/users/A@X.com/admin", json={"is_admin": False}, headers=HEADERS)
    assert demotion.status_code == 409
    assert demotion.json()["error"]["code"] == "SELF_CHANGE"
    assert roles(store) == [(ADMIN, True), (PLAIN, True)]


def test_the_sole_administrator_removing_themselves_gets_self_change() -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.delete(f"/api/admin/users/{ADMIN}", headers=HEADERS)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "SELF_CHANGE"
    assert roles(store) == [(ADMIN, True), (PLAIN, False)]
    assert store.recent_audit() == []


@pytest.mark.parametrize("call", ["remove", "revoke"])
def test_a_last_admin_refusal_from_the_store_is_409(
    call: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AccessError("LAST_ADMIN", "There must be at least one administrator.")

    monkeypatch.setattr(ReportStore, "remove_user", refuse)
    monkeypatch.setattr(ReportStore, "set_admin", refuse)
    client, verifier, _ = api()
    sign_in(client, verifier, ADMIN)
    if call == "remove":
        resp = client.delete(f"/api/admin/users/{PLAIN}", headers=HEADERS)
    else:
        resp = client.put(
            f"/api/admin/users/{PLAIN}/admin", json={"is_admin": False}, headers=HEADERS
        )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "LAST_ADMIN"
    assert resp.json()["error"]["message"] == "There must be at least one administrator."


def test_each_action_is_recorded() -> None:
    client, verifier, _ = api()
    add_plain_users("c@x.com", "d@x.com")
    set_role("d@x.com", True)
    sign_in(client, verifier, ADMIN)
    assert client.delete("/api/admin/users/c@x.com", headers=HEADERS).status_code == 200
    grant = client.put(f"/api/admin/users/{PLAIN}/admin", json={"is_admin": True}, headers=HEADERS)
    assert grant.status_code == 200
    revoke = client.put(
        "/api/admin/users/d@x.com/admin", json={"is_admin": False}, headers=HEADERS
    )
    assert revoke.status_code == 200
    shown = client.get("/api/admin/audit").json()["entries"]
    assert [(e["actor"], e["action"], e["target"]) for e in shown] == [
        (ADMIN, "revoke_admin", "d@x.com"),
        (ADMIN, "grant_admin", PLAIN),
        (ADMIN, "remove", "c@x.com"),
    ]


@pytest.mark.parametrize("method", ["delete", "put"])
def test_the_new_writes_need_a_session_an_administrator_and_the_csrf_header(method: str) -> None:
    client, verifier, store = api()
    url = f"/api/admin/users/{PLAIN}" + ("/admin" if method == "put" else "")
    body = {"json": {"is_admin": True}} if method == "put" else {}

    anonymous = client.request(method, url, headers=HEADERS, **body)
    assert anonymous.status_code == 401

    sign_in(client, verifier, PLAIN)
    plain = client.request(method, url, headers=HEADERS, **body)
    assert plain.status_code == 403
    assert plain.json()["error"]["code"] == "FORBIDDEN"
    assert client.get("/api/me").status_code == 200

    sign_in(client, verifier, ADMIN)
    no_header = client.request(method, url, **body)
    assert no_header.status_code == 403
    assert no_header.json()["error"]["code"] == "CSRF"
    assert roles(store) == [(ADMIN, True), (PLAIN, False)]
    assert store.recent_audit() == []


@pytest.mark.parametrize("how", ["remove", "revoke"])
def test_two_administrators_cannot_take_each_other_off_at_once(
    how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, verifier, store = api()
    set_role(PLAIN, True)
    second = other_client(first)
    sign_in(first, verifier, ADMIN)
    sign_in(second, verifier, PLAIN)

    # Hold both requests inside the handler, after authentication, until both have arrived,
    # so neither can be refused for the other's change having already landed.
    barrier = threading.Barrier(2)
    method = "remove_user" if how == "remove" else "set_admin"
    real = getattr(ReportStore, method)

    def together(self: ReportStore, *args: Any, **kwargs: Any) -> Any:
        barrier.wait(timeout=10)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(ReportStore, method, together)

    def take_off(client: TestClient, target: str) -> Response:
        if how == "remove":
            return client.delete(f"/api/admin/users/{target}", headers=HEADERS)
        return client.put(
            f"/api/admin/users/{target}/admin", json={"is_admin": False}, headers=HEADERS
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(take_off, first, PLAIN)
        two = pool.submit(take_off, second, ADMIN)
        results = [one.result(timeout=30), two.result(timeout=30)]

    assert sorted(r.status_code for r in results) == [200, 409]
    [refused] = [r for r in results if r.status_code == 409]
    assert refused.json()["error"]["code"] == "LAST_ADMIN"
    assert sum(1 for u in store.users() if u.is_admin) == 1
    assert len(store.recent_audit()) == 1


def test_a_removed_persons_reports_and_watchlist_return_when_added_again() -> None:
    client, verifier, store = api()
    store.save(saved("mine", "ticker", PLAIN))
    assert store.watch(PLAIN, "AAPL", NOW, 10)
    person = other_client(client)
    sign_in(person, verifier, PLAIN)
    before = person.get("/api/reports").json()
    assert "mine" in [r["id"] for r in before["reports"]]

    sign_in(client, verifier, ADMIN)
    assert client.delete(f"/api/admin/users/{PLAIN}", headers=HEADERS).status_code == 200
    assert person.get("/api/reports").status_code == 401
    assert person.get("/api/watchlist").status_code == 401

    assert client.post("/api/admin/users", json={"email": PLAIN}, headers=HEADERS).status_code == 201
    sign_in(person, verifier, PLAIN)
    assert person.get("/api/reports").json() == before
    symbols_back = [s["symbol"] for s in person.get("/api/watchlist").json()["symbols"]]
    assert symbols_back == ["AAPL"]


def started(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> list[str]:
    """Start the app as the server does; return the warnings it logged at startup."""
    for name, value in {**ENV, "MIDAS_WEB_DATABASE_URL": database_url()}.items():
        monkeypatch.setenv(name, value)
    with caplog.at_level(logging.WARNING):
        create_app_from_env()
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def test_startup_warns_once_when_the_list_has_nobody_who_administers(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    warnings = started(monkeypatch, caplog)
    assert len(warnings) == 1
    assert "python -m midas_web.core.users grant-admin" in warnings[0]
    assert "@" not in warnings[0].replace("<email>", "")
    assert ADMIN not in caplog.text and PLAIN not in caplog.text


def test_startup_is_quiet_when_an_administrator_exists(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    make_store("default")
    set_role(ADMIN, True)
    assert started(monkeypatch, caplog) == []


def test_startup_with_an_empty_list_gives_only_the_empty_list_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with psycopg.connect(database_url(), connect_timeout=5) as db:
        db.execute("DELETE FROM allowed_users")
    warnings = started(monkeypatch, caplog)
    assert len(warnings) == 1
    assert "allow list is empty" in warnings[0] and "grant-admin" not in warnings[0]


def test_recovery_with_zero_administrators_by_grant_admin() -> None:
    client, verifier, _ = api(admin=False)
    sign_in(client, verifier, PLAIN)
    assert client.get("/api/admin/users").status_code == 403
    assert users.main(["grant-admin", PLAIN], {"MIDAS_WEB_DATABASE_URL": database_url()}) == 0
    assert client.get("/api/admin/users").status_code == 200
