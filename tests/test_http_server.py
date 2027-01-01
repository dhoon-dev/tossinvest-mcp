from __future__ import annotations

import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from pytest_httpx import HTTPXMock
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from tossinvest_mcp.config import TossInvestMCPServerConfig
from tossinvest_mcp.errors import TossInvestMCPConfigError
from tossinvest_mcp.oauth import (
    JWTBearerTokenVerifier,
    OAuthResourceServerConfig,
    create_mcp_resource_server_auth,
)
from tossinvest_mcp.server_http import (
    HTTPServerConfig,
    TrustedForwardedHeadersMiddleware,
    create_http_app,
)

from .conftest import asgi_client, lifespan_asgi_client

ISSUER_URL = "https://auth.example.com"
JWKS_URI = f"{ISSUER_URL}/.well-known/jwks.json"
RESOURCE_URL = "https://mcp.example.com/mcp"
KEY_ID = "test-key"


async def test_http_bearer_token_protects_mcp_route() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(bearer_token="secret"),
    )

    async with lifespan_asgi_client(app) as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        )

    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized"}


async def test_http_bearer_token_does_not_protect_healthz() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(bearer_token="secret"),
    )

    async with lifespan_asgi_client(app) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200


async def test_mcp_route_reaches_fastmcp_app_when_unprotected() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(),
    )

    async with lifespan_asgi_client(app, follow_redirects=False) as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert response.status_code != 404


async def test_oauth_protected_resource_metadata_is_exposed() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(
            oauth=OAuthResourceServerConfig(
                issuer_url=ISSUER_URL,
                resource_url=RESOURCE_URL,
                jwks_uri=JWKS_URI,
                required_scopes=("tossinvest:read",),
            )
        ),
    )

    async with lifespan_asgi_client(app) as client:
        response = await client.get("/.well-known/oauth-protected-resource/mcp")

    assert response.status_code == 200
    assert response.json() == {
        "resource": RESOURCE_URL,
        "authorization_servers": [f"{ISSUER_URL}/"],
        "scopes_supported": ["tossinvest:read"],
        "bearer_methods_supported": ["header"],
    }


async def test_oauth_metadata_includes_live_order_scopes_when_enabled() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig(
            "client-id",
            "client-secret",
            enable_live_orders=True,
            live_order_required_scopes=("tossinvest:trade",),
        ),
        HTTPServerConfig(
            oauth=OAuthResourceServerConfig(
                issuer_url=ISSUER_URL,
                resource_url=RESOURCE_URL,
                jwks_uri=JWKS_URI,
                required_scopes=("tossinvest:read",),
            )
        ),
    )

    async with lifespan_asgi_client(app) as client:
        response = await client.get("/.well-known/oauth-protected-resource/mcp")

    assert response.status_code == 200
    assert response.json()["scopes_supported"] == ["tossinvest:read", "tossinvest:trade"]


def test_http_rejects_stdio_live_order_authorization() -> None:
    with pytest.raises(TossInvestMCPConfigError, match="STDIO"):
        create_http_app(
            TossInvestMCPServerConfig(
                "client-id",
                "client-secret",
                enable_live_orders=True,
                allow_stdio_live_orders=True,
            ),
            HTTPServerConfig(),
        )


def test_create_mcp_resource_server_auth_returns_fastmcp_inputs() -> None:
    config = OAuthResourceServerConfig(
        issuer_url=ISSUER_URL,
        resource_url=RESOURCE_URL,
        jwks_uri=JWKS_URI,
        required_scopes=("tossinvest:read",),
    )

    mcp_auth = create_mcp_resource_server_auth(config)

    assert mcp_auth.auth_settings == config.auth_settings()
    assert mcp_auth.auth_settings.validate_token_resource is False
    assert isinstance(mcp_auth.token_verifier, JWTBearerTokenVerifier)


async def test_oauth_protects_mcp_route() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(
            oauth=OAuthResourceServerConfig(
                issuer_url=ISSUER_URL,
                resource_url=RESOURCE_URL,
                jwks_uri=JWKS_URI,
                required_scopes=("tossinvest:read",),
            )
        ),
    )

    async with lifespan_asgi_client(app) as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert response.status_code == 401
    assert response.json()["error"] == "invalid_token"
    assert (
        'resource_metadata="https://mcp.example.com/.well-known/oauth-protected-resource/mcp"'
        in response.headers["www-authenticate"]
    )


@pytest.mark.parametrize(
    ("audiences", "audience", "scope", "expected_status"),
    [
        ((), RESOURCE_URL, "tossinvest:read", 200),
        ((), "https://other.example.com/mcp", "tossinvest:read", 401),
        (("api://tossinvest",), "api://tossinvest", "tossinvest:read", 200),
        (("api://tossinvest",), RESOURCE_URL, "tossinvest:read", 401),
        ((), RESOURCE_URL, "profile", 403),
    ],
)
async def test_oauth_enforces_jwt_audience_and_scope(
    httpx_mock: HTTPXMock,
    audiences: tuple[str, ...],
    audience: str,
    scope: str,
    expected_status: int,
) -> None:
    private_key = _rsa_private_key()
    httpx_mock.add_response(method="GET", url=JWKS_URI, json=_jwks(private_key))
    oauth = OAuthResourceServerConfig(
        issuer_url=ISSUER_URL,
        resource_url=RESOURCE_URL,
        jwks_uri=JWKS_URI,
        audiences=audiences,
        required_scopes=("tossinvest:read",),
    )
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(oauth=oauth),
    )
    token = _jwt(private_key, audience=audience, scope=scope)
    async with lifespan_asgi_client(app) as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={
                "Accept": "application/json, text/event-stream",
                "Authorization": f"Bearer {token}",
            },
        )

    assert response.status_code == expected_status
    if expected_status == 401:
        assert response.json()["error"] == "invalid_token"
    elif expected_status == 403:
        assert response.json()["error"] == "insufficient_scope"


@pytest.mark.asyncio
async def test_jwt_bearer_token_verifier_accepts_allowed_email(httpx_mock: HTTPXMock) -> None:
    private_key = _rsa_private_key()
    httpx_mock.add_response(method="GET", url=JWKS_URI, json=_jwks(private_key))
    verifier = JWTBearerTokenVerifier(
        OAuthResourceServerConfig(
            issuer_url=ISSUER_URL,
            resource_url=RESOURCE_URL,
            jwks_uri=JWKS_URI,
            required_scopes=("tossinvest:read",),
            allowed_emails=("owner@example.com",),
        )
    )

    access_token = await verifier.verify_token(
        _jwt(private_key, scope="profile tossinvest:read", email="owner@example.com")
    )

    assert access_token is not None
    assert access_token.client_id == "chatgpt"
    assert access_token.scopes == ["profile", "tossinvest:read"]
    assert access_token.subject == "owner"


@pytest.mark.asyncio
async def test_jwt_bearer_token_verifier_matches_allowed_email_case_insensitively(
    httpx_mock: HTTPXMock,
) -> None:
    private_key = _rsa_private_key()
    httpx_mock.add_response(method="GET", url=JWKS_URI, json=_jwks(private_key))
    verifier = JWTBearerTokenVerifier(
        OAuthResourceServerConfig(
            issuer_url=ISSUER_URL,
            resource_url=RESOURCE_URL,
            jwks_uri=JWKS_URI,
            required_scopes=("tossinvest:read",),
            allowed_emails=("owner@example.com",),
        )
    )

    access_token = await verifier.verify_token(
        _jwt(private_key, scope="profile tossinvest:read", email="Owner@Example.com")
    )

    assert access_token is not None
    assert access_token.subject == "owner"


@pytest.mark.asyncio
async def test_jwt_bearer_token_verifier_uses_provided_http_client() -> None:
    private_key = _rsa_private_key()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_jwks(private_key))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        verifier = JWTBearerTokenVerifier(
            OAuthResourceServerConfig(
                issuer_url=ISSUER_URL,
                resource_url=RESOURCE_URL,
                jwks_uri=JWKS_URI,
                required_scopes=("tossinvest:read",),
            ),
            http_client=http_client,
        )

        access_token = await verifier.verify_token(_jwt(private_key))

    assert access_token is not None
    assert [request.url for request in requests] == [httpx.URL(JWKS_URI)]


async def test_origin_validation_rejects_untrusted_origin() -> None:
    app = create_http_app(
        TossInvestMCPServerConfig("client-id", "client-secret"),
        HTTPServerConfig(allowed_origins=("https://trusted.example",)),
    )

    async with lifespan_asgi_client(app) as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Origin": "https://evil.example"},
        )

    assert response.status_code == 403
    assert response.json() == {"error": "forbidden_origin"}


async def test_forwarded_headers_apply_only_for_trusted_proxy() -> None:
    async def endpoint(request: Request) -> JSONResponse:
        return JSONResponse({"scheme": request.url.scheme, "host": request.url.hostname})

    app = Starlette(routes=[Route("/", endpoint)])
    wrapped = TrustedForwardedHeadersMiddleware(app, trusted_proxies=("10.0.0.0/8",))

    async with asgi_client(wrapped) as client:
        response = await client.get(
            "/",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "public.example",
            },
        )

    assert response.json() == {"scheme": "http", "host": "testserver"}


async def test_forwarded_headers_apply_for_trusted_proxy() -> None:
    async def endpoint(request: Request) -> JSONResponse:
        return JSONResponse({"scheme": request.url.scheme, "host": request.url.hostname})

    app = Starlette(routes=[Route("/", endpoint)])
    wrapped = TrustedForwardedHeadersMiddleware(app, trusted_proxies=("10.0.0.0/8",))

    async with asgi_client(wrapped, client=("10.1.2.3", 50000)) as client:
        response = await client.get(
            "/",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "public.example",
            },
        )

    assert response.json() == {"scheme": "https", "host": "public.example"}


def _rsa_private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwks(private_key: rsa.RSAPrivateKey) -> dict[str, object]:
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk.update({"kid": KEY_ID, "alg": "RS256"})
    return {"keys": [public_jwk]}


def _jwt(
    private_key: rsa.RSAPrivateKey,
    *,
    audience: str = RESOURCE_URL,
    scope: str = "tossinvest:read",
    email: str = "owner@example.com",
) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": ISSUER_URL,
            "aud": audience,
            "sub": "owner",
            "azp": "chatgpt",
            "email": email,
            "scope": scope,
            "iat": now,
            "exp": now + 300,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": KEY_ID},
    )
