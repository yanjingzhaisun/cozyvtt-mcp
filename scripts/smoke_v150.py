#!/usr/bin/env python3
"""Guarded, read-only smoke check for a pinned CozyVTT deployment.

Defaults to v1.8.2; the historical script name remains supported.
Importing this module is inert.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, redirect_stderr
import io
import json
import logging
import os
from pathlib import Path
import re
import stat
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

VERSION = 'v1.8.2'
REVISION = 'eb73dd8af1634365577eb0cff098fa28a2ea32f1'
VALID_ROLES = ('GM', 'DM', 'PLAYER', 'SPECTATOR')
VALID_SYSTEMS = ('HORROR_D100', 'CALL_OF_CTHULHU_7E')
READ_PATHS = ('/api/auth/me', '/api/game-systems', '/api/campaigns/', '/api/campaigns/{id}/messages',
              '/api/campaigns/{id}/maps', '/api/campaigns/{id}/characters',
              '/api/campaigns/{id}/creatures', '/api/assets',
              '/api/campaigns/{id}/documents', '/api/campaigns/{id}/macros',
              '/api/campaigns/{id}/sessions')


def parse_args(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--cookie-file')
    mode.add_argument('--allow-login',action='store_true')
    p.add_argument('--deployed-version',default=VERSION,
                   help=f'expected deployment version (default: {VERSION})')
    p.add_argument('--deployed-revision',default=REVISION,
                   help=f'expected full upstream commit (default: {REVISION})')
    p.add_argument('--deployment-evidence',required=True)
    p.add_argument('--report',required=True)
    p.add_argument('--ws',action='store_true')
    p.add_argument('--dry-run',action='store_true',
                   help='validate deployment evidence offline without reading credentials or connecting')
    a=p.parse_args(argv)
    if not a.deployed_version.strip(): p.error('deployed version must not be empty')
    if not re.fullmatch(r'[0-9a-fA-F]{40}',a.deployed_revision):
        p.error('deployed revision must be a full 40-character hexadecimal commit')
    return a


class GuardedSession:
    """Requests-compatible facade that rejects every non-allowlisted request before send."""
    def __init__(self, base, allow_login, timeline, campaign_id):
        import requests
        self.inner=requests.Session(); self.inner.trust_env=False
        self.origin=urlsplit(base)[:2]; self.allow_login=allow_login
        self.cookies=self.inner.cookies
        self.requests=[]
        self.timeline=timeline
        self.campaign_id=campaign_id
        self.closed=False
        self.login_attempted=False
    def request(self, method, url, **kw):
        parsed=urlsplit(url)
        if parsed[:2] != self.origin or kw.get('allow_redirects',False):
            raise RuntimeError('smoke request blocked by origin/redirect guard')
        path=parsed.path
        prefix=f'/api/campaigns/{self.campaign_id}'
        exact={prefix,prefix+'/messages',prefix+'/maps',prefix+'/characters',prefix+'/creatures',
               prefix+'/documents',prefix+'/macros',prefix+'/sessions'}
        map_detail=path.startswith(prefix+'/maps/') and path.count('/')==5
        allowed=(method.upper()=='GET' and (path in exact or map_detail or
                 path in ('/api/auth/me','/api/game-systems','/health','/api/assets')))
        if method.upper()=='POST' and path=='/api/auth/login' and self.allow_login:
            if self.login_attempted: raise RuntimeError('smoke allows only one login request')
            self.login_attempted=True
            allowed=True
        if not allowed: raise RuntimeError('smoke request blocked by method/path guard')
        kw['timeout']=min(float(kw.get('timeout',10)),10)
        kw['allow_redirects']=False
        response=self.inner.request(method,url,**kw)
        self.requests.append({'method':method.upper(),'path':path,'status':response.status_code})
        self.timeline.append({'kind':'HTTP','method':method.upper(),'path':path,'status':response.status_code})
        return response
    def get(self,url,**kw): return self.request('GET',url,**kw)
    def post(self,url,**kw): return self.request('POST',url,**kw)
    def close(self):
        self.inner.close()
        self.closed=True


class GuardedSIO:
    """Passively proxy Socket.IO, allowing only the two required application emits."""
    def __init__(self,timeline):
        import socketio
        self.inner=socketio.Client(reconnection=False,logger=False,engineio_logger=False,request_timeout=5)
        self.emits=[]
        self.connection_attempted=False
        self.disconnect_returned=False
        self.http_session_closed=False
        self.timeline=timeline
    def emit(self,event,data=None,*args,**kwargs):
        if event not in ('authenticate','initiative.request_state'):
            raise RuntimeError('smoke WS emit blocked by event guard')
        self.emits.append(event)
        self.timeline.append({'kind':'WS emit','event':event})
        return self.inner.emit(event,data,*args,**kwargs)
    def connect(self,*args,**kwargs):
        if any(item['kind']=='WS handshake' for item in self.timeline):
            raise RuntimeError('smoke allows only one WS connection attempt')
        self.connection_attempted=True
        self.timeline.append({'kind':'WS handshake'})
        return self.inner.connect(*args,**kwargs)
    def disconnect(self):
        self.inner.disconnect()
        self.disconnect_returned=True
    def close_http_session(self):
        if self.inner.eio.http is not None:
            self.inner.eio.http.close()
        self.http_session_closed=True
    def __getattr__(self,name): return getattr(self.inner,name)


class NoWS:
    """Default smoke mode has no WS connection and no application emit capability."""
    authenticated=False
    connected=False
    role=None
    def emit(self,*args,**kwargs): raise RuntimeError('WS is disabled in default smoke mode')
    def stop(self): pass


def disable_auth_refresh(client):
    """Keep this smoke invocation within its single-login authorization."""
    original=client.request
    def request(method,path,retry_401=True,**kwargs):
        return original(method,path,retry_401=False,**kwargs)
    client.request=request


def validate_cookie_file(path):
    cookie_path=Path(path).resolve(strict=True)
    if cookie_path.is_relative_to(ROOT):
        raise ValueError('cookie file must be outside the bridge repository')
    if stat.S_IMODE(cookie_path.stat().st_mode) != 0o600:
        raise ValueError('cookie file must have mode 0600')
    return cookie_path


@contextmanager
def quiet_platform_logs():
    """Keep inherited credential/error logging inside this helper invocation."""
    previous=logging.root.manager.disable
    logging.disable(sys.maxsize)
    try:
        yield
    finally:
        logging.disable(previous)


def object_field(payload, field):
    if not isinstance(payload,dict) or not isinstance(payload.get(field),dict):
        raise ValueError('required native object unavailable')
    return payload[field]


def list_field(payload, field):
    if not isinstance(payload,dict) or not isinstance(payload.get(field),list):
        raise ValueError('required native collection unavailable')
    if not all(isinstance(row,dict) for row in payload[field]):
        raise ValueError('invalid native collection row')
    return payload[field]


def campaign_fields(campaign):
    if (not isinstance(campaign.get('id'),str) or not campaign['id']
            or campaign.get('status') not in ('PREPARATION','ACTIVE','PAUSED','INACTIVE','COMPLETED','ARCHIVED')
            or 'currentMapId' not in campaign
            or (campaign['currentMapId'] is not None and
                (not isinstance(campaign['currentMapId'],str) or not campaign['currentMapId']))):
        raise ValueError('required campaign identity/state unavailable')
    return campaign


def roster_characters(payload):
    roster=list_field(payload,'roster')
    characters=[ch for row in roster for ch in list_field(row,'characters')]
    if not all(isinstance(ch.get('id'),str) and ch['id'] for ch in characters):
        raise ValueError('required roster character identity unavailable')
    return characters


READ_FIELDS={
    'campaign_get': ('campaign','health','current_map','me','features','feature_evidence','role','owner'),
    'chat_read': ('messages','pagination'), 'map_list': ('maps',),
    'character_list': ('roster',), 'creature_search': ('creatures','total','limit','offset'),
    'document_list': ('assets','pagination'), 'campaign_document_list': ('documents',),
    'saved_roll_list': ('macros',), 'session_list': ('sessions',),
    'events_poll': ('events','next_seq','latest_seq','high_water_seq','oldest_seq','has_more',
                    'gap','cursor_reset','connected','authenticated','last_error','role','stale','campaign_cache_stale'),
}


def native_shape(name, data):
    """Require native objects/collections; an explicitly empty collection is valid."""
    try:
        if not isinstance(data,dict) or not set(READ_FIELDS[name]) <= data.keys():
            return False
        if name=='campaign_get':
            camp=campaign_fields(object_field(data,'campaign'))
            if camp['currentMapId'] is not None and not isinstance(data['current_map'],dict):
                return False
            return (all(isinstance(data[k],dict) for k in ('me','health','features','feature_evidence','owner'))
                    and data['role'] in VALID_ROLES)
        if name=='character_list':
            roster_characters(data)
        else:
            collection=READ_FIELDS[name][0]
            rows=list_field(data,collection)
            if name!='events_poll' and not all(isinstance(row.get('id'),str) and row['id'] for row in rows):
                return False
            if name=='map_list' and not all(isinstance(row.get('id'),str) and row['id'] and
                    all(type(row.get(k)) is bool for k in ('fogEnabled','globalIllumination','explorationEnabled')) for row in rows):
                return False
            if name=='chat_read':
                page=object_field(data,'pagination')
                return (type(page.get('limit')) is int and page['limit']>0 and type(page.get('hasMore')) is bool
                        and 'nextCursor' in page and (page['nextCursor'] is None or isinstance(page['nextCursor'],str)))
            if name=='document_list':
                page=object_field(data,'pagination')
                return (all(type(page.get(k)) is int and page[k]>=0 for k in ('page','limit','total','totalPages'))
                        and page['page']>0 and page['limit']>0)
            if name=='creature_search':
                return all(type(data[k]) is int and data[k]>=0 for k in ('total','limit','offset')) and data['limit']>0
            if name=='events_poll':
                return (all(type(data[k]) is int and data[k]>=0 for k in ('next_seq','latest_seq','high_water_seq','oldest_seq'))
                        and all(type(data[k]) is bool for k in ('has_more','gap','cursor_reset','connected','authenticated','stale','campaign_cache_stale')))
        return True
    except (KeyError,TypeError,ValueError):
        return False


def initiative_shape(payload):
    try:
        return (isinstance(payload,dict) and type(payload.get('active')) is bool
                and type(payload.get('round')) is int and payload['round']>=0
                and 'currentTokenId' in payload
                and (payload['currentTokenId'] is None or isinstance(payload['currentTokenId'],str))
                and all(isinstance(row.get('tokenId'),str) and isinstance(row.get('mapId'),str)
                        for row in list_field(payload,'combatants')))
    except ValueError:
        return False


def cleanup_resources(resources, ws_requested):
    """Observe helper-owned cleanup after bounded listener/auth stop calls."""
    ws=resources.get('ws'); auth=resources.get('auth'); session=resources.get('session')
    errors=[]; worker=None
    evidence={'ws_requested':ws_requested,'ws_stop_returned':None,
              'ws_stop_join_timeout_seconds':20 if ws_requested else None,
              'ws_stop_elapsed_seconds':None,'worker_started':False,
              'worker_alive_before_stop':None,'worker_terminated':None,
              'socket_connection_count':0,'socket_disconnected':None,
              'socket_disconnect_returned':None,'socket_http_sessions_closed':None,
              'auth_stop_returned':None,'session_closed':None}
    try:
        worker=getattr(ws,'_thread',None)
        evidence['worker_started']=worker is not None
        evidence['worker_alive_before_stop']=worker.is_alive() if worker else None
    except Exception: errors.append('worker.before')
    if ws is not None:
        started=time.monotonic()
        try:
            ws.stop()
            evidence['ws_stop_returned']=True
        except Exception:
            evidence['ws_stop_returned']=False
            errors.append('ws.stop')
        evidence['ws_stop_elapsed_seconds']=round(time.monotonic()-started,6)
        try:
            evidence['worker_terminated']=not worker.is_alive() if worker else None
        except Exception: errors.append('worker.after')
    sockets=resources.get('sio_instances',[])
    attempted=[sio for sio in sockets if sio.connection_attempted]
    evidence['socket_connection_count']=len(attempted)
    try:
        evidence['socket_disconnected']=all(not sio.connected and sio.inner.eio.state=='disconnected' for sio in attempted) if attempted else None
        evidence['socket_disconnect_returned']=all(sio.disconnect_returned for sio in attempted) if attempted else None
    except Exception: errors.append('socket.state')
    for sio in sockets:
        try: sio.close_http_session()
        except Exception: errors.append('socket.http.close')
    if sockets:
        evidence['socket_http_sessions_closed']=all(sio.http_session_closed for sio in sockets)
    if auth is not None:
        try:
            auth.stop()
            evidence['auth_stop_returned']=True
        except Exception:
            evidence['auth_stop_returned']=False
            errors.append('auth.stop')
    if session is not None:
        try: session.close()
        except Exception: errors.append('session.close')
        evidence['session_closed']=session.closed
    evidence['errors']=errors  # Static stage names only; never exception bodies.
    clean=not errors and (session is None or evidence['session_closed'] is True)
    if ws_requested:
        clean=clean and evidence['worker_started'] and evidence['socket_connection_count']==1 and all(evidence[k] is True for k in ('ws_stop_returned','worker_terminated',
                         'socket_disconnected','socket_disconnect_returned','socket_http_sessions_closed'))
    return evidence,bool(clean)


def main(argv=None):
    """Bounded private failures; serialize the verdict only after observed cleanup."""
    args=None; resources={}; status=1; error_printed=False
    with quiet_platform_logs():
        try:
            # argparse may echo untrusted arguments/paths; keep its errors private.
            with redirect_stderr(io.StringIO()):
                args=parse_args(argv)
            status=run(args,resources)
        except SystemExit as exc:
            if exc.code:
                print('FAIL smoke: invalid arguments (details redacted)',file=sys.stderr)
            status=0 if exc.code==0 else 2
        except Exception:
            print('FAIL smoke: operation failed (details redacted)',file=sys.stderr)
            error_printed=True
        finally:
            if args is not None:
                teardown,clean=cleanup_resources(resources,args.ws and not args.dry_run)
                if not clean and status==0: status=1
                report=resources.get('report',{'checks':[['smoke_completed',False]],
                                              'error':'operation incomplete (details redacted)'})
                report['checks'].append(['teardown',clean])
                report.update(cozyvtt_version=args.deployed_version,source_revision=args.deployed_revision,
                              mode='dry-run' if args.dry_run else 'live-smoke',
                              teardown=teardown,exit_status=status,
                              verdict='PASS' if status==0 else 'SKIP' if status==2 else 'FAIL')
                print('teardown: '+('PASS' if clean else 'FAIL')+' '+json.dumps(teardown,sort_keys=True))
                try:
                    Path(args.report).write_text(json.dumps(report,indent=2)+'\n')
                except Exception:
                    status=1
                    if not error_printed:
                        print('FAIL smoke: operation failed (details redacted)',file=sys.stderr)
    return status


def run(args,resources):
    if os.getenv('COZYVTT_SMOKE')!='1': print('SKIP prerequisite: set COZYVTT_SMOKE=1'); return 2
    try:
        evidence=json.loads(Path(args.deployment_evidence).read_text())
    except Exception:
        resources['report']={'checks':[('deployment_evidence',False)]}
        print('SKIP prerequisite: deployment evidence unavailable'); return 2
    if (not isinstance(evidence,dict) or evidence.get('cozyvtt_version')!=args.deployed_version
            or evidence.get('source_revision')!=args.deployed_revision or not evidence.get('evidence')):
        resources['report']={'checks':[('deployment_evidence',False)]}
        print('SKIP prerequisite: deployment evidence does not attest requested version/revision'); return 2
    if args.dry_run:
        resources['report']={'checks':[('deployment_evidence',True)],'requests':[],'ws_emits':[]}
        print('PASS dry-run: deployment evidence matches requested pin; no network attempted')
        return 0
    base=os.environ.get('COZYVTT_URL','').rstrip('/'); cid=os.environ.get('COZYVTT_CAMPAIGN_ID')
    if not base or not cid: print('SKIP prerequisite: URL or campaign unset'); return 2
    from http.cookiejar import MozillaCookieJar
    from auth import AuthManager
    from client import CozyClient
    from tools import Ctx
    from ws_listener import WSListener
    timeline=[]
    session=GuardedSession(base,args.allow_login,timeline,cid)
    resources['session']=session
    auth=AuthManager(base,os.environ.get('COZYVTT_EMAIL',''),os.environ.get('COZYVTT_PASSWORD',''),session=session,backoff=())
    resources['auth']=auth
    if args.cookie_file:
        try: cookie_path=validate_cookie_file(args.cookie_file)
        except (OSError,ValueError): print('SKIP prerequisite: cookie file unavailable'); return 2
        jar=MozillaCookieJar(str(cookie_path)); jar.load(ignore_discard=True,ignore_expires=False)
        for cookie in jar: session.inner.cookies.set_cookie(cookie)
        # An expired cookie is never refreshed in cookie mode.
        if not list(session.inner.cookies): print('FAIL cookie session unavailable'); return 1
    else: auth.login()
    me=session.get(base+'/api/auth/me').json()
    auth.user=object_field(me,'user')
    if not isinstance(auth.user.get('id'),str) or not auth.user['id']:
        raise ValueError('authenticated user identity unavailable')
    sio_instances=[]
    resources['sio_instances']=sio_instances
    def sio_factory():
        obj=GuardedSIO(timeline); sio_instances.append(obj); return obj
    ws=WSListener(base,cid,auth.cookie_header,sio_factory=sio_factory) if args.ws else NoWS()
    resources['ws']=ws
    client=CozyClient(base,auth)
    disable_auth_refresh(client)
    ctx=Ctx(client,auth,ws,cid)
    import tools.read_tools as read_tools
    # Exercise same registered read implementations without listing contents in output.
    mcp=__import__('fastmcp').FastMCP('smoke')
    from tools import register_all
    register_all(mcp,lambda:ctx,'all')
    summaries={}
    async def run_reads():
        from fastmcp import Client
        checks=[]
        async with Client(mcp) as client:
            calls=[('campaign_get',{}),('chat_read',{'limit':5}),('map_list',{}),('character_list',{}),('creature_search',{'source':'custom','limit':3}),('document_list',{'scope':'USER'}),('campaign_document_list',{}),('saved_roll_list',{}),('session_list',{})]
            if args.ws and ws_started: calls.append(('events_poll',{}))
            for name,params in calls:
                try:
                    result=await client.call_tool(name,params)
                    import json as json_module
                    content=getattr(result,'structuredContent',None)
                    if not isinstance(content,dict) and result.content and getattr(result.content[0],'text',None):
                        try: content=json_module.loads(result.content[0].text)
                        except Exception: content=None
                    data=content.get('data') if isinstance(content,dict) else None
                    good=(not result.is_error and isinstance(content,dict)
                          and content.get('ok') is True and native_shape(name,data))
                    checks.append((name,good))
                    data_keys=sorted(k for k in READ_FIELDS[name] if isinstance(data,dict) and k in data)
                    counts={k:len(data[k]) for k in data_keys if isinstance(data[k],list)}
                    summaries[name]={'ok':good,
                                     'data_keys':data_keys,'counts':counts}
                    print(name+': '+('PASS' if good else 'FAIL')+f" envelope_ok={summaries[name]['ok']} data_keys="+','.join(data_keys)+(' counts='+json.dumps(counts,sort_keys=True) if counts else ''))
                except Exception: checks.append((name,False)); print(name+': FAIL')
        return checks
    import asyncio
    def snapshot():
        campaign=campaign_fields(object_field(ctx.client.get(f'/api/campaigns/{cid}'),'campaign'))
        characters=roster_characters(ctx.client.get(f'/api/campaigns/{cid}/characters'))
        return {'campaign_id':campaign['id'],'status':campaign['status'],'currentMapId':campaign['currentMapId'],
                'roster':tuple(sorted(ch['id'] for ch in characters))}
    checks=[]
    before=snapshot()
    campaign=campaign_fields(object_field(ctx.client.get(f'/api/campaigns/{cid}'),'campaign'))
    system=campaign.get('gameSystem'); role=ctx.get_role()
    identity_parts={'campaign_id_matches_config':campaign.get('id')==cid,
                    'status_present':bool(campaign.get('status')),
                    'system_matches':system in VALID_SYSTEMS,
                    'role_valid':role in VALID_ROLES}
    identity_ok=all(identity_parts.values())
    print('campaign_fields: '+','.join(sorted(k for k in ('status','gameSystem','currentMapId','ownerId','userRole','memberships') if k in campaign)))
    print('campaign_status: '+str(campaign.get('status','<absent>')))
    print('campaign_identity_system_role: '+('PASS' if identity_ok else 'FAIL'))
    print('campaign_identity_checks: '+json.dumps(identity_parts,sort_keys=True))
    checks.append(('campaign_identity_system_role',identity_ok))
    map_result=list_field(ctx.client.get(f'/api/campaigns/{cid}/maps'),'maps')
    map_fields_ok=all(type(row.get(k)) is bool for row in map_result for k in ('fogEnabled','globalIllumination','explorationEnabled'))
    print('map_settings_fields: '+('PASS' if (map_fields_ok or not map_result) else 'FAIL'))
    checks.append(('map_settings_fields',map_fields_ok or not map_result))
    current_map=next((row for row in map_result if row.get('id')==campaign.get('currentMapId')),None)
    if current_map:
        detail=object_field(ctx.client.get(f"/api/campaigns/{cid}/maps/{current_map['id']}"),'map')
        detail_fields={k:type(detail.get(k)) is bool for k in ('fogEnabled','globalIllumination','explorationEnabled')}
        detail_ok=all(detail_fields.values())
        print('current_map_detail: '+('PASS' if detail_ok else 'FAIL')+' boolean_flags='+json.dumps(detail_fields,sort_keys=True))
        checks.append(('current_map_detail',detail_ok))
    elif campaign['currentMapId'] is None:
        print('current_map_detail: SKIP — no readable current map')
        detail_fields=None
    else:
        print('current_map_detail: FAIL — configured current map unavailable')
        checks.append(('current_map_detail',False))
        detail_fields=None
    actual_characters=len(roster_characters(ctx.client.get(f'/api/campaigns/{cid}/characters')))
    ws_started=False
    ws_start_error=None
    user_match=False
    if args.ws:
        try: ws.start(wait_timeout=15); ws_started=True
        except Exception: ws_start_error='WS startup failed (details redacted)'
    checks.extend(asyncio.run(run_reads()))
    optional={'character_get_validate':'SKIP — campaign has no characters' if actual_characters==0 else 'not run',
              'document_raw_read':('SKIP — no readable campaign documents'
                 if summaries.get('campaign_document_list',{}).get('ok') is True and summaries['campaign_document_list']['counts'].get('documents')==0
                 else 'NOT VERIFIED — native document collection unavailable' if summaries.get('campaign_document_list',{}).get('ok') is not True else 'not run')}
    print('optional_character_get_validate: '+optional['character_get_validate'])
    print('optional_document_raw_read: '+optional['document_raw_read'])
    if args.ws:
        try:
            if not ws_started: raise RuntimeError(ws_start_error or 'WS startup failed')
            # start() performs the sole initial initiative state request.
            state=ws.wait_for_event('initiative.state',0,timeout=5)
            live_state=bool(state and state['generation']==ws._generation and initiative_shape(state.get('payload')))
            rest_user=(ctx.auth.user or {}).get('id')
            user_match=bool(rest_user and ws.user_id==rest_user)
            ws_matches=ws.role==role and user_match and ws.authenticated and ws.connected
            print('ws_handshake: '+('PASS' if live_state and ws_matches else 'FAIL')+f' user_match={user_match} role_match={ws.role==role} current_generation={live_state}')
            checks.append(('ws_handshake',live_state and ws_matches))
            poll_summary=summaries.get('events_poll',{})
            poll_ok=poll_summary.get('ok') is True and bool(poll_summary.get('data_keys'))
            print('events_poll: '+('PASS' if poll_ok else 'FAIL')+' data_keys='+','.join(poll_summary.get('data_keys',[])))
        except Exception: print('ws_handshake: FAIL'); checks.append(('ws_handshake',False))
    after=snapshot()
    comparisons={key:before.get(key)==after.get(key) for key in ('campaign_id','status','currentMapId','roster')}
    unchanged=all(comparisons.values())
    print('before_after_campaign_roster: '+('PASS' if unchanged else 'FAIL'))
    checks.append(('before_after_campaign_roster',unchanged))
    def safe_path(path):
        path=path.replace(cid,'{campaignId}')
        return re.sub(r'(/maps/)[^/]+$',r'\1{mapId}',path)
    report={'cozyvtt_version':args.deployed_version,'source_revision':args.deployed_revision,'checks':checks,
            'verdict':'PASS' if all(ok for _,ok in checks) else 'FAIL',
            'authentication':'login' if args.allow_login else 'cookie','permission_class':'read-only','ws':args.ws,
            'before_after_unchanged':unchanged,'campaign_system':system if system in VALID_SYSTEMS else None,'campaign_status_present':bool(campaign.get('status')),'role':role if role in VALID_ROLES else None,
            'campaign_identity_checks':identity_parts,
            'ws_user_role_match':{'user':user_match,'role':ws.role==role} if args.ws else None,
            'before_after_equal':comparisons,
            'map_count':len(map_result),'ws_emits':[event for item in sio_instances for event in item.emits],
            'envelopes':summaries,
            'optional_checks':optional,'character_count':actual_characters,
            'current_map_detail_flags':detail_fields,
            'requests':[{'method':r['method'],'path':safe_path(r['path']),'status':r['status']} for r in session.requests],
            'ordered_activity':[({**item,'path':safe_path(item['path'])} if item.get('path') else item) for item in timeline]}
    resources['report']=report
    return 0 if all(ok for _,ok in checks) else 1


if __name__=='__main__': raise SystemExit(main())
