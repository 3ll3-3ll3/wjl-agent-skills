import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import run_xiuren_unread as live


def source(chat='-1001'):
    return {'chat_id': chat, 'source_key': 'group' + chat[1:], 'title': '测试来源'}


def snap(chat, rows):
    return {'ok': True, 'chat': chat, 'lower': 10, 'upper': 20, 'count': len(rows),
            'unread_count': len(rows), 'pages': 2, 'items': rows, 'snapshot_token': 'not-for-output'}


def row(chat, mid, text):
    return {'source_chat_id': chat, 'message_id': mid, 'text': text}


def setup_adapter(monkeypatch, snapshots):
    monkeypatch.setattr(live.adapter, 'health_check', lambda *a, **k: {
        'authorized': True, 'compatible': True, 'capabilities': ['messages.current_unread_snapshot']})
    def collect(*a, **kw):
        value = snapshots[kw['chat']]
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(live.adapter, 'collect_unread_snapshot', collect)
    monkeypatch.setattr(live.adapter, 'mark_unread_snapshot_read', lambda *a, **k: pytest.fail('不能标已读'))


def test_complete_merge_and_no_remote_writes(tmp_path, monkeypatch):
    setup_adapter(monkeypatch, {
        '-1001': snap('-1001', [row('-1001', 12, 'No.5520'), row('-1001', 11, '#秀人 No.5519 private-body')]),
        '-1002': snap('-1002', [row('-1002', 11, '#秀人 No.5519 Vol.5521')]),
    })
    output = tmp_path / 'result'
    report = live.run([source(), source('-1002')], None, output)
    assert report['loaded_messages'] == 3
    assert report['cross_source_duplicates'] == 1
    assert report['marked_read'] is False
    assert (output / 'xiuren-ids.txt').read_text() == '5519\n5521\n'
    for path in output.iterdir():
        content = path.read_text(encoding='utf-8')
        assert 'private-body' not in content
        assert 'not-for-output' not in content
    assert len(report['sha256']) == 3


def test_later_source_failure_never_publishes_partial_result(tmp_path, monkeypatch):
    setup_adapter(monkeypatch, {'-1001': snap('-1001', [row('-1001', 11, '#秀人 No.5519')]),
                               '-1002': live.adapter.AdapterError('TIMEOUT', 'failure')})
    output = tmp_path / 'result'
    with pytest.raises(live.adapter.AdapterError):
        live.run([source(), source('-1002')], None, output)
    assert not output.exists()


@pytest.mark.parametrize('rows', [
    [row('-1001', 21, '#秀人 No.5519')],
    [row('-1001', 10, '#秀人 No.5519')],
    [row('-1002', 11, '#秀人 No.5519')],
    [row('-1001', 11, '#秀人 No.5519')] * 2,
    [{'message_id': 11, 'text': '#秀人 No.5519'}],
])
def test_invalid_identity_or_bounds_rejected(rows):
    with pytest.raises(ValueError):
        live.validate_snapshot(snap('-1001', rows), source())


def test_empty_unread_outputs_explicit_zero(tmp_path, monkeypatch):
    setup_adapter(monkeypatch, {'-1001': snap('-1001', [])})
    output = tmp_path / 'result'
    report = live.run([source()], None, output)
    assert report['unique_ids'] == 0
    assert (output / 'xiuren-ids.txt').read_text() == ''


def test_no_overwrite(tmp_path):
    with pytest.raises(ValueError):
        live.save_batch(tmp_path, {}, {})


def test_config_cannot_turn_on_mark_read_or_duplicate_sources(tmp_path):
    path = tmp_path / 'config.json'
    config = {'schema': 'loveav.xiuren-sources.v1', 'mark_read_after_processing': False,
              'sources': [{**source(), 'enabled': True}]}
    path.write_text(json.dumps(config), encoding='utf-8')
    assert len(live.load_sources(path)) == 1
    config['mark_read_after_processing'] = True
    path.write_text(json.dumps(config), encoding='utf-8')
    with pytest.raises(ValueError):
        live.load_sources(path)
    config['mark_read_after_processing'] = False
    config['sources'] *= 2
    path.write_text(json.dumps(config), encoding='utf-8')
    with pytest.raises(ValueError):
        live.load_sources(path)
