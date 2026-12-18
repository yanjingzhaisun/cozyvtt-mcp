"""Read tools: campaign_get / chat_read / events_poll / map_list /
initiative_read / character_list / character_get / character_validate /
creature_search / game_system_list / game_system_definition_get"""
from __future__ import annotations

from typing import Annotated

from mcp.types import ToolAnnotations
from pydantic import Field

from tools import (
    E_CURSOR, FIFTH_EDITION_SYSTEMS, is_fifth_edition, require_system,
    supports_initiative_roll, supports_temp_hp, wrap,
)
from tools.document_tools import segment


def register(mcp, get_ctx) -> None:

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def campaign_get() -> dict:
        """Read campaign identity, role, health, current map, and capability evidence.
        Use this for orientation; use map_list for all maps and session_list for sessions.
        Read-only for campaign members; /health reachability is not feature support, and
        unprobed capabilities remain unknown. Repeating reads does not change game state.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        health = {"reachable": False}
        try:
            h = ctx.client.get("/health")
            health = {"reachable": True, "detail": h if isinstance(h, dict) else {}}
        except Exception:
            # The frontend SPA may handle /health; a 200 response still indicates reachability
            try:
                ctx.client.get("/api/auth/ping")
                health = {"reachable": True, "detail": {"via": "/api/auth/ping"}}
            except Exception as e2:
                health = {"reachable": False, "error": str(e2)}
        camp = ctx.read_campaign()
        current_map = None
        if camp.get("currentMapId"):
            try:
                maps = ctx.client.get(f"/api/campaigns/{ctx.campaign_id}/maps").get("maps", [])
                current_map = next((m for m in maps if m.get("id") == camp["currentMapId"]), None)
            except Exception:
                pass
        system = camp.get("gameSystem")
        # Report features allowed by the campaign system; see tool docstrings for individual gates
        features = {
            "srd_creature_library": is_fifth_edition(system),  # Open5e provides 5e content only
            "homebrew_creature_library": True,
            "initiative_roll": supports_initiative_roll(system),
            "documents": "unknown",
            "saved_rolls": "unknown",
            "dm_transfer": "unknown",
            "hitdice_spend": "unknown" if is_fifth_edition(system) else False,
            "temp_hp": "unknown" if supports_temp_hp(system) else False,
            "whispers": "unknown",
            "game_systems": "unknown",
        }
        return {
            "health": health,
            "campaign": {k: camp.get(k) for k in
                         ("id", "name", "status", "gameSystem", "currentMapId", "description", "ownerId")},
            "features": features,
            "feature_evidence": {
                "new_api": "New endpoints have not been probed; unknown does not mean supported",
                "hitdice_spend": "Only FIFTH_EDITION (legacy DND_5E) passes the system gate; WS has no reliable capability probe",
                "temp_hp": "FIFTH_EDITION/FANTASY_D20 (legacy DND_5E/PATHFINDER_2E) and installed packages pass the gate; package support depends on table.hitPoints",
            },
            "role": ctx.role_from_campaign(camp),
            "owner": {"id": camp.get("ownerId"),
                      "is_me": camp["ownerId"] == (ctx.auth.user or {}).get("id") if camp.get("ownerId") else None},
            "current_map": current_map and {k: current_map.get(k) for k in ("id", "name", "width", "height")},
            "me": ctx.auth.user,
        }

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def chat_read(
        limit: Annotated[
            int, Field(description=(
                'Page size, 1..100 messages; defaults to 20.'
            )),
        ] = 20,
        cursor: Annotated[
            str | None, Field(description=(
                'Opaque pagination.nextCursor from the previous response; null starts with the '
                'latest page. Do not construct cursors or offsets.'
            )),
        ] = None,
    ) -> dict:
        """Read persisted campaign messages with opaque cursor pagination.
        Use chat_read for narration history; use events_poll for dice results and live events.
        Read-only for campaign members. Start without a cursor, then pass nextCursor unchanged;
        stop at null. Older servers support only the latest page and reject cursor history.
        DICE_ROLL entries are excluded. Repeated reads do not consume messages.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be in 1..100")
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise ValueError("cursor must be a nonempty string or null")
        ctx = get_ctx()
        if cursor is not None and ctx._cursor_supported is False:
            raise ValueError(E_CURSOR)
        params = {"limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        result = ctx.client.get(
            f"/api/campaigns/{ctx.campaign_id}/messages",
            params=params)
        ctx._cursor_supported = isinstance(result.get("pagination"), dict) and "nextCursor" in result["pagination"]
        if cursor is not None and not ctx._cursor_supported:
            raise ValueError(E_CURSOR)
        return result

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def events_poll(
        since: Annotated[
            int, Field(description=(
                'Last next_seq received, integer >=0; 0 starts at the oldest retained event. A '
                'cursor beyond this process resets to 0.'
            )),
        ] = 0,
        limit: Annotated[
            int, Field(description=(
                'Maximum events per page, 1..500; defaults to 100. Continue with next_seq when '
                'has_more is true.'
            )),
        ] = 100,
    ) -> dict:
        """Read buffered campaign events and asynchronous write errors without consuming them.
        Use after WS writes; use chat_read for persisted chat history. May connect WS lazily,
        but does not change game state. Returns earliest seq > since first; advance using
        next_seq (latest_seq is its alias), not high_water_seq. Check gap for eviction from
        the 500-event buffer, cursor_reset after process restart, and has_more for pagination.
        Inspect system.error and relevant state to assess pending writes; broadcasts are not
        correlated ACKs. Buffered events remain available on connection failure, marked stale;
        this is not durable dice history. Forwards GM transfers (campaign.gm.transferred), role,
        settings, game-system, map, token, and access-revocation notifications; drag frames remain
        observations, not proof of persisted state. Repeated reads can include newly arriving events.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        connection_error = None
        try:
            ctx.ensure_ws()
        except RuntimeError as exc:
            connection_error = str(exc)
        result = ctx.ws.poll(since=since, limit=limit)
        result["role"] = result.get("role") or ctx.cached_role()
        result["stale"] = not ctx.ws.authenticated
        result["campaign_cache_stale"] = ctx.cached_role() is None
        if connection_error:
            result["connection_error"] = connection_error
        return result

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def map_list() -> dict:
        """List maps accessible in the configured campaign to choose a map ID and inspect dimensions.
        Use map_switch to activate one; listing does not switch maps or place tokens.
        Read-only for campaign members; non-GMs may see only the current map. Map lighting, fog,
        and exploration flags pass through unchanged. Repeated calls leave game state unchanged.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        return ctx.client.get(f"/api/campaigns/{ctx.campaign_id}/maps")

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def initiative_read(
        refresh: Annotated[
            bool, Field(description=(
                'True requests and waits for fresh state; false uses cached state, which may be '
                'absent or stale.'
            )),
        ] = True,
    ) -> dict:
        """Read initiative state without changing turn order or advancing combat.
        Use initiative_manage to modify combat and events_poll for broadcast history.
        Campaign members may read. By default, request a new WS state and wait up to two
        seconds; timeout returns state=null/stale=true, not proof that combat is inactive.
        refresh=false reads the current connection's cache and marks it stale. Repeated
        requests do not change initiative; WS authentication is still required. State is recipient-filtered and only current-generation data is treated as fresh.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        ctx.ensure_ws()
        rec = ctx.ws.latest("initiative.state")
        if not ctx.ws.authenticated:
            return {"state": None, "note": "WS is not authenticated; initiative state is unavailable"}
        if refresh:
            receipt = ctx.ws.emit("initiative.request_state", {})
            rec = ctx.ws.wait_for_event("initiative.state", receipt["since"])
        if not rec:
            return {"state": None, "stale": True, "note": "Initiative state is unknown: no fresh initiative.state received. Read events_poll."}
        return {"state": rec["payload"], "seq": rec["seq"], "ts": rec["ts"], "stale": not refresh}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def character_list() -> dict:
        """List the configured campaign roster to discover character IDs and assignments.
        Use character_get for one full sheet or character_create to add a sheet.
        Read-only for campaign members; no creation or roster changes occur on repeat calls.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        return ctx.client.get(f"/api/campaigns/{ctx.campaign_id}/characters")

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def character_get(
        character_id: Annotated[
            str, Field(description=(
                'Existing character ID, normally discovered with character_list; the sheet may '
                'use its own gameSystem.'
            )),
        ],
    ) -> dict:
        """Read a full character sheet by ID, preserving unknown fields.
        Use character_list to discover roster IDs and character_update to patch a sheet.
        Upstream allows the owner or campaign members to read; GM-only notes (such as
        HORROR_D100 data.notes and installed-package gmOnly parts) are filtered out for
        non-GMs on current servers. Interpret data using the character's own gameSystem
        (use game_system_definition_get for installed packages). Repeated reads do not alter
        the sheet.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        return ctx.client.get(f"/api/characters/{segment(character_id)}")

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def character_validate(
        character_id: Annotated[
            str, Field(description=(
                'Existing character ID readable by the authenticated user; validates fixed, '
                'flexible, or loaded installed-package sheets upstream.'
            )),
        ],
    ) -> dict:
        """Read upstream validation diagnostics for a character sheet.
        Use character_get to inspect fields; do not use this as a reliable save gate.
        Current CozyVTT validates fixed, flexible, and loaded package sheets (returning 503 if
        a package is unloaded), while older v1.4.0 servers ignore failures so isValid=true is
        unproven across unverified servers. Always adds validation_reliable=false and
        validation_note. Repeating does not repair or save data.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        result = ctx.client.get(f"/api/characters/{segment(character_id)}/validate")
        return {**result, "validation_reliable": False,
                "validation_note": "CozyVTT v1.5.0 fixes the v1.4 validation.success=false handling defect. This bridge keeps validation_reliable=false because the running server version may be unverified; inspect upstream diagnostics and do not use this as a safety gate."}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def creature_search(
        search: Annotated[
            str, Field(description=(
                'Name/search filter passed upstream; empty string omits the filter.'
            )),
        ] = "",
        source: Annotated[
            str, Field(description=(
                'srd or custom (case-insensitive); empty chooses both for FIFTH_EDITION (legacy '
                'DND_5E) and custom for other, package, or flexible campaigns.'
            )),
        ] = "",
        cr: Annotated[
            str, Field(description=(
                'Challenge-rating filter passed as text, for example 1/2 or 3; empty omits it. '
                'Applicability is upstream-defined.'
            )),
        ] = "",
        limit: Annotated[
            int, Field(description=(
                'Requested page size, normally 1..100; defaults to 20. Values above 100 are '
                'capped; other validation is upstream.'
            )),
        ] = 20,
        offset: Annotated[
            int, Field(description=(
                'Number of search results to skip, normally >=0; defaults to 0. Forwarded '
                'without local range validation.'
            )),
        ] = 0,
    ) -> dict:
        """Search library templates for later placement with token_place_creature.
        Use character_list for campaign character sheets; this does not create either a
        character or a token. Read-only, restricted to the campaign GM upstream. Explicit srd
        requires FIFTH_EDITION (legacy DND_5E); custom works across all systems and installed
        packages. Empty source searches both in FIFTH_EDITION and custom otherwise.
        Search, challenge rating and offset are forwarded; limit is capped at 100 without
        local lower-bound validation. Repeating a search leaves the library unchanged.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        params = {"limit": min(limit, 100), "offset": offset}
        if search:
            params["search"] = search
        source = source.strip().lower()
        if source not in {"", "srd", "custom"}:
            raise ValueError("source must be srd, custom, or an empty string")
        if source == "srd":
            require_system(ctx, FIFTH_EDITION_SYSTEMS, "SRD creature library (Open5e provides 5e content)")
        elif not source and not is_fifth_edition(ctx.get_system()):
            source = "custom"
        if source:
            params["source"] = source
        if cr:
            params["cr"] = cr
        return ctx.client.get(f"/api/campaigns/{ctx.campaign_id}/creatures", params=params)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def game_system_list() -> dict:
        """List built-in game systems and enabled installed game system packages.
        Use campaign_get to see the configured campaign's gameSystem and
        game_system_definition_get to fetch an installed package's full sheet/creature schema.
        Read-only for any signed-in user; disabled packages are omitted from this list.
        Older servers without package support return the unsupported-feature 404 error.
        Repeating reads leaves server state unchanged.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        return ctx.client.get("/api/game-systems")

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def game_system_definition_get(
        system_id: Annotated[
            str, Field(description=(
                'Installed game system package ID from game_system_list or campaign_get; '
                'built-in systems (FIFTH_EDITION, FANTASY_D20, HORROR_D100) have no package '
                'definition and return 404.'
            )),
        ],
        if_none_match: Annotated[
            str | None, Field(description=(
                'Optional ETag or package checksum from an earlier read to request a 304 '
                'not_modified response when unchanged; bare checksums are quoted automatically.'
            )),
        ] = None,
    ) -> dict:
        """Read an installed game system package's full JSON definition and checksum.
        Use game_system_list to discover enabled package IDs and checksums, or character_get
        to inspect a sheet built on the package. Read-only for signed-in users; disabled
        packages are readable only by members/owners of campaigns or characters on them and
        admins. Pass if_none_match to check for updates without re-fetching up to 1 MB of
        definition JSON (returns {not_modified:true} on HTTP 304). Built-in or unknown IDs
        return 404. Repeating reads leaves server state unchanged.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        headers = {}
        if if_none_match is not None:
            if not isinstance(if_none_match, str) or not if_none_match.strip():
                raise ValueError("if_none_match must be a nonblank string or null")
            tag = if_none_match.strip()
            if tag != "*" and not (tag.startswith('"') and tag.endswith('"')) and not tag.startswith("W/"):
                tag = f'"{tag}"'
            headers["If-None-Match"] = tag
        ctx = get_ctx()
        return ctx.client.get(f"/api/game-systems/{segment(system_id)}/definition", headers=headers or None)
