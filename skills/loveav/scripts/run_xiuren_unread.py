"""读取私人配置群组的完整未读快照；只输出派生结果，不改变 Telegram 状态。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import tg_exporter_adapter as adapter
from extract_xiuren_ids import extract
from xiuren_message_input import json_messages


def load_sources(path):
    payload = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(payload, dict) or payload.get('schema') != 'loveav.xiuren-sources.v1':
        raise ValueError('秀人来源配置 schema 无效')
    if payload.get('mark_read_after_processing') is not False:
        raise ValueError('当前执行器仅支持保留未读；不得通过配置开启已读写操作')
    rows = payload.get('sources')
    if not isinstance(rows, list):
        raise ValueError('来源配置缺少 sources 数组')
    selected, seen_ids, seen_keys = [], set(), set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('enabled'), bool):
            raise ValueError('每个来源必须有显式 enabled 布尔值')
        if not row['enabled']:
            continue
        chat = str(row.get('chat_id', ''))
        key = row.get('source_key', '')
        if not re.fullmatch(r'-[1-9]\d*', chat) or not re.fullmatch(r'[a-z0-9_-]+', key):
            raise ValueError('来源必须使用稳定群组 ID 和合法 source_key')
        if chat in seen_ids or key in seen_keys:
            raise ValueError('来源 ID 或 source_key 重复')
        seen_ids.add(chat)
        seen_keys.add(key)
        selected.append({'chat_id': chat, 'source_key': key, 'title': str(row.get('title', key))})
    if not selected:
        raise ValueError('没有启用的秀人来源')
    return selected


def validate_snapshot(snapshot, source):
    if snapshot.get('ok') is not True or str(snapshot.get('chat')) != source['chat_id']:
        raise ValueError('未读快照失败或来源不匹配')
    lower, upper = int(snapshot['lower']), int(snapshot['upper'])
    if lower < 0 or upper < lower:
        raise ValueError('未读冻结边界无效')
    rows = snapshot.get('items')
    if not isinstance(rows, list) or len(rows) != snapshot.get('count'):
        raise ValueError('未读快照消息计数不一致')
    seen = set()
    for row in rows:
        mid = row.get('message_id', row.get('id'))
        chat = row.get('source_chat_id', row.get('chat_id'))
        if str(chat) != source['chat_id'] or not isinstance(mid, int) or not lower < mid <= upper:
            raise ValueError('快照消息身份缺失、来源错误或超出冻结范围')
        if mid in seen:
            raise ValueError('未读快照出现重复消息')
        seen.add(mid)
    if snapshot.get('unread_count', 0) == 0 and rows:
        raise ValueError('零未读快照却包含消息')
    return sorted(rows, key=lambda row: row.get('message_id', row.get('id')))


def save_batch(output, result, summary):
    if output.exists():
        raise ValueError('批次目录已存在，不覆盖历史结果')
    output.parent.mkdir(parents=True, exist_ok=True)
    # 整批回读通过后再发布；网络/解析失败不会留下伪完整编号文件。
    with tempfile.TemporaryDirectory(prefix='.xiuren-', dir=output.parent) as temporary:
        staging = Path(temporary)
        content = {
            'xiuren-ids.txt': ''.join(value + '\n' for value in result['ids']),
            'xiuren-review.json': json.dumps(result['review'], ensure_ascii=False, indent=2) + '\n',
            'xiuren-provenance.json': json.dumps({k: v for k, v in result.items() if k != 'review'}, ensure_ascii=False, indent=2) + '\n',
        }
        hashes = {}
        for name, text in content.items():
            data = text.encode('utf-8')
            target = staging / name
            target.write_bytes(data)
            if target.read_bytes() != data:
                raise OSError('派生结果回读校验失败')
            hashes[name] = hashlib.sha256(data).hexdigest()
        summary['sha256'] = hashes
        summary['files'] = [str(output / name) for name in (*content, 'run-summary.json')]
        encoded = (json.dumps(summary, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        (staging / 'run-summary.json').write_bytes(encoded)
        if (staging / 'run-summary.json').read_bytes() != encoded:
            raise OSError('运行报告回读校验失败')
        staging.rename(output)


def run(sources, located, output, timeout=120, progress=None):
    health = adapter.health_check(located, timeout=min(timeout, 30))
    if not health.get('authorized') or not health.get('compatible'):
        raise ValueError('Telegram 未连接、未登录或协议不兼容')
    adapter.require_capabilities(health, {'messages.current_unread_snapshot'})
    all_messages, summaries = [], []
    for source in sources:
        if progress:
            progress({'event': 'reading', 'source': source['title'], 'chat_id': source['chat_id']})
        snapshot = adapter.collect_unread_snapshot(located, chat=source['chat_id'], page_size=500, timeout=timeout)
        rows = validate_snapshot(snapshot, source)
        messages = json_messages(rows, source['source_key'], source['chat_id'])
        local = extract(messages)
        summary = {**source, 'live_title': snapshot.get('title'), 'lower': snapshot['lower'],
                   'upper': snapshot['upper'], 'unread_count': snapshot['unread_count'],
                   'loaded_messages': len(rows), 'pages': snapshot['pages'],
                   'tagged_messages': local['counts'].get('tagged_messages', 0),
                   'unique_ids': len(local['ids']), 'review_count': len(local['review']),
                   'marked_read': False, 'complete': True}
        summaries.append(summary)
        all_messages.extend(messages)
        if progress:
            progress({'event': 'source_complete', **summary})
    result = extract(all_messages)
    summary = {'schema': 'loveav.xiuren-unread-run.v1', 'mode': 'frozen-current-unread',
               'completed_at': datetime.now().astimezone().isoformat(), 'complete': True,
               'marked_read': False, 'sources': summaries,
               'loaded_messages': sum(s['loaded_messages'] for s in summaries),
               'unique_ids': len(result['ids']), 'review_count': len(result['review']),
               'cross_source_duplicates': sum(s['unique_ids'] for s in summaries) - len(result['ids'])}
    save_batch(output, result, summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description='秀人群组当前未读提取；不标已读、不下载、不收藏')
    parser.add_argument('--live', action='store_true', required=True, help='显式启用已授权的 Telegram 未读读取')
    parser.add_argument('--data-root', required=True, type=Path)
    parser.add_argument('--sources', type=Path)
    parser.add_argument('--tgctl', type=Path)
    parser.add_argument('--timeout', type=float, default=120)
    args = parser.parse_args(argv)
    try:
        sources = load_sources(args.sources or args.data_root / 'config' / 'xiuren-sources.json')
        output = args.data_root / 'xiuren' / 'results' / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '-unread')
        located = adapter.locate_tgctl(args.tgctl, args.data_root / 'config' / 'tools.json')
        emit = lambda value: print(json.dumps(value, ensure_ascii=False), flush=True)
        emit(run(sources, located, output.resolve(), args.timeout, emit))
        return 0
    except (adapter.AdapterError, ValueError, OSError, KeyError, TypeError) as exc:
        # 不把第三方错误中的正文、游标或快照签名写入日志。
        code = exc.code if isinstance(exc, adapter.AdapterError) else type(exc).__name__
        print(json.dumps({'complete': False, 'error': code, 'marked_read': False,
                          'message': '本批失败，未发布完整结果；未改变 Telegram 已读状态。'}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
