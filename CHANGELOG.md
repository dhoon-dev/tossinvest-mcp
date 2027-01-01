# Changelog

## Unreleased

- Require Python 3.13 or newer and test through Python 3.15 in CI.
- Update tossinvest-openapi to v1.4.0 and tossinvest-extensions to v0.3.0.
- Refresh dependencies and audit the lockfile in CI and release builds.
- Add 19 read-only tools covering stock listings and trends, rankings, market
  indicators, sectors, transactions and conditional orders.
- Add local search for stock and sector names, sector hierarchy filters and
  pagination for stock listings, sectors and sector stocks without caching.
- Document closed order history and inclusive candle pagination. Support ETFs
  without English names and Korean opening auctions on the opt-in order tool.
- Add stock community comment lookup via `tossinvest-extensions`.

## 0.2.0

- Rename the package, CLI, and import package to `tossinvest-mcp`.

## 0.1.2

- Pin `tossinvest-openapi` to the v1.2.0 SDK release tag.
- Support the official TossInvest OpenAPI 1.1.5 schema modeled by the SDK.
- Drop the obsolete SDK `mcp` extra, which is no longer published in v1.2.0.
- Expose official OpenAPI version metadata as read-only MCP tools.
- Add SDK rate-limit group guidance to MCP tool descriptions.
- Align read-only MCP tool schemas with SDK request enums and defaults.

## 0.1.0

- Initial remote MCP server scaffold with STDIO and Streamable HTTP transports.
