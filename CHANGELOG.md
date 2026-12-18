# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/); versions follow semver.

## [0.7.0] - 2026-12-19

### Breaking

- `campaign_transfer_dm` now calls canonical `PUT /api/campaigns/{id}/gm` (`routes/campaigns.ts:1391`, CozyVTT `v1.7.0+`) instead of legacy `/dm`.
- `chat_send` now defaults `type` to `"GM"` (CozyVTT `v1.7.0+`; `"DM"` and `"PLAYER"` remain accepted).
- `scripts/smoke_v150.py` defaults updated to CozyVTT `v1.8.2` (`eb73dd8af1634365577eb0cff098fa28a2ea32f1`).
- **Migration**: Operators running CozyVTT `< v1.7.0` (`v1.5.x`) must pin `cozyvtt-mcp v0.6.1`. Clients targeting CozyVTT `v1.7.0+` / `v1.8.2` require no tool-name changes.

### Added

- **3 new tools (41 → 44 tools, 100 → 112 parameters)**:
  - `character_temp_hp_set(character_id, temporary)` (WS `character.hp.temporary`, preset `play`): sets 1..99999 non-stacking temporary HP; gated to `FIFTH_EDITION`/`FANTASY_D20` (and legacy aliases) plus installed packages; returns a P01 pending receipt.
  - `game_system_list()` (REST `GET /api/game-systems`, preset `roster`): lists built-in game systems and enabled installed packages (`CozyVTT v1.8.0+`).
  - `game_system_definition_get(system_id, if_none_match=None)` (REST `GET /api/game-systems/{id}/definition`, preset `roster`): reads an installed package's full JSON definition and checksum with `If-None-Match` ETag / HTTP `304 {not_modified: true}` support (auto-quoting bare checksums; `CozyVTT v1.8.0+`).
- **4 new WS subscriptions (20 → 24 `LISTEN_EVENTS`)**: `campaign.gm.transferred` (`routes/campaigns.ts:1362`, replacing removed `campaign.dm.transferred` in `v1.8.0`), `campaign.settings.updated` (`routes/campaigns.ts:580`), `gameSystem.changed` (`v1.8.0` package updates/restores/removals), and `map.deleted` (`routes/maps.ts:1315`).
- `chat_send` gains optional `recipient_id` (`recipientId`, private whispers, `CozyVTT v1.6.0+`) and `client_id` (`clientId`, `^[A-Za-z0-9_-]{1,64}$`, 10-minute deduplication, `CozyVTT v1.5.4+`).
- `saved_roll_create` and `saved_roll_update` gain optional `character_name` (`characterName`) and `purpose` metadata (trimmed ≤200 chars; empty string clears on update, `null` preserves; `CozyVTT v1.6.0+`).
- `token_add` and `token_place_creature` gain optional `auto_place=False` (`autoPlace: true`, nearest-free-square placement and duplicate numbering, `CozyVTT v1.8.0+`).
- `session_manage` adds `action="resume"` (`PUT /api/campaigns/{id}/resume`, `CozyVTT v1.5.4+`).
- `campaign_get.features` adds `temp_hp`, `whispers`, and `game_systems` capability keys and reports system gates across `FIFTH_EDITION`, `FANTASY_D20`, `HORROR_D100`, installed packages, and legacy aliases.

### Changed

- Primary pinned upstream baseline updated to **CozyVTT `v1.8.2`** (`eb73dd8af1634365577eb0cff098fa28a2ea32f1`, published `2026-12-11`), adapting to upstream `v1.5.4`–`v1.8.2` changes.
- Updated tool-set presets to 44 tools: `play` (21), `docs` (9), `roster` (9), `macros` (4), `admin` (1), `all` (44).
- Updated system gating and role recognition for canonical `v1.7.0+` system IDs (`FIFTH_EDITION`, `FANTASY_D20`, `HORROR_D100`), installed game system packages (`^[a-z0-9-]{3,40}$`), and `GM` role while retaining legacy aliases (`DND_5E`, `PATHFINDER_2E`, `CALL_OF_CTHULHU_7E`, `SHADOWRUN_6E`, `DM`).
- `initiative_manage(action="roll")` now passes for `FIFTH_EDITION` (incl. `initiativeAdvantage`), `FANTASY_D20`, `HORROR_D100` (DEX placement, no dice), installed packages (`table.initiative`), and legacy aliases; legacy `CALL_OF_CTHULHU_7E` and unset flexible campaigns remain gated.
- `token_move` accepts `GM`/`DM`/`PLAYER`; `campaign.role.changed` accepts `GM`/`DM`/`PLAYER`/`SPECTATOR`.
- Refreshed tool descriptions and contract guidance for rebuilt `HORROR_D100` open d100 sheets (`v1.7.0`), GM-only notes and package `gmOnly` stripping, Flexible validation (`200`, `v1.5.4+`), `409 GAME_SYSTEM_CHANGED` and `503` unloaded package errors (`v1.8.0`), server-preserved `converted`/`retired` fields, `dice_roll` `d%` and trailing `adv`/`dis` (`v1.8.0+`, retaining 2.1s actual-send throttling), REST-only Personal API Keys (`X-API-Key`, confirming session cookies remain required for Socket.IO), and `character_validate` keeping `validation_reliable: false` (P12).
- `scripts/smoke_v150.py` accepts `GM`/`DM`/`PLAYER`/`SPECTATOR`, `HORROR_D100`/`CALL_OF_CTHULHU_7E`, and `GET /api/game-systems`.
- Synchronized package version to `0.7.0` in `pyproject.toml` and `uv.lock` without dependency changes.

### Fixed

- Login HTTP `403` with `error: "Password Sign-In Off"` (OIDC-only instances, `routes/auth.ts:363`) now raises terminal `CredentialsRejected`, stopping retry loops until credentials or server auth settings are updated and the bridge restarts.
- Login HTTP `503` with `Retry-After` (password hashing concurrency limit, `v1.5.4+`) now extends the monotonic cooldown (≥180s minimum) and preserves the upstream message.
- `campaign.access.revoked` now handles all 5 upstream revocation reasons (`removed`, `left`, `campaign-deleted`, `signed-out`, `not-member`), covering both refused `authenticate` joins (`v1.7.0` `websocket/events.ts:155-170`, `websocket/utils.ts:254-285`) and active session sweeps (`v1.5.4` `signInSweep.ts`).
- `CozyClient.request` now returns `{not_modified: true}` on HTTP `304` for non-raw conditional JSON GETs (`game_system_definition_get`).

### Verification

- Offline test suite: **678 passed** on Python 3.12.13 (`pytest -q` in an isolated copy of the working tree with the real-TCP guard active, leaving local `logs/` untouched; 503 v0.6.1 baseline + 175 new CozyVTT v1.5.4–v1.8.2 contract, auth, WS, smoke-pin, and path-guard cases).
- Docker wheel lock export verified via `.venv/bin/python scripts/docker_requirements.py` (78 hash-locked wheels; no dependency changes).
- Offline schema coverage verified via `.venv/bin/python scripts/schema_coverage.py`: 44/44 tools, 112/112 parameter descriptions, 44/44 annotations (4/4 hints), 44/44 minimum description lengths, and offline discovery (`server._ctx is None`). Offline stdio tool-budget measurements verified via `scripts/measure_tool_budget.py` across all 6 presets (`play`: 21, `docs`: 9, `roster`: 9, `macros`: 4, `admin`: 1, `all`: 44).
- Pinned upstream review of CozyVTT `v1.8.2` (`eb73dd8af1634365577eb0cff098fa28a2ea32f1`, published `2026-12-11`): complete `backend/docs` diff (`v1.5.3` → `v1.8.2`: 161→201 REST operations matching Express 201/201, 91→105 WS event entries), `docs/api-changes/1.5.4.md`–`1.8.2.md`, and `backend/src` inspection. Observed upstream doc-vs-code discrepancies at `v1.8.2`: `WEBSOCKET_DOCUMENTATION.md:870` omits installed-package `belowZero: true` HP behavior (`packageSheet.ts:914`, `handlers/characters.ts:84-86,110,238`); generated WS inventory omits `ping` (C→S) and `error` (S→C); `WEBSOCKET_DOCUMENTATION.md:3` header date is stale (`2026-10-31`).
- **Limits**: No live smoke was run against CozyVTT `v1.8.2`. The 2026-10-04 DM read-only live smoke against `v1.5.0` (`b03e287`) remains the last recorded live run; historical `v1.5.3`/`v1.4.0`/`v1.2.2` records remain unchanged.

## [0.6.1] — 2026-10-23

### Fixed

- Generalized the read-only smoke helper's deployment pin with `--deployed-version` and `--deployed-revision`, defaulting to CozyVTT v1.5.3 (`1dd6bccd536afe1defc48dfc42378653e86d6343`). Deployment evidence must match both supplied values; the report records that pin. The existing `scripts/smoke_v150.py` invocation path is retained and explicit pins can select other upstream revisions.

### Added

- `--dry-run` validates deployment evidence offline and writes a report identified as a dry run, before reading credentials or creating runtime/network objects. It retains the explicit authentication-mode choice and `COZYVTT_SMOKE=1` gate; it does not claim a live smoke result.

### Changed

- Updated English/Chinese smoke usage and the AI entry, and synchronized package metadata to 0.6.1 without dependency changes. This release changes tooling only: no runtime tool signatures or behavior changed. HTTP/WS allowlists, read-only enforcement, the offline TCP guard, login gating and live teardown remain unchanged.

### Verified

- 503 offline tests passed on Python 3.12.13 (456 baseline + 39 pin cases + 8 mocked workflow cases); the targeted smoke/adaptation suite passed 198 tests. Seven CLI dry-run cases verified the retained filename with defaults, explicit v1.5.3, v1.5.3 with `--ws`, explicit v1.5.0 and a custom pin, plus rejection of mismatched CLI/evidence revisions. A socket audit hook recorded zero socket operations. No new live campaign run or dependency update was performed.

## [0.6.0] — 2026-10-23

### Changed

- Reviewed CozyVTT v1.5.0 (`b03e287`) through v1.5.3 (`1dd6bcc`), including both backend REST/WS documentation snapshots and implementation. Updated scope-aware document edit guidance, Keeper-note filtering, newer input limits and conservative dice throttling. Public tool signatures remain unchanged; this is selected offline coverage, not full v1.5.3 or live compatibility certification.

### Fixed

- Encode resource IDs consistently in character, map, token, creature and dependent session/assignment REST paths. Malformed IDs can no longer normalize to another resource; valid identifiers and tool signatures remain unchanged.

- Preserve login Retry-After across failed context cleanup, including HTTP-date values. A new context cannot bypass a longer server cooldown.
- Stop password attempts after login HTTP 401 until corrected credentials are loaded by restarting the bridge. This covers startup, keepalive and reconnect recovery and avoids repeatedly triggering CozyVTT v1.5.3's per-account wrong-password limit. Transient failures retain bounded cooldown recovery; business-request 401 retains its one-retry policy.
- Reject malformed business REST responses instead of reporting HTML, empty HTTP 200 or non-object JSON as a successful document/map write. Preserve status with `INVALID_RESPONSE`, warn that writes are unconfirmed, and prevent subsequent map broadcasts without replaying writes. Raw content, ETag/304, empty HTTP 204 and `/health` reachability behavior remain covered.
- Handle `campaign.access.revoked` from newer servers with current-generation/scope guards, immediate authentication/role/cache invalidation, preserved event/error diagnostics, and sign-out credential refresh. Keep legacy error handling and pending-write receipts without replay.

### Verified

- 456 offline tests passed on Python 3.12.13, including real FastMCP schema/stdio checks; 41 tools and their parameter schemas/defaults/annotations remain unchanged. New coverage proves the defects against original code and checks selected v1.5.3 responses. No live campaign access, deployment or dependency update was performed; this release entry only records the version bump.

## [0.5.0] — 2026-10-04

### Added

- Pinned CozyVTT v1.5.0 bridge coverage for `campaign.role.changed`, `map:settings:updated`, `token:appeared`, and `token:disappeared` (19 broadcast subscriptions); a guarded read-only REST/passive-WS smoke helper.
- Offline coverage for v1.5.0 payloads, nullable fields and exact error envelopes; a path-aware public-contract comparison covering parameter definitions, annotations and all preset memberships.

### Changed

- Every accepted `character_update` patch now GETs under the process lock before PUT and forwards the exact nonempty `updatedAt` guard when present. A 409 retains upstream diagnostics and is not retried. The guard covers this tool's GET→PUT interval only, not stale intent from an earlier read; a genuinely absent `updatedAt` retains the legacy unguarded path. Upstream parsed fixed-system sheet persistence can drop undeclared fields even when the bridge preserves them outbound.
- Corrected map authorization guidance: on both REST and WS `token.move`, PLAYER must use the current campaign map while DM may use any map of this campaign. Other upstream control, plane and session-state checks still apply; REST token persistence does not confirm a broadcast. WS write receipts remain `sent:true,confirmed:false,status:"pending"`.
- Refreshed permission, map/token projections and validation guidance. `character_validate` still reports `validation_reliable:false`; an unversioned deployment is not detected or attested by the bridge.
- Declared exact CozyVTT **v1.5.0** (`b03e287`) as the primary tested baseline. v1.2.2/v1.4.0 rows remain historical; this is an explicit version pin, not a v1.5.x or future-compatibility promise.

### Fixed

- Campaign role changes and deleted-campaign WS errors invalidate cached authority. Matching role events with malformed list/dict role values remain buffered and notified without raising or overwriting authority.
- `character_create` now preserves upstream status/error details when roster assignment fails after creation, alongside the partial-created diagnostic; callers are warned not to create the character again.
- The smoke helper contains startup/login/read/cleanup failures and inherited authentication logs, validates native response shapes, and makes failed/inconclusive mandatory state comparisons or teardown return non-zero. Sanitized artifacts are written after observed cleanup. Its single-login/single-connection guards apply only to the helper.
- Corrected the offline schema checker from 37 to 41 tools.

### Verified

- **379 offline tests passed on Python 3.12.13**: 228 historical baseline + 89 adaptation cases in `tests/test_v050.py` + 62 helper cases in `tests/test_smoke_v150.py`. No failures, errors or skips. All 41 tools, 100 parameters, schemas/defaults/required fields/four annotations and preset memberships remain structurally unchanged: all41/play20/docs9/roster7/macros4/admin1. Structural digest: `57617111379c94cf96d64a217ec8914ccf8002ec42a737f76e3320b0c59ea352`; the path-aware comparison also passes. Schema coverage is 100/100 parameter descriptions, 41/41 annotations and 41/41 minimum description lengths.
- Pinned v1.4.0→v1.5.0 REST documentation: 153→154 operations (one added, none removed); WS directional inventory: 85→90. These inventory counts are not new bridge tool counts.
- Recorded live smoke on **2026-10-04 15:44 CST**: DM, `CALL_OF_CTHULHU_7E`, PREPARATION; 22 requests (one login POST + 21 GETs), one passive WS connection, only `authenticate` and `initiative.request_state` emits; **16/16 checks**. Campaign id/status/currentMapId/roster ids compared equal before/after. Post-cleanup worker termination, socket/session closure and process exit 0 were recorded, with the observed exit matching the artifact. Deployment identity is **operator-attested**, not probe-discovered; `/health` is reachability evidence only.
- **Limits:** no live campaign writes, conflict-write roundtrip, multi-user visibility or secret-recipient isolation testing. Optional character/document checks were skipped because the campaign has zero character sheets and zero readable documents. Sessions, Saved Rolls and custom creature results were empty; passing their list envelopes does not verify nonempty or write behavior. The recorded helper run does not verify every tool, full production lifecycle/reconnect behavior, or other-client absence. No new live run or container build was performed during release preparation.

## [0.4.0] — 2026-09-21

### Added

- Optional `--toolsets` / `COZYVTT_MCP_TOOLSETS` presets: `play`, `docs`, `roster`, `macros`, `admin`, and default `all`. Comma-separated selections use union semantics; filtering happens at registration. `--list-toolsets` prints memberships and counts offline.
- Four additive REST tools: `map_create`, `map_delete`, `token_delete`, and `character_delete` (37 → 41 tools). No existing tool name, description, input/output schema, or annotation changed; existing calls need no migration.
- Offline preset/transport regressions and a portable tool-budget measurement script with interactive stdio probes. README tables record measured JSON bytes and estimated token savings.

### Verified

- 228 offline tests; stdio counts: default 41, play 20, docs 9. All 37 existing tool definitions compared unchanged. CozyVTT v1.4.0 endpoint contracts reviewed from the pinned API snapshot and source; no live campaign access or new live compatibility claim.
- The `Dockerfile` was replayed against the real base image without a Docker daemon: the `python:3.12-slim` linux/amd64 layers were pulled from a registry mirror with each layer's sha256 checked, extracted into a chroot, the seven `COPY` paths replayed, the `uv.lock` closure installed with `pip --require-hashes` using the image's own Python 3.12.14, and `ENTRYPOINT` then run with an empty environment. It answers `initialize`, lists 41 tools (20 with `--toolsets play`), and exits 0 on stdin EOF. No OCI image was assembled and no container runtime was exercised.

## [0.3.0] — 2026-09-21

### Added

- JSON Schema descriptions for all 90 parameters across 37 tools, using Annotated and Pydantic Field without changing defaults or validation.
- Explicit MCP ToolAnnotations on every tool, with conservative side-effect and idempotency hints.
- Offline `scripts/schema_coverage.py` for parameter/annotation coverage and description-length checks through a real FastMCP client.
- Python 3.12 stdio Dockerfile, .dockerignore, and a lock-only runtime-wheel exporter; discovery requires neither credentials nor a live instance.
- `glama.json` with the maintainer claim and no additional fields.

### Changed

- Rewrote tool descriptions for purpose, alternatives, permissions, side effects, pending receipts, and errors; documented shared authentication limits in MCP initialization instructions.
- Renamed three tools to the object/action convention; synchronized references and root lock metadata. Tool count, defaults, business logic, routes, events, and result envelopes are unchanged.
- Recorded documentation/implementation discrepancies and annotation tradeoffs in `ForAI/TDQS_Quality_Report.md`, including secret-roll recipients and initiative permissions.

### Breaking

- `campaign_status` → `campaign_get`.
- `initiative_state` → `initiative_read`.
- `token_hp` → `token_hp_update`.
- Update client tool selections to the new names; no aliases are registered. Older release prose below uses current names for consistency.

### Verified

- 176 offline tests; parameter descriptions 90/90 and annotations 37/37. The `Dockerfile` was also built and booted on x86_64 (`docker 28.5.2`): the 220 MB image answers `initialize` and lists 37 tools with no environment variables set and no CozyVTT instance reachable. No live campaign access; no new Glama score is claimed.

## [0.2.1] — 2026-09-17

### Changed

- English is now the standard project language: tool docstrings (MCP tool descriptions), tool return values and error messages, logs, code comments, `scripts/` output, and `SPEC.md` are all in English. Upstream error payloads are still passed through verbatim; no behavior changes.

### Added

- `README.zh-CN.md` — full Chinese translation of the README; both files carry a language switcher (`README.md` stays the English default).

## [0.2.0] — 2026-09-17

CozyVTT v1.4.0 support. Dual baseline: v1.2.2 and v1.4.0. Adaptation driven by a full evidence-checked diff of upstream docs and sources (REST 123 → 153 endpoints, zero removals).

### Added

- **17 new tools (20 → 37)**: Documents (`document_upload/create/list/read/update/share/unshare/delete`, `campaign_document_list`), Saved Rolls (`saved_roll_list/create/update/delete`), `campaign_transfer_dm` (DM handover and owner reclaim), `character_hitdice_spend` (DND_5E-gated), `session_list`, `session_notes_update`.
- `dice_roll` gains `character_name` (Custom Roll attribution); `session_manage end` accepts `notes`.
- `events_poll` buffers `character.updated`, `campaign.dm.transferred`, `roster.updated`, `dice.historyCleared`.
- `campaign_get` reports capability keys (`documents`, `saved_rolls`, `dm_transfer`, `hitdice_spend`), `unknown` when undetectable.
- Explicit degradation on pre-v1.4.0 instances: route-missing 404 vs resource 404 are distinguished and reported with actionable messages.

### Changed

- **Breaking**: `chat_read` uses cursor pagination (`limit`, `cursor`); `offset` removed (upstream ignores it since v1.4.0).
- `map_switch` reports REST persistence separately from WS broadcast dispatch; `token_move` rejects spectators client-side; `token_add` enforces integer size 1..10.
- REST 401 invalidates WS authentication and campaign caches; losing campaign membership drops WS auth state instead of reconnect-looping.
- `character_validate` always returns `validation_reliable: false` (upstream v1.4.0 discards validation failures).

### Verified

- Offline suite 176/176; live smoke against a real v1.4.0 instance (read/write + Documents/Saved Rolls round-trips), 2026-09-17.

## [0.1.1] — 2026-09-08

### Fixed

- Codex review patch: secret dice field name (`isSecret` → `secret`) so secret rolls stopped leaking to the table; `character_update` now merge-patches instead of replacing whole sheets; `session_manage` moved to REST; roster assign flow; WebSocket lifecycle (wait for `connected` before `authenticate`).

## [0.1.0] — 2026-09-05

### Added

- Initial release: MCP bridge for CozyVTT (FastMCP, stdio) — chat narration, server-authoritative dice (open/secret), token/map control, initiative, character sheet read/write, creature library search, session management.
- System gating by campaign `gameSystem` enum (`creature_search source=srd` → DND_5E only; `initiative_manage action=roll` → DND_5E/PATHFINDER_2E/SHADOWRUN_6E; fail-closed on flexible campaigns); `campaign_get().features` reports available gated capabilities.
- Auth discipline: `rememberMe` login, 10-min keepalive, ≥3-min re-login spacing, 429 exponential backoff.
- WS listener with 500-event ring buffer, single reconnect worker, `events_poll` cursor semantics.

[0.7.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/yanjingzhaisun/cozyvtt-mcp/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/yanjingzhaisun/cozyvtt-mcp/releases/tag/v0.2.1
[0.2.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/releases/tag/v0.2.0
[0.1.1]: https://github.com/yanjingzhaisun/cozyvtt-mcp/releases/tag/v0.1.1
[0.1.0]: https://github.com/yanjingzhaisun/cozyvtt-mcp/releases/tag/v0.1.0
