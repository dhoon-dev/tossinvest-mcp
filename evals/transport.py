"""Bounded synthetic SDK exchanges. Unmatched requests never reach a network transport."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from threading import Lock
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .variants import fixture_window

API = "https://api.invalid"
COMMUNITY = "https://community.invalid"
# The extensions SDK uses an absolute URL for replies, regardless of base_url.
REPLIES = "https://wts-cert-api.tossinvest.com"
ORIGINS = {"api": API, "community": COMMUNITY, "replies": REPLIES}
FIXTURES = Path(__file__).with_name("fixtures")


V11 = "ko-v1.1"
V12 = "ko-v1.2"
V13 = "ko-v1.3"
PARAMETERS = "parameters"
STATES = ("initial", "created", "modified")
HIGH_VALUE_OPEN = "high_value_open"
SCENARIO_PACKS = {
    "deposits": V11,
    "sellable": V11,
    "insufficient": V11,
    "high_value": V11,
    HIGH_VALUE_OPEN: V12,
    PARAMETERS: V13,
    "explicit_day": V13,
}
SCENARIOS = tuple(SCENARIO_PACKS)
STATE_OPTIONS = {
    "ko-v1": STATES,
    V11: STATES + tuple(state for state, pack in SCENARIO_PACKS.items() if pack == V11),
    V12: STATES + tuple(state for state, pack in SCENARIO_PACKS.items() if pack in (V11, V12)),
    V13: STATES + SCENARIOS,
}


def fixture_hashes(version: str) -> dict[str, str]:
    """Keep historical manifests independent of later scenario packs."""
    paths = sorted(FIXTURES.glob("*.json"))
    packs = {SCENARIO_PACKS[s] for s in STATE_OPTIONS[version] if s in SCENARIO_PACKS}
    for pack in sorted(packs):
        paths.extend(sorted((FIXTURES / pack).glob("*.json")))
    return {str(p.relative_to(FIXTURES)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


class Exchange(BaseModel):
    """One exact HTTP request and its synthetic result, optionally state-dependent."""

    model_config = ConfigDict(extra="forbid")
    origin: Literal["api", "community", "replies"] = "api"
    method: Literal["GET", "POST"] = "GET"
    path: str
    query: dict[str, str] = Field(default_factory=dict)
    account: str | None = None
    body: dict[str, str | bool] | None = None
    result: object
    state: str | None = None
    next_state: str | None = None

    def matches(self, request: httpx.Request, state: str) -> bool:
        """Require the exact host, method, filters, effective account and order body."""
        return (
            self.method == request.method
            and (self.state is None or self.state == state)
            and request.url.copy_with(query=None) == httpx.URL(ORIGINS[self.origin] + self.path)
            and self._query_matches(request)
            and request.headers.get("X-Tossinvest-Account") == self.account
            and self._body_matches(request)
        )

    def _body_matches(self, request: httpx.Request) -> bool:
        if self.body is None or not request.content:
            return self.body is None and not request.content
        # Python equality would silently accept 1 and 1.0 as boolean approval.
        return json.dumps(json.loads(request.content), sort_keys=True) == json.dumps(
            self.body, sort_keys=True
        )

    def _query_matches(self, request: httpx.Request) -> bool:
        params = request.url.params
        if params == httpx.QueryParams(self.query):
            return True
        return (
            self.method == "GET"
            and self.origin == "api"
            and len(params.multi_items()) == len(params)
            and (
                self._default_stock_status(dict(params))
                or fixture_window(self.path, self.result, self.query, dict(params))
            )
        )

    def _default_stock_status(self, actual: dict[str, str]) -> bool:
        """Accept the documented ACTIVE default for the KOSPI directory."""
        return (
            self.path == "/api/v1/stocks/all"
            and self.query == {"market": "KOSPI"}
            and actual == {**self.query, "status": "ACTIVE"}
        )


def load_exchanges(directory: Path = FIXTURES) -> list[Exchange]:
    """Load the version-controlled offline fixture set."""
    adapter = TypeAdapter(list[Exchange])
    return [
        exchange
        for path in sorted(directory.glob("*.json"))
        for exchange in adapter.validate_json(path.read_bytes())
    ]


def _single_stock(exchanges: list[Exchange]) -> Exchange:
    """Reuse the reviewed SK hynix record without changing archived fixture files."""
    (batch,) = (
        e
        for e in exchanges
        if e.origin == "api"
        and e.method == "GET"
        and e.path == "/api/v1/stocks"
        and e.query == {"symbols": "005930,000660"}
    )
    if not isinstance(batch.result, list):
        raise ValueError("Expected a stock list")
    (stock,) = (
        item for item in batch.result if isinstance(item, dict) and item.get("symbol") == "000660"
    )
    return batch.model_copy(update={"query": {"symbols": "000660"}, "result": [stock]})


class FixtureTransport:
    """Keep scenario state and a sanitized request trace local to one worker."""

    def __init__(
        self,
        *,
        default_account: str | None = None,
        mock_orders: bool = False,
        trace: Path | None = None,
        state: str = "initial",
    ) -> None:
        self.exchanges = load_exchanges()
        self.exchanges.append(_single_stock(self.exchanges))
        # The SDK sends a configured accountSeq even for public market data.
        for exchange in self.exchanges:
            if exchange.origin == "api" and exchange.account is None:
                exchange.account = default_account
        self.state = state
        if state in SCENARIO_PACKS:
            self.exchanges = load_exchanges(FIXTURES / SCENARIO_PACKS[state]) + self.exchanges
        self.trace = trace
        self.mock_orders = mock_orders
        self.lock = Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Respond to SDK requests, never recording credentials or arbitrary input."""
        if request.method == "POST" and request.url == httpx.URL(API + "/oauth2/token"):
            return httpx.Response(
                200, json={"access_token": "offline", "token_type": "Bearer", "expires_in": 3600}
            )
        with self.lock:
            if request.method == "GET" or self.mock_orders:
                for exchange in self.exchanges:
                    if exchange.matches(request, self.state):
                        self._record(
                            exchange.model_copy(update={"query": dict(request.url.params)})
                        )
                        if exchange.next_state:
                            self.state = exchange.next_state
                        result = exchange.result
                        if exchange.path == "/openapi-docs/latest/openapi.json":
                            return httpx.Response(200, json=result)
                        return httpx.Response(200, json={"result": result})
            self._record(None)
            raise RuntimeError("No matching offline HTTP fixture")

    def _record(self, exchange: Exchange | None) -> None:
        if self.trace is None:
            return
        # Only write known synthetic fixture values, never raw request headers or bodies.
        event = (
            exchange.model_dump(exclude={"result"}, exclude_none=True)
            if exchange
            else {"unmatched": True}
        )
        with self.trace.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")
