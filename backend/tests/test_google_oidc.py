"""GoogleOidcVerifier against a mocked Google (no network), RSA-signed tokens."""

import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from authlib.jose import JsonWebKey, JsonWebToken
from midas_web.core.auth import JWKS_URI, TOKEN_ENDPOINT, GoogleOidcVerifier, OidcError
from midas_web.core.config import Settings

CLIENT_ID = "client-123.apps.googleusercontent.com"
REDIRECT = "https://midas.example.com/auth/callback"

KEY = JsonWebKey.generate_key("RSA", 2048, is_private=True, options={"kid": "k1"})
OTHER_KEY = JsonWebKey.generate_key("RSA", 2048, is_private=True, options={"kid": "k1"})
JWKS = {"keys": [KEY.as_dict(is_private=False)]}

SETTINGS = Settings(
    google_client_id=CLIENT_ID,
    google_client_secret="secret",
    session_secret="s" * 32,
    database_url="postgresql://localhost/unused",
    base_url="https://midas.example.com",
)


def make_token(key: Any = KEY, **overrides: Any) -> str:
    claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "exp": int(time.time()) + 600,
        "iat": int(time.time()),
        "nonce": "n1",
        "email": "a@example.com",
        "email_verified": True,
    }
    claims.update(overrides)
    token = JsonWebToken(["RS256"]).encode({"alg": "RS256", "kid": "k1"}, claims, key)
    return token.decode("ascii")


def verifier(token_response: httpx.Response) -> GoogleOidcVerifier:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == TOKEN_ENDPOINT:
            return token_response
        if str(request.url) == JWKS_URI:
            return httpx.Response(200, json=JWKS)
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return GoogleOidcVerifier(SETTINGS, client)


def with_token(token: str) -> GoogleOidcVerifier:
    return verifier(httpx.Response(200, json={"id_token": token}))


async def test_valid_token_returns_claims() -> None:
    claims = await with_token(make_token()).exchange("code", "ver", REDIRECT)
    assert claims["email"] == "a@example.com"
    assert claims["nonce"] == "n1"


async def test_audience_list_containing_client_id_is_accepted() -> None:
    token = make_token(aud=["other", CLIENT_ID])
    claims = await with_token(token).exchange("code", "ver", REDIRECT)
    assert claims["email_verified"] is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "https://evil.example.com"},
        {"aud": "someone-else"},
        {"exp": int(time.time()) - 3600},
        {"exp": "9999999999"},
        {"exp": float(int(time.time()) + 600) + 0.5},
        {"exp": None},
    ],
    ids=["iss", "aud", "expired", "exp-string", "exp-float", "exp-null"],
)
async def test_bad_claims_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(OidcError):
        await with_token(make_token(**overrides)).exchange("code", "ver", REDIRECT)


async def test_bad_signature_is_rejected() -> None:
    with pytest.raises(OidcError):
        await with_token(make_token(key=OTHER_KEY)).exchange("code", "ver", REDIRECT)


async def test_token_endpoint_400_is_rejected() -> None:
    v = verifier(httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(OidcError):
        await v.exchange("code", "ver", REDIRECT)


async def test_missing_id_token_is_rejected() -> None:
    v = verifier(httpx.Response(200, json={"access_token": "x"}))
    with pytest.raises(OidcError):
        await v.exchange("code", "ver", REDIRECT)


def test_authorization_url_parameters() -> None:
    url = GoogleOidcVerifier(SETTINGS).authorization_url("st", "no", "chal", REDIRECT)
    parsed = urlparse(url)
    q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == (
        "https://accounts.google.com/o/oauth2/v2/auth"
    )
    assert q["code_challenge_method"] == "S256"
    assert q["code_challenge"] == "chal"
    assert q["state"] == "st"
    assert q["nonce"] == "no"
    assert q["redirect_uri"] == REDIRECT
    assert q["client_id"] == CLIENT_ID
    assert q["response_type"] == "code"
