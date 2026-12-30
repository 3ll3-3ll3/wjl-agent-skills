import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import pikpak_collection_forward as c
import run_confirmed_unread_cycle as cycle
import run_pikpak_history_cycle as h
import run_pikpak_notification_redeem as redeem


def row(mid, text='', group=None):
    return {'message_id': mid, 'source_chat_id': '-1001', 'text': text,
            'grouped_id': group, 'media': {'photo_id': mid}}


def config():
    return {'source': {'chat_id': '-1001', 'title': '来源'},
            'target': {'chat_id': '-1002', 'title': '收藏'}}


def policy():
    return {'mode': 'native_forward', 'auto_forward': True, 'destination_key': 'target',
            'direct_source_keys': ['source'], 'extraction_group_key': 'extract'}


def test_link_in_caption_entities_or_buttons_selects_full_album_only():
    a = row(1, group=99)
    a['caption'] = '资源 https://mypikpak.com/s/a 密码：abc'
    b = row(3)
    b['entities'] = [{'url': 'https://mypikpak.com/s/b'}]
    d = row(4)
    d['buttons'] = [{'url': 'https://mypikpak.com/s/c'}]
    units = c.select_units([a, row(2, group=99), b, d, row(5, 'https://mypikpak.com.evil.test/s/x')])
    assert [u['message_ids'] for u in units] == [[1, 2], [3], [4]]
    assert 'https://' not in json.dumps(units)


def test_exclusion_overrides_category_without_affecting_other_features():
    cfg = {'sources': {'a': {'chat_id': '-1001', 'pikpak_enabled': False},
                       'b': {'chat_id': '-1002'}}}
    settings = {'group_export_categories': {'-1001': 'pikpak消息', '-1002': 'pikpak消息'}}
    assert [r['source_key'] for r in cycle._category_sources(settings, cfg, 'pikpak消息')] == ['b']


@pytest.mark.parametrize('kind', ['disabled', 'excluded', 'self', 'unlisted', 'no_authorization'])
def test_invalid_scope_stops_before_network(tmp_path, monkeypatch, kind):
    sources, p = config(), policy()
    if kind == 'disabled': sources['source']['pikpak_enabled'] = False
    if kind == 'excluded': p['excluded_source_keys'] = ['source']
    if kind == 'self': sources['source']['chat_id'] = '-1002'
    if kind == 'unlisted': p['direct_source_keys'] = []
    if kind == 'no_authorization': p['auto_forward'] = False
    monkeypatch.setattr(c.native.adapter, 'health_check', lambda *a: pytest.fail('不应联网'))
    with pytest.raises(ValueError):
        c.forward_rows(None, tmp_path, sources, 'source', [], 5, policy=p)


def mock_forwarding(monkeypatch, tmp_path):
    rows = [row(1, '原文 https://mypikpak.com/s/a', 88), row(2, group=88)]
    monkeypatch.setattr(c.native.adapter, 'health_check', lambda *a: {'capabilities': list(c.native.CAPS)})
    monkeypatch.setattr(c.native, 'validate_destination', lambda *a: None)
    monkeypatch.setattr(c.native, 'prepare_unit', lambda l,u,*a: {**u, 'status': 'ready', 'message_ids': [1,2]})
    def get_rows(l, chat, ids):
        return [{**rows[(mid if chat == '-1001' else mid-100)-1],
                 'source_chat_id': chat, 'message_id': mid,
                 'grouped_id': 88 if chat == '-1001' else 188} for mid in ids]
    monkeypatch.setattr(c.native, 'get_rows', get_rows)
    calls = []
    def execute(cfg, frozen, located, ledger_path, confirmation):
        calls.append(frozen)
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        c.native.adapter._write_json_atomic(ledger_path, {'messages': {
            c.native.ledger_key('-1002','-1001',mid): {'status':'verified','target_message_id':mid+100}
            for mid in [1,2]}})
        return {'verified_messages':2, 'skipped_messages':0}
    monkeypatch.setattr(c.native, 'execute', execute)
    return rows, calls


def test_native_album_forward_and_recheck_skip(tmp_path, monkeypatch):
    rows, calls = mock_forwarding(monkeypatch, tmp_path)
    first = c.forward_rows(None, tmp_path, config(), 'source', rows, 2, policy=policy())
    assert first['verified_messages'] == 2
    # 下次只读到 caption 成员，仍应展开并核验整组回执。
    second = c.forward_rows(None, tmp_path, config(), 'source', rows[:1], 2, policy=policy())
    assert second['skipped_messages'] == 2
    assert len(calls) == 1
    assert first['target_rows'][0]['text'] == rows[0]['text']


def test_protected_album_stops_without_send(tmp_path, monkeypatch):
    rows, calls = mock_forwarding(monkeypatch, tmp_path)
    monkeypatch.setattr(c.native, 'prepare_unit', lambda l,u,*a: {**u, 'status': 'blocked'})
    with pytest.raises(ValueError, match='预检阻塞'):
        c.forward_rows(None, tmp_path, config(), 'source', rows, 2, policy=policy())
    assert not calls


def test_unknown_receipt_never_replayed(tmp_path, monkeypatch):
    rows, calls = mock_forwarding(monkeypatch, tmp_path)
    path = tmp_path / 'pikpak-collection/forward-ledger.json'
    c.native.adapter._write_json_atomic(path, {'messages': {
        c.native.ledger_key('-1002','-1001',1): {'status':'sending'}}})
    with pytest.raises(ValueError, match='未知'):
        c.forward_rows(None, tmp_path, config(), 'source', rows, 2, policy=policy())
    assert not calls


def test_disabled_source_cannot_advance_archive_progress():
    runner = object.__new__(h.Runner)
    runner.sources = {'disabled': {'pikpak_enabled': False}}
    with pytest.raises(ValueError, match='排除'):
        runner.resource_source(8, 'disabled', None, 'x')


def test_old_redeem_entry_cannot_send_reformatted_text():
    with pytest.raises(redeem.RedeemError, match='旧入口'):
        redeem.execute(located=None, private_sources={redeem.COLLECTION_KEY: {
            'collection_delivery':'native_forward'}}, confirmation=redeem.adapter.REDEEM_CONFIRMATION)


def test_history_redeem_uses_captured_original_not_send_text(tmp_path, monkeypatch):
    from types import SimpleNamespace
    runner = object.__new__(h.Runner)
    runner.root, runner.located = tmp_path, None
    keys = [*redeem.SOURCE_KEYS, redeem.EXTRACTION_KEY, redeem.COLLECTION_KEY]
    runner.sources = {k: {'chat_id': str(-1001-i), 'title': k} for i,k in enumerate(keys)}
    runner.collection_policy = {'mode':'native_forward', 'destination_key':redeem.COLLECTION_KEY}
    runner.args = SimpleNamespace(confirm_redeem=h.adapter.REDEEM_CONFIRMATION)
    runner.report, runner.report_path = {'results':{}, 'errors':[]}, tmp_path/'report.json'
    runner.bounds = lambda feature,key: (tmp_path/(key+'.json'), None)
    runner.snapshot = lambda key: None
    runner.fetch = lambda key,*a: {'items': [] if key==redeem.COLLECTION_KEY else [
        {'message_id':1,'chat_id':runner.sources[key]['chat_id'], 'text':'回复关键词：#Example'}]}
    caps = set(c.native.CAPS) | set(h.adapter.REDEEM_CAPABILITIES)
    monkeypatch.setattr(h.adapter, 'health_check', lambda *a: {'capabilities':list(caps)})
    monkeypatch.setattr(c.native, 'validate_destination', lambda *a: None)
    monkeypatch.setattr(redeem, 'load_private_sources', lambda *a: runner.sources)
    original = {'message_id':10, 'source_chat_id':runner.sources[redeem.EXTRACTION_KEY]['chat_id'],
                'text':'原始回复 https://mypikpak.com/s/a 密码：abc'}
    monkeypatch.setattr(h.adapter, 'send_and_capture', lambda *a,**k: {'captured':[original]})
    monkeypatch.setattr(h.adapter, 'send_text', lambda *a,**k: pytest.fail('不允许重组文本发送'))
    calls = []
    def forward(*args, **kwargs):
        calls.append(args[4])
        return {'target_rows':[{**original, 'message_id':20,
                'source_chat_id':runner.sources[redeem.COLLECTION_KEY]['chat_id']}],
                'verified_messages':1, 'skipped_messages':0}
    monkeypatch.setattr(c, 'forward_rows', forward)
    finished = []
    runner._finish_redeem = lambda *args: finished.append(args)
    runner.redeem_history()
    assert calls == [[original]]  # 两通知群相同关键词只兑换、收藏一次。
    assert finished[0][-1][0]['status'] == 'success'


def test_explicit_direct_sources_override_dynamic_category(tmp_path, monkeypatch):
    from types import SimpleNamespace
    runner = object.__new__(h.Runner)
    runner.root = tmp_path
    runner.args = SimpleNamespace(features=[6])
    runner.sources = {'new': {'chat_id':'-1001','title':'新来源'},
                      'excluded':{'chat_id':'-1002','pikpak_enabled':False}}
    runner.collection_policy = {'mode':'native_forward', 'direct_source_keys':['new','excluded']}
    runner.report = {'results':{},'errors':[]}
    runner.report_path = tmp_path/'report.json'
    monkeypatch.setattr(h, 'read_json', lambda *a: {})
    called = []
    runner.resource_source = lambda feature,key,*a: called.append(key)
    runner.run()
    assert called == ['new']
