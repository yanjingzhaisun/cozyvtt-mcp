# cozyvtt-mcp — SPEC v2 (v0.7.0, 2026-12-19)

A Python FastMCP stdio bridge for CozyVTT, fixed to one campaign, allowing an AI GM/DM/KP to read and write game state through the API. Primary pinned baseline: CozyVTT **v1.8.2** (`eb73dd8af1634365577eb0cff098fa28a2ea32f1`, published `2026-12-11`), verified offline via complete `backend/docs` diff (`v1.5.3` → `v1.8.2`: 161→201 REST operations matching Express 201/201, 91→105 WS event entries), `docs/api-changes/1.5.4.md`–`1.8.2.md`, `backend/src` inspection, and the offline contract suite. No live `v1.8.2` smoke was run; `v1.5.0` (`b03e287`) remains the last live-smoked historical baseline, and `v1.5.3`/`v1.4.0`/`v1.2.2` evidence remains historical. Pinned upstream source takes precedence over documentation.

## 0. Project conventions and compatibility

- Version: `0.7.0`; tools: **44** (**112** parameters); no redundant `saved_roll_get`.
- Python ≥3.11, FastMCP stdio, requests + python-socketio; dependencies managed with uv.
- One `COZYVTT_CAMPAIGN_ID`; all campaign-specific tools use this campaign. Document asset scopes may explicitly specify `campaign_id`; `CAMPAIGN` defaults to the current campaign when omitted.
- **Breaking vs pre-v1.7.0 CozyVTT**: `campaign_transfer_dm` calls canonical `PUT /api/campaigns/{id}/gm` (`routes/campaigns.ts:1391`, CozyVTT `v1.7.0+`) and `chat_send` defaults to `type="GM"` (CozyVTT `v1.7.0+`; still accepts `"DM"` and `"PLAYER"`). Operators on CozyVTT `< v1.7.0` (`v1.5.x`) must pin `cozyvtt-mcp v0.6.1`.
- The bridge handles API protocols and state transfer only. The caller calculates rules math (checks, SAN loss, healing, advantage outcomes, package sheet rules). The character's own `gameSystem` determines the sheet schema; the campaign system must not be used to rewrite character data.
- Upstream permissions are authoritative: `GM` (legacy `DM`), `PLAYER`, `SPECTATOR`, platform `ADMIN`, and owner are distinct concepts. `ownerId` does not establish GM privileges.

| CozyVTT baseline | Supported scope | Verification boundary |
|---|---|---|
| **v1.8.2** (`eb73dd8`) | **Primary pinned baseline (`0.7.0`)**: 44 tools (112 params); canonical GM endpoint/roles, temp HP (`character.hp.temporary`), whispers & 10-min `clientId` dedup, Saved Roll `characterName`/`purpose`, token `autoPlace`, session `resume`, installed game system packages, 24 WS events, OIDC `403` and hashing-busy `503` login handling | Full `backend/docs` diff (`v1.5.3`→`v1.8.2`: 161→201 REST ops matching Express 201/201, 91→105 WS entries), `docs/api-changes/1.5.4.md`–`1.8.2.md`, `backend/src` inspection, and offline contract suite; no live `v1.8.2` smoke run |
| v1.5.3 (`1dd6bcc`) | Historical (`0.6.0`/`0.6.1`): 41 tools; scope-aware document edits, Keeper-note filtering, input limits, `campaign.access.revoked` | Complete `backend/docs` diff vs `v1.5.0`, source inspection, and offline regressions; no live run |
| v1.5.0 (`b03e287`) | Historical (`0.5.0`, last live-smoked baseline): 41 tools; guarded character saves, role/deletion invalidation, additive map/token events | Pinned source review, offline suite, and recorded 2026-10-04 DM read-only REST + passive WS live smoke |
| v1.4.0 (`8d91e52`) | Historical (`0.2.0`–`0.4.0`): Documents / Saved Rolls / DM transfer / Hit Dice / session history; cursor pagination | Source contracts, offline HTTP/WS mocks, and recorded 2026-09-17 `v0.2.0` live smoke |
| v1.2.2 | Historical (`0.1.x`–`0.4.0`): original 20 tools; latest-page-only chat fallback; precise 404 degradation | Old API snapshots and historical offline regressions |

Do not infer the server version from an arbitrary 404, an empty list, or a WS timeout. New API capabilities in `campaign_get.features` default to `unknown`. `hitdice_spend` is `false` outside `FIFTH_EDITION` (legacy `DND_5E`) and `unknown` inside it; `temp_hp` is `false` outside `FIFTH_EDITION`/`FANTASY_D20` (legacy `DND_5E`/`PATHFINDER_2E`) and installed packages, and `unknown` inside them: passing a local system gate does not establish that the server implements the event or package `table.hitPoints`.

Observed upstream doc-vs-code discrepancies at CozyVTT `v1.8.2` (`eb73dd8af1634365577eb0cff098fa28a2ea32f1`):

- `backend/docs/WEBSOCKET_DOCUMENTATION.md:870` omits installed-package `belowZero: true` HP behavior implemented in `backend/src/utils/packageSheet.ts:914` and `backend/src/websocket/handlers/characters.ts:84-86,110,238`.
- The generated WS event inventory omits `ping` (client→server) and `error` (server→client).
- `backend/docs/WEBSOCKET_DOCUMENTATION.md:3` carries a stale header date (`2026-10-31`).

Per P13, pinned `backend/src` is authoritative where upstream docs lag.

### 0.1 Tool metadata and migration

Every parameter (112/112) has an `Annotated`/Pydantic `Field` description, and every tool (44/44) has explicit `readOnlyHint`/`destructiveHint`/`idempotentHint`/`openWorldHint` annotations. Descriptions explain alternatives, permissions, side effects, pending receipts, and error boundaries.

- `0.7.0` breaking points: `campaign_transfer_dm` calls `PUT /api/campaigns/{id}/gm` and `chat_send` defaults to `type="GM"` (both require CozyVTT `v1.7.0+`; pin `cozyvtt-mcp v0.6.1` for CozyVTT `v1.5.x`).
- `0.3.0` tool renames: use `campaign_get`, `initiative_read`, and `token_hp_update`; previous names have no aliases (see `CHANGELOG.md#breaking`).

Read-only annotations describe upstream resources. `document_read` additionally writes or replaces local binary downloads. Delete/unshare hints describe repeated resource effects, not identical success responses. Other writes conservatively avoid full-call idempotency promises. All tools may contact an external CozyVTT service. Shared auth limits are also disclosed in MCP initialize instructions, avoiding repetition in each tool. See [accuracy audit and evidence](ForAI/TDQS_Quality_Report.md).

### 0.2 Tool sets

`server.py --toolsets NAMES` selects comma-separated presets. If the flag is absent, read `COZYVTT_MCP_TOOLSETS`; if both are absent, use `all`. The flag replaces the env selection. Whitespace around names is ignored; names are case-sensitive. Presets use union semantics, duplicates are allowed, and `all` wins over other valid names. Empty strings, empty comma-separated entries, and unknown names exit non-zero with all valid names and tool counts, even when `all` is also present.

| Preset | Tools | Selection |
|---|---:|---|
| `play` | 21 | `campaign_get`, `character_temp_hp_set`, `chat_read`, `chat_send`, `creature_search`, `dice_roll`, `events_poll`, `initiative_manage`, `initiative_read`, `map_create`, `map_delete`, `map_list`, `map_switch`, `session_list`, `session_manage`, `session_notes_update`, `token_add`, `token_delete`, `token_hp_update`, `token_move`, `token_place_creature` |
| `docs` | 9 | All `document_*` tools plus `campaign_document_list` |
| `roster` | 9 | All `character_*` tools (except `character_temp_hp_set`) plus `game_system_list`, `game_system_definition_get` |
| `macros` | 4 | All `saved_roll_*` tools |
| `admin` | 1 | `campaign_transfer_dm` |
| `all` (default) | 44 | Every tool |

Filtering occurs before FastMCP registration: excluded tools are absent from both the registry and `tools/list`. `--list-toolsets` prints every preset's count and tools, marks `all` as default, and exits 0 before registration or authentication; it takes precedence over selection validation. Discovery never initializes a campaign.

## 1. Authentication and REST client

Resource IDs in REST paths are encoded as individual URL segments, including IDs returned by upstream for dependent writes. Empty IDs and dot/dot-dot segments are rejected; caller text must not normalize to a different resource. Configured campaign IDs remain trusted configuration.

- **Session cookies remain required**: CozyVTT `v1.8.0` Personal API Keys (`X-API-Key`) are REST-only and cannot authenticate Socket.IO connections, `/health`, or `PUT /api/campaigns/{id}/gm` transfers. The bridge authenticates via `POST /api/auth/login` (`email`, `password`, `rememberMe=true`) and stores session Cookies in a shared `requests.Session`. Session requests and login are serialized for thread safety.
- Lazy initialization; after login, start a `GET /api/auth/ping` keepalive every 10 minutes. Transient initialization failures can be retried after at least 180 seconds; preserve any longer login `Retry-After` deadline when discarding the failed context.
- **Terminal credential rejection (`CredentialsRejected`)**: login HTTP `401` OR HTTP `403` with upstream `error: "Password Sign-In Off"` (OIDC-only instances, `routes/auth.ts:363`) stops further password login attempts for this bridge process, including initialization, keepalive, and WS recovery. Update configured credentials or server authentication settings and restart the bridge to retry. This avoids repeated failed attempts triggering CozyVTT's per-account wrong-password limit (10 failures/hour); ordinary business-request `401` remains eligible for one bounded re-login/retry.
- **Password hashing concurrency limit (`503`)**: CozyVTT `v1.5.4+` may answer login with HTTP `503` and `Retry-After` when password hashing concurrency is saturated. The bridge extends its monotonic cooldown (at least 180 seconds minimum) to cover any longer `Retry-After` and surfaces the upstream message without looping.
- Each REST request receiving `401` may re-log in and retry once. Login cooldown across calls is at least 180 seconds, including failures; `Retry-After` (delta seconds or HTTP-date) may extend it. Never loop through re-logins.
- For `429`, back off 1/2/4 seconds, at most three retries. Network failures and other errors do not automatically replay writes.
- REST `401` invalidates `Ctx` role/system caches and existing WS authentication, triggering reconnection with a fresh Cookie. Upstream session revocation does not guarantee disconnection of established WS connections and has no dedicated revocation `401` code.
- `ApiError` preserves status/message/upstream JSON, including `validationErrors` and codes such as `PASSWORD_CHANGE_REQUIRED`, `CHARACTER_CHANGED`, and `GAME_SYSTEM_CHANGED`. Error results include `data:{status,upstream}`.
- JSON GET/POST/PUT/PATCH/DELETE; multipart POST uses `requests` `data=` + `files=` to generate the boundary. Every `401`/`429` retry rewinds file streams to their initial position to avoid uploading an empty file.
- `get_raw` returns text or bytes according to `Content-Type` and preserves `ETag`. PDFs never pass through JSON or `_raw`. Text without charset uses UTF-8. HTTP `304` returns `{not_modified:true}` for both `get_raw` (documents) and conditional JSON GETs (`game_system_definition_get`).
- Business REST responses must be JSON objects; malformed JSON, HTML, empty HTTP `200`, and non-object JSON return `data:{status,upstream:{code:"INVALID_RESPONSE"}}`. A write's outcome remains unconfirmed: inspect state before retrying. Do not dispatch a later WS step or replay the request. Empty HTTP `204` remains valid; `GET /health` retains its reachability-only exception, and raw document reads retain their separate content contract.
- Credential environment variables remain `COZYVTT_URL / COZYVTT_EMAIL / COZYVTT_PASSWORD / COZYVTT_CAMPAIGN_ID`.
- Remembered sign-ins have an absolute lifetime; `SIGN_IN_EXPIRED` remains a normal business-request `401`. `MFA_ENROLMENT_REQUIRED` is a preserved `403`, not a reason to retry passwords. MFA login/enrolment is not implemented by this bridge.

## 2. WebSocket and caches

- The Socket.IO handshake carries a URL-filtered session Cookie. The first WS tool call connects lazily, waits for namespace `connect` and server `connected`, sends `authenticate {campaignId}`, then waits for `authenticated` with the matching `campaignId`.
- A single background worker handles reconnection; connection generation isolates callbacks from old connections. Send `initiative.request_state {}` after each successful campaign authentication.
- In-memory ring buffer capacity: 500. Records are `{seq,ts,event,payload,generation}`. Preserve raw payloads; `character.updated` does not guarantee a `character` field.
- Subscribe to **24 broadcasts** (`LISTEN_EVENTS`): `chat.message`, `dice.rolled`, `dice.rolled.secret`, `map.changed`, `map.deleted`, `token.moved`, `initiative.state`, `session.started`, `session.paused`, `session.ended`, `session.resumed`, `character.hp.updated`, `character.updated`, `campaign.gm.transferred`, `campaign.dm.transferred`, `roster.updated`, `dice.historyCleared`, `campaign.role.changed`, `campaign.settings.updated`, `gameSystem.changed`, `map:settings:updated`, `token:appeared`, `token:disappeared`, and `campaign.access.revoked`.
- **v1.6.0–v1.8.2 broadcast handling**:
  - `campaign.gm.transferred` (`routes/campaigns.ts:1362`, sole GM-transfer broadcast from `v1.8.0`, replacing removed `campaign.dm.transferred`): clears `Ctx` role/system caches and updates the listener role (`newGmId` → `"GM"`, `previousGmId` → `"PLAYER"`) for matching `campaignId` (or `None`). Legacy `campaign.dm.transferred` remains supported with `newDmId`/`previousDmId`. A successful REST transfer also clears caches rather than relying on a best-effort broadcast.
  - `campaign.role.changed` accepts `GM`, `DM`, `PLAYER`, and `SPECTATOR`; matching valid events invalidate `Ctx` caches, and the authenticated user's own matching event updates the listener role.
  - `campaign.settings.updated` (`routes/campaigns.ts:580`) and `gameSystem.changed` (`v1.8.0` package updates/restores/removals) invalidate `Ctx` caches when `campaignId` matches.
  - `map.deleted` (`routes/maps.ts:1315`) is buffered for `events_poll`.
  - `campaign.access.revoked` handles all 5 upstream reasons (`removed`, `left`, `campaign-deleted`, `signed-out`, `not-member`), covering both live session sweeps (`v1.5.4` `signInSweep.ts`) and refused `authenticate` joins (`v1.7.0` `websocket/events.ts:155-170`, `websocket/utils.ts:254-285`). On a valid current-generation event for this campaign (or `campaignId: null` with `reason: "signed-out"`), clear authentication/role/campaign caches and expose both the original event and `system.error`. Only `signed-out` requests cooldown-governed credential refresh; `removed`, `left`, `campaign-deleted`, and `not-member` do not refresh credentials.
- Server `error` → `system.error`, preserving the original detail. `unauthorized`, `no longer a member`, `not a member`, and `this campaign was deleted` cancel authentication and clear caches; ordinary business errors, such as invalid rolls, do not cancel authentication.
- `Ctx.get_system()` caches lazily; `read_campaign()` updates role and system; `token_move` refreshes the role before writing. Cache reads do not hold locks during network I/O, avoiding deadlocks with WS callbacks.
- WS writes may only return `{sent:true,confirmed:false,status:'pending',since,...}`. Nearby broadcasts are not correlated ACKs for a call. Read results and errors through `events_poll`; do not automatically replay writes.
- `events_poll` returns `events`/`next_seq`/`latest_seq`/`high_water_seq`/`oldest_seq`/`has_more`/`gap`/`cursor_reset`/`connected`/`authenticated`/`last_error`, plus `role`/`stale`/`campaign_cache_stale`. Use `next_seq` for the next `since`; `high_water_seq` is not a read cursor. Buffered errors remain readable while disconnected.

## 3. Rate limits and concurrency

- Authentication: 5 failed credential attempts per 15 minutes/IP and 10 per hour/account on reviewed `v1.8.2`; successful requests do not count toward the IP failure limit. Login may also return `429` or `503` with `Retry-After` under hashing concurrency limits (`v1.5.4+`). Retain the conservative ≥180s monotonic cooldown.
- REST defaults to a global 300/min/IP limit. Handle `429` without spending quota on proactive probes.
- Dice: the bridge retains its conservative minimum **2.1-second** actual-send interval from the older 30/min/user ceiling, even though newer CozyVTT versions allow 200/min/user with a 50/second burst ceiling (`backend/src/websocket/shared.ts:207`).
- Document uploads and direct creation share an additional limit, default 30/min/user (configurable upstream via `ASSET_UPLOAD_RATE_LIMIT`). The instance determines upload size limits, defaulting to 50 MiB; the bridge does not treat this default as an immutable cap.
- Saved Rolls: 50 per user per campaign. Creation is serialized within this bridge; the server validates expressions and enforces the quota. Cross-client races remain possible; the bridge does not promise a hard database constraint.
- `character_update` serializes read–merge–write within this process. When `updatedAt` is present, the server guard rejects intervening changes with `409 CHARACTER_CHANGED` (or `409 GAME_SYSTEM_CHANGED` if a package updated, `503` if an installed package is unloaded); legacy responses without `updatedAt` remain unguarded. Concurrent clients outside the GET-to-PUT interval may still overwrite data.

## 4. Tool inventory (44 tools)

Tool bodies return `{ok:bool,data?:any,error?:string}`. FastMCP handles argument schema validation errors. In the paths below, `{id}` is the current `campaign_id`.

| Tool | Channel | Endpoint/event | Parameters and result summary |
|---|---|---|---|
| `campaign_get` | REST | GET /api/campaigns/{id} + /health (fallback /api/auth/ping) | No parameters; health/campaign/current_map/me/features/feature_evidence/role/owner |
| `chat_send` | WS | chat.message | Nonblank content≤2000, type=GM/DM/PLAYER (default GM), recipient_id=null (whisper), client_id=null (1..64 `[A-Za-z0-9_-]` dedup); pending |
| `chat_read` | REST | GET /api/campaigns/{id}/messages | limit:int=20[1..100], cursor:str/null; messages+pagination unchanged |
| `events_poll` | Buffer | 24 subscribed events | since:int=0≥0, limit:int=100[1..500]; pagination/role/stale state, including GM transfer, package, and revocation diagnostics |
| `dice_roll` | WS | dice.roll | expression (incl. `d%`, trailing `adv`/`dis`), is_secret=false, purpose='', character_name=null → secret/purpose/characterName; pending |
| `map_list` | REST | GET /api/campaigns/{id}/maps | No parameters; map list |
| `map_switch` | REST+WS | PUT /api/campaigns/{id}/maps/{mapId}/set-current → map.change | map_id; report persisted and broadcast_pending separately; reject malformed REST response before WS |
| `token_add` | REST | POST /api/campaigns/{id}/maps/{mapId}/tokens | map_id/name/image_url/x/y, character_id='', width/height:int1..10=1, layer='token', visible=true, controlled_by=null, auto_place=false |
| `token_move` | REST | PUT /api/campaigns/{id}/maps/{mapId}/tokens/{tokenId} | map_id/token_id/x/y → position; allow GM/DM/PLAYER, reject SPECTATOR/unknown; persisted with broadcast unconfirmed |
| `token_hp_update` | WS | character.hp.update | character_id/delta (-100000..100000 upstream); pending |
| `character_temp_hp_set` | WS | character.hp.temporary | character_id, temporary:int 1..99999 (non-stacking); gated to FIFTH_EDITION/FANTASY_D20 (+legacy) & installed packages; pending |
| `initiative_read` | WS read+buffer | initiative.request_state → initiative.state | refresh:bool=true; only new events count as a refresh, timeout returns state=null/stale=true |
| `initiative_manage` | WS | initiative.add/remove/roll/set/reorder/start/next/end | action, token_id/map_id/value/ordered_token_ids/expression/character_name; roll gated (passes FIFTH_EDITION/FANTASY_D20/HORROR_D100/packages/+legacy except CALL_OF_CTHULHU_7E) |
| `character_list` | REST | GET /api/campaigns/{id}/characters | roster unchanged |
| `character_get` | REST | GET /api/characters/{characterId} | character_id; full sheet, preserving unknown fields (GM-only/gmOnly notes filtered for non-GMs) |
| `character_update` | REST | GET + PUT /api/characters/{characterId} | character_id, data as top-level patch; recursively merge sheet data, replace whole arrays; forwards updatedAt OCC |
| `character_create` | REST | POST /api/characters; GET roster; POST /api/characters/{characterId}/assign if needed | name 1..200, data object/null, token_image_url=''; do not create duplicates |
| `character_validate` | REST | GET /api/characters/{characterId}/validate | character_id; upstream result + validation_reliable:false/validation_note |
| `creature_search` | REST | GET /api/campaigns/{id}/creatures | search/source/cr/limit/offset; srd requires FIFTH_EDITION (legacy DND_5E) |
| `token_place_creature` | REST | GET /api/campaigns/{id}/creatures/{creatureId} → POST /api/campaigns/{id}/maps/{mapId}/tokens | creature_id/map_id/x/y, auto_place=false; use the template name/image |
| `session_manage` | REST | POST /api/campaigns/{id}/sessions; PUT /api/campaigns/{id}/resume; PUT /api/campaigns/{id}/sessions/{sessionId}/pause or /end | action=start/pause/resume/end, notes:null/string≤2000, save_state=true; last two apply only to end |
| `document_upload` | REST multipart | POST /api/assets/upload | file_path, scope=USER, optional campaign_id/name/description/tags; type fixed to DOCUMENT |
| `document_create` | REST | POST /api/assets/documents | name, format:txt/md, content, scope=USER, optional campaign_id/description |
| `document_list` | REST | GET /api/assets?type=DOCUMENT | Optional scope/campaign_id/search, page=1≥1, limit=50[1..100] |
| `campaign_document_list` | REST | GET /api/campaigns/{id}/documents | No parameters; shared links and native CAMPAIGN documents |
| `document_read` | REST raw+local file | GET /api/assets/documents/{documentId} | document_id, optional etag; text or downloads/ file path, `{not_modified:true}` on 304 |
| `document_update` | REST | PUT /api/assets/documents/{documentId}/content | document_id/content; replace entire text, not PDFs; malformed REST response leaves outcome unconfirmed |
| `document_share` | REST | POST /api/campaigns/{id}/documents | document_id → assetId; GM only, server validates asset sharing permissions |
| `document_unshare` | REST | DELETE /api/campaigns/{id}/documents/{documentId} | document_id; revoke only this link |
| `document_delete` | REST | DELETE /api/assets/{documentId} | document_id; delete the asset and all sharing links |
| `saved_roll_list` | REST | GET /api/campaigns/{id}/macros | No parameters; all fields of the current user's macros |
| `saved_roll_create` | REST | POST /api/campaigns/{id}/macros | name:trim1..60, expression:trim1..200, optional character_name:trim≤200, purpose:trim≤200 |
| `saved_roll_update` | REST | PUT /api/campaigns/{id}/macros/{macroId} | macro_id, at least one of name/expression/character_name/purpose (empty clears character_name/purpose, null preserves) |
| `saved_roll_delete` | REST | DELETE /api/campaigns/{id}/macros/{macroId} | macro_id; current user and campaign only |
| `campaign_transfer_dm` | REST+buffer | PUT /api/campaigns/{id}/gm; listen for campaign.gm.transferred | user_id → userId; CozyVTT v1.7.0+, caller must be GM/owner/admin, target must already be a member |
| `character_hitdice_spend` | WS | character.hitdice.spend | character_id/index:int≥0; FIFTH_EDITION (legacy DND_5E) only, pending, no rolling/healing |
| `session_list` | REST | GET /api/campaigns/{id}/sessions | No parameters; at most 50 sessions, descending order, including active sessions |
| `session_notes_update` | REST | PUT /api/campaigns/{id}/sessions/{sessionId}/notes | session_id/notes≤2000; GM, empty string clears notes |
| `map_create` | REST | POST /api/campaigns/{id}/maps | name/image_url/width/height; grid_size:int≥1=50, spirit_layer_url:null/string; returns `{map}` |
| `map_delete` | REST | DELETE /api/campaigns/{id}/maps/{mapId} | map_id; GM only, cannot delete current map; returns `{message}` |
| `token_delete` | REST | DELETE /api/campaigns/{id}/maps/{mapId}/tokens/{tokenId} | map_id/token_id; GM only, removes token, not sheet; returns `{message}` |
| `character_delete` | REST | DELETE /api/characters/{characterId} | character_id; owner only, deletes sheet itself; returns `{message}` |
| `game_system_list` | REST | GET /api/game-systems | No parameters; built-in game systems and enabled installed packages (CozyVTT v1.8.0+) |
| `game_system_definition_get` | REST | GET /api/game-systems/{systemId}/definition | system_id, optional if_none_match=null (If-None-Match, bare checksums auto-quoted); returns definition+checksum or `{not_modified:true}` on 304 |

### 4.1 System gates and capability status

CozyVTT `v1.7.0+` defines three canonical built-in game systems (`FIFTH_EDITION`, `FANTASY_D20`, `HORROR_D100`, `backend/src/utils/rules/systemRules.ts`), preserves legacy aliases (`DND_5E`→`FIFTH_EDITION`, `PATHFINDER_2E`→`FANTASY_D20`, `CALL_OF_CTHULHU_7E`→`HORROR_D100`, plus historical `SHADOWRUN_6E`, `backend/src/legacy/gameSystemAliases.ts`), and `v1.8.0+` supports installed game system packages whose IDs match `^[a-z0-9-]{3,40}$`.

- `creature_search source=srd`: `FIFTH_EDITION` (legacy `DND_5E`). When `source` is omitted, other built-in, installed-package, and unset flexible campaigns default to `custom`.
- `initiative_manage action=roll`: passes for `FIFTH_EDITION` (including `initiativeAdvantage`), `FANTASY_D20`, `HORROR_D100` (places by DEX without dice), installed packages (`table.initiative`), and legacy `DND_5E`/`PATHFINDER_2E`/`SHADOWRUN_6E`. Legacy `CALL_OF_CTHULHU_7E` and unset flexible (`None`) campaigns stay gated. Structural actions are GM-only; a controlling player may roll for an existing combatant before combat, subject to upstream checks.
- `character_hitdice_spend`: `FIFTH_EDITION` (legacy `DND_5E`) only; flexible and other campaigns fail. There is no reliable WS capability probe, no additional version rejection, and no fabricated confirmation of spending.
- `character_temp_hp_set`: `FIFTH_EDITION`, `FANTASY_D20` (legacy `DND_5E`/`PATHFINDER_2E`), and installed packages (`allow_packages=True`; package runtime support depends on `table.hitPoints`). `HORROR_D100`, legacy `CALL_OF_CTHULHU_7E`, and flexible campaigns fail the gate.
- Other tools are not restricted by game system; the server validates membership, role, and resource permissions.
- `campaign_get.features` reports `srd_creature_library`, `homebrew_creature_library`, `initiative_roll`, `documents`, `saved_rolls`, `dm_transfer`, `hitdice_spend`, `temp_hp`, `whispers`, and `game_systems`. Unprobed REST capabilities (`documents`, `saved_rolls`, `dm_transfer`, `whispers`, `game_systems`) stay `"unknown"`; `hitdice_spend` and `temp_hp` report `false` when gated out and `"unknown"` when gated through. `unknown` never establishes support.
- `campaign_get.role` comes from `userRole` or the current user's membership (`GM`/`DM`/`PLAYER`/`SPECTATOR`). `owner` is `{id,is_me}`, with `null` where evidence is missing. Never treat the owner as GM by inference.

### 4.2 Breaking chat_read migration

The old call `chat_read(limit=20,offset=20)` is no longer accepted. Start with `chat_read(limit=20)`; if the response contains a non-null `pagination.nextCursor`, call `chat_read(limit=20,cursor=<original value>)` next. Pass messages/pagination through unchanged (persisted whispers you sent or received appear in your message history). Do not construct offset, before, total, or custom cursors; dice rolls do not occupy message pages.

Older instances without `nextCursor` allow only the latest page. Subsequent cursor calls return: `"This instance does not support reliable cursor pagination for history; only the latest page can be read."` If the first call already supplies a cursor, inspect the actual response and reject missing `nextCursor` too; never present a repeated latest page as history. Invalid cursor/limit errors do not trigger fallback retries.

### 4.3 Documents

- Edit rights remain server-authoritative by asset scope: `ADMIN` for any scope, `USER` uploader, `GLOBAL` uploader who is also a global asset manager, and `CAMPAIGN` current-member uploader or GM. `canEdit` in campaign documents and `canChange` in assets pass through unchanged when supplied; denied edits remain resource 404.
- `scope` uses `USER`/`CAMPAIGN`/`GLOBAL`, not `personal`. `USER` means personal documents; an admin `USER` listing automatically adds `uploadedBy=<current user ID>`. `GLOBAL` is readable after login; `CAMPAIGN` creation requires that campaign's GM role.
- Upload local PDF/txt/md with `type=DOCUMENT`; join tags as a comma-separated string. The server validates file signatures, UTF-8/control characters, actual size limits, and scope permissions.
- Direct creation: `name` trim 1..200, `description` trim ≤1000; `content` may be empty, UTF-8 ≤900 KiB, with NUL/C0/DEL forbidden except TAB/LF/FF/CR. Content updates have the same limits. JSON bodies also face the server's 1 MiB limit.
- `MAX_DOCUMENT_SIZE_MB` is an upstream environment variable, default 50; admin settings only display it, and changes require restart. The bridge does not impose a fixed 50 MiB upload cap.
- Discover private documents shared with the campaign via `campaign_document_list`, then read content via `document_read`. Do not first check permissions using `/api/assets/{id}` metadata: that endpoint can reject shared `USER` files.
- txt/md returns `{mime_type,etag,content}` (upstream commonly serves md as `text/plain`). PDFs return `{mime_type:'application/pdf',etag,file_path,file_size}`, with raw bytes atomically written to project `downloads/<document_id>.pdf`; other binary content uses `.bin`. Reject filename traversal and a symlinked `downloads` directory. `downloads` is excluded from Git.
- Send `etag` unchanged as `If-None-Match`; 304 → `{not_modified:true}`. The caller reuses existing results; the bridge does not automatically download again. Local users manage downloaded content; upstream deletion does not remove local copies.
- Editing follows the scope rules above and does not support PDFs. `document_share`/`document_unshare` require the current campaign's GM role; on CozyVTT `v1.5.4+`, even platform admins cannot share another user's private `USER` document. `shared=false` means a native document with no link to revoke. Unshare neither deletes the asset nor revokes access granted by `GLOBAL`, native `CAMPAIGN` scope, or other shares.
- Creation/editing/upload passes through upstream JSON such as `{asset}`; lists pass through `assets`/`pagination` or `documents`. Asset deletion may be allowed for uploader/GM/admin depending on scope, as enforced by the server.

### 4.4 Saved Rolls, GM transfer, Hit Dice, and Temporary HP

- Saved Rolls are `DiceMacro`, strictly per-user/per-campaign; any member can manage their own macros. `saved_roll_list` returns complete macros. Callers cannot impersonate others with `userId`; there is no `saved_roll_get` or invented execute endpoint. `saved_roll_create` and `saved_roll_update` accept optional `character_name` (wire `characterName`) and `purpose` (each trimmed to ≤200 characters, `v1.6.0+`); on create, null or blank omits them, while on update, `null` preserves the existing value and an empty/blank string sends `""` to clear it upstream. The server parses expressions (including `d%` and trailing `adv`/`dis`) when saving; to execute a macro, pass its expression to `dice_roll`.
- GM transfer and owner reclaim use canonical `PUT /api/campaigns/{id}/gm` (`routes/campaigns.ts:1391`, CozyVTT `v1.7.0+`); for reclaim, `user_id` is the owner's own ID. The former GM becomes `PLAYER`, the new GM must already be a member, and `ownerId` remains unchanged. Clear caches after REST success; do not simulate transfer with two role updates.
- `character_hitdice_spend {characterId,index}` spends one remaining use from a `FIFTH_EDITION` (legacy `DND_5E`) sheet's `data.hitDice`. Success normally broadcasts `character.updated`; failure appears as `error` → `system.error`. Dispatch returns pending (`E_PENDING`). Hit Dice spending, rolling, and `token_hp_update` healing are three separate steps with no transaction or ACK.
- `character_temp_hp_set {characterId,temporary}` sets non-stacking temporary HP (`1..99999`, replacing existing temporary HP) through WS `character.hp.temporary` (`CozyVTT v1.6.0+`). Gated locally to `FIFTH_EDITION`, `FANTASY_D20` (and legacy aliases), and installed packages (`table.hitPoints`); returns pending (`E_PENDING`).
- `dice_roll` supports `d%` and trailing `adv`/`dis` (`CozyVTT v1.8.0+`), maps `is_secret` → `secret` (delivering to the roller and GMs on reviewed upstream), and carries optional `purpose` (≤300 chars) and `character_name` → `characterName` (≤200 chars, display attribution only). No live multi-user secret-recipient isolation verification has been performed.

### 4.5 Character, map, and session changes

- `character_get` preserves unknown data fields. `character_update` allows only `name`/`data`/`tokenImageUrl` at the top level; sheet `data` must be an object. Every accepted patch GETs under the local lock, recursively merges sheet `data` when supplied, then PUTs once. Exact nonempty `updatedAt` is forwarded as the optimistic concurrency guard; `409 CHARACTER_CHANGED` (or `409 GAME_SYSTEM_CHANGED` on package updates, or `503` if an installed package is unloaded, `v1.8.0+`) is returned with diagnostics and never retried. If `updatedAt` is absent, the legacy unguarded path remains. This only guards edits after this tool's GET, not stale intent from an earlier read. Parsed upstream validation may discard undeclared fixed-system fields even when preserved outbound; upstream preserves server-managed `converted`/`retired` fields.
- `HORROR_D100` uses CozyVTT `v1.7.0`'s rebuilt open d100 sheet schema (while legacy CoC7e fields still survive merge-patching untouched; do not implicitly synchronize legacy `spellsAndMythos.cthulhuMythos` and `skills.cthulhuMythos.currentValue`). Non-GMs receive sheets with GM-only notes (such as `HORROR_D100` `data.notes` and installed-package `gmOnly` parts) stripped, and upstream preserves stored private notes on non-GM saves; do not reconstruct omitted private fields.
- Preserve legacy `total` and new `die`/`maximum`/`remaining`/`class` fields in 5e `data.hitDice` arrays. Do not rewrite pool structures or use PUT to simulate spend.
- `character_validate` validates fixed, flexible (`200`, `v1.5.4+`), and loaded installed-package sheets (`503` if unloaded, `v1.8.0+`), while always returning `validation_reliable:false` and `validation_note` because an unversioned running server cannot be attested (P12). Preserve upstream fields verbatim.
- `character_create` accepts `name` 1..200 and optional complete `data`. GET roster after creation; skip assign if already assigned, otherwise use `POST /api/characters/{characterId}/assign`. Failures include `created`/`assigned`/`character` and warn against duplicate creation.
- `token_hp_update` applies signed HP deltas (`-100000..100000` upstream) through WS `character.hp.update`. Upstream system rules determine temp-HP absorption and whether HP can drop below zero: `HORROR_D100` and installed packages with `belowZero: true` (`packageSheet.ts:914`, `handlers/characters.ts:84-86,110,238`) permit negative HP even though `WEBSOCKET_DOCUMENTATION.md:870` omits package `belowZero` handling.
- `token_add` `width`/`height` are integers 1..10; `controlled_by` → `controlledBy`; optional `auto_place: true` sends `autoPlace: true` (`v1.8.0+`) so upstream picks the nearest free footprint square from `(x, y)` and numbers duplicate names under the map lock (`token_place_creature` supports the same `auto_place` parameter). Upstream checks `TOKEN` asset type (`v1.6.0+`).
- `token_move` requires a known `GM`/`DM`/`PLAYER` role before writing and rejects `SPECTATOR`/unknown; the server then checks GM or `controlledBy=current user`. On both REST and WS token.move, PLAYER must use the current campaign map; GM (legacy DM) may use any map of this campaign. CozyVTT `v1.5.4+` schedules a debounced `map.changed` broadcast for the current map on REST token updates, while older servers do not; REST persistence still returns `broadcast_confirmed: false`.
- Upstream requires whole-square token coordinates and clamps accepted footprints at the map edge. Preserve the server's returned coordinates and `400` diagnostics; do not round caller input. New map dimensions are limited to 500 squares, map images must be `MAP` assets (including versioned drawn-map URLs on `v1.6.0+`), and `gridSize` outside 10..500 defaults to 50 on creation.
- `map_switch` saves through REST (`v1.5.4+` also emits `map.changed` directly from `set-current`), then sends WS `map.change` and reports `persisted` separately from `broadcast_pending`. WS dispatch failure returns `ok=false` with `persisted=true`/`broadcast_pending=false`/`confirmed=false`; do not roll back or replay REST.
- `initiative_read(refresh=true)` sends `initiative.request_state` and waits at most 2 seconds for a new current-generation event. Timeout means unknown state, not proof that combat has not started. `refresh=false` may return cached state marked `stale`. On `v1.8.0+`, `initiative_manage` `remove`/`end` clears token initiative values upstream.
- `session_manage` supports `start` (`POST /api/campaigns/{id}/sessions`), `resume` (`PUT /api/campaigns/{id}/resume`, `v1.5.4+`, reopens a paused session without reverting mid-break edits), and `pause`/`end` (resolving `activeSession.id`). `notes` (≤2000 characters, shared campaign-wide) and `save_state` apply only to `end`. Empty end notes do not clear existing content; `session_notes_update` clears notes when empty after trimming. Lists may include unfinished sessions; recap edits do not broadcast or end the session again.

### 4.6 Map creation and resource deletion

- `map_create` requires a nonblank name, a nonempty existing image asset ID/URL, and positive integer width/height in grid units. It sends `{name,imageUrl,width,height,gridSize}` plus `spiritLayerUrl` when non-null; `grid_size` defaults to 50 pixels per grid square. It neither uploads images nor switches the current map. Upstream checks GM/image permissions (`MAP` asset type, including versioned drawn-map URLs on `v1.6.0+`), trims the name, normalizes asset URLs, and supplies default `fogEnabled`/`globalIllumination`/`explorationEnabled` (`false`).
- `map_delete` removes the map and its stored tokens/state (GM only) and broadcasts `map.deleted` to GM sockets (`v1.6.0+`, `routes/maps.ts:1315`). The server rejects deletion of the current map with HTTP 400; use `map_switch` first.
- `token_delete` removes only the specified map token (GM only). It does not delete its linked sheet, adjust HP, or require a second initiative write (upstream removes its combatants, repairs initiative order, and schedules a debounced `map.changed` for the current map on `v1.5.4+`). `token_hp_update` adjusts sheet HP through WS and takes a **character ID**, not a token ID.
- `character_delete` permanently deletes the sheet itself (owner only; GM authority alone is insufficient) and broadcasts `roster.updated` (`v1.5.4+`). Map tokens remain.
- All four use REST only, pass through `{map}` or `{message}` inside `{ok:true,data}`, and do not claim a WS broadcast receipt. Deletes have no undo tool; repeated deletion leaves the resource absent but can return 404.

### 4.7 Game systems and whispers

- `game_system_list` calls `GET /api/game-systems` (`CozyVTT v1.8.0+`) for any signed-in user, returning built-in systems and enabled installed packages (disabled packages are omitted). Pre-1.8.0 servers return `E-old` on the route-missing 404.
- `game_system_definition_get(system_id, if_none_match=None)` calls `GET /api/game-systems/{systemId}/definition` (`CozyVTT v1.8.0+`) to fetch an installed package's full JSON definition (up to 1 MB) and checksum. Disabled packages remain readable only to members/owners of campaigns or characters using them and admins; built-in or unknown IDs return 404. Passing `if_none_match` sends `If-None-Match` (auto-quoting bare checksums while preserving `*`, quoted tags, and `W/` weak tags); HTTP `304` returns `{not_modified: true}`.
- `chat_send` defaults to `type="GM"` (accepting `"GM"`, legacy `"DM"`, and `"PLAYER"`). Optional `recipient_id` sends wire `recipientId` (`CozyVTT v1.6.0+`) for a private `WHISPER` visible only to sender and recipient (not other GMs; self-whispers rejected upstream). Optional `client_id` (`^[A-Za-z0-9_-]{1,64}$`) sends wire `clientId` (`CozyVTT v1.5.4+`) for 10-minute upstream deduplication.

## 5. Fallback and error rules

| Condition | Bridge error / behavior |
|---|---|
| HTTP 404 with upstream message exactly `The requested resource does not exist` | **E-old**: `This CozyVTT instance does not provide this feature; upgrade to a supported version and retry.` |
| Other HTTP 404 (Document/Macro/Session/Asset/Campaign/Package not found, etc.) | **E-resource**: `Resource not found or inaccessible to the current account (HTTP 404): <upstream message>` |
| Login HTTP 401 or HTTP 403 `Password Sign-In Off` | Terminal `CredentialsRejected`: stop password retries in this process until credentials/server auth config are updated and the bridge restarts |
| Login HTTP 429 or HTTP 503 with `Retry-After` | Extend monotonic cooldown (≥180s minimum) and surface upstream message without retry loops |
| HTTP 409 `CHARACTER_CHANGED` / `GAME_SYSTEM_CHANGED` or HTTP 503 unloaded package | Preserve `HTTP <status>: <message>` and `data:{status,upstream}` without automatic retry |
| HTTP 400/401/403/413/429/500, etc. | Preserve `HTTP <status>: <message>`; `data.status`/`upstream` retain validation details and codes |
| HTTP 304 on `document_read` or `game_system_definition_get` | Return `{not_modified: true}` without body or re-download |
| Old upload route exists but rejects DOCUMENT with 400 | Pass through the unsupported-type error; do not change scope, re-upload, or misreport a missing route |
| Old chat response lacks `nextCursor` and a history cursor is requested | Return `E-cursor`; permit the latest page without a cursor |
| WS write dispatched without a business ACK | `sent:true,confirmed:false,status:"pending"`; Hit Dice and Temp HP use `E-pending`; errors surface via `events_poll` |
| Character created but assignment failed / map saved but broadcast failed | `ok=false` + recovery data; clearly report completed side effects and prohibit blind write retries |

Do not permanently disable features after a business 404, infer missing capabilities from empty lists, turn PDFs into `_raw` strings, fall back to public uploads, treat WS timeouts as proof that nothing was spent, or modify membership to bypass permission failures.

## 6. Logging, testing, and delivery

- Logs go to project `logs/`. Do not log uploaded content, PDF bytes, Cookies, passwords, or full authentication requests. Preserve business errors for diagnosis. Do not commit logs or downloads.
- Primary verification: `.venv/bin/python -m pytest -q`. HTTP uses `responses` mocks; WS uses `FakeSIO`. Test fixtures block real TCP, including in the stdio subprocess.
- Cover legacy contracts, 44-tool / 112-parameter registration and presets, chat cursor/offset rejection, whispers + `clientId` dedup, Saved Roll `characterName`/`purpose`, token `autoPlace`, session `resume`, canonical `/gm` transfer, Hit Dice and Temp HP system gates/pending receipts, `game_system_list` and `game_system_definition_get` ETag/304, 24 WS events + 5-reason access revocation, login `403 Password Sign-In Off` and `503 Retry-After`, multipart retries/raw/304, both 404 categories, `HORROR_D100` / package validation and `validation_reliable: false`, OCC `409` / `503`, token roles/sizes, map step results, and fresh initiative state.
- Offline schema check: `.venv/bin/python scripts/schema_coverage.py` (44/44 tools, 112/112 parameters, 44/44 annotations).
- `scripts/smoke_v150.py` defaults to CozyVTT `v1.8.2` (`eb73dd8af1634365577eb0cff098fa28a2ea32f1`), accepts `GM`/`DM`/`PLAYER`/`SPECTATOR`, `HORROR_D100`/`CALL_OF_CTHULHU_7E`, and `GET /api/game-systems`, and supports `--dry-run` offline pin validation. Live smoke runs require separate explicit authorization and are outside offline verification.

## 7. Non-goals

Account/invitation/OIDC/MFA management, Personal API Key REST-only mode, rules calculations, concurrent campaigns, map uploads, Personal Notes, a separate `saved_roll_get`, live deployment, and upstream fixes are outside this bridge's scope. Document file uploads are included.
