"""Administrator role on every request, /api/me is_admin, and the read-only admin endpoints."""

import psycopg
import pytest
from conftest import database_url, make_store
from fastapi.testclient import TestClient
from midas_web.config import Settings
from midas_web.jobs import JobService
from midas_web.main import create_app
from midas_web.store import ReportStore
from test_auth import ENV, FakeVerifier
from test_jobs import FakeClient
from test_reports_api import HEADERS, sign_in

ADMIN = "a@x.com"
PLAIN = "b@x.com"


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


@pytest.mark.parametrize("body", [{}, {"email": 5}, {"email": "n@x.com", "is_admin": "maybe"}])
def test_add_with_a_malformed_body_is_422(body: dict[str, object]) -> None:
    client, verifier, store = api()
    sign_in(client, verifier, ADMIN)
    resp = client.post("/api/admin/users", json=body, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert emails(store) == [ADMIN, PLAIN]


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
