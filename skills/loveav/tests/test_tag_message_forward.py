import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import tag_message_forward as f


def row(mid, text='', album=None):
    return {'message_id': mid, 'source_chat_id': -1001, 'text': text, 'caption': None,
            'grouped_id': album, 'media': {'media_type': 'photo', 'photo_id': mid}}


def config():
    return {'schema': f.SCHEMA, 'tags': ['artgravia', 'patreon'], 'whole_album': True,
            'mark_read': False, 'destination': {'chat_id': '-1002', 'title': '目标'},
            'sources': [{'chat_id': '-1001', 'title': '来源'}]}


def test_configurable_tags_and_exact_case_insensitive_matches():
    tags = f.normalize_tags(['#ArtGravia', 'Patreon', '#ARTGRAVIA'])
    assert tags == ['artgravia', 'patreon']
    assert f.match_tags(row(1, '#ARTGRAVIA #Patreon'), tags) == tags
    assert f.match_tags(row(1, '#ArtGraviaExtra Patreon https://x.org/#Patreon'), tags) == []
    assert f.match_tags(row(1, '#NewTag'), f.normalize_tags(['#NewTag'])) == ['newtag']
    with pytest.raises(ValueError):
        f.normalize_tags([])


def test_album_members_included_but_nearby_messages_not_selected():
    units = f.select_units([row(1, '#ArtGravia', 88), row(2, '', 88), row(3, 'no tag'),
                            row(4, '#Patreon', 99), row(5, '#Patreon', 99)], ['artgravia', 'patreon'])
    assert len(units) == 2
    assert units[0]['message_ids'] == [1, 2]
    assert len(units[1]['matches']) == 2
    assert 'no tag' not in json.dumps(units)
    assert '#ArtGravia' not in json.dumps(units)


def test_tag_in_caption_and_hidden_link_not_used():
    message = row(1)
    message['caption'] = '#Patreon'
    assert f.match_tags(message, ['patreon']) == ['patreon']
    message['caption'] = [{'text': '点击', 'href': 'https://x.org/#Patreon'}]
    assert not f.match_tags(message, ['patreon'])


def test_unit_preflight_completes_same_album(monkeypatch):
    rows = [row(10, '', 88), row(11, '#Patreon', 88)]
    unit = f.select_units(rows[1:], ['patreon'])[0]
    monkeypatch.setattr(f, 'native_preview', lambda *args: {'planned_ids': [10, 11], 'failed_ids': []})
    monkeypatch.setattr(f, 'get_rows', lambda *args: rows)
    prepared = f.prepare_unit(None, unit, '-1001', '-1002', 20)
    assert prepared['status'] == 'ready'
    assert prepared['expanded_ids'] == [10]
    assert f.prepare_unit(None, unit, '-1001', '-1002', 10)['status'] == 'blocked'
    rows[0]['grouped_id'] = 99
    with pytest.raises(ValueError):
        f.prepare_unit(None, unit, '-1001', '-1002', 20)


def test_protected_or_partial_album_never_sent(monkeypatch):
    unit = f.select_units([row(11, '#Patreon', 88)], ['patreon'])[0]
    monkeypatch.setattr(f, 'native_preview', lambda *args: {'failed_ids': [11], 'failures': [{'code': 'CONTENT_PROTECTED'}]})
    assert f.prepare_unit(None, unit, '-1001', '-1002', 20)['status'] == 'blocked'


def setup_execution(monkeypatch):
    cfg = config()
    rows = [row(11, '#Patreon')]
    unit = f.select_units(rows, cfg['tags'])[0] | {'status': 'ready', 'source_chat_id': '-1001'}
    frozen = {'ready': True, 'config_hash': f.digest(cfg), 'units': [unit]}
    frozen['plan_hash'] = f.digest(frozen)
    monkeypatch.setattr(f.adapter, 'health_check', lambda *a: {'authorized': True, 'compatible': True, 'capabilities': list(f.CAPS)})
    monkeypatch.setattr(f, 'validate_destination', lambda *a: None)
    monkeypatch.setattr(f, 'get_rows', lambda *a: rows)
    monkeypatch.setattr(f, 'native_preview', lambda *a: {'failed_ids': [], 'planned_ids': [11]})
    monkeypatch.setattr(f.adapter, 'mark_unread_snapshot_read', lambda *a, **k: pytest.fail('禁止标已读'))
    monkeypatch.setattr(f, 'verify_targets', lambda *a: None)
    return cfg, frozen


def test_confirmation_required_before_any_write(tmp_path):
    with pytest.raises(ValueError):
        f.execute(config(), {}, None, tmp_path / 'ledger.json', None)
    assert not list(tmp_path.iterdir())


def test_ledger_dedup_same_source_and_target(tmp_path, monkeypatch):
    cfg, frozen = setup_execution(monkeypatch)
    sends = []
    def forward(*a, **kwargs):
        sends.append(kwargs)
        return {'tgctl': {'dry_run': False, 'successful_ids': [11], 'failed_ids': [],
                          'source_chat_id': -1001, 'destination_chat_id': -1002,
                          'forwarded': [{'source_message_id': 11, 'target_message_id': 200}]}}
    monkeypatch.setattr(f.adapter, 'forward_messages', forward)
    ledger = tmp_path / 'ledger.json'
    assert f.execute(cfg, frozen, None, ledger, f.CONFIRM)['verified_messages'] == 1
    assert f.execute(cfg, frozen, None, ledger, f.CONFIRM)['skipped_messages'] == 1
    assert len(sends) == 1
    assert '#Patreon' not in ledger.read_text()
    assert f.ledger_key('-1002', '-1001', 11) != f.ledger_key('-1002', '-1003', 11)


def test_unknown_write_never_automatically_retried(tmp_path, monkeypatch):
    cfg, frozen = setup_execution(monkeypatch)
    def uncertain(*a, **kwargs):
        raise f.adapter.AdapterError('WRITE_OUTCOME_UNKNOWN', 'error')
    monkeypatch.setattr(f.adapter, 'forward_messages', uncertain)
    ledger = tmp_path / 'ledger.json'
    with pytest.raises(f.adapter.AdapterError):
        f.execute(cfg, frozen, None, ledger, f.CONFIRM)
    state = json.loads(ledger.read_text())
    assert next(iter(state['messages'].values()))['status'] == 'sending'
    with pytest.raises(ValueError):
        f.execute(cfg, frozen, None, ledger, f.CONFIRM)


def test_target_verification_checks_original_content_and_album(monkeypatch):
    rows = [row(11, '#Patreon', 88), row(12, '', 88)]
    targets = [{**r, 'message_id': 200 + i, 'grouped_id': 900} for i, r in enumerate(rows)]
    monkeypatch.setattr(f, 'get_rows', lambda *a: targets)
    mapping = [{'source_message_id': 11, 'target_message_id': 200}, {'source_message_id': 12, 'target_message_id': 201}]
    f.verify_targets(None, '-1001', '-1002', rows, mapping, True)
    targets[1]['grouped_id'] = 901
    with pytest.raises(ValueError):
        f.verify_targets(None, '-1001', '-1002', rows, mapping, True)
    targets[1]['grouped_id'] = 900
    targets[0]['text'] = 'changed'
    with pytest.raises(ValueError):
        f.verify_targets(None, '-1001', '-1002', rows, mapping, True)


def test_config_changes_require_new_preview(tmp_path, monkeypatch):
    cfg, frozen = setup_execution(monkeypatch)
    cfg['tags'].append('newtag')
    with pytest.raises(ValueError):
        f.execute(cfg, frozen, None, tmp_path / 'ledger.json', f.CONFIRM)


def test_changed_source_rejected_before_send(tmp_path, monkeypatch):
    cfg, frozen = setup_execution(monkeypatch)
    monkeypatch.setattr(f, 'get_rows', lambda *a: [row(11, 'edited')])
    monkeypatch.setattr(f.adapter, 'forward_messages', lambda *a, **k: pytest.fail('编辑后不得发送'))
    with pytest.raises(ValueError):
        f.execute(cfg, frozen, None, tmp_path / 'ledger.json', f.CONFIRM)


def test_config_rejects_empty_tags_and_source_equals_target(tmp_path):
    path = tmp_path / 'config.json'
    cfg = config()
    path.write_text(json.dumps(cfg), encoding='utf-8')
    assert f.load_config(path)['tags'] == ['artgravia', 'patreon']
    cfg['tags'] = []
    path.write_text(json.dumps(cfg), encoding='utf-8')
    with pytest.raises(ValueError):
        f.load_config(path)
    cfg = config()
    cfg['sources'][0]['chat_id'] = cfg['destination']['chat_id']
    path.write_text(json.dumps(cfg), encoding='utf-8')
    with pytest.raises(ValueError):
        f.load_config(path)


def test_migrated_destination_is_rejected(monkeypatch):
    monkeypatch.setattr(f.adapter, 'list_dialogs', lambda *a, **kw: {'data': {'items': [
        {'chat_id': -1002, 'title': '目标', 'migrated_to_chat_id': -1003}]}})
    with pytest.raises(ValueError):
        f.validate_destination(None, config()['destination'])


def test_failed_target_verification_records_receipt_without_retry(tmp_path, monkeypatch):
    cfg, frozen = setup_execution(monkeypatch)
    def not_verified(*a):
        raise ValueError('目标内容不一致')
    monkeypatch.setattr(f, 'verify_targets', not_verified)
    monkeypatch.setattr(f.adapter, 'forward_messages', lambda *a, **k: {'tgctl': {
        'dry_run': False, 'source_chat_id': -1001, 'destination_chat_id': -1002,
        'successful_ids': [11], 'forwarded': [{'source_message_id': 11, 'target_message_id': 200}]}})
    ledger = tmp_path / 'ledger.json'
    with pytest.raises(ValueError):
        f.execute(cfg, frozen, None, ledger, f.CONFIRM)
    entry = next(iter(json.loads(ledger.read_text())['messages'].values()))
    assert entry['status'] == 'forwarded_unverified'
    assert entry['target_message_id'] == 200
    monkeypatch.setattr(f.adapter, 'forward_messages', lambda *a, **k: pytest.fail('未核验不得重发'))
    with pytest.raises(ValueError):
        f.execute(cfg, frozen, None, ledger, f.CONFIRM)


def test_no_capabilities_still_produces_readonly_blocked_preview(monkeypatch):
    cfg = config()
    monkeypatch.setattr(f.adapter, 'health_check', lambda *a: {'authorized': True, 'compatible': True,
                                                            'capabilities': ['messages.current_unread_snapshot']})
    monkeypatch.setattr(f, 'validate_destination', lambda *a: None)
    monkeypatch.setattr(f.adapter, 'collect_unread_snapshot', lambda *a, **k: {
        'ok': True, 'chat': '-1001', 'lower': 10, 'upper': 12, 'count': 2, 'pages': 1,
        'items': [row(11, '#Patreon', 88), row(12, '', 88)], 'unread_count': 2})
    monkeypatch.setattr(f.adapter, 'forward_messages', lambda *a, **k: pytest.fail('无能力不得转发'))
    value = f.plan(cfg, None)
    assert value['read_complete']
    assert not value['ready']
    assert value['units'][0]['status'] == 'blocked'


def test_authorized_auto_forward_uses_same_verified_execution(tmp_path, monkeypatch):
    cfg, frozen = setup_execution(monkeypatch)
    cfg['auto_forward'] = True
    frozen['config_hash'] = f.digest(cfg)
    frozen['plan_hash'] = f.digest({k: v for k, v in frozen.items() if k != 'plan_hash'})
    sends = []
    def forward(*args, **kwargs):
        sends.append(kwargs)
        return {'tgctl': {'dry_run': False, 'successful_ids': [11], 'failed_ids': [],
                          'source_chat_id': -1001, 'destination_chat_id': -1002,
                          'forwarded': [{'source_message_id': 11, 'target_message_id': 200}]}}
    monkeypatch.setattr(f.adapter, 'forward_messages', forward)
    ledger = tmp_path / 'ledger.json'
    assert f.execute(cfg, frozen, None, ledger, None)['verified_messages'] == 1
    assert f.execute(cfg, frozen, None, ledger, None)['skipped_messages'] == 1
    assert len(sends) == 1


@pytest.mark.parametrize('value', ['true', 1, None])
def test_auto_forward_config_requires_boolean(tmp_path, value):
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({**config(), 'auto_forward': value}), encoding='utf-8')
    with pytest.raises(ValueError):
        f.load_config(path)


@pytest.mark.parametrize('auto,run,ready,expected_calls,exit_code', [
    (True, True, True, 1, 0),
    (True, True, False, 0, 2),
    (True, False, True, 0, 0),
    (False, True, True, 0, 2),
])
def test_cli_auto_mode_respects_preview_and_blockers(tmp_path, monkeypatch, auto, run, ready, expected_calls, exit_code):
    cfg = {**config(), 'auto_forward': auto}
    directory = tmp_path / 'config'
    directory.mkdir()
    (directory / 'tag-forward.json').write_text(json.dumps(cfg), encoding='utf-8')
    monkeypatch.setattr(f.adapter, 'locate_tgctl', lambda *args: None)
    frozen = {'ready': ready, 'sources': [], 'plan_hash': 'test',
              'missing_capabilities': [] if ready else sorted(f.CAPS)}
    monkeypatch.setattr(f, 'plan', lambda *args: frozen)
    calls = []
    def execute(*args):
        previews = list((tmp_path / 'tag-forward' / 'results').glob('*-preview.json'))
        assert len(previews) == 1
        assert json.loads(previews[0].read_text(encoding='utf-8')) == frozen
        assert args[0]['auto_forward'] is True
        assert args[4] is None
        calls.append(args)
        return {'complete': True, 'verified_messages': 1, 'marked_read': False}
    monkeypatch.setattr(f, 'execute', execute)
    arguments = ['--data-root', str(tmp_path)] + (['--run'] if run else [])
    assert f.main(arguments) == exit_code
    assert len(calls) == expected_calls
    reports = list((tmp_path / 'tag-forward' / 'results').glob('*-execution.json'))
    assert len(reports) == expected_calls
    if reports:
        assert json.loads(reports[0].read_text(encoding='utf-8'))['authorization'] == 'configured_auto_forward'


def test_either_tag_suffices_and_xiuren_does_not_cancel_match():
    tags = f.normalize_tags(['#ArtGravia', '#Patreon'])
    assert f.match_tags(row(1, '#ArtGravia'), tags) == ['artgravia']
    assert f.match_tags(row(2, '#Patreon'), tags) == ['patreon']
    assert f.match_tags(row(3, '#秀人网 #Patreon'), tags) == ['patreon']
    assert f.match_tags(row(4, '#秀人网'), tags) == []
