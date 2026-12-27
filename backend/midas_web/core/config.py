"""Environment-driven settings, validated at startup."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

REQUIRED = (
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "MIDAS_WEB_SESSION_SECRET",
    "MIDAS_WEB_DATABASE_URL",
    "MIDAS_WEB_BASE_URL",
)
MIN_SESSION_SECRET_LENGTH = 32


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    google_client_id: str = field(repr=False)
    google_client_secret: str = field(repr=False)
    session_secret: str = field(repr=False)
    database_url: str = field(repr=False)  # holds the password
    base_url: str
    a2a_url: str = "http://127.0.0.1:9999/"
    a2a_token: str | None = field(default=None, repr=False)
    polygon_api_key: str | None = field(default=None, repr=False)
    midas_dir: str | None = None  # the midas checkout, for the weekly report

    def environment(self) -> str:
        """`prod` once the base URL is https (as deploy/env.example sets it), else `dev`."""
        return "prod" if self.base_url.lower().startswith("https") else "dev"

    def __post_init__(self) -> None:
        if len(self.session_secret) < MIN_SESSION_SECRET_LENGTH:
            raise ConfigError(
                "MIDAS_WEB_SESSION_SECRET must be at least "
                f"{MIN_SESSION_SECRET_LENGTH} characters"
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        missing = [n for n in REQUIRED if not env.get(n, "").strip()]
        if missing:
            raise ConfigError(
                "Missing required environment variable(s): " + ", ".join(missing)
            )
        return cls(
            google_client_id=env["GOOGLE_CLIENT_ID"],
            google_client_secret=env["GOOGLE_CLIENT_SECRET"],
            session_secret=env["MIDAS_WEB_SESSION_SECRET"],
            database_url=env["MIDAS_WEB_DATABASE_URL"].strip(),
            base_url=env["MIDAS_WEB_BASE_URL"],
            a2a_url=env.get("MIDAS_A2A_URL", "").strip() or cls.a2a_url,
            a2a_token=env.get("MIDAS_A2A_TOKEN", "").strip() or None,
            polygon_api_key=env.get("POLYGON_API_KEY", "").strip() or None,
            midas_dir=env.get("MIDAS_WEB_MIDAS_DIR", "").strip() or None,
        )
