"""Write tools: chat_send / dice_roll / map_switch / token_add / token_move /
token_hp_update / character_temp_hp_set / initiative_manage / character_update /
character_create / token_place_creature / session_manage / map_create /
map_delete / token_delete / character_delete"""
from __future__ import annotations

from copy import deepcopy
import re
from typing import Annotated

from mcp.types import ToolAnnotations
from pydantic import Field

from tools import (
    E_PENDING, INITIATIVE_ROLL_SYSTEMS, MOVER_ROLES, PartialFailure,
    TEMP_HP_SYSTEMS, require_system, wrap,
)
from tools.document_tools import segment

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def merge_patch(current: dict, patch: dict) -> dict:
    """Merge dictionaries recursively; replace lists and scalars. null is an explicit value, not a deletion."""
    result = deepcopy(current)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_patch(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def register(mcp, get_ctx) -> None:

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def chat_send(
        content: Annotated[
            str, Field(description=(
                'Nonblank message text, at most 2000 characters; whitespace is preserved on '
                'dispatch and trimmed upstream.'
            )),
        ],
        type: Annotated[
            str, Field(description=(
                'Message category: GM (default narration), DM (legacy alias for GM), or PLAYER. '
                'Ignored for whispers (stored as WHISPER); does not change authenticated role.'
            )),
        ] = "GM",
        recipient_id: Annotated[
            str | None, Field(description=(
                'Optional campaign member user UUID for a private whisper (wire recipientId, '
                'CozyVTT v1.6.0+); null posts to the whole campaign. Cannot whisper to yourself.'
            )),
        ] = None,
        client_id: Annotated[
            str | None, Field(description=(
                'Optional 1..64 char [A-Za-z0-9_-] deduplication ID (wire clientId, CozyVTT '
                'v1.5.4+); resending the same ID within 10 minutes deduplicates upstream. Null omits it.'
            )),
        ] = None,
    ) -> dict:
        """Post one campaign chat message or private whisper through WS.
        Use chat_read to inspect history (including your own whispers); use dice_roll for dice,
        not chat text pretending to be a roll. Authenticated campaign membership is required;
        type is a message category (GM, legacy DM, or PLAYER), not a role grant. Providing
        recipient_id sends a WHISPER visible only to sender and recipient (not other GMs).
        Providing client_id enables 10-minute upstream deduplication on CozyVTT v1.5.4+.
        Upstream campaign chat cooldown may reject messages. Without client_id, each accepted
        send creates another message; do not retry blindly.
        Returns sent:true,confirmed:false,status:"pending" inside data: dispatch is not a business ACK.
        Read events_poll for results/system.error and inspect state before further action; never blindly
        resend.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if type not in {"GM", "DM", "PLAYER"}:
            raise ValueError("type must be GM / DM / PLAYER")
        if not content.strip() or len(content) > 2000:
            raise ValueError("content must be a nonempty string of at most 2000 characters")
        if recipient_id is not None:
            if not isinstance(recipient_id, str) or not recipient_id.strip():
                raise ValueError("recipient_id must be a nonblank string or null")
            recipient_id = recipient_id.strip()
        if client_id is not None:
            if not isinstance(client_id, str) or not CLIENT_ID_RE.fullmatch(client_id):
                raise ValueError("client_id must be 1..64 characters matching [A-Za-z0-9_-]")
        ctx = get_ctx()
        ctx.ensure_ws()
        payload = {"content": content, "type": type}
        extra = {}
        if recipient_id is not None:
            payload["recipientId"] = recipient_id
            extra["recipientId"] = recipient_id
        if client_id is not None:
            payload["clientId"] = client_id
            extra["clientId"] = client_id
        return {**ctx.ws.emit("chat.message", payload),
                "content": content, "type": type, **extra}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def dice_roll(
        expression: Annotated[
            str, Field(description=(
                'Server-parsed dice expression, e.g. 1d20+5, d%, d20+5 adv, or 4d6kh3; '
                'invalid syntax is reported asynchronously.'
            )),
        ],
        is_secret: Annotated[
            bool, Field(description=(
                'False publishes to the campaign; true requests secret delivery to the roller '
                'and GMs (wire field secret).'
            )),
        ] = False,
        purpose: Annotated[
            str, Field(description=(
                'Optional broadcast label explaining the roll; empty string omits it, without '
                'changing dice calculation.'
            )),
        ] = "",
        character_name: Annotated[
            str | None, Field(description=(
                'Optional display attribution (wire characterName), not a character ID or '
                'permission credential; null omits it.'
            )),
        ] = None,
    ) -> dict:
        """Roll server-authoritative dice and publish the result to the permitted audience.
        Use saved_roll_list for stored expressions; saving a macro does not execute it.
        Authenticated GM and PLAYER accounts may roll (spectators are rejected); secret routing
        and the shared user budget remain server-authoritative. Supports d% and trailing adv/dis
        on CozyVTT v1.8.0+. Each send creates a new roll; never retry on missing results. Calls
        queue with a 2.1-second minimum between actual sends, retaining the conservative 30/min
        policy. Newer servers allow higher rates but cap characterName at 200 and purpose at
        300 characters; server errors remain visible through events_poll.
        The bridge performs no random generation or rules calculations.
        Returns sent:true,confirmed:false,status:"pending" inside data: dispatch is not a business ACK.
        Read events_poll for results/system.error and inspect state before further action; never blindly
        resend.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        ctx.ensure_ws()
        payload = {"expression": expression, "secret": is_secret}
        if purpose:
            payload["purpose"] = purpose
        if character_name is not None:
            payload["characterName"] = character_name
        return {**ctx.send_dice(payload), "expression": expression, "secret": is_secret,
                "purpose": purpose, "character_name": character_name}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def map_switch(
        map_id: Annotated[
            str, Field(description=(
                'Existing map ID in the configured campaign, obtained from map_list; becomes '
                'the active map for the table.'
            )),
        ],
    ) -> dict:
        """Set the current campaign map through REST, then notify via WS map.change (GM only).
        Use map_list to choose an existing map; token_move changes a token, not the active map.
        REST persistence and WS dispatch are separate: persisted=true does not prove clients
        received the change. CozyVTT v1.5.4+ also emits map.changed directly from set-current;
        this bridge retains the separate map.change dispatch receipt. A WS failure returns
        ok=false with data.persisted=true; do not replay or roll back the saved change.
        Broadcast receipt remains sent=true,confirmed=false,status="pending"; inspect
        events_poll for results/errors, not an ACK. Repeating may repeat notifications.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        result = ctx.client.put(f"/api/campaigns/{ctx.campaign_id}/maps/{segment(map_id)}/set-current")
        data = {"persisted": True, "response": result, "broadcast_pending": False,
                "confirmed": False}
        try:
            ctx.ensure_ws()
            receipt = ctx.ws.emit("map.change", {"mapId": map_id})
        except Exception as exc:
            raise PartialFailure(f"Current map saved, but broadcast dispatch failed; do not replay the REST write: {exc}", data) from exc
        return {**data, "broadcast_pending": True, "broadcast": receipt}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def token_add(
        map_id: Annotated[
            str, Field(description=(
                'Destination map ID in this campaign; discover it and its dimensions with '
                'map_list.'
            )),
        ],
        name: Annotated[
            str, Field(description=(
                'Display label for the new token; upstream requires nonempty text.'
            )),
        ],
        image_url: Annotated[
            str, Field(description=(
                'Token artwork URL passed upstream; empty text is accepted as a placeholder by '
                'v1.4.0, with older behavior unverified.'
            )),
        ],
        x: Annotated[
            float, Field(description=(
                'Horizontal position in map units; upstream requires 0 <= x < map width.'
            )),
        ],
        y: Annotated[
            float, Field(description=(
                'Vertical position in map units; upstream requires 0 <= y < map height.'
            )),
        ],
        character_id: Annotated[
            str, Field(description=(
                'Existing sheet ID to link; empty string creates a token without a character '
                'link.'
            )),
        ] = "",
        width: Annotated[
            int, Field(description=(
                'Horizontal token size in map units, integer 1..10; defaults to 1.'
            )),
        ] = 1,
        height: Annotated[
            int, Field(description=(
                'Vertical token size in map units, integer 1..10; defaults to 1.'
            )),
        ] = 1,
        layer: Annotated[
            str, Field(description=(
                'Rendering layer: token (default) or spirit; upstream validates it and applies '
                'visibility rules.'
            )),
        ] = "token",
        visible: Annotated[
            bool, Field(description=(
                'True requests a visible token; false requests a hidden token. Layer and role '
                'may further restrict visibility.'
            )),
        ] = True,
        controlled_by: Annotated[
            str | None, Field(description=(
                'User ID allowed to control the token, subject to upstream checks; null omits '
                'explicit assignment.'
            )),
        ] = None,
        auto_place: Annotated[
            bool, Field(description=(
                'True sends autoPlace=true (CozyVTT v1.8.0+) so upstream picks the nearest '
                'free footprint square from (x, y) and numbers duplicate names; false omits it.'
            )),
        ] = False,
    ) -> dict:
        """Create a manually configured token on a campaign map (GM only).
        Use token_place_creature for a library template's name/image, token_move for an
        existing token, and character_create when a new sheet is needed. This creates only
        a token; character_id optionally links an existing sheet. Position uses map units;
        upstream checks map bounds, TOKEN asset type (v1.6.0+), and layer. Width/height are
        integer sizes in 1..10. Newer servers require whole-square coordinates and clamp the
        token footprint; with auto_place=true (v1.8.0+), upstream chooses the nearest free
        square and numbers duplicate names under the map lock. Read returned coordinates and
        name. When controlled_by is omitted, upstream may autoassign the bound character owner.
        REST returns persisted=true,broadcast_confirmed=false; inspect events_poll or the
        VTT for visibility, since persistence does not confirm a broadcast. Every accepted
        call creates another token, so repeated calls are not idempotent.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if any(type(n) is not int or not 1 <= n <= 10 for n in (width, height)):
            raise ValueError("width/height must be integers in 1..10")
        if type(auto_place) is not bool:
            raise ValueError("auto_place must be a boolean")
        ctx = get_ctx()
        payload = {
            "name": name, "imageUrl": image_url,
            "position": {"x": x, "y": y},
            "size": {"width": width, "height": height},
            "layer": layer, "visible": visible,
        }
        if character_id:
            payload["characterId"] = character_id
        if controlled_by is not None:
            payload["controlledBy"] = controlled_by
        if auto_place:
            payload["autoPlace"] = True
        result = ctx.client.post(f"/api/campaigns/{ctx.campaign_id}/maps/{segment(map_id)}/tokens", payload)
        return {**result, "persisted": True, "broadcast_confirmed": False}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def token_move(
        map_id: Annotated[
            str, Field(description=(
                'Map ID containing the existing token. On both REST and WS token.move, '
                'PLAYER must use the current campaign map; GM (legacy DM) may use any map of this campaign.'
            )),
        ],
        token_id: Annotated[
            str, Field(description=(
                'Existing token ID on that map; this is not a character or creature ID.'
            )),
        ],
        x: Annotated[
            float, Field(description=(
                'Absolute horizontal position in map units; upstream requires 0 <= x < map '
                'width.'
            )),
        ],
        y: Annotated[
            float, Field(description=(
                'Absolute vertical position in map units; upstream requires 0 <= y < map '
                'height.'
            )),
        ],
    ) -> dict:
        """Set an existing token's absolute position through REST.
        Use token_add to create a token or map_switch to change the active map. The bridge
        rejects SPECTATOR/unknown roles; upstream requires GM (legacy DM) or the controlling
        player. The same coordinates produce the same position, but repeated writes may produce
        notifications. Returns persisted=true,broadcast_confirmed=false; CozyVTT v1.5.4+
        schedules a debounced map.changed for the current map, while older servers do not.
        On both REST and WS token.move, PLAYER must use the current campaign map; GM (legacy DM)
        may use any map of this campaign. Upstream applies control, plane, and session-state
        restrictions; returned token fields may be null. Newer servers require whole-square
        coordinates and may clamp the footprint at map edges. Read the returned position rather
        than assuming the requested one. Inspect events_poll or the VTT before assuming others
        saw the move; this result is not a correlated broadcast ACK.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        role = ctx.get_role()
        if role not in MOVER_ROLES:
            raise ValueError(f"token_move requires GM/DM/PLAYER; current role: {role or 'unknown'}. SPECTATOR cannot move tokens")
        result = ctx.client.put(
            f"/api/campaigns/{ctx.campaign_id}/maps/{segment(map_id)}/tokens/{segment(token_id)}",
            {"position": {"x": x, "y": y}})
        return {**result, "persisted": True, "broadcast_confirmed": False,
                "note": "Persisted; broadcast not confirmed. Newer servers schedule a debounced map.changed for the current map, while older servers do not; inspect events_poll or state."}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def token_hp_update(
        character_id: Annotated[
            str, Field(description=(
                'Campaign-assigned character ID whose sheet HP is changed; do not pass a map '
                'token ID.'
            )),
        ],
        delta: Annotated[
            int, Field(description=(
                'Signed integer HP adjustment (-100000..100000 upstream): positive heals, '
                'negative damages (absorbing temp HP first where supported), zero requests no change.'
            )),
        ],
    ) -> dict:
        """Apply a signed HP delta to a character sheet through WS, not to a token ID.
        Use character_get to inspect HP, character_temp_hp_set to grant temporary HP, or
        character_update for an absolute sheet patch. Upstream requires character ownership or
        GM authority (never a spectator) and campaign assignment; system rules determine temp-HP
        absorption and whether HP can drop below zero (HORROR_D100 and belowZero packages allow
        negative HP). Repeating applies the delta again and is not idempotent.
        Returns sent:true,confirmed:false,status:"pending" inside data: dispatch is not a business ACK.
        Read events_poll for results/system.error and inspect state before further action; never blindly
        resend.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        ctx.ensure_ws()
        return {**ctx.ws.emit("character.hp.update", {"characterId": character_id, "delta": delta}),
                "characterId": character_id, "delta": delta}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def character_temp_hp_set(
        character_id: Annotated[
            str, Field(description=(
                'Campaign-assigned character ID to grant temporary HP; do not pass a map '
                'token ID.'
            )),
        ],
        temporary: Annotated[
            int, Field(ge=1, le=99999, description=(
                'Whole-number temporary hit points (1..99999) replacing any current temporary '
                'HP; temporary HP does not stack.'
            )),
        ],
    ) -> dict:
        """Set a character's temporary hit points through WS character.hp.temporary (CozyVTT v1.6.0+).
        Use token_hp_update for signed damage/healing deltas and character_get to inspect current
        HP first. Replaces any existing temporary HP with the given 1..99999 whole number rather
        than adding to it. Upstream requires character ownership or GM authority (never a
        spectator) and campaign assignment. Gated to FIFTH_EDITION, FANTASY_D20 (and legacy
        aliases), plus installed packages whose table.hitPoints resource tracks temporary HP;
        systems without temporary HP (such as HORROR_D100) are rejected.
        Returns sent:true,confirmed:false,status:"pending" inside data: dispatch is not a business ACK.
        Read events_poll for results/system.error and inspect state before further action; never blindly
        resend.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if not isinstance(character_id, str) or not character_id.strip():
            raise ValueError("character_id is required")
        if type(temporary) is not int or not 1 <= temporary <= 99999:
            raise ValueError("temporary must be an integer in 1..99999")
        ctx = get_ctx()
        require_system(ctx, TEMP_HP_SYSTEMS, "Temporary HP (character.hp.temporary)", allow_packages=True)
        ctx.ensure_ws()
        receipt = ctx.ws.emit("character.hp.temporary", {"characterId": character_id, "temporary": temporary})
        return {**receipt, "characterId": character_id, "temporary": temporary,
                "confirmed": False, "status": "pending", "note": E_PENDING}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def initiative_manage(
        action: Annotated[
            str, Field(description=(
                'One of add, remove, roll, set, reorder, start, next, end; case-insensitive. '
                'Determines required companion parameters.'
            )),
        ],
        token_id: Annotated[
            str, Field(description=(
                'Token to add/remove/roll/set; required for those actions. Empty default is '
                'appropriate for reorder/start/next/end.'
            )),
        ] = "",
        map_id: Annotated[
            str, Field(description=(
                'Map containing the token; required for add/roll/set, otherwise unused (empty '
                'default).'
            )),
        ] = "",
        value: Annotated[
            float | None, Field(description=(
                'Manual initiative number required for set; null means unspecified. Other '
                'actions ignore it.'
            )),
        ] = None,
        ordered_token_ids: Annotated[
            list[str] | None, Field(description=(
                'Nonempty ordered list of combatant token IDs for reorder; overrides value '
                'ordering. Null is appropriate for other actions.'
            )),
        ] = None,
        expression: Annotated[
            str, Field(description=(
                'Optional roll fallback for a DM when system derivation has no value; empty '
                'uses the server default. Ignored outside roll.'
            )),
        ] = "",
        character_name: Annotated[
            str, Field(description=(
                'Optional display label passed only for roll; empty omits it and does not '
                'affect permissions.'
            )),
        ] = "",
    ) -> dict:
        """Modify campaign combatants, initiative values, order, or combat lifecycle.
        Use initiative_read for current state and events_poll for results/errors. Structural
        actions are GM-only; a controlling player may roll for an already added token before
        combat, subject to upstream checks. Actions may remove entries, clear token initiative
        (remove/end on v1.8.0+), reroll, or advance turns; the combined tool is not idempotent.
        add needs token_id/map_id; remove needs token_id; set needs token_id/map_id/value;
        reorder needs ordered_token_ids; start/next/end need only action. roll needs token_id
        and map_id and passes for FIFTH_EDITION (incl. initiativeAdvantage), FANTASY_D20,
        HORROR_D100 (places by DEX without dice), installed packages, and legacy aliases;
        legacy CALL_OF_CTHULHU_7E and unset flexible campaigns stay gated. The server derives
        system rolls; expression is a GM fallback, not a guaranteed override. The dice_roll
        2.1-second queue does not wrap initiative_manage. Caller characterName is ignored
        upstream and retained only for legacy compatibility.
        Returns sent:true,confirmed:false,status:"pending" inside data: dispatch is not a business ACK.
        Read events_poll for results/system.error and inspect state before further action; never blindly
        resend.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        action = action.strip().lower()
        allowed = {"add", "remove", "roll", "set", "reorder", "start", "next", "end"}
        if action not in allowed:
            raise ValueError(f"action must be one of {sorted(allowed)}")
        payload = {}
        if action == "add":
            if not token_id or not map_id:
                raise ValueError("add requires token_id and map_id")
            payload = {"tokenId": token_id, "mapId": map_id}
        elif action == "remove":
            if not token_id:
                raise ValueError("remove requires token_id")
            payload = {"tokenId": token_id}
        elif action == "roll":
            require_system(ctx, INITIATIVE_ROLL_SYSTEMS,
                           "initiative.roll (legacy CALL_OF_CTHULHU_7E and unset flexible campaigns do not pass this gate)",
                           allow_packages=True)
            if not token_id or not map_id:
                raise ValueError("roll requires token_id and map_id")
            payload = {"tokenId": token_id, "mapId": map_id}
            if expression:
                payload["expression"] = expression
            if character_name:
                payload["characterName"] = character_name
        elif action == "set":
            if not token_id or not map_id or value is None:
                raise ValueError("set requires token_id, map_id, and value")
            payload = {"tokenId": token_id, "mapId": map_id, "value": value}
        elif action == "reorder":
            if not ordered_token_ids:
                raise ValueError("reorder requires ordered_token_ids (a list of token IDs)")
            payload = {"orderedTokenIds": ordered_token_ids}
        ctx.ensure_ws()
        return {**ctx.ws.emit(f"initiative.{action}", payload),
                "action": action, "payload": payload}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def character_update(
        character_id: Annotated[
            str, Field(description=(
                'Existing sheet ID to modify; upstream enforces owner or campaign GM access.'
            )),
        ],
        data: Annotated[
            dict, Field(description=(
                'Nonempty request patch containing only name, data, tokenImageUrl. Sheet '
                'changes go inside data as an object; arrays replace, null is explicit.'
            )),
        ],
    ) -> dict:
        """Patch an existing sheet while preserving unspecified fields (owner or campaign GM).
        Use character_get first (and game_system_definition_get for installed packages); use
        token_hp_update for a signed HP change and character_create for a new sheet. data is
        a request-field object, e.g. {"data":{"hp":{"current":5}}}. Only name/data/tokenImageUrl
        are allowed at the top level. Nested data dictionaries merge recursively after a GET;
        arrays/scalars replace whole values and null is an explicit value, not deletion. The
        caller calculates rules values using the sheet's own gameSystem (HORROR_D100 uses the
        rebuilt open d100 schema). Updates are locked only within this process; concurrent
        browser saves may be lost outside this tool's GET-to-PUT window. Forwarded updatedAt
        guards produce 409 CHARACTER_CHANGED (or GAME_SYSTEM_CHANGED on package updates; 503
        if an installed package is unloaded); server-managed converted/retired fields are
        preserved upstream. Upstream parsed validation may discard undeclared fields.
        REST errors retain diagnostics.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        allowed = {"name", "data", "tokenImageUrl"}
        if not data or set(data) - allowed:
            raise ValueError("Provide name/data/tokenImageUrl fields; put sheet patches inside the data object")
        if "data" in data and not isinstance(data["data"], dict):
            raise ValueError("The sheet data patch must be an object; clearing the entire sheet is not allowed")
        ctx = get_ctx()
        path = f"/api/characters/{segment(character_id)}"
        with ctx._character_lock:
            payload = deepcopy(data)
            current = ctx.client.get(path)
            character = current.get("character") if isinstance(current, dict) else None
            if not isinstance(character, dict):
                raise ValueError("Upstream character response is missing the character object; refusing to overwrite")
            if "data" in payload:
                if not isinstance(character.get("data"), dict):
                    raise ValueError("Upstream character response is missing the data object; refusing to overwrite")
                payload["data"] = merge_patch(character["data"], payload["data"])
            if "updatedAt" in character:
                updated_at = character["updatedAt"]
                if not isinstance(updated_at, str) or not updated_at.strip():
                    raise ValueError("Upstream character updatedAt is invalid; refusing to overwrite")
                payload["updatedAt"] = updated_at
            return ctx.client.put(path, payload)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def character_create(
        name: Annotated[
            str, Field(description=(
                'New sheet display name, 1..200 characters; passed without trimming.'
            )),
        ],
        data: Annotated[
            dict | None, Field(description=(
                'Optional initial sheet-field object for the campaign system, not a nested '
                'request patch; null omits it and lets upstream choose defaults.'
            )),
        ] = None,
        token_image_url: Annotated[
            str, Field(description=(
                'Optional artwork URL for the sheet; empty string omits it. This does not '
                'create a map token.'
            )),
        ] = "",
    ) -> dict:
        """Create a character sheet and ensure it appears in the current campaign roster.
        Use character_update for an existing sheet and token_add to place a linked token;
        creation does not place one. Campaign gameSystem determines the initial schema;
        upstream validates membership and sheet data. Do not trust character_validate as a
        save gate. After POST, the bridge reads the roster and assigns only if not found.
        This is not atomic or idempotent: assignment failure returns ok=false with the
        created character ID in data; missing ID means creation status is unknown. Inspect
        the roster/UI and recover the existing sheet instead of creating a duplicate.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if not name or len(name) > 200:
            raise ValueError("name must be 1..200 characters")
        ctx = get_ctx()
        payload = {"name": name, "campaignId": ctx.campaign_id}
        if data is not None:
            payload["data"] = data
        if token_image_url:
            payload["tokenImageUrl"] = token_image_url
        created = ctx.client.post("/api/characters", payload)
        character = created.get("character") if isinstance(created, dict) else None
        if not isinstance(character, dict) or not character.get("id"):
            raise PartialFailure("Character creation response is missing the character ID; creation status is unknown. Check upstream; do not create again",
                                 {"created": None, "response": created})
        # v1.4 creation automatically adds to the roster; character.campaignId alone does not prove assignment.
        # Keep the original assign path if an older instance does not include this card in the roster.
        try:
            roster = ctx.client.get(f"/api/campaigns/{ctx.campaign_id}/characters").get("roster", [])
            assigned = any(c.get("id") == character["id"] for member in roster
                           for c in member.get("characters", []))
        except Exception:
            assigned = False
        if assigned:
            return {**created, "assigned": True}
        try:
            ctx.client.post(f"/api/characters/{segment(character['id'])}/assign", {"campaignId": ctx.campaign_id})
        except Exception as exc:
            from client import ApiError
            partial = {"created": True, "assigned": False, "character": character}
            if isinstance(exc, ApiError):
                partial.update(status=exc.status, upstream=exc.details or {"message": exc.message})
            raise PartialFailure(
                f"Character {character['id']} was created but roster assignment failed; assign it in the UI, do not create again: {exc}",
                partial) from exc
        return {**created, "assigned": True}

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def token_place_creature(
        creature_id: Annotated[
            str, Field(description=(
                'Library template ID from creature_search; the template must have a usable '
                'imageUrl, tokenImageUrl, or image.'
            )),
        ],
        map_id: Annotated[
            str, Field(description=(
                'Destination map ID in this campaign; discover dimensions through map_list.'
            )),
        ],
        x: Annotated[
            float, Field(description=(
                'Horizontal position in map units; upstream requires 0 <= x < map width.'
            )),
        ],
        y: Annotated[
            float, Field(description=(
                'Vertical position in map units; upstream requires 0 <= y < map height.'
            )),
        ],
        auto_place: Annotated[
            bool, Field(description=(
                'True sends autoPlace=true (CozyVTT v1.8.0+) so upstream picks the nearest '
                'free square from (x, y) and numbers duplicate names; false omits it.'
            )),
        ] = False,
    ) -> dict:
        """Create a visible 1x1 token from a library template's name and image (GM only).
        Use creature_search to obtain a template ID; use token_add for custom size, layer,
        controller, visibility, or a character link. This reads the template and copies
        only name/image into a token: it does not create a sheet or copy creature stats.
        Fails before creation if no usable image exists. Position must be within the map;
        with auto_place=true (v1.8.0+), upstream picks the nearest free square and numbers
        duplicate names under the map lock. Each accepted call creates another token. Returns
        upstream REST data without a broadcast receipt; the template read is GM-only and
        upstream validates TOKEN image access. Use events_poll or the VTT to inspect visibility.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if type(auto_place) is not bool:
            raise ValueError("auto_place must be a boolean")
        ctx = get_ctx()
        tpl = ctx.client.get(f"/api/campaigns/{ctx.campaign_id}/creatures/{segment(creature_id)}")
        creature = tpl.get("creature", tpl)
        name = creature.get("name", "creature")
        image_url = (creature.get("imageUrl") or creature.get("tokenImageUrl")
                     or creature.get("image") or "")
        if not image_url:
            raise ValueError(f"Creature template {creature_id} has no usable image field; cannot place a token")
        payload = {
            "name": name, "imageUrl": image_url,
            "position": {"x": x, "y": y},
            "size": {"width": 1, "height": 1},
            "layer": "token", "visible": True,
        }
        if auto_place:
            payload["autoPlace"] = True
        return ctx.client.post(f"/api/campaigns/{ctx.campaign_id}/maps/{segment(map_id)}/tokens", payload)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def session_manage(
        action: Annotated[
            str, Field(description=(
                'Lifecycle transition: start, pause, resume, or end, case-insensitive. '
                'pause/end target activeSession.id; resume reopens a paused session.'
            )),
        ],
        notes: Annotated[
            str | None, Field(description=(
                'Shared recap for end, at most 2000 characters; null omits it. Empty end text '
                'does not clear old notes; use session_notes_update.'
            )),
        ] = None,
        save_state: Annotated[
            bool, Field(description=(
                'True (default) requests saving state on end; false preserves any prior '
                'snapshot instead of saving a new one. Must remain true for start/pause/resume.'
            )),
        ] = True,
    ) -> dict:
        """Start, pause, resume, or end a campaign session through REST (GM only).
        Use session_list to inspect history and session_notes_update to edit or clear a
        recap without another lifecycle transition. start creates a session (fails while one is
        active or paused); pause/end resolve campaign.activeSession.id; resume calls
        PUT /api/campaigns/{id}/resume to reopen a paused session without reverting mid-break
        edits. Lifecycle changes are not guaranteed idempotent: do not repeat start/end to
        repair notes. notes and save_state apply only to end; other actions reject nondefault
        values. End notes are campaign-wide, and empty text does not clear an existing recap.
        Returns upstream REST data; it does not wait for a WS business ACK.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        action = action.strip().lower()
        allowed = {"start", "pause", "resume", "end"}
        if action not in allowed:
            raise ValueError(f"action must be one of {sorted(allowed)}")
        if notes is not None and (not isinstance(notes, str) or len(notes) > 2000):
            raise ValueError("notes must be a string of at most 2000 characters")
        if action != "end" and (notes is not None or save_state is not True):
            raise ValueError("notes/save_state apply only to end")
        path = f"/api/campaigns/{ctx.campaign_id}"
        if action == "start":
            return ctx.client.post(f"{path}/sessions")
        if action == "resume":
            return ctx.client.put(f"{path}/resume")
        campaign = ctx.client.get(path).get("campaign", {})
        active = campaign.get("activeSession")
        if not isinstance(active, dict) or not active.get("id"):
            raise ValueError("The current campaign has no active session to pause or end")
        payload = {}
        if action == "end":
            payload["saveState"] = save_state
            if notes is not None:
                payload["notes"] = notes
        return ctx.client.put(f"{path}/sessions/{segment(active['id'])}/{action}", payload)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False,
        idempotentHint=False, openWorldHint=True,
    ))
    @wrap
    def map_create(
        name: Annotated[
            str, Field(description=(
                'Nonblank display name for the new map; upstream trims it.'
            )),
        ],
        image_url: Annotated[
            str, Field(description=(
                'Existing map image asset ID or URL; upstream checks asset access. No file '
                'upload.'
            )),
        ],
        width: Annotated[
            int, Field(ge=1, description=(
                'Map width as a positive integer, in grid units.'
            )),
        ],
        height: Annotated[
            int, Field(ge=1, description=(
                'Map height as a positive integer, in grid units.'
            )),
        ],
        grid_size: Annotated[
            int, Field(ge=1, description=(
                'Positive integer pixels per grid square; defaults to 50.'
            )),
        ] = 50,
        spirit_layer_url: Annotated[
            str | None, Field(description=(
                'Optional existing spirit-layer image asset ID or URL; null omits it.'
            )),
        ] = None,
    ) -> dict:
        """Create a campaign map using existing image assets (GM only).
        Use map_list to inspect existing maps and map_switch to activate one; creation
        does not switch the current map. This creates a map with empty tokens, not an
        uploaded image. Upstream checks image access and normalizes asset URLs (including
        versioned drawn-map URLs on v1.6.0+). Newer servers require MAP image assets, cap
        width/height at 500 squares, and default grid sizes outside 10..500 to 50. These
        limits are server-enforced. Each accepted call creates another map; do not blindly
        retry an uncertain result. CozyVTT supplies fogEnabled, globalIllumination, and
        explorationEnabled defaults (false); this tool intentionally has no inputs for them.
        Returns upstream {map} in data without a broadcast receipt. REST validation and
        permission errors retain upstream diagnostics.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        if not name.strip() or not image_url:
            raise ValueError("name must be nonblank and image_url must not be empty")
        for field, value in (("width", width), ("height", height), ("grid_size", grid_size)):
            if type(value) is not int or value < 1:
                raise ValueError(f"{field} must be a positive integer")
        ctx = get_ctx()
        payload = {"name": name, "imageUrl": image_url, "width": width,
                   "height": height, "gridSize": grid_size}
        if spirit_layer_url is not None:
            payload["spiritLayerUrl"] = spirit_layer_url
        return ctx.client.post(f"/api/campaigns/{ctx.campaign_id}/maps", payload)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def map_delete(
        map_id: Annotated[
            str, Field(description=(
                'Map ID in the configured campaign to delete; must not be the current map.'
            )),
        ],
    ) -> dict:
        """Delete a campaign map and its stored tokens and map state (GM only).
        Use map_list to inspect maps first; use map_switch to select another current map
        before deletion. Upstream rejects deletion of the current map with HTTP 400 and
        broadcasts map.deleted to GM sockets on v1.6.0+. Use token_delete to remove only one
        token instead of the entire map. Deletion is destructive and has no undo tool.
        Repeating leaves the map absent but may return a not-found error. Returns upstream
        {message} in data without a broadcast receipt; REST permission and resource errors
        retain upstream diagnostics.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        return ctx.client.delete(f"/api/campaigns/{ctx.campaign_id}/maps/{segment(map_id)}")

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def token_delete(
        map_id: Annotated[
            str, Field(description=(
                'Map ID containing the token in the configured campaign.'
            )),
        ],
        token_id: Annotated[
            str, Field(description=(
                'Map token ID to remove, not a character sheet ID.'
            )),
        ],
    ) -> dict:
        """Delete one token from a campaign map (GM only).
        Use token_move to reposition a token instead. Use token_hp_update for a signed
        sheet HP adjustment through WS: that tool takes a character ID, whereas this
        tool takes a map token ID. Deletion removes the placed token, not its linked
        character sheet or HP. Upstream also removes its combatants, repairs initiative
        order, and schedules a debounced map.changed for the current map (v1.5.4+); do not
        send a second initiative write. It is destructive and has no undo tool. Repeating
        leaves the token absent but may return a not-found error. Returns upstream {message}
        in data without a broadcast receipt; REST permission and resource errors retain
        upstream diagnostics.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        ctx = get_ctx()
        return ctx.client.delete(
            f"/api/campaigns/{ctx.campaign_id}/maps/{segment(map_id)}/tokens/{segment(token_id)}")

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=True,
        idempotentHint=True, openWorldHint=True,
    ))
    @wrap
    def character_delete(
        character_id: Annotated[
            str, Field(description=(
                'Character sheet ID owned by the authenticated user; not a map token ID.'
            )),
        ],
    ) -> dict:
        """Delete a character sheet permanently (owner only).
        Use character_get to inspect the sheet first and character_update to edit it;
        use token_delete to remove only a placed map token. This deletes the sheet
        itself, not just its campaign assignment, and broadcasts roster.updated upstream
        (v1.5.4+). GM authority alone does not grant deletion rights. It has no undo tool
        and does not remove map tokens. Repeating leaves the sheet absent but may return a
        not-found error. Returns upstream {message} in data; REST permission and resource
        errors retain diagnostics.
        Returns {ok:true,data} on success; tool-body failures return {ok:false,error} with optional
        diagnostic data. Argument-schema errors are MCP errors."""
        return get_ctx().client.delete(f"/api/characters/{segment(character_id)}")
