"""按可配置标签筛选未读并原生转发；先预览，完整相册，最小账本。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

import tg_exporter_adapter as adapter
from run_xiuren_unread import validate_snapshot
from xiuren_message_input import visible_text

SCHEMA = 'loveav.tag-forward.v1'
CONFIRM = 'FORWARD_TAG_MESSAGES'
CAPS = {'forward.photos', 'forward.albums.atomic', 'forward.target_message_ids', 'messages.rich_get'}
TAG = re.compile(r'(?<![\w/])#(\w+)', re.UNICODE)
URL = re.compile(r'(?i)(?:[a-z][a-z0-9+.-]*://|www\.|t\.me/)\S+')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def normalize_tags(values):
    if not isinstance(values, list) or not values:
        raise ValueError('标签列表必须非空')
    result = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError('标签必须是字符串')
        value = unicodedata.normalize('NFKC', value.strip()).lstrip('#').casefold()
        if not re.fullmatch(r'\w+', value):
            raise ValueError('只接受完整标签，不接受正则表达式或子串')
        if value not in result:
            result.append(value)
    return result


def load_config(path):
    cfg = json.loads(path.read_text(encoding='utf-8-sig'))
    if cfg.get('schema') != SCHEMA or cfg.get('mark_read') is not False or cfg.get('whole_album') is not True:
        raise ValueError('配置必须保留未读、启用整组相册并使用正确 schema')
    if 'auto_forward' in cfg and not isinstance(cfg['auto_forward'], bool):
        raise ValueError('auto_forward 必须是布尔值')
    cfg['tags'] = normalize_tags(cfg.get('tags'))
    destination = cfg.get('destination', {})
    if not re.fullmatch(r'-[1-9]\d*', str(destination.get('chat_id'))) or not destination.get('title'):
        raise ValueError('目标必须绑定稳定群组 ID 与标题')
    seen = set()
    for source in cfg.get('sources', []):
        chat = str(source.get('chat_id'))
        if not re.fullmatch(r'-[1-9]\d*', chat) or chat == str(destination['chat_id']) or chat in seen:
            raise ValueError('来源错误、重复或等于目标群')
        seen.add(chat)
        source['chat_id'] = chat
    if not seen:
        raise ValueError('没有来源')
    cfg['destination']['chat_id'] = str(destination['chat_id'])
    return cfg


def match_tags(row, allowed):
    text = '\n'.join(visible_text(row.get(k)) for k in ('text', 'caption'))
    text = URL.sub(' ', unicodedata.normalize('NFKC', text))
    found = {m.group(1).casefold() for m in TAG.finditer(text)}
    return [tag for tag in allowed if tag in found]


def fingerprint(row):
    # 不保留正文；转发前重读时用哈希检测原帖编辑或媒体变化。
    return digest({k: row.get(k) for k in ('text', 'caption', 'entities', 'buttons', 'media', 'grouped_id')})


def select_units(rows, allowed):
    groups = {}
    for row in sorted(rows, key=lambda r: r['message_id']):
        key = ('album', str(row['grouped_id'])) if row.get('grouped_id') else ('single', str(row['message_id']))
        groups.setdefault(key, []).append(row)
    units = []
    for (kind, key), members in groups.items():
        matches = [{'message_id': row['message_id'], 'tags': match_tags(row, allowed)} for row in members]
        matches = [item for item in matches if item['tags']]
        if not matches:
            continue
        units.append({'kind': kind, 'grouped_id': key if kind == 'album' else None,
                      'message_ids': [row['message_id'] for row in members], 'matches': matches,
                      'fingerprints': {str(row['message_id']): fingerprint(row) for row in members}})
    return units


def get_rows(located, chat, ids):
    payload = adapter.run_tgctl_json(located.path, ['messages', 'get', '--chat', str(chat), '--ids',
                                                 *map(str, ids), '--json'], timeout=120)
    data = payload.get('data')
    rows = data.get('items') if isinstance(data, dict) else data
    if not isinstance(rows, list) or len(rows) != len(ids):
        raise ValueError('消息回读数量不完整')
    if {r.get('message_id') for r in rows} != set(ids):
        raise ValueError('消息回读 ID 不一致')
    if any(str(r.get('source_chat_id', r.get('chat_id'))) != str(chat)
           or r.get('availability', 'available') != 'available' for r in rows):
        raise ValueError('消息回读来源或可用性错误')
    return rows


def native_preview(located, source, destination, ids):
    value = adapter.forward_messages(located, source_chat=source, destination_chat=destination,
                                     message_ids=ids, timeout=120)['tgctl']
    if value.get('dry_run') is not True or str(value.get('source_chat_id')) != source or str(value.get('destination_chat_id')) != destination:
        raise ValueError('转发预览身份不一致')
    return value


def prepare_unit(located, unit, source, destination, upper):
    preview = native_preview(located, source, destination, unit['message_ids'])
    if preview.get('failed_ids') or preview.get('failures'):
        return {**unit, 'status': 'blocked', 'reason': '原生预检失败，不转发不完整或受保护内容',
                'failure_codes': sorted({r.get('code', 'UNKNOWN') for r in preview.get('failures', [])})}
    ids = preview.get('planned_ids', [])
    if not ids or len(ids) != len(set(ids)) or not set(unit['message_ids']).issubset(ids):
        raise ValueError('转发预览缺少原消息或包含重复 ID')
    if any(not isinstance(mid, int) or mid <= 0 for mid in ids):
        raise ValueError('转发预览 ID 无效')
    if max(ids) > upper:
        return {**unit, 'status': 'blocked', 'reason': '相册跨越冻结上界，留待下一轮完整处理'}
    rows = get_rows(located, source, ids)
    if unit['kind'] == 'single' and set(ids) != set(unit['message_ids']):
        raise ValueError('单条消息出现未授权扩展')
    if unit['kind'] == 'album' and any(str(r.get('grouped_id')) != unit['grouped_id'] for r in rows):
        raise ValueError('预览扩展了无关相册')
    for row in rows:
        old = unit['fingerprints'].get(str(row['message_id']))
        if old and old != fingerprint(row):
            raise ValueError('筛选后的原消息发生变化，须重新预览')
    return {**unit, 'status': 'ready', 'message_ids': sorted(ids),
            'expanded_ids': sorted(set(ids) - set(unit['message_ids'])),
            'fingerprints': {str(row['message_id']): fingerprint(row) for row in rows}}


def validate_destination(located, destination):
    page = adapter.list_dialogs(located, search=destination['title'], limit=100)['data']
    rows = [r for r in page.get('items', []) if str(r.get('chat_id')) == destination['chat_id']]
    if len(rows) != 1 or rows[0].get('migrated_to_chat_id') or rows[0].get('title') != destination['title']:
        raise ValueError('目标身份变化或已迁移，须重新确认')


def plan(cfg, located, progress=None):
    health = adapter.health_check(located)
    if not health.get('authorized') or not health.get('compatible'):
        raise ValueError('Telegram 未就绪')
    adapter.require_capabilities(health, {'messages.current_unread_snapshot'})
    validate_destination(located, cfg['destination'])
    missing = sorted(CAPS - set(health.get('capabilities', [])))
    result = {'schema': SCHEMA, 'created_at': datetime.now().astimezone().isoformat(),
              'config_hash': digest(cfg), 'destination': cfg['destination'], 'tags': cfg['tags'],
              'missing_capabilities': missing, 'sources': [], 'units': [], 'marked_read': False}
    for source in cfg['sources']:
        if progress:
            progress({'event': 'reading', 'source': source['title']})
        snapshot = adapter.collect_unread_snapshot(located, chat=source['chat_id'], timeout=180)
        rows = validate_snapshot(snapshot, source)
        units = select_units(rows, cfg['tags'])
        prepared = []
        for unit in units:
            if missing:
                unit.update(status='blocked', reason='后台缺少原生完整相册转发/目标回读能力')
            else:
                unit = prepare_unit(located, unit, source['chat_id'], cfg['destination']['chat_id'], snapshot['upper'])
            prepared.append({**unit, 'source_chat_id': source['chat_id']})
        result['units'].extend(prepared)
        summary = {**source, 'lower': snapshot['lower'], 'upper': snapshot['upper'],
                   'loaded_messages': len(rows), 'pages': snapshot['pages'],
                   'matched_messages': sum(len(u['matches']) for u in prepared),
                   'matched_units': len(prepared), 'candidate_messages': sum(len(u['message_ids']) for u in prepared)}
        result['sources'].append(summary)
        if progress:
            progress({'event': 'source_complete', **summary})
    result['read_complete'] = True
    result['ready'] = not missing and all(u['status'] == 'ready' for u in result['units'])
    result['plan_hash'] = digest(result)
    return result


def ledger_key(destination, source, mid):
    return f'{destination}:{source}:{mid}'


def verify_targets(located, source, destination, source_rows, mapping, album):
    expected = {r['message_id']: r for r in source_rows}
    if len(mapping) != len(expected) or {m['source_message_id'] for m in mapping} != set(expected):
        raise ValueError('转发源消息回执不完整')
    target_ids = [m['target_message_id'] for m in mapping]
    if any(not isinstance(mid, int) or mid <= 0 for mid in target_ids) or len(target_ids) != len(set(target_ids)):
        raise ValueError('目标回执 ID 无效')
    target_rows = get_rows(located, destination, target_ids)
    mapped = {m['target_message_id']: m['source_message_id'] for m in mapping}
    album_ids = set()
    for target in target_rows:
        original = expected[mapped[target['message_id']]]
        # 原帖可能已是转发消息，其 forward_origin 可指向更早来源；比较原生内容而非猜测身份。
        for field in ('text', 'caption', 'entities', 'buttons', 'media'):
            if target.get(field) != original.get(field):
                raise ValueError('目标内容与原帖不一致，禁止把不完整转发记为成功')
        album_ids.add(target.get('grouped_id'))
    if album and (None in album_ids or len(album_ids) != 1):
        raise ValueError('目标相册分组不完整')


def execute(cfg, frozen, located, ledger_path, confirmation, progress=None):
    if confirmation != CONFIRM and cfg.get('auto_forward') is not True:
        raise ValueError('真实转发需要已授权的自动转发配置或本次确认')
    if not frozen.get('ready') or frozen.get('config_hash') != digest(cfg):
        raise ValueError('预览未就绪或配置已变化，须重新预览')
    if frozen.get('plan_hash') != digest({k: v for k, v in frozen.items() if k != 'plan_hash'}):
        raise ValueError('计划完整性校验失败')
    health = adapter.health_check(located)
    if not health.get('authorized') or not health.get('compatible'):
        raise ValueError('Telegram 未就绪')
    adapter.require_capabilities(health, CAPS)
    validate_destination(located, cfg['destination'])
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = ledger_path.with_suffix('.lock')
    # 崩溃后保留锁时需要人工核实；不抢锁、不自动重发。
    with lock_path.open('x', encoding='utf-8') as lock:
        lock.write(frozen['plan_hash'])
    try:
        ledger = json.loads(ledger_path.read_text(encoding='utf-8')) if ledger_path.exists() else {'schema': SCHEMA, 'messages': {}}
        if ledger.get('schema') != SCHEMA or not isinstance(ledger.get('messages'), dict):
            raise ValueError('转发账本无效，禁止当作空账本')
        count, skipped = 0, 0
        for unit in frozen['units']:
            src, dest = unit['source_chat_id'], cfg['destination']['chat_id']
            ids = unit['message_ids']
            keys = [ledger_key(dest, src, mid) for mid in ids]
            entries = [ledger['messages'].get(key) for key in keys]
            if any(entries):
                if all(e and e.get('status') == 'verified' for e in entries):
                    skipped += len(ids)
                    continue
                raise ValueError('存在部分相册或写入结果未知，禁止自动重发')
            rows = get_rows(located, src, ids)
            if any(fingerprint(row) != unit['fingerprints'].get(str(row['message_id'])) for row in rows):
                raise ValueError('原帖编辑或媒体变化，须重新预览')
            preview = native_preview(located, src, dest, ids)
            if preview.get('failed_ids') or preview.get('failures') or set(preview.get('planned_ids', [])) != set(ids):
                raise ValueError('预检失败或相册成员变化，停止发送')
            for key in keys:
                ledger['messages'][key] = {'status': 'sending', 'plan_hash': frozen['plan_hash']}
            adapter._write_json_atomic(ledger_path, ledger)
            try:
                value = adapter.forward_messages(located, source_chat=src, destination_chat=dest,
                                                 message_ids=ids, confirmation=adapter.FORWARD_CONFIRMATION, timeout=180)['tgctl']
                mapping = value.get('forwarded', [])
                for item in mapping:
                    key = ledger_key(dest, src, item['source_message_id'])
                    if key in keys:
                        ledger['messages'][key].update(status='forwarded_unverified', target_message_id=item['target_message_id'])
                adapter._write_json_atomic(ledger_path, ledger)
                if (value.get('dry_run') is not False or value.get('failed_ids')
                        or str(value.get('source_chat_id')) != src
                        or str(value.get('destination_chat_id')) != dest
                        or set(value.get('successful_ids', [])) != set(ids)):
                    raise ValueError('转发回执不完整')
                verify_targets(located, src, dest, rows, mapping, unit['kind'] == 'album')
                for key in keys:
                    ledger['messages'][key]['status'] = 'verified'
                adapter._write_json_atomic(ledger_path, ledger)
                count += len(ids)
                if progress:
                    progress({'event': 'verified', 'source': src, 'messages': len(ids), 'total': count})
            except Exception:
                # sending / forwarded_unverified 都保留，下一次禁止自动重发。
                raise
        return {'complete': True, 'verified_messages': count, 'skipped_messages': skipped, 'marked_read': False}
    finally:
        lock_path.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description='标签消息与整组相册转发；默认只读预览')
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--tgctl', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--execute-plan', type=Path)
    mode.add_argument('--run', action='store_true', help='按已授权自动策略预检并转发；不标已读')
    parser.add_argument('--confirm')
    args = parser.parse_args(argv)
    emit = lambda value: print(json.dumps(value, ensure_ascii=False), flush=True)
    try:
        cfg = load_config(args.data_root / 'config' / 'tag-forward.json')
        if args.run and cfg.get('auto_forward') is not True:
            raise ValueError('未启用用户授权的自动转发策略')
        located = adapter.locate_tgctl(args.tgctl, args.data_root / 'config' / 'tools.json')
        root = args.data_root / 'tag-forward'
        if args.execute_plan:
            frozen = json.loads(args.execute_plan.read_text(encoding='utf-8'))
            result = execute(cfg, frozen, located, root / 'forward-ledger.json', args.confirm, emit)
            report = root / 'results' / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '-execution.json')
            adapter._write_json_atomic(report, {**result, 'plan_hash': frozen['plan_hash']})
            emit({**result, 'report': str(report)})
        else:
            frozen = plan(cfg, located, emit)
            output = root / 'results' / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '-preview.json')
            adapter._write_json_atomic(output, frozen)
            if json.loads(output.read_text(encoding='utf-8')) != frozen:
                raise ValueError('计划回读失败')
            emit({'preview': str(output), 'ready': frozen['ready'], 'sources': frozen['sources'],
                  'missing_capabilities': frozen['missing_capabilities'], 'forwarded': 0, 'marked_read': False})
            if args.run:
                if not frozen['ready']:
                    emit({'complete': False, 'status': 'blocked', 'preview': str(output),
                          'message': '预检未就绪，未转发；请检查预览中的阻塞原因。', 'marked_read': False})
                    return 2
                result = execute(cfg, frozen, located, root / 'forward-ledger.json', None, emit)
                report = root / 'results' / (datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '-execution.json')
                adapter._write_json_atomic(report, {**result, 'plan_hash': frozen['plan_hash'],
                                                    'authorization': 'configured_auto_forward'})
                emit({**result, 'report': str(report)})
        return 0
    except (adapter.AdapterError, ValueError, OSError, KeyError, TypeError) as exc:
        emit({'complete': False, 'error': exc.code if isinstance(exc, adapter.AdapterError) else type(exc).__name__,
              'message': '已停止；若已开始转发请检查账本，不要盲目重发。', 'marked_read': False})
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
