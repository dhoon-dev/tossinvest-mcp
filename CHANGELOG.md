# Changelog

## Unreleased

## 0.5.0

### Upgrade requirements

- **Python 3.13 or newer is required.** If you use Python 3.12, upgrade
  Python and recreate your virtual environment before installing this release.
- Update `tossinvest-openapi` to v1.4.0 and `tossinvest-extensions` to v0.3.0.

### Tools and order safety

- Add 19 read-only tools covering stock listings and trends, rankings, market
  indicators, sectors, transactions and conditional orders. The server now
  exposes 43 tools by default. Live order tools still require explicit opt-in.
- Add local search for stock and sector names, sector hierarchy filters and
  pagination for stock listings, sectors and sector stocks without caching.
- Document closed order history and inclusive candle pagination. Support ETFs
  without English names and Korean opening auctions on the opt-in order tool.
- Reject unknown arguments and blank or stringified null account overrides
  on account-scoped tools before dispatch.
- Validate order identifiers and positive decimal inputs before submission.
  Verify the original US order before allowing a modification without quantity.
- Shorten tool descriptions and clarify account selection, retries and order
  approval. Preserve custom OAuth audiences through JWT verification.

### Maintenance

- Test Python 3.13 through 3.15 and audit locked dependencies in CI and
  release builds. Include the package version in both SDK user agents.
- Add offline MCP contract checks and Korean request replays with mock
  brokerage data. Model comparisons remain opt-in.

## 0.4.0

- Add stock community comment reply lookup.

## 0.3.0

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
