import importlib.metadata

import pytest
from fastapi.testclient import TestClient
from midas_web.core.config import ConfigError, Settings
from midas_web.main import create_app

ENV = {
    "GOOGLE_CLIENT_ID": "cid",
    "GOOGLE_CLIENT_SECRET": "csecret",
    "MIDAS_WEB_SESSION_SECRET": "s" * 32,
    "MIDAS_WEB_DATABASE_URL": "set per test by conftest",
    "MIDAS_WEB_BASE_URL": "http://localhost:8000",
}


def test_health_is_open() -> None:
    client = TestClient(create_app(Settings.from_env(ENV)))
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert set(body) == {"status", "version"}


def test_health_reports_a_version() -> None:
    client = TestClient(create_app(Settings.from_env(ENV)))
    version = client.get("/api/health").json()["version"]
    assert isinstance(version, str)
    assert version


def test_health_version_matches_installed_package() -> None:
    client = TestClient(create_app(Settings.from_env(ENV)))
    assert client.get("/api/health").json()["version"] == importlib.metadata.version("midas-web")


def test_health_version_unknown_when_package_metadata_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing(_: str) -> str:
        raise importlib.metadata.PackageNotFoundError

    monkeypatch.setattr("midas_web.main.version", missing)
    client = TestClient(create_app(Settings.from_env(ENV)))
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": "unknown"}


def test_settings_defaults_and_normalisation() -> None:
    s = Settings.from_env(ENV)
    assert s.database_url == ENV["MIDAS_WEB_DATABASE_URL"]
    assert s.database_url not in repr(s)  # it holds the password
    assert s.a2a_url == "http://127.0.0.1:9999/"
    assert s.a2a_token is None


@pytest.mark.parametrize("name", sorted(ENV))
def test_missing_required_names_variable(name: str) -> None:
    env = {k: v for k, v in ENV.items() if k != name}
    with pytest.raises(ConfigError) as exc:
        Settings.from_env(env)
    assert name in str(exc.value)


def test_error_never_contains_secret_values() -> None:
    env = {k: v for k, v in ENV.items() if k != "GOOGLE_CLIENT_ID"}
    with pytest.raises(ConfigError) as exc:
        Settings.from_env(env)
    assert "csecret" not in str(exc.value)
    assert "s" * 32 not in str(exc.value)


def test_short_session_secret_rejected() -> None:
    env = {**ENV, "MIDAS_WEB_SESSION_SECRET": "s" * 31}
    with pytest.raises(ConfigError) as exc:
        Settings.from_env(env)
    assert "MIDAS_WEB_SESSION_SECRET" in str(exc.value)
    assert "32" in str(exc.value)
    assert "s" * 31 not in str(exc.value)


def test_session_secret_of_32_chars_accepted() -> None:
    Settings.from_env({**ENV, "MIDAS_WEB_SESSION_SECRET": "s" * 32})


def test_direct_settings_with_short_secret_rejected() -> None:
    with pytest.raises(ConfigError) as exc:
        Settings(
            google_client_id="cid",
            google_client_secret="csecret",
            session_secret="s" * 31,
            database_url="postgresql://localhost/x",
            base_url="http://localhost:8000",
        )
    assert "MIDAS_WEB_SESSION_SECRET" in str(exc.value)
    assert "s" * 31 not in str(exc.value)


def test_env_example_secret_placeholder_fails_until_set() -> None:
    from pathlib import Path

    values = dict(
        line.split("=", 1)
        for line in (Path(__file__).parents[1] / ".env.example").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    with pytest.raises(ConfigError):
        Settings.from_env({**ENV, "MIDAS_WEB_SESSION_SECRET": values["MIDAS_WEB_SESSION_SECRET"]})
