# tossinvest-mcp

MCP server for the unofficial TossInvest OpenAPI Python SDK.

This project is not affiliated with, endorsed by, or maintained by Toss Securities.
Verify all behavior against the official API documentation before using this server in
production. The server exposes read-only tools by default. The server does not provide
investment advice. Live order tools are available only through explicit opt-in.

## Purpose

`tossinvest-openapi` provides the SDK used by this server. This repository provides
a production-oriented MCP layer for ChatGPT Apps/Connectors and Codex,
including Streamable HTTP at `/mcp`, while keeping a STDIO entrypoint for local
Codex usage.

This repository does not vendor or reimplement the SDK. It depends on
`tossinvest-openapi` and calls public APIs such as `TossInvestClient`. Stock
community comment tools use `tossinvest-extensions`, which wraps unofficial
TossInvest web APIs that may change without notice.

## Installation

Python 3.13 or newer is required. Recreate older virtual environments with Python 3.13+.

Development currently uses the public HTTPS Git dependency pinned to the SDK release tag:

```toml
dependencies = [
  "tossinvest-openapi @ git+https://github.com/dhoon-dev/tossinvest-openapi.git@v1.4.0",
  "tossinvest-extensions @ git+https://github.com/dhoon-dev/tossinvest-extensions.git@v0.3.0",
]
```

When a matching PyPI package is published, deployments can use PyPI:

```toml
dependencies = [
  "tossinvest-openapi>=1.4.0",
  "tossinvest-extensions>=0.3.0",
]
```

## STDIO

```bash
uv run tossinvest-mcp stdio \
  --client-id-command "/usr/bin/security find-generic-password -s tossinvest-api-key -w" \
  --client-secret-command "/usr/bin/security find-generic-password -s tossinvest-secret-key -w" \
  --account "12345678901"
```

Environment-variable launch is also supported by the CLI layer:

```bash
TOSSINVEST_CLIENT_ID="..." \
TOSSINVEST_CLIENT_SECRET="..." \
TOSSINVEST_ACCOUNT_NO="12345678901" \
uv run tossinvest-mcp stdio
```

STDIO mode writes MCP protocol messages to stdout only. Diagnostics go to stderr.

Local Codex STDIO can register live order tools, but this is a local trust decision
and does not perform OAuth scope checks:

```bash
uv run tossinvest-mcp stdio \
  --client-id-command "/usr/bin/security find-generic-password -s tossinvest-api-key -w" \
  --client-secret-command "/usr/bin/security find-generic-password -s tossinvest-secret-key -w" \
  --account "12345678901" \
  --enable-live-orders \
  --allow-stdio-live-orders
```

## HTTP

Local development binds to localhost by default:

```bash
uv run tossinvest-mcp serve-http \
  --host 127.0.0.1 \
  --port 8000 \
  --client-id-command "/usr/bin/security find-generic-password -s tossinvest-api-key -w" \
  --client-secret-command "/usr/bin/security find-generic-password -s tossinvest-secret-key -w" \
  --account "12345678901"
```

Behind a reverse proxy or in a container, bind explicitly:

```bash
uv run tossinvest-mcp serve-http \
  --host 0.0.0.0 \
  --port 8000 \
  --trusted-proxy "10.0.0.0/8" \
  --client-id-command "/usr/bin/security find-generic-password -s tossinvest-api-key -w" \
  --client-secret-command "/usr/bin/security find-generic-password -s tossinvest-secret-key -w" \
  --account "12345678901"
```

The app serves internal HTTP. Public HTTPS, TLS certificates, mTLS, IP allowlisting,
and product-specific bot controls belong at the reverse proxy or load balancer.

```text
https://your-domain.example/mcp     -> http://app:8000/mcp
https://your-domain.example/healthz -> http://app:8000/healthz
```

## Access Control

Milestone 1 is single-user personal server mode. One TossInvest credential set is
configured server-wide, so ChatGPT and Codex share the same account context. Anyone
who can access the MCP endpoint may access the configured account data.

For public HTTP deployments, use HTTPS plus access control:

- reverse proxy authentication
- network allowlisting
- private tunnel for development
- optional static bearer-token check for clients that can send `Authorization`
- OAuth 2.1 resource-server mode for ChatGPT Apps/Connectors

For ChatGPT Apps/Connectors, prefer OAuth resource-server mode with an external
authorization server such as Keycloak, Zitadel, Auth0, or Ory Hydra:

```bash
uv run tossinvest-mcp serve-http \
  --host 0.0.0.0 \
  --port 8000 \
  --trusted-proxy "10.0.0.0/8" \
  --client-id-command "cat /run/secrets/tossinvest_client_id" \
  --client-secret-command "cat /run/secrets/tossinvest_client_secret" \
  --account "12345678901" \
  --oauth-issuer-url "https://auth.example.com/realms/tossinvest" \
  --oauth-resource-url "https://your-domain.example/mcp" \
  --oauth-jwks-uri "https://auth.example.com/realms/tossinvest/protocol/openid-connect/certs" \
  --oauth-audience "https://your-domain.example/mcp" \
  --oauth-required-scope "tossinvest:read" \
  --oauth-allowed-email "you@example.com"
```

This server verifies OAuth access tokens on every `/mcp` request but does not issue
tokens itself. Keep using one server instance per TossInvest credential set unless you
also add a separate per-user TossInvest credential mapping layer.

If you enable live order tools on a public HTTP deployment, require a distinct
tool-level OAuth scope with `--live-order-required-scope`. For example, the endpoint
can require `tossinvest:read` globally while `create_order`, `modify_order`, and
`cancel_order` require an additional `tossinvest:trade` scope.

MCP clients should apply explicit approval policies to `create_order`, `modify_order`,
and `cancel_order` before enabling them for real accounts.

## Accounts

`--account` accepts the official account number (`accountNo`) and resolves it lazily
to `accountSeq` when an account-scoped tool first needs it. `--account-seq` accepts
the official `accountSeq` directly and avoids account discovery. Account list results
are cached briefly with a 1-second default TTL to avoid unnecessary ACCOUNT rate-limit
usage.

For an account override, pass the account's sequence as `account_seq`.
Omitting it or passing null selects the configured default. Account-scoped
reads and orders reject blank strings, the string `"null"`, and undeclared
arguments such as `accountSeq` or `accountNo` before any account lookup or
order request.
If the user excludes the default account, identify the intended account
before calling the tool.

## Credential Helpers

Credential helper commands are parsed with `shlex` and run without a shell. The
trimmed stdout value becomes the credential. The server does not log helper stdout,
stderr, API keys, client secrets, authorization headers, cookies, or bearer tokens.

macOS Keychain:

```bash
/usr/bin/security add-generic-password -U -a "$USER" -s tossinvest-api-key -w
/usr/bin/security add-generic-password -U -a "$USER" -s tossinvest-secret-key -w
```

Ubuntu `pass`:

```bash
pass insert tossinvest/api-key
pass insert tossinvest/secret-key
```

Command-line arguments and environment variables can be visible to local tools or
process managers. Prefer credential helper commands for personal deployments.

## ChatGPT

Expose a public HTTPS URL ending in `/mcp`, then create an Apps/Connectors entry with
that URL. Milestone 1 provides MCP tools only: no iframe UI, widget resources, or
custom UI components. See [docs/chatgpt.md](docs/chatgpt.md).

## Codex

Codex can use either a local STDIO server or a Streamable HTTP URL. Prefer editing
`~/.codex/config.toml` because it supports explicit URLs, bearer token environment
variables, headers, timeout settings, tool allow/deny lists, and approval settings.
See [docs/codex.md](docs/codex.md).

## Tools

The server registers 43 read-only tools by default. SDK v1.4.0 models
[TossInvest REST OpenAPI 1.2.32](https://openapi.tossinvest.com/openapi-docs/latest/openapi.json).

| Group | Tools |
| --- | --- |
| OpenAPI metadata | `get_supported_openapi_version`, `get_latest_openapi_version` |
| Account lookup | `list_accounts`, `find_account_by_number` |
| Stock information | `list_stocks`, `get_stock`, `get_stocks`, `get_stock_warnings` |
| Korean stock trading trends | `get_stock_investor_trading`, `get_stock_program_trades`, `get_stock_short_selling`, `get_stock_credit_trades`, `get_stock_securities_lending` |
| Rankings | `get_rankings`, `get_investor_trading_rankings` |
| Market indicators | `get_market_indicator_prices`, `get_market_indicator_candles`, `get_market_indicator_investor_trading` |
| Sectors | `list_sectors`, `get_sector_rankings`, `get_sector`, `get_sector_stocks`, `get_sector_etfs` |
| Stock community | `get_stock_comments`, `get_comment_replies` |
| Market data | `get_orderbook`, `get_price`, `get_prices`, `get_trades`, `get_price_limit`, `get_candles` |
| Market information | `get_exchange_rate`, `get_kr_market_calendar`, `get_us_market_calendar` |
| Account data | `get_holdings`, `get_transactions`, `list_orders`, `get_order`, `get_buying_power`, `get_sellable_quantity`, `get_commissions` |
| Conditional orders | `list_conditional_orders`, `get_conditional_order` |

### Search and pagination

`list_stocks` matches `query` anywhere in a stock name or symbol. `list_sectors`
matches `query` anywhere in a sector name. Both searches ignore case.
Use `depth=0` for top-level sectors, `depth=1` for intermediate sectors and
`depth=2` for the lowest level. Set `parent_sector_id` to a returned `sectorId`
to list its direct children. All supplied filters must match.

`list_stocks`, `list_sectors` and `get_sector_stocks` fetch a fresh list per call,
filter before paging and apply `limit` (default 50, range 1–100) and
`offset` (default 0) locally. The result contains `items`, `total`, `limit`,
`offset`, `hasNext` and `nextOffset`. Use `nextOffset` as the next `offset`
until it is null. The API sorts listings by symbol, sectors by depth then numeric
sector ID, and sector stocks by descending market capitalization. Changing data
can cause missing or repeated rows across pages.

Investor rankings default to 10 entries per list in MCP. The API defaults to 100.
Each of the three investor groups has separate net buy and net sell lists.
Stock investor trading reports shares. Market indicator investor trading reports KRW.

For older data, pass `nextUntil` as `until` for trading trends and `nextBefore`
as `before` for candles. Both bounds are inclusive. Keep the returned value unchanged.
For transactions, closed orders and conditional orders, pass `nextCursor` as
`cursor` with the same account and filters while `hasNext` is true.
Transaction dates refer to settlement (expected for unsettled trades). Order
dates refer to order creation. Both use KST. Ordinary open orders ignore paging.

### Measuring sector responses

Run `uv run --locked python scripts/sector_live.py` in a terminal to measure the
first directory page and the first sector's KR and US ETF and stock results.
The script prompts for credentials and calls the live read-only APIs. It reports
the serialized MCP result size including text and structured content.
Use `--sector-id 1 --etfs-only` to measure just the ETFs for sector 1 in both
markets. ETF results exclude subsectors and can be empty.

### Live orders

Conditional orders remain read-only in all modes. Ordinary live orders require
explicit opt-in. Korean opening auctions accept `time_in_force="OPG"` for limit
and market orders. US closing auctions require `"CLS"` and a limit order.

- `create_order`
- `modify_order`
- `cancel_order`

For new orders, specify exactly one of `quantity` and `order_amount`.
Use positive decimal strings such as `"1"`, `"180.50"` or `"0.000001"` for
any supplied quantity, price or amount. The server rejects signs, exponents,
grouping separators and whitespace. The SDK also checks which fields and
fractional quantities are valid for the requested order. Order IDs and
symbols must be nonempty and contain no whitespace.

For a Korean order modification, include the quantity even when only changing
the price. For a US modification, omit the quantity. When quantity is omitted,
the server reads the original order on the same account and checks the stock
market before sending a modification. Both reads must succeed and identify
the same US stock. The server never fills in a missing quantity.

Enable these tools only for deployments that are allowed to place, modify, or cancel real
orders. HTTP deployments require at least one configured live-order scope, and each
tool call must include an OAuth access token containing every configured scope:

```bash
uv run tossinvest-mcp serve-http \
  --host 0.0.0.0 \
  --port 8000 \
  --client-id-command "cat /run/secrets/tossinvest_client_id" \
  --client-secret-command "cat /run/secrets/tossinvest_client_secret" \
  --account "12345678901" \
  --oauth-issuer-url "https://auth.example.com/realms/tossinvest" \
  --oauth-resource-url "https://your-domain.example/mcp" \
  --oauth-jwks-uri "https://auth.example.com/realms/tossinvest/protocol/openid-connect/certs" \
  --oauth-required-scope "tossinvest:read" \
  --live-order-required-scope "tossinvest:trade" \
  --enable-live-orders
```

For local Codex STDIO, use `--enable-live-orders --allow-stdio-live-orders` instead.
This bypasses OAuth because STDIO has no request token; rely on Codex tool approval
for `create_order`, `modify_order`, and `cancel_order`, local account isolation, and
credential-helper controls.

## Development

CI tests Python 3.13, 3.14 and 3.15. Use a version of uv with `uv audit` support.
The audit requires network access and runs on Python 3.13 in CI and before release builds.

For tool additions, removals and changes, start with the
[evaluation maintenance guide](evals/MAINTENANCE.md). It covers
catalog drift, Korean scenario design, isolated brokerage fixtures,
paired comparisons and regression checks.

```bash
uv lock
uv audit --locked
uv sync --locked --all-extras --group docs
uv run ruff format .
uv run ruff check .
uv run ty check
uv run pytest
```

Normal tests use mocked SDK or HTTP behavior and do not require real TossInvest
credentials or network access.
