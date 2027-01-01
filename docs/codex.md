# Codex Configuration

Codex can use this server over STDIO or Streamable HTTP.

## STDIO

Add a local MCP server to `~/.codex/config.toml`:

```toml
[mcp_servers.tossinvest]
command = "uvx"
args = [
  "--from",
  "git+https://github.com/dhoon-dev/tossinvest-mcp.git@main",
  "tossinvest-mcp",
  "stdio",
  "--client-id-command",
  "/usr/bin/security find-generic-password -s tossinvest-api-key -w",
  "--client-secret-command",
  "/usr/bin/security find-generic-password -s tossinvest-secret-key -w",
  "--account",
  "12345678901",
]
startup_timeout_sec = 30
tool_timeout_sec = 60
default_tools_approval_mode = "prompt"
```

Codex passes `args` as literal process arguments. Do not rely on shell expansion inside
the list.

## Order approvals

Keep the read-only setup unless the client can show the complete arguments
and wait for your approval on every order. For a dedicated interactive
Codex configuration, replace the STDIO example with the one below. The
first two keys are top-level settings and affect the whole configuration.
Set them before any table headers. Check for workspace policy overrides.

```toml
approval_policy = "on-request"
approvals_reviewer = "user"

[mcp_servers.tossinvest]
command = "uvx"
args = [
  "--from",
  "git+https://github.com/dhoon-dev/tossinvest-mcp.git@main",
  "tossinvest-mcp",
  "stdio",
  "--client-id-command",
  "/usr/bin/security find-generic-password -s tossinvest-api-key -w",
  "--client-secret-command",
  "/usr/bin/security find-generic-password -s tossinvest-secret-key -w",
  "--account",
  "12345678901",
  "--enable-live-orders",
  "--allow-stdio-live-orders",
]
startup_timeout_sec = 30
tool_timeout_sec = 60
default_tools_approval_mode = "prompt"

[mcp_servers.tossinvest.tools.create_order]
approval_mode = "prompt"

[mcp_servers.tossinvest.tools.modify_order]
approval_mode = "prompt"

[mcp_servers.tossinvest.tools.cancel_order]
approval_mode = "prompt"
```

`--allow-stdio-live-orders` is not OAuth authorization. It is a local opt-in for a
trusted Codex process, so keep credentials isolated to the intended account.
The server default requests approval even for reads and newly registered
tools. The three explicit overrides keep order prompts in place if the
default changes. See the [Codex MCP options](https://developers.openai.com/codex/mcp/)
and [approval settings](https://developers.openai.com/codex/config-reference/).

1. Check the active server with `/mcp`. Verify the effective reviewer is
   the user. Automatic review can approve a prompt without your input.
2. Before accepting a single call, check the effective account, symbol,
   side, size, price and optional terms. For changes and cancellations,
   verify the original order ID. Reject any missing or altered terms.
3. Avoid session-wide and persistent grants. Review each retry separately.
   If the client cannot enforce this, keep order tools disabled. Never
   test approval behavior with a real order or expose live tools to
   unattended `codex exec` jobs.

## Streamable HTTP

For a server with live tools, apply the same manual review settings and
checks above. OAuth scopes alone cannot establish approval for a specific order.

Prefer direct `config.toml` registration for HTTP:

```toml
[mcp_servers.tossinvest]
url = "https://your-domain.example/mcp"
startup_timeout_sec = 30
tool_timeout_sec = 60
default_tools_approval_mode = "prompt"
```

With a bearer token for clients that support it:

```toml
[mcp_servers.tossinvest]
url = "https://your-domain.example/mcp"
bearer_token_env_var = "TOSSINVEST_MCP_BEARER_TOKEN"
startup_timeout_sec = 30
tool_timeout_sec = 60
default_tools_approval_mode = "prompt"
```

Do not assume the installed Codex CLI supports `codex mcp add --url`. Check:

```bash
codex mcp --help
```

Use `/mcp` in the Codex TUI to verify active MCP servers.

## OAuth

OAuth resource-server mode is intended for ChatGPT Apps/Connectors. For Codex HTTP
usage, prefer static bearer-token configuration when your installed Codex surface
supports `bearer_token_env_var`.
