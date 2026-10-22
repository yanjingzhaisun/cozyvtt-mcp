"""Offline contracts for the CozyVTT v1.5.0 bridge adaptation."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest
import responses
from fastmcp import Client

import server
from test_cozyvtt import BASE, CID, StubClient, build_tools, make_ctx, make_ws
from test_contracts import http_ctx
from tools import Ctx, _SYSTEM_UNSET
from ws_listener import LISTEN_EVENTS

BASELINE = '57617111379c94cf96d64a217ec8914ccf8002ec42a737f76e3320b0c59ea352'
FIXTURE = Path(__file__).parent / 'fixtures/v040_tool_contract.json'
PROSE_ALLOWLIST = {
    'chat_send','dice_roll','map_switch','token_add','token_move','token_hp_update',
    'initiative_manage','character_update','token_place_creature','map_create',
    'token_delete','events_poll','map_list','initiative_read','character_validate',
    'creature_search','character_hitdice_spend',
    'document_update',  # Scope-aware edit guidance from the pinned v1.5.3 review.
}


@pytest.mark.parametrize('patch', [
    {'data': {'hp': {'current': 2}}}, {'name':'New'}, {'tokenImageUrl':'x'},
    {'name':'N','data':{'x':None},'tokenImageUrl':'y'},
])
@responses.activate
def test_character_occ_patch_modes(patch):
    original = {'hp':{'current':1,'max':4},'unknown':3,'items':['a']}
    stamp = '2026-10-04T01:02:03.123456Z'
    responses.get(f'{BASE}/api/characters/c1', json={'character':{'data':original,'updatedAt':stamp}})
    responses.put(f'{BASE}/api/characters/c1', json={'character':{'id':'c1'}})
    before = copy.deepcopy(patch)
    result = build_tools(http_ctx())['character_update']('c1',patch)
    assert result['ok'] and len(responses.calls)==2
    sent = json.loads(responses.calls[-1].request.body)
    assert sent['updatedAt']==stamp and patch==before
    if 'data' in patch:
        assert sent['data']['unknown']==3
        assert sent['data']['items']==['a']


@pytest.mark.parametrize('stamp', [None, '', 12])
@responses.activate
def test_character_occ_malformed_timestamp_refuses_put(stamp):
    responses.get(f'{BASE}/api/characters/c1',json={'character':{'data':{},'updatedAt':stamp}})
    # Permit PUT so a mock rejection cannot masquerade as a fail-closed refusal.
    responses.put(f'{BASE}/api/characters/c1',json={'character':{'id':'c1'}})
    result=build_tools(http_ctx())['character_update']('c1',{'name':'x'})
    assert not result['ok'] and len(responses.calls)==1
    assert [call.request.method for call in responses.calls] == ['GET']


@responses.activate
def test_character_occ_legacy_missing_timestamp_and_conflict_preserved():
    responses.get(f'{BASE}/api/characters/c1',json={'character':{'data':{'a':1}}})
    responses.put(f'{BASE}/api/characters/c1',status=409,json={'code':'CHARACTER_CHANGED','message':'changed'})
    result=build_tools(http_ctx())['character_update']('c1',{'data':{'b':2}})
    assert not result['ok'] and result['data']['status']==409
    assert result['data']['upstream']=={'code':'CHARACTER_CHANGED','message':'changed'}
    assert len(responses.calls)==2 and 'updatedAt' not in json.loads(responses.calls[-1].request.body)


@pytest.mark.parametrize('event', ['campaign.role.changed','map:settings:updated','token:appeared','token:disappeared'])
def test_ws_v150_broadcast_payload_retained(event):
    ws=make_ws()
    payload={'x':[1], 'campaignId':'c1'}
    ws.sio.push(event,payload)
    payload['x'].append(2)
    assert ws.poll()['events'][-1]['payload']['x']==[1]


@pytest.mark.parametrize('role', ['DM','PLAYER','SPECTATOR'])
def test_ws_v150_own_role_updates_and_invalidates(role):
    ws=make_ws(); ws.authenticated=True; ws.user_id='u1'; ws.role='PLAYER'
    seen=[]; ws.on_context_invalidated=lambda:seen.append(True)
    ws.sio.push('campaign.role.changed',{'campaignId':'camp-123','userId':'u1','role':role})
    assert ws.role==role and seen


def test_ws_v150_role_change_invalidates_ctx_cache():
    ctx=make_ctx(client=StubClient(system='DND_5E')); ws=make_ws(); ctx.ws=ws; ws.on_context_invalidated=ctx.invalidate_campaign
    ctx._role='PLAYER'; ctx._system='CALL_OF_CTHULHU_7E'
    ws.authenticated=True; ws.user_id='u1'
    ws.sio.push('campaign.role.changed',{'campaignId':'camp-123','userId':'u2','role':'PLAYER'})
    assert ctx.cached_role() is None and ctx._system is not None
    assert ctx._role is _SYSTEM_UNSET and ctx._system is _SYSTEM_UNSET
    assert ctx.client.calls == []
    assert ctx.get_system() == 'DND_5E' and ctx.cached_role() == 'DM'
    assert ctx.client.calls == [('GET', f'/api/campaigns/{CID}', {})]


@pytest.mark.parametrize('payload', [
    {'campaignId':'other','userId':'u1','role':'DM'},
    {'campaignId':CID,'userId':'u2','role':'DM'},
    {'campaignId':CID,'userId':'u1','role':'OWNER'},
    {'campaignId':CID,'role':'DM'}, None,
])
def test_ws_v150_invalid_or_other_role_does_not_change_own(payload):
    ws=make_ws(); ws.authenticated=True; ws.user_id='u1'; ws.role='PLAYER'
    ws.sio.push('campaign.role.changed',payload)
    assert ws.role=='PLAYER'


@pytest.mark.parametrize('role', [[], {}])
def test_ws_v150_matching_malformed_role_is_buffered_and_notified(role):
    ws=make_ws(); ws.authenticated=True; ws.user_id='u1'; ws.role='PLAYER'
    seen=[]; ws.on_context_invalidated=lambda:seen.append(True)
    payload={'campaignId':CID,'userId':'u1','role':role}
    with patch.object(ws._state, 'notify_all', wraps=ws._state.notify_all) as notify:
        ws.sio.push('campaign.role.changed',payload)
    assert ws.role=='PLAYER' and not seen
    assert ws.poll()['events'][-1]['payload']==payload
    notify.assert_called_once_with()


def test_ws_v150_listener_count_and_deletion_invalidation():
    assert len(LISTEN_EVENTS)==20 and len(set(LISTEN_EVENTS))==20
    ws=make_ws(); ws.authenticated=True; ws.role='DM'; ws.last_error=None
    ws.sio.push('error',{'message':'This campaign was deleted'})
    assert not ws.authenticated and ws.role is None and not ws._refresh_needed
    assert ws.poll()['events'][-1]['event']=='system.error'


@pytest.mark.parametrize('error', ['Forbidden','Too many requests','Unauthorized'])
def test_ws_v150_business_error_auth_policy(error):
    ws=make_ws(); ws.authenticated=True; ws.role='PLAYER'
    ws.sio.push('error',error)
    if error=='Unauthorized':
        assert not ws.authenticated and ws._refresh_needed
    else:
        assert ws.authenticated and ws.role=='PLAYER'


def test_validation_v150_conservative_note():
    result=build_tools(make_ctx())['character_validate']('c1')
    assert result['ok'] and result['data']['validation_reliable'] is False
    assert 'v1.5.0' in result['data']['validation_note']


@pytest.mark.parametrize('source', ['custom','srd','invalid'])
def test_rest_v150_creature_source_routes(source):
    ctx=make_ctx(client=StubClient(system='CALL_OF_THE_CTHULHU_7E'))
    result=build_tools(ctx)['creature_search'](source=source)
    if source=='custom': assert result['ok']
    else: assert not result['ok']


# Fixtures below follow CozyVTT v1.5.0 (b03e287), not a live campaign.
CAMPAIGN_PATH = f'/api/campaigns/{CID}'
TOKEN_PATH = f'{CAMPAIGN_PATH}/maps/m1/tokens/t1'


def rest_v150_calls():
    return [(call.request.method, call.request.path_url.split('?')[0])
            for call in responses.calls]


@pytest.mark.parametrize('flags', [(False, False, False), (True, True, True), (True, False, True)])
@responses.activate
def test_rest_v150_map_flags_and_filtered_list(flags):
    # routes/maps.ts:235-267: non-DM lists only the current map.
    row = {'id': 'm1', 'name': 'Current', 'lightingEnabled': True,
           **dict(zip(('fogEnabled', 'globalIllumination', 'explorationEnabled'), flags))}
    upstream = {'maps': [row]}
    responses.get(f'{BASE}{CAMPAIGN_PATH}/maps', json=upstream)
    ctx = http_ctx()
    assert build_tools(ctx)['map_list']() == {'ok': True, 'data': upstream}
    assert rest_v150_calls() == [('GET', f'{CAMPAIGN_PATH}/maps')]
    assert not ctx.ws.emitted  # No fetch of other maps or role-based expansion.


@pytest.mark.parametrize('token', [None, {
    'id': 't1', 'name': 'Visible', 'characterId': None, 'controlledBy': None,
    'hp': None, 'initiative': None, 'disposition': None,
    'position': {'x': 2, 'y': 3},
}])
@responses.activate
def test_rest_v150_token_move_nullable_and_role_filtered_map(token):
    # routes/maps.ts:1437-1440: filtered token may be null; map is role-filtered.
    upstream = {'message': 'Token updated successfully', 'token': token,
                'map': {'id': 'm1', 'tokens': [] if token is None else [token],
                        'spiritLayerUrl': None, 'fogEnabled': True,
                        'globalIllumination': False, 'explorationEnabled': True}}
    responses.get(f'{BASE}{CAMPAIGN_PATH}', json={'campaign': {'userRole': 'PLAYER'}})
    responses.put(f'{BASE}{TOKEN_PATH}', json=upstream)
    ctx = http_ctx()
    result = build_tools(ctx)['token_move']('m1', 't1', 2, 3)
    assert result['ok'] and {key: result['data'][key] for key in upstream} == upstream
    assert result['data']['persisted'] is True
    assert result['data']['broadcast_confirmed'] is False
    assert json.loads(responses.calls[-1].request.body) == {'position': {'x': 2, 'y': 3}}
    assert rest_v150_calls() == [('GET', CAMPAIGN_PATH), ('PUT', TOKEN_PATH)]
    assert not ctx.ws.emitted  # In particular, no token.move or map.change.


@pytest.mark.parametrize('tool', ['document_list', 'campaign_document_list'])
@pytest.mark.parametrize('uploader', [None, {'id': 'u2', 'displayName': 'Uploader'}])
@responses.activate
def test_rest_v150_document_public_projection_and_nullable_uploader(tool, uploader):
    # routes/assets.ts:73-89,261; campaignDocuments.ts:26-76;
    # prisma/schema.prisma:529-530 makes the uploader nullable on deletion.
    row = {'id': 'a1', 'name': 'Document', 'description': None,
           'originalName': 'notes.md', 'mimeType': 'text/plain', 'fileSize': 0,
           'createdAt': '2026-10-04T01:02:03.000Z', 'uploadedBy': uploader}
    if tool == 'document_list':
        row.update(type='DOCUMENT', scope='GLOBAL', uploadedById=None if uploader is None else 'u2',
                   campaignId=None, campaign=None, filename='notes.md', tags=[])
        upstream = {'assets': [row], 'pagination': {'page': 1, 'limit': 50, 'total': 1, 'totalPages': 1}}
        path = '/api/assets'
        kwargs = {'scope': 'GLOBAL'}
    else:
        row.update(linkedAt=row['createdAt'], linkedBy=uploader, shared=False)
        upstream = {'documents': [row]}
        path = f'{CAMPAIGN_PATH}/documents'
        kwargs = {}
    responses.get(f'{BASE}{path}', json=upstream)
    ctx = http_ctx()
    assert build_tools(ctx)[tool](**kwargs) == {'ok': True, 'data': upstream}
    assert rest_v150_calls() == [('GET', path)]
    if tool == 'document_list':
        assert responses.calls[0].request.params == {'type': 'DOCUMENT', 'page': '1', 'limit': '50', 'scope': 'GLOBAL'}
    assert not ctx.ws.emitted  # No metadata/content fetch to reconstruct missing identities.


@pytest.mark.parametrize('pointer', [None, 't1'])
@pytest.mark.parametrize('refresh', [False, True])
def test_rest_v150_initiative_map_id_and_nullable_pointer(pointer, refresh):
    # websocket/initiativeState.ts:13-33,173-205: a hidden acting token yields
    # a null pointer, even while combat remains active and other entries exist.
    state = {'active': True, 'round': 2, 'currentTokenId': pointer, 'combatants': [{
        'tokenId': 't1', 'mapId': 'm1', 'name': 'Visible', 'imageUrl': '',
        'initiative': None, 'hp': None, 'type': 'npc', 'disposition': None,
    }]}
    ws = make_ws()
    ws.authenticated = True
    ctx = make_ctx(ws=ws)
    ws.sio.push('initiative.state', state)
    original_emit = ws.emit

    def emit_state(event, payload):
        receipt = original_emit(event, payload)
        ws.sio.push('initiative.state', state)
        return receipt

    with patch.object(ws, 'emit', side_effect=emit_state):
        result = build_tools(ctx)['initiative_read'](refresh=refresh)
    assert result['ok'] and result['data']['state'] == state
    assert result['data']['stale'] is (not refresh)
    assert ws.sio.emitted == ([('initiative.request_state', {})] if refresh else [])
    assert ctx.client.calls == []  # No REST lookup to invent hidden combatants or a pointer.


@pytest.mark.parametrize('action,save_state,notes', [
    ('start', True, None), ('pause', True, None), ('end', True, None),
    ('end', False, ''), ('notes', True, ''), ('notes', True, 'Recap'),
])
@responses.activate
def test_rest_v150_session_write_projections(action, save_state, notes):
    # routes/campaigns.ts:1794-1797,1871-1878,1946-1949,2033-2036.
    ctx = http_ctx()
    session = {'id': 's1', 'sessionNumber': 3, 'startedAt': '2026-10-04T01:02:03.000Z'}
    if action == 'start':
        path = f'{CAMPAIGN_PATH}/sessions'
        upstream = {'message': 'Session started successfully', 'session': session}
        responses.post(f'{BASE}{path}', status=201, json=upstream)
        expected_calls = [('POST', path)]
    elif action == 'notes':
        path = f'{CAMPAIGN_PATH}/sessions/s1/notes'
        upstream = {'session': {**session, 'endedAt': None, 'notes': notes or None}}
        responses.put(f'{BASE}{path}', json=upstream)
        expected_calls = [('PUT', path)]
    else:
        path = f'{CAMPAIGN_PATH}/sessions/s1/{action}'
        upstream = {'message': f'Session {"paused" if action == "pause" else "ended"} successfully',
                    'stateSaved': save_state}
        responses.get(f'{BASE}{CAMPAIGN_PATH}', json={'campaign': {'activeSession': {'id': 's1'}}})
        responses.put(f'{BASE}{path}', json=upstream)
        expected_calls = [('GET', CAMPAIGN_PATH), ('PUT', path)]
    tools = build_tools(ctx)
    result = (tools['session_notes_update']('s1', notes) if action == 'notes'
              else tools['session_manage'](action, notes=notes, save_state=save_state))
    assert result == {'ok': True, 'data': upstream}  # No invented session on pause/end.
    assert rest_v150_calls() == expected_calls
    if action != 'start':
        expected_body = {'notes': notes} if action == 'notes' else ({'saveState': save_state} if action == 'end' else {})
        if action == 'end' and notes is not None:
            expected_body['notes'] = notes
        assert json.loads(responses.calls[-1].request.body) == expected_body
    assert not ctx.ws.emitted


@pytest.mark.parametrize('controller', [None, 'u2'])
@responses.activate
def test_rest_v150_token_add_controller_omission(controller):
    # routes/maps.ts:1098-1121: omission lets upstream choose the character owner.
    path = f'{CAMPAIGN_PATH}/maps/m1/tokens'
    upstream = {'message': 'Token added successfully', 'token': {'id': 't1', 'controlledBy': 'u2'},
                'map': {'id': 'm1', 'tokens': [{'id': 't1', 'controlledBy': 'u2'}]}}
    responses.post(f'{BASE}{path}', status=201, json=upstream)
    ctx = http_ctx()
    result = build_tools(ctx)['token_add']('m1', 'Token', '', 2, 3, character_id='c1', controlled_by=controller)
    expected_body = {'name': 'Token', 'imageUrl': '', 'position': {'x': 2, 'y': 3},
                     'size': {'width': 1, 'height': 1}, 'layer': 'token', 'visible': True, 'characterId': 'c1'}
    if controller is not None:
        expected_body['controlledBy'] = controller
    assert json.loads(responses.calls[0].request.body) == expected_body
    assert result == {'ok': True, 'data': {**upstream, 'persisted': True, 'broadcast_confirmed': False}}
    assert rest_v150_calls() == [('POST', path)] and not ctx.ws.emitted


@responses.activate
def test_rest_v150_token_delete_no_second_initiative_write():
    # routes/maps.ts:1591-1599: upstream removes the combatant and repairs order.
    upstream = {'message': 'Token removed successfully'}
    responses.delete(f'{BASE}{TOKEN_PATH}', json=upstream)
    ctx = http_ctx()
    assert build_tools(ctx)['token_delete']('m1', 't1') == {'ok': True, 'data': upstream}
    assert rest_v150_calls() == [('DELETE', TOKEN_PATH)] and not ctx.ws.emitted


@pytest.mark.parametrize('broadcast_fails', [False, True])
@responses.activate
def test_rest_v150_map_switch_partial_outcome_no_replay(broadcast_fails):
    # routes/maps.ts:933-954: REST saves before the separate WS dispatch.
    path = f'{CAMPAIGN_PATH}/maps/m1/set-current'
    upstream = {'message': 'Current map updated successfully',
                'campaign': {'id': CID, 'currentMapId': 'm1',
                             'currentMap': {'id': 'm1', 'name': 'Current', 'imageUrl': ''}}}
    responses.put(f'{BASE}{path}', json=upstream)
    ctx = http_ctx()
    original_emit = ctx.ws.emit

    def emit(event, payload):
        assert rest_v150_calls() == [('PUT', path)]
        receipt = original_emit(event, payload)
        if broadcast_fails:
            raise RuntimeError('offline dispatch failure')
        return receipt

    with patch.object(ctx.ws, 'emit', side_effect=emit):
        result = build_tools(ctx)['map_switch']('m1')
    assert result['ok'] is (not broadcast_fails)
    assert result['data']['persisted'] is True and result['data']['confirmed'] is False
    assert result['data']['response'] == upstream
    assert result['data']['broadcast_pending'] is (not broadcast_fails)
    if broadcast_fails:
        assert 'do not replay' in result['error'] and 'broadcast' not in result['data']
    else:
        assert result['data']['broadcast']['status'] == 'pending'
        assert result['data']['broadcast']['confirmed'] is False
    assert rest_v150_calls() == [('PUT', path)]
    assert ctx.ws.emitted == [('map.change', {'mapId': 'm1'})]


# Literal denials: routes/maps.ts:1083,1102-1116,1224-1273,1575;
# routes/creatures.ts:84 + middleware/rbac.ts:99-103,65-67.
@pytest.mark.parametrize('tool,status,error,message', [
    ('creature_search', 403, 'Forbidden', 'This action requires Dungeon Master (DM) role'),
    ('token_add', 403, 'Forbidden', 'You do not have access to that image'),
    ('token_add', 400, 'Validation Error', 'Token controlledBy must name a player of this campaign'),
    ('token_add', 400, 'Validation Error', 'Token characterId must name a character of this campaign'),
    ('token_delete', 404, 'Not Found', 'Token not found on this map'),
    ('map_list', 403, 'Forbidden', 'You are not a member of this campaign'),
    ('token_move', 404, 'Not Found', 'Map not found in this campaign'),
    ('token_move', 403, 'Forbidden', 'You can only update tokens you control'),
    ('token_move', 403, 'Forbidden', 'You cannot interact with spirit layer tokens'),
    ('token_move', 403, 'Forbidden', 'Players cannot move tokens while the session is paused or ended'),
])
@responses.activate
def test_rest_v150_upstream_denials_exact_no_fallback(tool, status, error, message):
    upstream = {'error': error, 'message': message}  # These routes have no code field.
    ctx = http_ctx()
    if tool == 'creature_search':
        method, path, args, kwargs = 'GET', f'{CAMPAIGN_PATH}/creatures', (), {'source': 'custom'}
    elif tool == 'map_list':
        method, path, args, kwargs = 'GET', f'{CAMPAIGN_PATH}/maps', (), {}
    elif tool == 'token_add':
        method, path, args, kwargs = 'POST', f'{CAMPAIGN_PATH}/maps/m1/tokens', ('m1', 'Token', '/api/assets/a1/file', 2, 3), {}
        if 'controlledBy' in message:
            kwargs['controlled_by'] = 'u2'
        if 'characterId' in message:
            kwargs['character_id'] = 'c1'
    else:
        method, path, args, kwargs = ('PUT' if tool == 'token_move' else 'DELETE'), TOKEN_PATH, ('m1', 't1'), {}
        if tool == 'token_move':
            args += (2, 3)
            responses.get(f'{BASE}{CAMPAIGN_PATH}', json={'campaign': {'userRole': 'PLAYER'}})
    responses.add(method, f'{BASE}{path}', status=status, json=upstream)
    result = build_tools(ctx)[tool](*args, **kwargs)
    assert result['ok'] is False and result['data'] == {'status': status, 'upstream': upstream}
    assert result['error'].endswith(message)
    assert rest_v150_calls() == ([('GET', CAMPAIGN_PATH)] if tool == 'token_move' else []) + [(method, path)]
    assert not ctx.ws.emitted  # No alternate channel, role change, retry or bypass.


@pytest.mark.parametrize('status,error,message', [
    (400, 'Game System Mismatch', 'Cannot assign a DND_5E character to a CALL_OF_CTHULHU_7E campaign. Character and campaign game systems must match.'),
    (403, 'Forbidden', 'You must be a member of the campaign to assign a character to it'),
])
@responses.activate
def test_rest_v150_character_assignment_denial_preserves_partial_and_diagnostics(status, error, message):
    # routes/characters.ts:952-971: never recreate a sheet after assignment fails.
    character = {'id': 'c1', 'gameSystem': 'DND_5E', 'name': 'Created'}
    upstream = {'error': error, 'message': message}
    responses.post(f'{BASE}/api/characters', status=201, json={'character': character})
    responses.get(f'{BASE}{CAMPAIGN_PATH}/characters', json={'roster': []})
    responses.post(f'{BASE}/api/characters/c1/assign', status=status, json=upstream)
    ctx = http_ctx()
    result = build_tools(ctx)['character_create']('Created')
    assert result['ok'] is False
    assert result['data'] == {'created': True, 'assigned': False, 'character': character,
                              'status': status, 'upstream': upstream}
    assert message in result['error'] and 'do not create again' in result['error']
    assert rest_v150_calls() == [('POST', '/api/characters'), ('GET', f'{CAMPAIGN_PATH}/characters'),
                                ('POST', '/api/characters/c1/assign')]
    assert json.loads(responses.calls[-1].request.body) == {'campaignId': CID}
    assert not ctx.ws.emitted


@responses.activate
def test_rest_v150_conflict_code_preserved_without_retry():
    # routes/characters.ts:590-596: preserve the code as well as status/message.
    upstream = {'error': 'Conflict', 'code': 'CHARACTER_CHANGED',
                'message': 'This character was changed after you loaded it. Load it again and make your change on the new version.'}
    stamp = '2026-10-04T01:02:03.000Z'
    responses.get(f'{BASE}/api/characters/c1', json={'character': {'data': {}, 'updatedAt': stamp}})
    responses.put(f'{BASE}/api/characters/c1', status=409, json=upstream)
    ctx = http_ctx()
    result = build_tools(ctx)['character_update']('c1', {'name': 'Changed'})
    assert result == {'ok': False, 'error': f'HTTP 409: {upstream["message"]}',
                      'data': {'status': 409, 'upstream': upstream}}
    assert rest_v150_calls() == [('GET', '/api/characters/c1'), ('PUT', '/api/characters/c1')]
    assert json.loads(responses.calls[-1].request.body) == {'name': 'Changed', 'updatedAt': stamp}
    assert not ctx.ws.emitted


def compare_public_contract(before, after, path):
    """Compare all structure; permit prose only at explicitly authorized leaf paths."""
    allowed = {(name, 'description') for name in PROSE_ALLOWLIST}
    allowed.add(('token_move', 'inputSchema', 'properties', 'map_id', 'description'))
    assert type(before) is type(after), path
    if isinstance(before, dict):
        assert before.keys() == after.keys(), path
        for key in before:
            compare_public_contract(before[key], after[key], (*path, key))
    elif isinstance(before, list):
        assert len(before) == len(after), path
        for index, (old, new) in enumerate(zip(before, after)):
            compare_public_contract(old, new, (*path, index))
    elif path in allowed:
        assert isinstance(before, str) and isinstance(after, str), path
    else:
        assert before == after, path


def test_public_contract():
    async def discover():
        with patch('socket.socket.connect',side_effect=AssertionError('offline')):
            async with Client(server.create_server('all')) as client:
                return await client.list_tools()
    tools=asyncio.run(discover())
    now=[{k:t.model_dump(by_alias=True).get(k) for k in ('name','description','inputSchema','outputSchema','annotations')} for t in sorted(tools,key=lambda x:x.name)]
    old=json.loads(FIXTURE.read_text())
    assert len(now)==41 and sum(len(t['inputSchema'].get('properties',{})) for t in now)==100
    def clean(x):
        if isinstance(x,dict): return {k:clean(v) for k,v in x.items() if k!='description'}
        if isinstance(x,list): return [clean(v) for v in x]
        return x
    shape=[{k:t[k] for k in ('name','inputSchema','outputSchema','annotations')} for t in now]
    digest=hashlib.sha256(json.dumps(clean(shape),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    assert digest==BASELINE
    before={t['name']:t for t in old}; after={t['name']:t for t in now}
    assert before.keys() == after.keys()
    for name in before:
        compare_public_contract(before[name], after[name], (name,))
        for field in ('name','inputSchema','outputSchema','annotations'):
            assert clean(before[name][field])==clean(after[name][field])
        if before[name]['description']!=after[name]['description']:
            assert name in PROSE_ALLOWLIST
    assert server._ctx is None
    # The older preset fixture predates this adaptation and pins membership, not counts.
    from test_v040 import EXPECTED
    from tools.toolsets import PRESETS
    assert PRESETS == EXPECTED
    async def presets():
        for preset, names in EXPECTED.items():
            async with Client(server.create_server(preset)) as client:
                assert {tool.name for tool in await client.list_tools()} == names
    asyncio.run(presets())
    assert server._ctx is None
    print('path_aware_tools=41 parameters=100 presets=6 ctx=None PASS')


@pytest.mark.parametrize('name', ['document_create','document_upload'])
@pytest.mark.parametrize('mutation', ['type','default','required','keyset','description','annotation'])
def test_public_contract_path_aware_detects_description_parameter_mutations(name, mutation):
    original=next(t for t in json.loads(FIXTURE.read_text()) if t['name']==name)
    changed=copy.deepcopy(original)
    schema=changed['inputSchema']
    if mutation=='type':
        schema['properties']['description']['type']='number'
    elif mutation=='default':
        schema['properties']['description']['default']='unexpected'
    elif mutation=='required':
        schema['required'].append('description')
    elif mutation=='keyset':
        del schema['properties']['description']
    elif mutation=='description':
        schema['properties']['description']['description']='unauthorized prose'
    else:
        changed['annotations']['readOnlyHint']=not changed['annotations']['readOnlyHint']
    with pytest.raises(AssertionError):
        compare_public_contract(original,changed,(name,))


def test_token_move_role_qualified_public_prose():
    async def discover():
        async with Client(server.create_server('all')) as client:
            return next(tool for tool in await client.list_tools() if tool.name=='token_move')
    tool=asyncio.run(discover()).model_dump(by_alias=True)
    param=tool['inputSchema']['properties']['map_id']['description']
    shared = ('On both REST and WS token.move, PLAYER must use the current campaign map; '
              'DM may use any map of this campaign.')
    prose = ' '.join(tool['description'].split())
    assert 'PLAYER must use the current campaign map' in param
    assert 'DM may use any map of this campaign' in param
    assert 'PLAYER must use the current campaign map' in prose
    assert 'DM may use any map of this campaign' in prose
    assert shared in param
    assert shared in prose
    assert shared in (Path(__file__).resolve().parents[1] / 'SPEC.md').read_text()
    assert 'WS token.move event has its own current-map restriction' not in prose


@responses.activate
def test_rest_v150_dm_token_move_on_noncurrent_map_keeps_rest_route():
    responses.get(f'{BASE}{CAMPAIGN_PATH}',json={'campaign':{'userRole':'DM','currentMapId':'m1'}})
    path=f'{CAMPAIGN_PATH}/maps/m2/tokens/t1'
    responses.put(f'{BASE}{path}',json={'token':{'id':'t1'}})
    ctx=http_ctx()
    result=build_tools(ctx)['token_move']('m2','t1',2,3)
    assert result['ok'] and result['data']['persisted'] is True
    assert rest_v150_calls()==[('GET',CAMPAIGN_PATH),('PUT',path)]
    assert not ctx.ws.emitted


@pytest.mark.parametrize('args', [[], ['--allow-login','--cookie-file','x']])
def test_smoke_guard_prerequisites(args):
    from scripts.smoke_v150 import parse_args
    with pytest.raises(SystemExit):
        parse_args([*args, '--deployment-evidence', 'offline-evidence.json',
                    '--report', 'offline-report.json'])


def test_smoke_guard_blocks_mutations_before_transport():
    from scripts.smoke_v150 import GuardedSession
    timeline=[]
    guard=GuardedSession('http://example.invalid',False,timeline,'campaign')
    with pytest.raises(RuntimeError,match='blocked'):
        guard.post('http://example.invalid/api/campaigns/x/maps',json={})
    with pytest.raises(RuntimeError,match='blocked'):
        guard.get('http://other.invalid/api/auth/me')
    assert not timeline
    guard.close()


def test_smoke_guard_ws_emit_allowlist():
    from scripts.smoke_v150 import GuardedSIO
    timeline=[]; sio=GuardedSIO(timeline)
    with pytest.raises(RuntimeError,match='blocked'):
        sio.emit('token.move',{})
    assert not timeline


def test_smoke_cookie_mode_disables_401_relogin():
    from scripts.smoke_v150 import disable_auth_refresh
    class Client:
        def request(self,method,path,retry_401=True,**kwargs): return retry_401
    client=Client(); disable_auth_refresh(client)
    assert client.request('GET','/api/auth/me') is False


def test_smoke_cookie_file_requires_external_0600(tmp_path):
    from scripts.smoke_v150 import validate_cookie_file
    cookie=tmp_path/'read.cookies'; cookie.write_text('# Netscape HTTP Cookie File\n'); cookie.chmod(0o600)
    assert validate_cookie_file(cookie)==cookie.resolve()
    cookie.chmod(0o644)
    with pytest.raises(ValueError,match='0600'): validate_cookie_file(cookie)
