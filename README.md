# cozyvtt-mcp

[![cozyvtt-mcp MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/yanjingzhaisun/cozyvtt-mcp/badges/card.svg)](https://glama.ai/mcp/servers/yanjingzhaisun/cozyvtt-mcp)

**English** | [中文](README.zh-CN.md)

MCP (Model Context Protocol) bridge for [CozyVTT](https://github.com/CheekyChinchilla/CozyVTT) — the self-hosted, open-source virtual tabletop. It lets an AI agent join a campaign as **GM/DM/KP**: narrate over chat, send private whispers, roll server-authoritative dice on the server, move tokens, switch maps, manage initiative, inspect installed game systems, and settle character sheets.

Built for and tested with [Hermes Agent](https://github.com/NousResearch/hermes-agent), but works with any MCP client (stdio transport).

## Upgrading

This README describes how to install and use the current release; version history lives in [CHANGELOG.md](CHANGELOG.md). Check these breaking points before upgrading:

- **CozyVTT `< v1.7.0` (`v1.5.x`)**: `campaign_transfer_dm` now calls canonical `PUT /api/campaigns/{id}/gm` and `chat_send` defaults to `type="GM"`. Pin `cozyvtt-mcp v0.6.1` if your server runs CozyVTT `v1.5.x`. See [breaking changes and migration](CHANGELOG.md#breaking).
- **Renamed tools (0.3.0)**: `campaign_status` → `campaign_get`, `initiative_state` → `initiative_read`, `token_hp` → `token_hp_update` (no aliases).
- **`chat_read` pagination (0.2.0)**: uses `limit`/`cursor` (`offset` was removed).

The default tool set is every tool; optional presets are described under [Tool sets](#tool-sets).

## Tool sets

**The default is every tool.** Optional registration-time filtering drops excluded tools from `tools/list` entirely; it changes nothing about how the remaining tools behave. Choose comma-separated presets (union); duplicates are accepted and `all` wins. The flag overrides `COZYVTT_MCP_TOOLSETS`. Empty values or unknown names fail with valid preset names and counts. `--list-toolsets` prints all memberships and the default, then exits successfully without connecting to CozyVTT.

| Preset | Tools | Selection |
|---|---:|---|
| `play` | 21 | `campaign_get`, `character_temp_hp_set`, `chat_read`, `chat_send`, `creature_search`, `dice_roll`, `events_poll`, `initiative_manage`, `initiative_read`, `map_create`, `map_delete`, `map_list`, `map_switch`, `session_list`, `session_manage`, `session_notes_update`, `token_add`, `token_delete`, `token_hp_update`, `token_move`, `token_place_creature` |
| `docs` | 9 | All `document_*` tools plus `campaign_document_list` |
| `roster` | 9 | `character_list`, `character_get`, `character_create`, `character_update`, `character_validate`, `character_hitdice_spend`, `character_delete`, `game_system_list`, `game_system_definition_get` |
| `macros` | 4 | All `saved_roll_*` tools |
| `admin` | 1 | `campaign_transfer_dm` |
| `all` (default) | 44 | Every tool |

```sh
.venv/bin/python server.py --toolsets play,macros
COZYVTT_MCP_TOOLSETS=docs,roster .venv/bin/python server.py
.venv/bin/python server.py --list-toolsets
```

For an MCP client, append `"--toolsets", "play"` to its server `args`, or set `COZYVTT_MCP_TOOLSETS` in its server `env`.

Measured with `.venv/bin/python scripts/measure_tool_budget.py` (offline stdio). Bytes sum UTF-8 JSON tool definitions, excluding JSON-RPC envelope/list separators; tokens are estimates (`bytes // 4`), not tokenizer measurements.

| Preset | JSON bytes | Estimated tokens | Savings vs all |
|---|---:|---:|---:|
| `play` | 36,579 | 9,144 | 47% |
| `docs` | 13,655 | 3,413 | 80% |
| `roster` | 12,246 | 3,061 | 82% |
| `macros` | 5,668 | 1,417 | 92% |
| `admin` | 1,319 | 329 | 98% |
| `all` | 69,467 | 17,366 | 0% |

Create maps from existing image assets with `map_create`; use `map_switch` before deleting the current map with `map_delete`. `token_delete` removes a map token; `token_hp_update` and `character_temp_hp_set` modify sheet HP using a character ID. `character_delete` permanently deletes an owned sheet. Add `roster` or `docs` when a session needs character/game-system or document tools.

## Compatibility

| cozyvtt-mcp | CozyVTT | Notes |
|---|---|---|
| **0.7.0** | **v1.8.2** (`eb73dd8`) | Primary pinned baseline. Complete `backend/docs` diff (`v1.5.3`→`v1.8.2`: 161→201 REST ops matching Express 201/201, 91→105 WS entries), `docs/api-changes/1.5.4.md`–`1.8.2.md`, `backend/src` inspection, and offline contract suite across 44 tools (112 parameters). No live `v1.8.2` campaign run performed; `v1.5.0` remains the last live-smoked baseline. Operators on CozyVTT `< v1.7.0` (`v1.5.x`) must pin `cozyvtt-mcp v0.6.1`. |
| **0.6.1** | **v1.5.3** (`1dd6bcc`) | Tooling-only patch: configurable smoke pins and offline deployment-evidence validation. 503 offline tests on Python 3.12.13, including the v0.6.0 contract coverage; 41 runtime tools and parameter schemas unchanged. No new live campaign run performed. |
| **0.6.0** | **v1.5.3** (`1dd6bcc`) | Offline review of v1.5.0→v1.5.3 (REST/WS docs + implementation): scope-aware document edits, Keeper-note filtering, newer input limits, conservative dice throttling, `campaign.access.revoked`. 456 offline tests on Python 3.12.13; 41 tools unchanged. No live v1.5.3 campaign run. |
| **0.5.0** | **v1.5.0** (`b03e287`) | Last live-smoked baseline. 379 offline tests on Python 3.12.13 (89 adaptation + 62 helper + 228 historical); recorded 2026-10-04 15:44 CST DM read-only REST/passive WS smoke: 16/16 checks, post-cleanup teardown and observed exit 0. Deployment identity is operator-attested. |
| **0.4.0** | **v1.2.2 / v1.4.0** | Dual baseline. Tool-set presets plus `map_create`/`map_delete`/`token_delete`/`character_delete`. Offline contract suite 228/228; `Dockerfile` replayed inside real `python:3.12-slim` rootfs (41 tools, empty env). No live campaign run. |
| **0.3.0** | **v1.2.2 / v1.4.0** | Dual baseline. Parameter descriptions, MCP annotations, container image. Offline suite 176/176; image built and booted (37 tools, no env). No live campaign run. |
| **0.2.0** | **v1.2.2 / v1.4.0** | Dual baseline: retain original tools; new REST routes degrade explicitly on old instances. Offline suite 176/176; live v1.4.0 smoke (read/write + Documents/Saved Rolls round-trips) passed 2026-09-17. |
| 0.1.1 | v1.2.2 | Previous 20-tool release |

The recorded 2026-10-04 live DM run (`v1.5.0`) used `CALL_OF_CTHULHU_7E` in PREPARATION: 22 requests (1 login + 21 GETs), one passive WS connection, and only `authenticate` / `initiative.request_state` emits. No live campaign writes, conflict-write roundtrip, multi-user visibility, or secret-recipient isolation were tested. Optional character/document checks were skipped (zero character sheets/readable documents); session, Saved Roll, and custom creature lists were empty. Older compatibility rows remain historical evidence only.

The compatibility table describes supported contracts, not an inferred server version. Unprobed API capabilities in `campaign_get.features` stay `unknown`; an empty list or a business 404 is not evidence that a route is missing. See [SPEC v2](SPEC.md) for the complete 44-tool contract and [CHANGELOG.md](CHANGELOG.md#070---2026-12-19) for the full verification record and limits.

## Features

44 tools (112 parameters) returning `{ok, data?, error?}` for tool-body results. MCP argument validation is handled by FastMCP:

- **Session/campaign**: `campaign_get` (role and owner reported separately; unprobed capabilities stay `unknown`), `session_manage` (`start` / `pause` / `resume` / `end`), `session_list`, `session_notes_update`, `campaign_transfer_dm` (canonical `/gm` transfer and owner reclaim), `map_list`, `map_switch`
- **Narration & whispers**: `chat_send` (`GM` / legacy `DM` / `PLAYER`, private whispers via `recipient_id`, 10-minute dedup via `client_id`), `chat_read` (cursor pagination)
- **Dice**: `dice_roll` (server-authoritative results supporting `d%` and trailing `adv`/`dis`; `is_secret=true` maps to wire `secret` for roller + GMs), `events_poll` (recent buffered events, not durable history; `DICE_ROLL` entries do not appear in chat history)
- **Tokens/maps**: `token_add` (integer sizes 1..10, optional `auto_place`), `token_move`, `token_hp_update`, `character_temp_hp_set` (1..99999 non-stacking temporary HP), `token_place_creature` (optional `auto_place`), `token_delete`, `map_create`, `map_delete`, `creature_search` (SRD + custom library)
- **Combat**: `initiative_manage` (`add` / `remove` / `roll` / `set` / `reorder` / `start` / `next` / `end`), `initiative_read`
- **Characters**: `character_list`, `character_get`, `character_create`, `character_delete`, `character_validate`, `character_update` (rules math is done by the agent; the bridge writes values)
- **Game systems**: `game_system_list` (built-in systems + enabled installed packages), `game_system_definition_get` (package JSON schema + checksum with `If-None-Match` / 304 support)
- **Documents**: `document_upload`, `document_create`, `document_list`, `campaign_document_list`, `document_read`, `document_update`, `document_share`, `document_unshare`, `document_delete`
- **Saved Rolls**: `saved_roll_list`, `saved_roll_create`, `saved_roll_update`, `saved_roll_delete` (private per user and campaign; optional `character_name` and `purpose`; 50 macros per user/campaign, server-validated expressions). `saved_roll_list` returns complete macros — there is no `saved_roll_get`.
- **Hit Dice**: `character_hitdice_spend` (`FIFTH_EDITION` / legacy `DND_5E` only; dispatches one spend without rolling dice or healing)

## System gating

The bridge stays game-system agnostic, but four capabilities depend on specific system semantics and are gated locally against the campaign's `gameSystem` (fetched lazily and cached). Supported identifiers cover CozyVTT's canonical built-in systems (`FIFTH_EDITION`, `FANTASY_D20`, `HORROR_D100`), installed game system package IDs (`^[a-z0-9-]{3,40}$`), and legacy aliases (`DND_5E`, `PATHFINDER_2E`, `CALL_OF_CTHULHU_7E`, `SHADOWRUN_6E`):

| Capability | Allowed systems | Why |
|---|---|---|
| `creature_search source=srd` | `FIFTH_EDITION` (legacy `DND_5E`) | The SRD library is seeded from Open5e — a 5e data source |
| `initiative_manage action=roll` | `FIFTH_EDITION`, `FANTASY_D20`, `HORROR_D100`, installed packages, legacy `DND_5E` / `PATHFINDER_2E` / `SHADOWRUN_6E` | The server derives initiative per system (`HORROR_D100` places by DEX without dice; packages use `table.initiative`). Legacy `CALL_OF_CTHULHU_7E` and flexible campaigns stay gated |
| `character_hitdice_spend` | `FIFTH_EDITION` (legacy `DND_5E`) | Only the local system gate is enforced; WS has no reliable capability probe and dispatch always remains pending |
| `character_temp_hp_set` | `FIFTH_EDITION`, `FANTASY_D20` (legacy `DND_5E` / `PATHFINDER_2E`), installed packages | Temporary HP is non-stacking (`1..99999`); package support depends on upstream `table.hitPoints`, while `HORROR_D100` and flexible campaigns do not track temp HP |

Gated calls return a clear `{ok: false, error}` explaining which systems are allowed, instead of emitting an event the server would ignore or reject. Campaigns with no `gameSystem` set (flexible) fail closed on gated tools. With no `source` specified, non-5e/package/flexible campaigns search only `custom`; 5e campaigns search both sources. `campaign_get().features` reports the current campaign's available gated capabilities (`temp_hp`, `hitdice_spend`, `initiative_roll`, `srd_creature_library`, plus unprobed keys as `unknown`).

## Architecture

```
MCP client (stdio)
  └─ server.py (FastMCP, lazy init, synchronous first-call self-check)
      ├─ auth.py        — rememberMe session cookies, 10-min keepalive, ≥180s cooldown, 429/503 Retry-After
      ├─ client.py      — REST wrapper: one 401→re-login→retry, 429 backoff (1/2/4s, ≤3), JSON/raw/304
      ├─ ws_listener.py — socket.io listener, 24 subscribed events, 500-event ring buffer, one reconnect worker
      └─ tools/         — 44 MCP tools (read/write, documents, campaign, game systems, toolset presets)
```

Design notes:

- **Session cookies are required**: CozyVTT Personal API Keys (`X-API-Key`) are REST-only and cannot authenticate Socket.IO connections, `/health`, or `/gm` transfers. The bridge therefore uses email/password session cookies for unified REST + WS operation.
- **Dice discipline**: rolls are generated and persisted by the server. Public results go to the table; secret results (`secret: true`) are routed to the roller and GMs. The bridge provides recent buffered events, not a durable roll-history query.
- **Rules live outside the bridge**: skill checks, SAN loss, damage, and package mechanics are computed by the agent/GM; the bridge performs authoritative rolls and writes values.
- **`token_move` and `map_switch`**: `token_move` uses REST PUT; the server checks GM/`controlledBy` permissions, and the bridge rejects spectators. On both REST and WS `token.move`, PLAYER must use the current campaign map; GM (legacy DM) may use any map of this campaign. REST persistence returns `broadcast_confirmed: false`. `map_switch` persists via REST and then dispatches WS `map.change`; a WS failure preserves the saved REST result and never replays it.

## Result and update contracts

- Resource IDs identify one URL segment. Empty IDs and `.`/`..` are rejected; separators in other IDs are encoded so a malformed ID cannot select a different resource through URL normalization.
- Transient login failures wait at least 180 seconds, extended by any longer server `Retry-After` (including HTTP `429` and HTTP `503` when password hashing concurrency is saturated). Login HTTP `401` or HTTP `403` `Password Sign-In Off` (on OIDC-only servers) stops further password retries in this process until configuration is fixed and the bridge is restarted.
- Keepalive does not extend an absolute sign-in lifetime. Session-expiry `401` gets one bounded recovery attempt; policy `403` retains its upstream code. The bridge has no MFA or OIDC interactive login workflow.
- Send whole-square token coordinates, `MAP`/`TOKEN` image assets as required by the route, and maps at most 500 squares wide/high (grid sizes 10..500; values outside that range may default to 50). `token_add` and `token_place_creature` support `auto_place=true` for nearest-free-square placement and duplicate name numbering. Dice labels fit 200 characters for `character_name` and 300 for `purpose`. The bridge preserves server refusals and returned coordinates without silently coercing inputs.
- Malformed business REST responses return `INVALID_RESPONSE` with the actual HTTP status. A write may already have happened: inspect state before retrying. An invalid `map_switch` response prevents the later WS broadcast. Raw document content, conditional HTTP `304` reads, and `/health` reachability retain their separate handling.
- WS writes — `dice_roll`, `chat_send`, `token_hp_update`, `character_temp_hp_set`, `initiative_manage`, and `character_hitdice_spend` — return `sent: true`, `confirmed: false`, `status: "pending"`. Read business broadcasts and `system.error` with `events_poll`; do not blindly replay writes. Upstream provides no correlated business ACKs. `chat_send` supports `recipient_id` (private `WHISPER` visible only to sender and recipient, not other GMs) and `client_id` (10-minute upstream deduplication). Hit Dice spending, rolling, and healing are independent operations, not a transaction.
- `token_hp_update` applies signed deltas (`-100000..100000`), while `character_temp_hp_set` sets non-stacking temporary HP (`1..99999`). System rules determine temp-HP absorption and negative-HP clamping (`HORROR_D100` and installed packages with `belowZero: true` allow HP below zero).
- `events_poll` returns the oldest unread events first. Save `next_seq` for the next `since`; `latest_seq` is its compatibility alias. `high_water_seq` is the buffer high-water mark, not a pagination cursor. Check `gap`, `cursor_reset`, `has_more`, `connected`, and `authenticated`.
- `character_update(character_id, data={"data": {"hp": {"current": 5}}})` recursively merges sheet fields before PUT. Unspecified fields survive; arrays/scalars replace values and `null` is explicit. Top-level fields are `name`, `data`, and `tokenImageUrl`. Every accepted update reads under the process lock and forwards exact `updatedAt` when present. `409 CHARACTER_CHANGED`, `409 GAME_SYSTEM_CHANGED`, and `503` (unloaded installed package) are returned with diagnostics and never retried. If `updatedAt` is absent, the legacy unguarded path remains. Server-managed `converted`/`retired` fields are preserved upstream; parsed fixed-system validation may discard undeclared fields.
- `character_create` creates the card, checks the roster, then assigns it only if not confirmed as assigned. If assignment fails, the error includes the created character ID: assign that card in the UI instead of creating another. The server filters GM-only notes (such as `HORROR_D100` `data.notes` and installed-package `gmOnly` parts) for non-GMs; do not reconstruct omitted private fields.
- `game_system_list` lists built-in systems and enabled installed packages; `game_system_definition_get` fetches an installed package's JSON schema and checksum, supporting `if_none_match` (auto-quoting bare checksums) and returning `{not_modified: true}` on HTTP `304`.
- `session_manage` uses REST: `start` creates a session, `resume` reopens a paused session without reverting mid-break edits, and `pause`/`end` resolve `campaign.activeSession.id`. `end` accepts `notes` (≤2000 characters, shared with the campaign) and `save_state=true`. Empty end notes do not clear old notes; use `session_notes_update(session_id, notes="")` to clear. `session_list` returns up to the most recent 50 sessions, including active ones.
- Documents use scope `USER` (personal), `CAMPAIGN`, or `GLOBAL`. `document_list` filters the asset library; `campaign_document_list` discovers shared private documents too. Typed txt/md create/update is limited to 900 KiB UTF-8; file uploads use the instance limit (default 50 MiB). PDF content cannot be edited. Consult `canEdit`/`canChange` when supplied; edit rights depend on asset scope and current membership. Even admins cannot share another user's private `USER` document. Unsharing removes only one link (`shared: false` indicates a native campaign document); deleting removes the asset and all its links.
- WS reconnects use fresh, URL-scoped Cookies and request current initiative state after campaign authentication. Use HTTPS for remote deployments.
- `chat_read` paginates with `limit` + `cursor`: read the newest page first, then pass the returned `pagination.nextCursor` back as `cursor`, and stop when it is `null`. Instances without cursor metadata serve only the latest page and return an explicit message instead of repeating it.
- Raw document reads preserve MIME type and ETag. Text returns `{mime_type, etag, content}`; PDFs are written atomically to `downloads/<document_id>.pdf` and return `{mime_type, etag, file_path, file_size}`. Pass `etag` as `If-None-Match`; HTTP `304` returns `{not_modified: true}`. Downloads are Git-ignored and survive upstream deletion.
- REST `401` invalidates WS authentication and campaign caches; losing campaign membership cancels WS authentication and clears cached authority. `campaign_transfer_dm` clears role and system caches. The bridge buffers 24 events including `campaign.gm.transferred` (and legacy `campaign.dm.transferred`), `campaign.role.changed` (`GM`/`DM`/`PLAYER`/`SPECTATOR`), `campaign.settings.updated`, `gameSystem.changed`, `map.deleted`, `character.updated`, `roster.updated`, `dice.historyCleared`, `map:settings:updated`, `token:appeared`, `token:disappeared`, and `campaign.access.revoked` (all 5 reasons: `removed`, `left`, `campaign-deleted`, `signed-out`, `not-member`). Revocation also emits `system.error`; only `signed-out` requests a credential refresh, subject to cooldown and terminal login rejection.
- `character_validate` validates fixed, flexible, and loaded package sheets upstream, but always includes `validation_reliable: false` because a running server's version is unverified.
- `initiative_read(refresh=true)` requests fresh state and reports unknown on timeout; use returned server token coordinates because the server may clamp footprints at map edges.
- Route-missing 404 (upstream message exactly `The requested resource does not exist`) returns `This CozyVTT instance does not provide this feature; upgrade to a supported version and retry.` Other 404s return `Resource not found or inaccessible to the current account (HTTP 404): <upstream message>`. Error `data` preserves status and upstream details. Uploading a `DOCUMENT` to an old upload route may return 400; that error is preserved without retrying.

## Requirements

- Python ≥ 3.11
- A CozyVTT v1.8.2 instance (current default baseline; CozyVTT `v1.5.x` requires `cozyvtt-mcp v0.6.1`; see [Compatibility](#compatibility)) with password sign-in enabled and a campaign where your account has the permissions required by the tools
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

## Install

```bash
git clone https://github.com/yanjingzhaisun/cozyvtt-mcp.git
cd cozyvtt-mcp
uv sync   # or: python -m venv .venv && .venv/bin/pip install fastmcp requests "python-socketio[client]" websocket-client
```

### Docker (stdio)

```bash
docker build -t cozyvtt-mcp:0.7.0 .
docker run --rm -i --env-file /path/to/cozyvtt.env cozyvtt-mcp:0.7.0
```

Use `-i` to keep stdin open; MCP uses stdin/stdout, without a network port or TTY. The image installs only compatible, hash-checked runtime wheels from `uv.lock`, including `fastmcp`, `requests`, `python-socketio[client]`, and `websocket-client`. No editable package install or dependency re-resolution is performed. Credentials are supplied at runtime. Without any `COZYVTT_*` variables, `initialize` and `tools/list` still work; only business tool calls initialize authentication. Mount upload files inside the container and pass those container paths to `document_upload`. Mount `/app/downloads` if binary downloads must survive container removal.

Wheel URLs come from the lock as direct links with `sha256` hashes, so only the host serving those blobs is configurable. The default is the canonical CDN; builders in mainland China can use a mirror, which serves byte-identical files (the hashes still verify):

```bash
docker build --build-arg WHEEL_BASE=https://mirrors.aliyun.com/pypi/packages -t cozyvtt-mcp:0.7.0 .
```

`scripts/docker_requirements.py --wheel-base ""` keeps the lock file's own URLs.

## Configuration

Environment variables (no secrets in the repo; session cookies require email and password because CozyVTT Personal API Keys are REST-only):

| Var | Example | Notes |
|---|---|---|
| `COZYVTT_URL` | `http://localhost:8899` | Your instance URL |
| `COZYVTT_EMAIL` | `gm@example.local` | GM/DM account |
| `COZYVTT_PASSWORD` | — | GM/DM password |
| `COZYVTT_CAMPAIGN_ID` | `uuid` | Target campaign |

### Hermes Agent (`config.yaml`)

```yaml
mcp_servers:
  cozyvtt:
    command: /path/to/cozyvtt-mcp/.venv/bin/python
    args: [/path/to/cozyvtt-mcp/server.py]
    env:
      COZYVTT_URL: "http://localhost:8899"
      COZYVTT_EMAIL: "gm@example.local"
      COZYVTT_PASSWORD: "<secret>"
      COZYVTT_CAMPAIGN_ID: "<campaign-uuid>"
```

Restart Hermes after registering (MCP servers are not hot-reloaded).

### Generic MCP client

Any stdio-capable client: command = the venv python, args = `server.py`, env as above.

## Testing

```bash
.venv/bin/python -m pytest -q
```

The guarded smoke helper retains its `scripts/smoke_v150.py` filename and accepts any explicit upstream pin. `--deployed-version` defaults to `v1.8.2`; `--deployed-revision` defaults to `eb73dd8af1634365577eb0cff098fa28a2ea32f1` and requires a full 40-character hexadecimal revision. It accepts `GM`/`DM`/`PLAYER`/`SPECTATOR`, `HORROR_D100`/`CALL_OF_CTHULHU_7E`, and `GET /api/game-systems`. The nonempty version and revision must exactly match `cozyvtt_version` and `source_revision` in the JSON file supplied with `--deployment-evidence`. Both values are emitted in the report. To smoke an older or different revision, supply both flags and its matching evidence.

Create an evidence file outside the repository using this structure, replacing `evidence` with the actual operator verification record (never credentials):

```json
{
  "cozyvtt_version": "v1.8.2",
  "source_revision": "eb73dd8af1634365577eb0cff098fa28a2ea32f1",
  "evidence": "Replace with the operator's deployment verification record"
}
```

Check the pin offline before a live run:

```bash
COZYVTT_SMOKE=1 .venv/bin/python scripts/smoke_v150.py \
  --dry-run --allow-login \
  --deployed-version v1.8.2 \
  --deployed-revision eb73dd8af1634365577eb0cff098fa28a2ea32f1 \
  --deployment-evidence /path/to/deployment-evidence.json \
  --report /path/to/smoke-dry-run.json
```

`--dry-run` checks evidence without reading credentials, initializing the bridge, or contacting the network. Its report is identified as a dry run and does not prove live compatibility. It still requires `COZYVTT_SMOKE=1`, an explicit `--cookie-file` or `--allow-login` choice, evidence, and a report path.

For an authorized live read-only smoke, set `COZYVTT_URL`, `COZYVTT_CAMPAIGN_ID`, `COZYVTT_EMAIL`, and `COZYVTT_PASSWORD` in the environment as described under [Configuration](#configuration), then run:

```bash
COZYVTT_SMOKE=1 .venv/bin/python scripts/smoke_v150.py \
  --allow-login \
  --deployed-version v1.8.2 \
  --deployed-revision eb73dd8af1634365577eb0cff098fa28a2ea32f1 \
  --deployment-evidence /path/to/deployment-evidence.json \
  --report /path/to/smoke-report.json
```

Alternatively, replace `--allow-login` with `--cookie-file /path/to/session-cookie.txt`: the file must be outside the repository with mode `0600`; no default credential path exists. Add `--ws` only when passive WS observation is authorized. The helper retains its HTTP/WS allowlists, single-login/connection limits, read-only state comparisons, and teardown checks. Deployment identity is operator-attested; `/health` does not discover the server version.

(`scripts/smoke_write.py` writes chat, a public roll, and a secret roll — run it manually and only on a throwaway campaign. It checks sender and unique purpose; proving that players do not receive secret rolls additionally requires an independent player connection.)

Offline tests block TCP connections and include real FastMCP in-memory and stdio checks; they do not require campaign credentials. No live smoke has been run against CozyVTT `v1.8.2`; the 2026-10-04 read-only live run against an attested `v1.5.0` instance remains the last recorded live verification, and historical `v1.4.0` read/write evidence remains historical.

## Troubleshooting

- **Logs**: `logs/cozyvtt-mcp.log` (auth events, WS state, tool calls; never contains passwords)
- **Login 401 / 403 / 503**: CozyVTT enforces 5 failed login attempts per 15 minutes per IP and 10 per hour per account, and may answer `503` with `Retry-After` under password-hashing load. The bridge enforces at least a 180-second cooldown across calls (extended by `Retry-After`). HTTP `401` or HTTP `403 Password Sign-In Off` (OIDC-only instances) stops further retries until you fix credentials or server settings and restart the bridge.
- **`events_poll` empty**: may mean no new events. Inspect `connected`, `authenticated`, `last_error`, and `connection_error`; the single WS worker retries disconnected or rejected connections. Transient initialization failures can be retried after a 180-second cooldown without restarting.
- **`HORROR_D100` / CoC7e initiative doesn't roll dice**: upstream behavior — `HORROR_D100` places combatants by DEX without rolling dice, and legacy `CALL_OF_CTHULHU_7E` is gated locally.

## License

MIT (see [LICENSE](LICENSE)). CozyVTT itself is AGPLv3 — this project is an independent API client and contains no CozyVTT code.

## Links

- CozyVTT upstream: https://github.com/CheekyChinchilla/CozyVTT
- AI-integration discussion: https://github.com/CheekyChinchilla/CozyVTT/issues/32
- Release history and breaking-change mappings: [CHANGELOG.md](CHANGELOG.md)
- Releases: https://github.com/yanjingzhaisun/cozyvtt-mcp/releases
- Tool-definition accuracy audit (wording corrections and limits): [ForAI/TDQS_Quality_Report.md](ForAI/TDQS_Quality_Report.md)

## Ecosystem

- [dnd5e-rules](https://github.com/yanjingzhaisun/dnd5e-rules) — deterministic D&D 5e rules calculations (pure functions, SRD 5.1 data under CC-BY-4.0). The rules layer we pair with this bridge: the server rolls the dice, the bridge carries them, this library does the math, the agent narrates.
