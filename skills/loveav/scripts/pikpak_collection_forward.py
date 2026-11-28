"""PikPak 原帖收藏：复用完整相册预检、回读验证和防重账本。"""
from pathlib import Path
import json

import pikpak_resources as resources
import tag_message_forward as native


def enabled(source):
    return source.get('pikpak_enabled', True) is not False


def select_units(rows):
    groups = {}
    for row in sorted(rows, key=lambda r: r['message_id']):
        key = ('album', str(row['grouped_id'])) if row.get('grouped_id') else ('single', str(row['message_id']))
        groups.setdefault(key, []).append(row)
    result = []
    for (kind, group), members in groups.items():
        matches = [r['message_id'] for r in members if resources.canonical_resources(r)]
        if matches:
            result.append({'kind': kind, 'grouped_id': group if kind == 'album' else None,
                           'message_ids': [r['message_id'] for r in members],
                           'matches': [{'message_id': mid} for mid in matches],
                           'fingerprints': {str(r['message_id']): native.fingerprint(r) for r in members}})
    return result


def forward_rows(located, root, sources, source_key, rows, upper, *, policy):
    """只在业务调用已授权时使用；不下载、不标已读、不用 send 降级。"""
    if policy.get('mode') not in ('native_forward', 'collection_first') or policy.get('auto_forward') is not True:
        raise ValueError('未配置原帖收藏授权')
    target_key = policy['destination_key']
    source, target = sources[source_key], sources[target_key]
    chat, dest = str(source['chat_id']), str(target['chat_id'])
    if not enabled(source) or source_key in policy.get('excluded_source_keys', []) or chat == dest:
        raise ValueError('来源已排除或等于收藏目标，禁止转发')
    if source_key not in policy.get('direct_source_keys', []) + [policy.get('extraction_group_key')]:
        raise ValueError('来源不在已授权的原帖收藏名单')
    if any(str(r.get('source_chat_id', r.get('chat_id'))) != chat for r in rows):
        raise ValueError('原帖来源不一致，不能把合成评论或迁移消息当作当前群原帖')
    health = native.adapter.health_check(located)
    native.adapter.require_capabilities(health, native.CAPS)
    native.validate_destination(located, {'chat_id': dest, 'title': target['title']})
    cfg = {'schema': native.SCHEMA, 'auto_forward': True, 'whole_album': True,
           'mark_read': False, 'destination': {'chat_id': dest, 'title': target['title']},
           'sources': [{'chat_id': chat}], 'resource_policy': policy}
    ledger_path = Path(root) / 'pikpak-collection/forward-ledger.json'
    ledger = json.loads(ledger_path.read_text(encoding='utf-8')) if ledger_path.exists() else {'messages': {}}
    total, skipped, target_rows = 0, 0, []
    for unit in select_units(rows):
        unit = native.prepare_unit(located, unit, chat, dest, upper)
        if unit['status'] != 'ready':
            raise ValueError('原帖预检阻塞：受保护、相册不完整或超过冻结上界')
        # 已有回执必须重读目标核验；账本不是永久免检的成功证明。
        entries = [ledger['messages'].get(native.ledger_key(dest, chat, mid)) for mid in unit['message_ids']]
        if any(entries):
            if not all(e and e.get('status') == 'verified' for e in entries):
                raise ValueError('存在未知转发结果，先核对账本，不重发')
            current = native.get_rows(located, chat, unit['message_ids'])
            mapping = [{'source_message_id': mid, 'target_message_id': e['target_message_id']}
                       for mid, e in zip(unit['message_ids'], entries)]
            native.verify_targets(located, chat, dest, current, mapping, unit['kind'] == 'album')
            skipped += len(entries)
        else:
            frozen = {'ready': True, 'config_hash': native.digest(cfg),
                      'units': [{**unit, 'source_chat_id': chat}]}
            frozen['plan_hash'] = native.digest(frozen)
            result = native.execute(cfg, frozen, located, ledger_path, None)
            total += result['verified_messages']
            skipped += result['skipped_messages']
            ledger = json.loads(ledger_path.read_text(encoding='utf-8'))
            mapping = [{'source_message_id': mid, 'target_message_id':
                        ledger['messages'][native.ledger_key(dest, chat, mid)]['target_message_id']}
                       for mid in unit['message_ids']]
        target_rows.extend(native.get_rows(located, dest, [m['target_message_id'] for m in mapping]))
    return {'verified_messages': total, 'skipped_messages': skipped, 'target_rows': target_rows}
