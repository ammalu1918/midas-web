"""Google OIDC sign-in (authorization code + PKCE + state + nonce) and session routes."""

import base64
import hashlib
import hmac
import logging
import secrets
import time
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx
from authlib.jose import JsonWebKey, JsonWebToken
from authlib.jose.errors import JoseError
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import EMAIL_KEY, _session, require_csrf
from midas_web.core.config import Settings
from midas_web.core.store import ReportStore

log = logging.getLogger(__name__)

AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
PENDING_KEY = "oidc_pending"
LEEWAY_SECONDS = 60


class OidcError(Exception):
    """Code exchange or id_token verification failed (details are never exposed)."""


class OidcVerifier(Protocol):
    def authorization_url(
        self, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str: ...

    async def exchange(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> dict[str, Any]: ...


class GoogleOidcVerifier:
    """Real verifier: exchanges the code at Google and validates the id_token."""

    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http = http or httpx.AsyncClient(timeout=10.0)

    async def aclose(self) -> None:
        await self._http.aclose()

    def authorization_url(
        self, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        query = urlencode(
            {
                "client_id": self._settings.google_client_id,
                "response_type": "code",
                "scope": "openid email",
                "redirect_uri": redirect_uri,
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{AUTHORIZATION_ENDPOINT}?{query}"

    async def exchange(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> dict[str, Any]:
        try:
            return await self._exchange(code, code_verifier, redirect_uri)
        except (httpx.HTTPError, JoseError, KeyError, ValueError, TypeError) as exc:
            raise OidcError("verification failed") from exc

    async def _exchange(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> dict[str, Any]:
        resp = await self._http.post(
            TOKEN_ENDPOINT,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
                "client_id": self._settings.google_client_id,
                "client_secret": self._settings.google_client_secret,
            },
        )
        resp.raise_for_status()
        id_token = resp.json()["id_token"]
        jwks = (await self._http.get(JWKS_URI)).raise_for_status().json()
        claims = JsonWebToken(["RS256"]).decode(id_token, JsonWebKey.import_key_set(jwks))
        now = int(time.time())
        if claims.get("iss") not in ISSUERS:
            raise ValueError("bad issuer")
        aud = claims.get("aud")
        auds = aud if isinstance(aud, list) else [aud]
        if self._settings.google_client_id not in auds:
            raise ValueError("bad audience")
        exp = claims.get("exp")
        if not isinstance(exp, int) or exp + LEEWAY_SECONDS < now:
            raise ValueError("expired")
        return dict(claims)


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_router(settings: Settings, verifier: OidcVerifier) -> APIRouter:
    router = APIRouter()
    base = settings.base_url.rstrip("/")
    redirect_uri = f"{base}/auth/callback"

    def back(error: str | None = None) -> RedirectResponse:
        suffix = f"?error={error}" if error else ""
        return RedirectResponse(f"{base}/{suffix}", status_code=302)

    @router.get("/auth/login")
    async def login(request: Request) -> RedirectResponse:
        request.session.clear()
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        request.session[PENDING_KEY] = {
            "state": state,
            "nonce": nonce,
            "verifier": code_verifier,
        }
        url = verifier.authorization_url(
            state, nonce, _pkce_challenge(code_verifier), redirect_uri
        )
        return RedirectResponse(url, status_code=302)

    @router.get("/auth/callback")
    async def callback(
        request: Request, code: str = "", state: str = ""
    ) -> RedirectResponse:
        pending = request.session.pop(PENDING_KEY, None)
        request.session.pop(EMAIL_KEY, None)
        if (
            not isinstance(pending, dict)
            or not code
            or not state
            or not hmac.compare_digest(str(pending.get("state", "")).encode(), state.encode())
        ):
            return back("login_failed")
        try:
            claims = await verifier.exchange(code, pending["verifier"], redirect_uri)
        except OidcError:
            log.warning("OIDC code exchange or verification failed")
            return back("login_failed")
        claim_nonce = claims.get("nonce")
        email = claims.get("email")
        if (
            not isinstance(claim_nonce, str)
            or not hmac.compare_digest(claim_nonce, pending["nonce"])
            or claims.get("email_verified") is not True
            or not isinstance(email, str)
            or not email
        ):
            return back("login_failed")
        email = email.strip().lower()
        users: ReportStore = request.app.state.users
        if not await run_in_threadpool(users.is_allowed, email):
            return back("not_allowed")
        request.session[EMAIL_KEY] = email
        return back()

    @router.post("/auth/logout", dependencies=[Depends(require_csrf)])
    async def logout(request: Request) -> Response:
        request.session.clear()
        return Response(status_code=204)

    @router.get("/api/me")
    def me(request: Request) -> dict[str, str | bool]:
        email, is_admin = _session(request)
        return {"email": email, "is_admin": is_admin}

    return router
