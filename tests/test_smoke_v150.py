"""Offline helper failure/privacy and mandatory native-shape acceptance checks."""
import contextlib
import io
import json
import logging
import os
import traceback
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests
import responses

from scripts import smoke_v150 as smoke

ENV = {'COZYVTT_SMOKE': '1', 'COZYVTT_URL': 'http://example.invalid',
       'COZYVTT_CAMPAIGN_ID': 'PRIVATE-CAMPAIGN-SENTINEL',
       'COZYVTT_EMAIL': 'PRIVATE-EMAIL-SENTINEL',
       'COZYVTT_PASSWORD': 'PRIVATE-PASSWORD-SENTINEL'}
COOKIE = 'PRIVATE-COOKIE-SENTINEL'
SECRETS = (*[ENV[k] for k in ('COZYVTT_CAMPAIGN_ID', 'COZYVTT_EMAIL', 'COZYVTT_PASSWORD')], COOKIE)
CP = '/api/campaigns/' + ENV['COZYVTT_CAMPAIGN_ID']
BASELINE_VERSION = 'v1.8.2'
BASELINE_REVISION = 'eb73dd8af1634365577eb0cff098fa28a2ea32f1'
# Includes startup/login, every direct snapshot/read site and each registered read.
FAILURES = ['startup', 'login_body', 'cookie_load', 'cleanup',
            'POST:/api/auth/login:1', 'GET:/api/auth/me:1',
            *[f'GET:{CP}:{n}' for n in range(1, 6)],
            *[f'GET:{CP}/characters:{n}' for n in range(1, 5)],
            *[f'GET:{CP}/maps:{n}' for n in range(1, 4)],
            f'GET:{CP}/maps/m1:1', f'GET:{CP}/messages:1',
            f'GET:{CP}/creatures:1', 'GET:/api/assets:1',
            f'GET:{CP}/documents:1', f'GET:{CP}/macros:1', f'GET:{CP}/sessions:1',
            'report_write']


def exercise(tmp_path, scenario='valid', ws=False, *, version=BASELINE_VERSION,
             revision=BASELINE_REVISION, explicit_version=False,
             game_system='HORROR_D100', role='GM'):
    """Use source-shaped synthetic responses; return only captured offline evidence."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    evidence = tmp_path / 'deployment.json'
    evidence.write_text(json.dumps({'cozyvtt_version': version,
                                   'source_revision': revision, 'evidence': 'offline synthetic'}))
    report_path = tmp_path / 'report.json'
    args = ['--allow-login', '--deployed-revision', revision,
            '--deployment-evidence', str(evidence), '--report', str(report_path)]
    if explicit_version: args += ['--deployed-version', version]
    if ws: args.append('--ws')
    campaign = {'id': ENV['COZYVTT_CAMPAIGN_ID'], 'status': 'PREPARATION',
                'currentMapId': 'm1', 'gameSystem': game_system, 'userRole': role}
    user = {'id': 'u1', 'email': ENV['COZYVTT_EMAIL']}
    flags = {'id': 'm1', 'fogEnabled': True, 'globalIllumination': False, 'explorationEnabled': True}
    payloads = {'/api/auth/login': {'user': user}, '/api/auth/me': {'user': user},
                '/health': {'status': 'healthy'}, CP: {'campaign': campaign},
                CP + '/characters': {'roster': []}, CP + '/maps': {'maps': [flags]},
                CP + '/maps/m1': {'map': flags},
                CP + '/messages': {'messages': [], 'pagination': {'limit': 5, 'hasMore': False, 'nextCursor': None}},
                CP + '/creatures': {'creatures': [], 'total': 0, 'limit': 3, 'offset': 0},
                '/api/assets': {'assets': [], 'pagination': {'page': 1, 'limit': 50, 'total': 0, 'totalPages': 0}},
                CP + '/documents': {'documents': []}, CP + '/macros': {'macros': []},
                CP + '/sessions': {'sessions': []}}
    counts = {}
    fault = requests.ConnectionError(' '.join(SECRETS))

    def callback(request):
        path = request.path_url.split('?')[0]
        key = (request.method, path)
        counts[key] = counts.get(key, 0) + 1
        if scenario == f'{request.method}:{path}:{counts[key]}':
            raise fault
        payload = json.loads(json.dumps(payloads[path]))
        if scenario == 'login_body' and path == '/api/auth/login':
            return 403, {}, json.dumps({'message': ' '.join(SECRETS)})
        if scenario == 'changed' and path == CP and counts[key] == 5:
            payload['campaign']['status'] = 'PAUSED'
        if scenario == 'inconclusive' and path == CP and counts[key] == 5:
            del payload['campaign']['currentMapId']
        if scenario == 'missing_roster' and path == CP + '/characters':
            payload = {}
        if scenario == 'bad_roster_row' and path == CP + '/characters':
            payload = {'roster': [{'id': 'u1'}]}
        if scenario.startswith('malformed:') and path == scenario.split(':', 1)[1]:
            payload = {}
        if scenario == 'wrong_list_type' and path == CP + '/sessions':
            payload = {'sessions': {}}
        if scenario == 'bad_session_row' and path == CP + '/sessions':
            payload = {'sessions': [{}]}
        if scenario == 'empty_maps' and path == CP:
            payload['campaign']['currentMapId'] = None
        if scenario == 'empty_maps' and path == CP + '/maps':
            payload = {'maps': []}
        return 200, {'Content-Type': 'application/json', 'Set-Cookie': f'sid={COOKIE}; Path=/'}, json.dumps(payload)

    sockets=[]
    class FakeHTTP:
        def __init__(self): self.closed=False
        def close(self):
            if scenario=='ws_http_close_error': raise fault
            self.closed=True
    class FakeSocket:
        """Native callback sequence through the real listener worker, without TCP."""
        def __init__(self, **kwargs):
            self.handlers={}; self.connected=False
            self.eio=SimpleNamespace(state='disconnected',http=FakeHTTP())
            sockets.append(self)
        def on(self,event,handler): self.handlers[event]=handler
        def connect(self,*args,**kwargs):
            self.connected=True; self.eio.state='connected'
            self.handlers['connect']()
            self.handlers['connected']({})
        def emit(self,event,data,*args,**kwargs):
            if event=='authenticate':
                self.handlers['authenticated']({'campaignId':data['campaignId'],'role':role,'userId':'u1'})
            elif event=='initiative.request_state':
                self.handlers['initiative.state']({'active':False,'round':0,'currentTokenId':None,'combatants':[]})
            else: raise AssertionError('unauthorized offline emit')
        def disconnect(self):
            self.connected=scenario=='ws_socket_still_connected'
            self.eio.state='connected' if self.connected else 'disconnected'
            self.handlers['disconnect']('offline closure')
            if scenario=='ws_disconnect_error': raise fault

    stdout, stderr, logs = io.StringIO(), io.StringIO(), io.StringIO()
    handler = logging.StreamHandler(logs)
    logger = logging.getLogger('cozyvtt.auth')
    previous_level = logger.level
    previous_disable = logging.root.manager.disable
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    with contextlib.ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, ENV))
        stack.enter_context(contextlib.redirect_stdout(stdout))
        stack.enter_context(contextlib.redirect_stderr(stderr))
        rs = stack.enter_context(responses.RequestsMock(assert_all_requests_are_fired=False))
        for path in payloads:
            rs.add_callback('POST' if path == '/api/auth/login' else 'GET',
                            ENV['COZYVTT_URL'] + path, callback=callback)
        if ws:
            stack.enter_context(patch('socketio.Client', FakeSocket))
        if scenario in ('ws_worker_stuck','ws_stop_error'):
            from ws_listener import WSListener
            original_stop=WSListener.stop
            def stop(listener):
                original_stop(listener)  # Always terminate the actual offline worker.
                if scenario=='ws_worker_stuck':
                    listener._thread.is_alive=lambda:True
                else: raise fault
            stack.enter_context(patch.object(WSListener,'stop',stop))
        if scenario=='auth_stop_error':
            from auth import AuthManager
            original_stop=AuthManager.stop
            def stop(auth):
                original_stop(auth)
                raise fault
            stack.enter_context(patch.object(AuthManager,'stop',stop))
        if scenario == 'startup':
            stack.enter_context(patch.object(smoke, 'GuardedSession', side_effect=fault))
        if scenario == 'cookie_load':
            cookie_path = tmp_path / 'cookies'
            cookie_path.write_text('offline cookie placeholder')
            cookie_path.chmod(0o600)
            args[:1] = ['--cookie-file', str(cookie_path)]
            stack.enter_context(patch('http.cookiejar.MozillaCookieJar.load', side_effect=fault))
        if scenario == 'cleanup':
            stack.enter_context(patch.object(smoke.GuardedSession, 'close', side_effect=fault))
        if scenario == 'report_write':
            original_write = type(report_path).write_text

            def write(path, *a, **kw):
                if path == report_path:
                    raise fault
                return original_write(path, *a, **kw)

            stack.enter_context(patch.object(type(report_path), 'write_text', write))
        try:
            code = smoke.main(args)
        except Exception:
            # Reproduce the CLI traceback on the unfixed implementation.
            traceback.print_exc()
            code = 1
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)
    assert logging.root.manager.disable == previous_disable
    report_text = report_path.read_text() if report_path.exists() else ''
    return {'code': code, 'stdout': stdout.getvalue(), 'stderr': stderr.getvalue(),
            'logs': logs.getvalue(), 'report_text': report_text,
            'report': json.loads(report_text) if report_text else {}, 'requests': counts,
            'socket_states':[(s.connected,s.eio.state,s.eio.http.closed) for s in sockets]}


@pytest.mark.parametrize('scenario', FAILURES)
def test_smoke_privacy_failure_paths(tmp_path, scenario):
    result = exercise(tmp_path, scenario)
    assert result['code'] != 0
    for channel in ('stdout', 'stderr', 'logs', 'report_text'):
        assert not any(secret in result[channel] for secret in SECRETS), channel
    assert 'Traceback' not in result['stderr']
    assert len(result['stderr']) <= 128


def test_smoke_privacy_info_success_log(tmp_path):
    result = exercise(tmp_path)
    assert result['code'] == 0
    assert not any(secret in result['logs'] for secret in SECRETS)


@pytest.mark.parametrize('ws', [False, True])
@pytest.mark.parametrize('version,revision,explicit_version', [
    (BASELINE_VERSION, BASELINE_REVISION, False),
    (BASELINE_VERSION, BASELINE_REVISION, True),
    ('v1.5.3', '1dd6bccd536afe1defc48dfc42378653e86d6343', True),
    ('v1.5.0', 'b03e287d223f0be2e49c4dd78c1b19691bf076ff', True),
    ('synthetic-future-release', 'a' * 40, True),
])
def test_smoke_reports_selected_deployment_pin(tmp_path, ws, version, revision, explicit_version):
    result = exercise(tmp_path, ws=ws, version=version, revision=revision,
                      explicit_version=explicit_version)
    assert result['code'] == 0
    report = result['report']
    assert report['mode'] == 'live-smoke'
    assert report['cozyvtt_version'] == version
    assert report['source_revision'] == revision
    assert report['verdict'] == 'PASS'
    assert report['permission_class'] == 'read-only'
    assert result['requests']  # Exercise the mocked read workflow, not just preflight.
    assert report['ws_emits'] == (['authenticate', 'initiative.request_state'] if ws else [])
    assert report['teardown']['session_closed'] is True


@pytest.mark.parametrize('scenario', [
    'changed', 'inconclusive', 'missing_roster', 'bad_roster_row', 'wrong_list_type', 'bad_session_row',
    *['malformed:' + path for path in (CP + '/messages', CP + '/maps', CP + '/creatures',
                                     '/api/assets', CP + '/documents', CP + '/macros', CP + '/sessions')],
])
def test_smoke_native_shape_and_mandatory_gate(tmp_path, scenario):
    result = exercise(tmp_path, scenario)
    assert result['code'] == 1
    assert result['report']['verdict'] == 'FAIL'
    assert any(ok is False for _, ok in result['report']['checks'])
    if scenario == 'changed':
        assert result['report']['before_after_unchanged'] is False
        assert ['before_after_campaign_roster', False] in result['report']['checks']


@pytest.mark.parametrize('scenario', ['valid', 'empty_maps'])
def test_smoke_native_empty_collections_are_valid(tmp_path, scenario):
    result = exercise(tmp_path, scenario)
    assert result['code'] == 0
    assert result['report']['verdict'] == 'PASS'
    assert result['report']['before_after_unchanged'] is True
    assert all(ok is True for _, ok in result['report']['checks'])
    assert result['report']['optional_checks']['character_get_validate'].startswith('SKIP')


@pytest.mark.parametrize('payload,valid', [
    ({'active': False, 'round': 0, 'currentTokenId': None, 'combatants': []}, True),
    ({}, False),
    ({'active': True, 'round': 2, 'currentTokenId': None,
      'combatants': [{'tokenId': 't1', 'mapId': 'm1'}]}, True),
    ({'active': True, 'round': 2, 'currentTokenId': None, 'combatants': [{}]}, False),
])
def test_smoke_initiative_native_shape(payload, valid):
    assert smoke.initiative_shape(payload) is valid


@pytest.mark.parametrize('ws', [False, True])
def test_smoke_teardown_record_and_exit_status(tmp_path, ws):
    result=exercise(tmp_path,ws=ws)
    assert result['code']==0
    report=result['report']; teardown=report['teardown']
    assert report['exit_status']==result['code']
    assert ['teardown',True] in report['checks']
    assert teardown['errors']==[]
    assert teardown['ws_stop_returned'] is True
    assert teardown['auth_stop_returned'] is True
    assert teardown['session_closed'] is True
    assert teardown['ws_requested'] is ws
    assert teardown['worker_started'] is ws
    if ws:
        assert teardown['worker_alive_before_stop'] is True
        assert teardown['worker_terminated'] is True
        assert teardown['ws_stop_join_timeout_seconds']==20
        assert 0<=teardown['ws_stop_elapsed_seconds']<20
        assert teardown['socket_connection_count']==1
        assert teardown['socket_disconnected'] is True
        assert teardown['socket_disconnect_returned'] is True
        assert teardown['socket_http_sessions_closed'] is True
        assert report['ws_emits']==['authenticate','initiative.request_state']
        assert all(state==(False,'disconnected',True) for state in result['socket_states'])
    else:
        assert teardown['worker_terminated'] is None
        assert teardown['socket_disconnected'] is None
        assert teardown['socket_connection_count']==0


@pytest.mark.parametrize('ws', [False, True])
def test_smoke_artifact_written_after_cleanup(tmp_path,ws):
    from pathlib import Path
    from ws_listener import WSListener
    closed=[]; stopped=[]; writes=[]
    original_close=smoke.GuardedSession.close
    original_stop=WSListener.stop
    original_write=Path.write_text
    def close(session):
        result=original_close(session)
        closed.append(session.closed)
        return result
    def stop(listener):
        result=original_stop(listener)
        stopped.append(not listener._thread.is_alive())
        return result
    def write(path,*args,**kwargs):
        if path.name=='report.json': writes.append((bool(closed),bool(stopped)))
        return original_write(path,*args,**kwargs)
    with patch.object(smoke.GuardedSession,'close',close), patch.object(WSListener,'stop',stop), patch.object(Path,'write_text',write):
        result=exercise(tmp_path,ws=ws)
    assert result['code']==0
    assert writes==[(True,ws)]
    assert all(closed) and all(stopped)


@pytest.mark.parametrize('scenario,field', [
    ('ws_worker_stuck','worker_terminated'),('ws_stop_error','ws_stop_returned'),
    ('ws_socket_still_connected','socket_disconnected'),
    ('ws_disconnect_error','socket_disconnect_returned'),
    ('ws_http_close_error','socket_http_sessions_closed'),
    ('auth_stop_error','auth_stop_returned'),('cleanup','session_closed'),
])
def test_smoke_teardown_failure_gate_and_privacy(tmp_path,scenario,field):
    result=exercise(tmp_path,scenario,ws=True)
    assert result['code']==1
    assert result['report']['exit_status']==1
    assert result['report']['verdict']=='FAIL'
    assert result['report']['teardown'][field] is False
    assert ['teardown',False] in result['report']['checks']
    for channel in ('stdout','stderr','logs','report_text'):
        assert not any(secret in result[channel] for secret in SECRETS),channel
    assert 'Traceback' not in result['stderr']
    assert len(result['stderr'])<=128


@pytest.mark.parametrize('scenario', ['login_body','GET:/api/auth/me:1',f'GET:{CP}:1'])
def test_smoke_partial_startup_records_session_cleanup(tmp_path,scenario):
    result=exercise(tmp_path,scenario)
    assert result['code']==1
    assert result['report']['exit_status']==1
    assert result['report']['teardown']['session_closed'] is True
    assert result['report']['teardown']['auth_stop_returned'] is True
    assert result['report']['teardown']['worker_started'] is False


@responses.activate
def test_smoke_only_one_login_attempt_reaches_transport():
    session=smoke.GuardedSession(ENV['COZYVTT_URL'],True,[],ENV['COZYVTT_CAMPAIGN_ID'])
    responses.post(ENV['COZYVTT_URL']+'/api/auth/login',json={'user':{'id':'u1'}})
    session.post(ENV['COZYVTT_URL']+'/api/auth/login',json={})
    with pytest.raises(RuntimeError,match='only one login'):
        session.post(ENV['COZYVTT_URL']+'/api/auth/login',json={})
    assert len(responses.calls)==1
    session.close()


@pytest.mark.parametrize('game_system,role', [
    ('HORROR_D100', 'GM'),
    ('CALL_OF_CTHULHU_7E', 'DM'),
])
@pytest.mark.parametrize('ws', [False, True])
def test_smoke_accepts_v182_horror_d100_gm_and_legacy_coc_dm(tmp_path, game_system, role, ws):
    result = exercise(tmp_path, ws=ws, game_system=game_system, role=role)
    assert result['code'] == 0
    report = result['report']
    assert report['verdict'] == 'PASS'
    assert report['campaign_system'] == game_system
    assert report['role'] == role
    if ws:
        assert report['ws_user_role_match'] == {'user': True, 'role': True}


@responses.activate
def test_smoke_guard_allows_game_systems_read():
    timeline = []
    session = smoke.GuardedSession(ENV['COZYVTT_URL'], False, timeline, ENV['COZYVTT_CAMPAIGN_ID'])
    responses.get(ENV['COZYVTT_URL'] + '/api/game-systems', json={'systems': []})
    resp = session.get(ENV['COZYVTT_URL'] + '/api/game-systems')
    assert resp.status_code == 200
    assert timeline == [{'kind': 'HTTP', 'method': 'GET', 'path': '/api/game-systems', 'status': 200}]
    session.close()


def test_smoke_only_one_ws_connection_attempt_reaches_transport():
    timeline=[]
    with patch('socketio.Client') as factory:
        first=smoke.GuardedSIO(timeline)
        second=smoke.GuardedSIO(timeline)
        first.connect(ENV['COZYVTT_URL'])
        with pytest.raises(RuntimeError,match='only one WS connection'):
            second.connect(ENV['COZYVTT_URL'])
    assert factory.return_value.connect.call_count==1
    assert timeline==[{'kind':'WS handshake'}]
