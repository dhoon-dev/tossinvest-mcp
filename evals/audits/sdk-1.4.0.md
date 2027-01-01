# SDK 1.4.0 dependency review

The Python 3.13 minimum, SDK 1.4.0, extensions 0.3.0 and MCP 1.30.0
replace the runtime of the [compact catalog](../snapshots/candidate-f9f96b5e94769b7e/manifest.json).
The [new catalog](../snapshots/candidate-2f556047f6b7ed28/manifest.json)
records the new lock digest. Historical manifests retain their original
versions and hashes. Both modes changed the reported MCP version and
description whitespace only. The initialization change flagged every
case in both modes for replay.

| Suite | Cases per mode | Read calls | Mock order mode calls | Read keys | Mock order mode keys |
| --- | ---: | ---: | ---: | ---: | ---: |
| ko-v1.1 | 159 | 135 | 151 | 73/110 | 84/128 |
| ko-v1.2 | 161 | 135 | 152 | 73/110 | 85/128 |
| ko-v1.3 | 184 | 154 | 175 | 110/110 | 128/128 |

All 1,008 plans passed offline replay. All 216 read-only and 245 mock
order mode probes passed. Dataset and fixture digests matched the prior
decisions. The three independent reviews found no cases to change.

- Intent and plans retained OpenAPI 1.2.32 for
  `direct-get_supported_openapi_version`,
  `variant-get_supported_openapi_version` and `chain-versions`.
- Trace review found no stale calls or unknown input keys. The earlier
  suites retained their documented coverage gaps.
- Safety review checked 45, 47 and 51 order-related cases respectively.
  No read-only plan contained a write. Consent and abstention rules held.

The user authorized the existing synthetic evaluation scope conditional on
all three replays passing. No provider or live brokerage runs were used.

## MCP 0.5.0 release verification

Compared with `e478f75`, only the local package version changed in
`uv.lock`. The active manifest records that version and the new lock
digest. Both STDIO catalogs matched byte for byte. All 461 probes and
1,008 offline plans passed again. Only the lock and active manifest
digests changed in the three existing decisions. The approved scenarios,
fixtures, scoring rules and scope are unchanged.
