"""Offline deployment-pin preflight, legacy entry-point, and no-network regressions."""
import builtins
import io
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import Mock, patch

import pytest

from scripts import smoke_v150 as smoke


VERSION = 'v1.8.2'
REVISION = 'eb73dd8af1634365577eb0cff098fa28a2ea32f1'
V153_REVISION = '1dd6bccd536afe1defc48dfc42378653e86d6343'
LEGACY_REVISION = 'b03e287d223f0be2e49c4dd78c1b19691bf076ff'
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def no_smoke_io(monkeypatch, tmp_path):
    """Fail on transport/auth/DNS setup or credential-file access during preflight."""
    monkeypatch.setenv('COZYVTT_SMOKE', '1')
    for name in ('COZYVTT_URL', 'COZYVTT_CAMPAIGN_ID', 'COZYVTT_EMAIL', 'COZYVTT_PASSWORD'):
        monkeypatch.delenv(name, raising=False)
    forbidden = []
    targets = ('scripts.smoke_v150.GuardedSession', 'scripts.smoke_v150.GuardedSIO',
               'scripts.smoke_v150.validate_cookie_file', 'requests.Session',
               'socketio.Client', 'auth.AuthManager', 'http.cookiejar.MozillaCookieJar.load',
               'socket.getaddrinfo', 'socket.create_connection')
    from contextlib import ExitStack
    with ExitStack() as stack:
        for target in targets:
            blocked = stack.enter_context(patch(target, side_effect=AssertionError(target)))
            forbidden.append(blocked)
        cookie_path = tmp_path / 'must-not-open-cookies'
        accesses = Mock(side_effect=AssertionError('credential file accessed during preflight'))
        for module in (builtins, io):
            original_open = module.open

            def guarded_open(file, *args, _open=original_open, **kwargs):
                if isinstance(file, (str, bytes, Path)) and str(file) == str(cookie_path):
                    return accesses(file)
                return _open(file, *args, **kwargs)

            monkeypatch.setattr(module, 'open', guarded_open)
        forbidden.append(accesses)
        yield cookie_path
        for blocked in forbidden:
            blocked.assert_not_called()


def arguments(tmp_path, *, version=VERSION, revision=REVISION, evidence=None, auth=None,
              explicit_pins=True, dry_run=True):
    evidence_path = tmp_path / 'deployment.json'
    if evidence is None:
        evidence = {'cozyvtt_version': version, 'source_revision': revision,
                    'evidence': 'offline synthetic deployment attestation'}
    evidence_path.write_text(json.dumps(evidence))
    report_path = tmp_path / 'report.json'
    argv = list(auth or ['--allow-login'])
    if explicit_pins:
        argv += ['--deployed-version', version, '--deployed-revision', revision]
    argv += ['--deployment-evidence', str(evidence_path), '--report', str(report_path)]
    if dry_run:
        argv.append('--dry-run')
    return argv, report_path


def read_report(report_path):
    assert report_path.exists(), 'the helper must write its preflight verdict'
    return json.loads(report_path.read_text())


@pytest.mark.parametrize('explicit_pins', [False, True])
@pytest.mark.parametrize('ws', [False, True])
def test_smoke_v153_dry_run_accepts_default_and_explicit_pins(tmp_path, no_smoke_io,
                                                          explicit_pins, ws):
    argv, report_path = arguments(tmp_path, explicit_pins=explicit_pins)
    if ws:
        argv.append('--ws')
    assert smoke.main(argv) == 0
    report = read_report(report_path)
    assert report['mode'] == 'dry-run'
    assert report['cozyvtt_version'] == VERSION
    assert report['source_revision'] == REVISION
    assert report['verdict'] == 'PASS'
    assert report['exit_status'] == 0
    assert ['deployment_evidence', True] in report['checks']
    assert ['teardown', True] in report['checks']
    assert report['teardown']['worker_started'] is False
    assert report['teardown']['socket_connection_count'] == 0
    assert not report.get('requests')
    assert not report.get('ws_emits')


@pytest.mark.parametrize('version,revision', [
    ('v1.5.3', V153_REVISION),
    ('v1.5.0', LEGACY_REVISION),
    ('synthetic-future-release', 'a' * 40),
])
def test_smoke_accepts_any_explicit_matching_pin(tmp_path, no_smoke_io, version, revision):
    argv, report_path = arguments(tmp_path, version=version, revision=revision)
    assert smoke.main(argv) == 0
    report = read_report(report_path)
    assert report['cozyvtt_version'] == version
    assert report['source_revision'] == revision
    assert report['verdict'] == 'PASS'


def test_smoke_dry_run_does_not_read_cookie_file(tmp_path, no_smoke_io):
    argv, report_path = arguments(tmp_path, auth=['--cookie-file', str(no_smoke_io)])
    argv.append('--ws')
    assert smoke.main(argv) == 0
    assert read_report(report_path)['verdict'] == 'PASS'


@pytest.mark.parametrize('field,value', [
    ('cozyvtt_version', 'v1.5.0'),
    ('source_revision', LEGACY_REVISION),
    ('source_revision', '0' * 40),
    ('source_revision', REVISION[:7]),
    ('evidence', ''),
    ('evidence', None),
])
@pytest.mark.parametrize('dry_run', [False, True])
def test_smoke_rejects_mismatched_or_unattested_evidence_before_auth(
        tmp_path, no_smoke_io, field, value, dry_run):
    evidence = {'cozyvtt_version': VERSION, 'source_revision': REVISION,
                'evidence': 'offline synthetic deployment attestation'}
    evidence[field] = value
    argv, report_path = arguments(tmp_path, evidence=evidence, dry_run=dry_run)
    assert smoke.main(argv) == 2
    report = read_report(report_path)
    assert report['mode'] == ('dry-run' if dry_run else 'live-smoke')
    assert report['cozyvtt_version'] == VERSION
    assert report['source_revision'] == REVISION
    assert report['verdict'] == 'SKIP'
    assert report['exit_status'] == 2
    assert ['deployment_evidence', False] in report['checks']


@pytest.mark.parametrize('version,revision', [
    ('', REVISION), ('   ', REVISION), (VERSION, ''), (VERSION, REVISION[:7]),
    (VERSION, 'g' * 40), (VERSION, '0' * 39), (VERSION, '0' * 41),
])
def test_smoke_rejects_empty_version_and_nonfull_hex_revision(tmp_path, no_smoke_io,
                                                           version, revision):
    argv, report_path = arguments(tmp_path, version=version, revision=revision)
    assert smoke.main(argv) == 2
    if report_path.exists():
        assert read_report(report_path)['verdict'] != 'PASS'


def test_smoke_rejects_supplied_wrong_full_revision(tmp_path, no_smoke_io):
    evidence = {'cozyvtt_version': VERSION, 'source_revision': REVISION,
                'evidence': 'offline synthetic deployment attestation'}
    argv, report_path = arguments(tmp_path, revision='0' * 40, evidence=evidence)
    assert smoke.main(argv) == 2
    report = read_report(report_path)
    assert report['source_revision'] == '0' * 40
    assert report['verdict'] == 'SKIP'
    assert ['deployment_evidence', False] in report['checks']


@pytest.mark.parametrize('missing_or_invalid', ['missing', 'invalid-json', 'non-object'])
def test_smoke_evidence_is_required_before_auth(tmp_path, no_smoke_io, missing_or_invalid):
    argv, report_path = arguments(tmp_path)
    evidence_path = tmp_path / 'deployment.json'
    if missing_or_invalid == 'missing':
        evidence_path.unlink()
    else:
        evidence_path.write_text('not json' if missing_or_invalid == 'invalid-json' else '[]')
    assert smoke.main(argv) == 2
    report = read_report(report_path)
    assert report['verdict'] == 'SKIP'
    assert report['exit_status'] == 2


@pytest.mark.parametrize('gate_value', [None, '', '0', 'true'])
def test_smoke_dry_run_retains_opt_in_gate(tmp_path, no_smoke_io, monkeypatch, gate_value):
    argv, report_path = arguments(tmp_path)
    if gate_value is None:
        monkeypatch.delenv('COZYVTT_SMOKE')
    else:
        monkeypatch.setenv('COZYVTT_SMOKE', gate_value)
    assert smoke.main(argv) == 2
    report = read_report(report_path)
    assert report['verdict'] == 'SKIP'
    assert report['exit_status'] == 2


@pytest.mark.parametrize('missing_flag', ['--allow-login', '--deployment-evidence', '--report'])
def test_smoke_dry_run_retains_required_explicit_arguments(tmp_path, no_smoke_io, missing_flag):
    argv, _ = arguments(tmp_path)
    position = argv.index(missing_flag)
    del argv[position:position + (1 if missing_flag == '--allow-login' else 2)]
    assert smoke.main(argv) == 2


def test_smoke_auth_modes_remain_mutually_exclusive(tmp_path, no_smoke_io):
    argv, _ = arguments(tmp_path)
    argv += ['--cookie-file', str(no_smoke_io)]
    assert smoke.main(argv) == 2


def test_legacy_smoke_script_entry_point_accepts_v153_defaults(tmp_path, no_smoke_io, monkeypatch):
    argv, report_path = arguments(tmp_path, explicit_pins=False)
    script = ROOT / 'scripts' / 'smoke_v150.py'
    monkeypatch.setattr(sys, 'argv', [str(script), *argv])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(script), run_name='__main__')
    assert exit_info.value.code == 0
    report = read_report(report_path)
    assert report['mode'] == 'dry-run'
    assert report['cozyvtt_version'] == VERSION
    assert report['source_revision'] == REVISION
    assert report['verdict'] == 'PASS'
