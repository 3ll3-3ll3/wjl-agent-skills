#!/usr/bin/env python3
"""功能6/7/8：历史补漏、自动接受、本地入库和独立于未读的增量进度。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import archive_pikpak_channel as archive
import pikpak_resources as resources
import plan_pikpak_notification_redeem as planner
import run_confirmed_unread_cycle as cycle
import run_pikpak_notification_redeem as redeem
import tg_exporter_adapter as adapter
import pikpak_collection_forward as collection_forward
import pikpak_collection_text as collection_text


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def save_json(path, value):
    archive._atomic_write(path, archive._json_bytes(value))


def event(name, **data):
    print(json.dumps({"event": name, **data}, ensure_ascii=False), flush=True)


def merge_records(previous, incoming):
    """只增加/补全，补漏时不把当前不可见的旧记录当成删除。"""
    merged = {row["canonical_url"].casefold(): row for row in previous}
    for row in incoming:
        key = row["canonical_url"].casefold()
        merged[key] = cycle._merge_channel_record(merged[key], row) if key in merged else row
    return sorted(merged.values(), key=lambda row: (str(row.get("created", "")), int(row.get("message_id", 0))))


def verify_manifest(manifest):
    for name, path in manifest["files"].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != manifest["sha256"][name]:
            raise ValueError(f"归档回读校验失败：{name}")


def persist_messages(root, items, folder, strategy):
    unique_items = {}
    for index, item in enumerate(items):
        chat = item.get("source_chat_id", item.get("chat_id"))
        mid = item.get("message_id", item.get("id"))
        key = (str(chat), int(mid)) if chat is not None and mid else ("unidentified", index)
        unique_items[key] = item
    items = list(unique_items.values())
    records, summary = archive.build_library(
        {"ok": True, "complete": True, "source_exhausted": True, "items": items}, folder=folder
    )
    previous = archive._read_jsonl(root / "current/resource-library.jsonl")
    merged = merge_records(previous, records)
    summary["current_unique_resources"] = len(merged)
    manifest = archive.write_archive(merged, summary, root, strategy=strategy)
    verify_manifest(manifest)
    return {"messages": len(items), "resource_messages": summary["resource_messages"],
            "batch_resources": len(records), "current_resources": len(merged),
            "delta": manifest["delta"], "files": manifest["files"],
            "update_dir": manifest["update_dir"], "snapshot": manifest["snapshot"]}


def legacy_export_records(data_root, source_key, folder):
    """保留过去已经接受的CSV资源，包括现已撤回或早于补查起点的消息。"""
    paths = list((data_root / "pikpak-messages" / source_key / "outputs").glob("**/*raindrop-import.csv"))
    if source_key == "svip":
        paths += list((data_root / "svip/outputs").glob("**/*.csv"))
    rows = []
    for path in sorted(paths):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for index, row in enumerate(csv.DictReader(handle), 1):
                try:
                    canonical = resources.canonical_url(row.get("url", ""))
                except (ValueError, UnicodeError):
                    continue
                if not canonical:
                    continue
                # 原导出本身是接受证据；不虚构Telegram消息ID或来源链接。
                record = archive.build_library({"ok": True, "complete": True, "source_exhausted": True,
                    "items": [{"message_id": 0, "date": row.get("created", ""),
                               "text": row.get("title", "") + "\n" + row.get("note", ""),
                               "entities": [{"url": row["url"]}]}]}, folder=folder)[0]
                for item in record:
                    if item["canonical_url"].casefold() != canonical.casefold():
                        continue
                    item["title"] = row.get("title") or item["title"]
                    item["legacy_export_sources"] = [{"file": str(path), "row": index}]
                    for source in item["source_messages"]:
                        source["legacy_export_file"] = str(path)
                        source["legacy_export_row"] = index
                    rows.append(item)
    return merge_records([], rows)


def legacy_gap_export(data_root, source_key, output):
    folder = read_json(data_root / "config/telegram-sources.json")["sources"][source_key]["raindrop_folder"]
    old = {r["canonical_url"].casefold() for r in legacy_export_records(data_root, source_key, folder)}
    current = archive._read_jsonl(data_root / "pikpak-messages" / source_key / "current/resource-library.jsonl")
    gap = [r for r in current if r["canonical_url"].casefold() not in old]
    archive._atomic_write(output, archive._csv_bytes([archive._raindrop_row(r) for r in gap], archive.RAINDROP_COLUMNS))
    return {"rows": len(gap), "file": str(output), "comparison": "previous_export_files_not_remote_raindrop"}


def job_identity(job, target):
    refs = sorted((str(r["source_key"]), str(r["chat_id"]), int(r["message_id"])) for r in job["source_messages"])
    raw = json.dumps([str(target), job["keyword_key"], refs], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def select_history_range(items, since, until):
    """全量遍历后的日期筛选；已读状态和旧检查点不能缩小扫描范围。"""
    lower = datetime.fromisoformat(since) if since else None
    upper = datetime.fromisoformat(until)
    selected, stamps = [], []
    for row in items:
        value = row.get("date")
        if not value:
            raise ValueError("全量历史存在无日期消息，不能证明时间范围完整。")
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("消息日期缺少时区。")
        stamps.append(stamp)
        if (lower is None or stamp >= lower) and stamp < upper:
            selected.append(row)
    return selected, stamps


def reusable_historical_success(job, ledger, known):
    """旧目录增加来源引用时，复用较新通知已成功且当前收藏仍存在的资源。"""
    refs = {(str(r['source_key']), str(r['chat_id']), int(r['message_id'])) for r in job['source_messages']}
    for previous in ledger['jobs'].values():
        if previous.get('status') != 'success' or planner.keyword_key(previous['keyword']) != job['keyword_key']:
            continue
        old_refs = {(str(r['source_key']), str(r['chat_id']), int(r['message_id'])) for r in previous['source_messages']}
        if not old_refs.issubset(refs) or not (previous.get('resources') or previous.get('resource_message_ids')):
            continue
        dates = [r.get('date') for r in previous['source_messages']]
        added = [r for r in job['source_messages'] if (str(r['source_key']),str(r['chat_id']),int(r['message_id'])) not in old_refs]
        if not all(dates) or any(not r.get('date') for r in added):
            continue
        latest = max(datetime.fromisoformat(d.replace('Z','+00:00')) for d in dates)
        if any(datetime.fromisoformat(r['date'].replace('Z','+00:00')) > latest for r in added):
            continue
        ids = [int(mid) for mid in previous.get('resource_message_ids', [])]
        ids += [int(m['message_id']) for m in previous.get('resources', []) if m.get('message_id')]
        by_id = {int(m['message_id']): m for m in known.values() if m.get('message_id')}
        if ids and all(mid in by_id for mid in ids):
            return [by_id[mid] for mid in dict.fromkeys(ids)]
    return None


def notification_fingerprint(row):
    value = {k: row.get(k) for k in ('text','caption','entities','buttons','service_action')}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class Runner:
    def __init__(self, args):
        self.args = args
        self.root = args.data_root
        self.sources = read_json(self.root / "config/telegram-sources.json")["sources"]
        self.policy = read_json(self.root / "config/pikpak-history-policy.json")
        self.collection_policy = read_json(self.root / "config/pikpak-collection-policy.json", {})
        if not self.policy or self.policy.get("auto_accept") is not True:
            raise ValueError("尚未配置功能6/7/8自动接受策略。")
        self.located = adapter.locate_tgctl(None, self.root / "config/tools.json")
        health = adapter.health_check(self.located)
        if not health.get("authorized") or not health.get("compatible") or health.get("export_active"):
            raise ValueError("Telegram 未就绪或存在手动导出任务。")
        self.now = datetime.now(ZoneInfo("Asia/Shanghai"))
        self.until = self.now.isoformat()
        self.stamp = self.now.strftime("%Y%m%d_%H%M%S")
        self.progress = self.root / "pikpak-history/state"
        self.report_path = self.root / "reports/pikpak-history" / f"{self.stamp}.json"
        mode = "all_history_replenishment" if getattr(args, "all_history", False) else "full_history_rescan" if getattr(args, "full_rescan", False) else "backfill" if args.backfill else "incremental"
        self.report = {"started_at": self.until, "mode": mode,
                       "auto_accept": True, "results": {}, "errors": [], "report": str(self.report_path)}

    def fetch(self, key, since=None, until=None):
        chat = str(self.sources[key]["chat_id"])
        query = {"chat": chat}
        full_rescan = getattr(getattr(self, "args", None), "full_rescan", False)
        if since and not full_rescan:
            query["since"] = since
        query["until"] = until or self.until
        pages = 0
        def traced(command, timeout):
            nonlocal pages
            result = adapter._default_runner(command, timeout)
            if "history" in command:
                pages += 1
                event("读取分页", source=key, page=pages)
            return result
        result = adapter.collect_pages(self.located, mode="history", query=query,
                                       total_limit=500000, timeout=180, runner=traced)
        if result.get("complete") is False or not result.get("source_exhausted") or result.get("identity_missing"):
            raise ValueError(f"{key} 未完整读到范围起点或消息身份缺失。")
        returned_ids = {str(row.get("source_chat_id", row.get("chat_id"))) for row in result["items"]}
        if returned_ids - {chat}:
            # Telegram升级超级群后历史仍带旧普通群ID；必须由chats.get证明迁移关系。
            info = adapter.run_tgctl_json(self.located.path, ["chats", "get", "--chat", chat, "--json"], timeout=90)["data"]
            allowed = {chat}
            if str(info.get("chat_id")) == chat and info.get("migrated_from_chat_id"):
                allowed.add(str(info["migrated_from_chat_id"]))
            if returned_ids - allowed:
                raise ValueError(f"{key} 返回消息稳定来源不匹配。")
            event("已核实旧群迁移", source=key, logical_chat=chat, migrated_from=info.get("migrated_from_chat_id"))
        if full_rescan:
            selected, stamps = select_history_range(result["items"], since, query["until"])
            audit = {"source": key, "chat_id": chat, "read_mode": "all_accessible_history",
                     "read_since": None, "selected_since": since, "until": query["until"],
                     "history_messages": len(result["items"]), "selected_messages": len(selected),
                     "before_design_date": len(result["items"]) - len(selected),
                     "pages": result["pages"], "source_exhausted": True,
                     "oldest_date": min(stamps).isoformat() if stamps else None,
                     "newest_date": max(stamps).isoformat() if stamps else None,
                     "unread_filter_used": False, "checkpoint_filter_used": False}
            if stamps:
                # 独立探测最早已读消息之前；不能只信最后一页的has_more=false。
                probe = adapter.collect_pages(self.located, mode="history", query={
                    "chat": chat, "until": min(stamps).isoformat()}, total_limit=1, page_size=1, timeout=180)
                if probe["items"]:
                    raise ValueError(f"{key} 最早消息之前仍有历史，拒绝报告全量遍历完成。")
                audit["older_history_probe_count"] = 0
            identities = sorted((str(m.get("source_chat_id", m.get("chat_id"))),
                                 int(m.get("message_id", m.get("id", 0)))) for m in result["items"])
            audit["message_identity_sha256"] = hashlib.sha256(json.dumps(identities).encode()).hexdigest()
            self.report.setdefault("history_audits", []).append(audit)
            save_json(self.report_path, self.report)
            event("全量历史遍历核验", **audit)
            result = {**result, "items": selected, "count": len(selected), "history_audit": audit}
        return result

    def bounds(self, feature, key):
        path = self.progress / f"{feature}-{key}.json"
        state = read_json(path, {})
        chat = str(self.sources[key]["chat_id"])
        if state and state["chat_id"] != chat:
            raise ValueError(f"{key} 来源ID改变，不能复用旧进度。")
        if getattr(self.args, "all_history", False):
            return path, None
        initial = self.policy["since"][str(feature)]
        since = initial
        if state and not self.args.backfill:
            # 重读边界附近消息以涵盖边界时间精度和近期编辑；按消息URL幂等合并。
            since = max(initial, (datetime.fromisoformat(state["until"]) - timedelta(days=2)).isoformat())
        return path, since

    def snapshot(self, key):
        if not self.args.mark_read:
            return None
        return adapter.collect_unread_snapshot(self.located, chat=str(self.sources[key]["chat_id"]), timeout=180)

    def ack(self, snapshot, accepted_ids):
        if not snapshot or not snapshot["unread_count"]:
            return {"confirmed": False, "reason": "no_unread_or_not_requested"}
        ids = {int(m.get("message_id", m.get("id", 0))) for m in snapshot["items"]}
        if snapshot["count"] != snapshot["unread_count"] or not ids.issubset(accepted_ids):
            return {"confirmed": False, "reason": "unprocessed_messages_preserved"}
        return adapter.mark_unread_snapshot_read(self.located, chat=snapshot["chat"],
                  snapshot_token=snapshot["snapshot_token"], max_id=snapshot["upper"],
                  confirmation=adapter.REDEEM_CONFIRMATION, timeout=60)

    def resource_source(self, feature, key, root, folder):
        if not collection_forward.enabled(self.sources[key]):
            raise ValueError("该来源已被用户排除")
        state_path, since = self.bounds(feature, key)
        event("开始来源", feature=feature, source=key, since=since, until=self.until)
        snap = self.snapshot(key)
        data = self.fetch(key, since)
        forwarded = None
        policy = getattr(self, 'collection_policy', {})
        collection_first = policy.get('mode') == 'collection_first'
        if collection_first:
            # 收藏群回读是唯一完成凭据；历史扫描报告不再写本地资源库。
            rows = data['items']
            text_sources = set(policy.get('text_repost_source_keys', []))
            if key in text_sources:
                forwarded = collection_text.deliver_rows(self.located, self.root, self.sources,
                    key, rows, policy=policy)
            else:
                dest = str(self.sources[policy['destination_key']]['chat_id'])
                chat = str(self.sources[key]['chat_id'])
                old_ledger = read_json(self.root / 'pikpak-collection/forward-ledger.json', {'messages': {}})
                by_id = {int(row['message_id']): row for row in rows}
                text_ids, native_ids = set(), set()
                for unit in collection_forward.select_units(rows):
                    ids = [int(mid) for mid in unit['message_ids']]
                    entries = [old_ledger['messages'].get(collection_forward.native.ledger_key(dest, chat, mid)) for mid in ids]
                    bucket = text_ids if any(e and e.get('status') != 'verified' for e in entries) else native_ids
                    bucket.update(ids)
                native_rows = [by_id[mid] for mid in sorted(native_ids)]
                text_rows = [by_id[mid] for mid in sorted(text_ids)]
                native_result = collection_forward.forward_rows(self.located, self.root, self.sources,
                    key, native_rows, max(native_ids, default=0), policy=policy) if native_rows else {}
                text_result = collection_text.deliver_rows(self.located, self.root, self.sources,
                    key, text_rows, policy=policy) if text_rows else {}
                forwarded = {'native': {k: v for k, v in native_result.items() if k != 'target_rows'},
                             'text': text_result, 'blocked': text_result.get('blocked', [])}
            result = {'source': key, 'chat_id': str(self.sources[key]['chat_id']),
                      'messages': len(rows), 'resource_units': len(collection_forward.select_units(rows)),
                      'since': since, 'until': self.until, 'pages': data['pages'],
                      'source_exhausted': True, 'telegram_collection': forwarded}
            self.report['results'][f'{feature}:{key}'] = result
            save_json(self.report_path, self.report)
            if forwarded.get('blocked'):
                raise ValueError(f"{key} 有 {len(forwarded['blocked'])} 条收藏未核实，进度和已读均保持不变。")
            save_json(state_path, {'chat_id': str(self.sources[key]['chat_id']), 'until': self.until,
                                   'report': str(self.report_path), 'since': since})
            result['ack'] = self.ack(snap, {int(m.get('message_id', m.get('id', 0))) for m in rows})
            save_json(self.report_path, self.report)
            event('来源收藏完成', feature=feature, source=key, units=result['resource_units'])
            return
        if key in policy.get('direct_source_keys', []):
            # 原帖转发发生在说明文字合成与本地归档之前。
            forwarded = collection_forward.forward_rows(self.located, self.root, self.sources,
                key, data['items'], max((m['message_id'] for m in data['items']), default=0), policy=policy)
        if self.sources[key].get("include_comments"):
            adapter.require_capabilities(adapter.health_check(self.located), {"messages.replies"})
            parents = list(data["items"])
            for parent in parents:
                if int(parent.get("reply_count") or 0) <= 0:
                    continue
                reply = adapter.collect_pages(self.located, mode="replies", query={
                    "chat": str(self.sources[key]["chat_id"]), "message_id": int(parent["message_id"])
                }, total_limit=500000, timeout=180)
                if not reply["source_exhausted"]:
                    raise ValueError("评论未读完，进度不更新。")
                data["items"].extend(archive._reply_with_parent_context(parent, m) for m in reply["items"])
        legacy_stats = None
        if feature == 6:
            legacy = legacy_export_records(self.root, key, folder)
            before = archive._read_jsonl(root / "current/resource-library.jsonl")
            merged_legacy = merge_records(legacy, before)
            if {r["canonical_url"].casefold() for r in merged_legacy} != {r["canonical_url"].casefold() for r in before}:
                summary = {"input_messages": 0, "unique_resources": len(merged_legacy),
                           "newest_message_id": 0, "oldest_message_id": 0, "legacy_export_resources": len(legacy)}
                legacy_manifest = archive.write_archive(merged_legacy, summary, root, strategy="legacy_exports_preserved")
                verify_manifest(legacy_manifest)
                legacy_stats = {"resources": len(legacy), "delta": legacy_manifest["delta"],
                                "update_dir": legacy_manifest["update_dir"]}
        result = persist_messages(root, data["items"], folder,
                                  "history_backfill_merge" if self.args.backfill else "history_cursor_merge")
        if legacy_stats:
            result["legacy_exports"] = legacy_stats
        if feature == 6 and self.args.backfill:
            result["not_in_legacy_exports"] = legacy_gap_export(
                self.root, key, Path(result["update_dir"]) / "raindrop-not-in-legacy-exports.csv")
        result.update({"source": key, "chat_id": str(self.sources[key]["chat_id"]), "since": since,
                       "until": self.until, "pages": data["pages"], "source_exhausted": True})
        if forwarded is not None:
            result['telegram_collection'] = {k: v for k, v in forwarded.items() if k != 'target_rows'}
        if "history_audit" in data:
            result["history_audit"] = data["history_audit"]
        save_json(state_path, {"chat_id": str(self.sources[key]["chat_id"]), "until": self.until,
                              "report": str(self.report_path), "since": since})
        result["ack"] = self.ack(snap, {int(m.get("message_id", m.get("id", 0))) for m in data["items"]})
        self.report["results"][f"{feature}:{key}"] = result
        save_json(self.report_path, self.report)
        event("来源已入库", feature=feature, source=key, messages=result["messages"], delta=result["delta"])

    def redeem_history(self):
        adapter.require_capabilities(adapter.health_check(self.located), adapter.REDEEM_CAPABILITIES)
        if getattr(self, 'collection_policy', {}).get('mode') == 'native_forward':
            adapter.require_capabilities(adapter.health_check(self.located), collection_forward.native.CAPS)
            target = self.sources[self.collection_policy['destination_key']]
            collection_forward.native.validate_destination(self.located,
                {'chat_id': str(target['chat_id']), 'title': target['title']})
        redeem.load_private_sources(self.root / "config/telegram-sources.json")
        groups, snapshots, state_paths = [], {}, {}
        for key in redeem.SOURCE_KEYS:
            state_paths[key], since = self.bounds(7, key)
            snapshots[key] = self.snapshot(key)
            data = self.fetch(key, since)
            groups.append((key, data["items"]))
        plan = planner.build_plan(groups)
        decisions = read_json(self.root / 'config/pikpak-notification-exclusions.json', {}).get('items', [])
        excluded = {(x['source_key'],int(x['message_id'])):x for x in decisions}
        confirmed_excluded = {}
        for key, rows in groups:
            for row in rows:
                identity_key = (key,int(row.get('message_id',row.get('id',0))))
                decision = excluded.get(identity_key)
                if decision and decision['sha256'] == notification_fingerprint(row):
                    confirmed_excluded[identity_key] = decision['reason']
        plan['review'] = [x for x in plan['review'] if (x['source_key'],x.get('message_id')) not in confirmed_excluded]
        plan['summary']['review_messages'] = len(plan['review'])
        plan['summary']['excluded_nonresource_messages'] = len(confirmed_excluded)
        plan['excluded'] = [{'source_key':key,'message_id':mid,'reason':reason} for (key,mid),reason in confirmed_excluded.items()]
        ledger_path = self.root / "pikpak-redeem/state/jobs.json"
        ledger = read_json(ledger_path, {"jobs": {}})
        collection = self.sources[redeem.COLLECTION_KEY]
        target = str(collection["chat_id"])
        existing = self.fetch(redeem.COLLECTION_KEY)["items"]
        known = {resources.resource_identity(r): m for m in existing for r in resources.canonical_resources(m)}
        event("兑换计划", **plan["summary"])
        self.report['redeem_plan'] = {"summary": plan['summary'], "review": plan['review']}
        save_json(self.report_path, self.report)
        results, success = [], {}
        pending_messages = [m for entry in ledger["jobs"].values() for m in entry.get("resources", [])]
        for job in plan["jobs"]:
            identity = job_identity(job, target)
            prior = ledger["jobs"].get(identity, {})
            if not prior or prior.get('status') == 'no_resource_reply':
                reusable = reusable_historical_success(job, ledger, known)
                if reusable:
                    prior = {"keyword":job['keyword'], "source_messages":job['source_messages'],
                             "status":"success", "resources":[],
                             "resource_message_ids":[int(row['message_id']) for row in reusable], "saved":0,
                             "recovery_evidence":"newer_notification_succeeded_and_collection_reverified"}
                    ledger['jobs'][identity] = prior
                    save_json(ledger_path, ledger)
            if prior.get("status") in ("capture_started", "save_started", "write_outcome_unknown"):
                results.append({"keyword": job["keyword"], "status": "write_outcome_unknown", "saved": 0})
                success[job["keyword_key"]] = False
                continue
            if prior.get("status") == "success":
                ids = [int(mid) for mid in prior.get('resource_message_ids', [])]
                ids += [int(m['message_id']) for m in prior.get('resources', []) if m.get('message_id')]
                current_ids = {int(m['message_id']) for m in known.values() if m.get('message_id')}
                if not ids or not set(ids).issubset(current_ids):
                    prior['status'] = 'failed'
                    prior['error'] = '旧收藏目标消息已不存在，需重新兑换'
                    save_json(ledger_path, ledger)
            if prior.get("status") == "success":
                success[job["keyword_key"]] = True
                results.append({"keyword": job["keyword"], "status": "already_completed", "saved": 0})
                continue
            if self.args.confirm_redeem != adapter.REDEEM_CONFIRMATION:
                raise ValueError("第七功能真实兑换缺少执行授权参数。")
            record = {"keyword": job["keyword"], "source_messages": job["source_messages"],
                      "status": "capture_started", "resources": [], "resource_message_ids": [], "saved": 0}
            ledger["jobs"][identity] = record
            save_json(ledger_path, ledger)
            event("兑换关键词", keyword=job["keyword"])
            try:
                capture = adapter.send_and_capture(self.located,
                    destination_chat=str(self.sources[redeem.EXTRACTION_KEY]["chat_id"]),
                    text=job["send_text"], confirmation=adapter.REDEEM_CONFIRMATION,
                    first_reply_timeout=20, settle_seconds=4, timeout=120)
                found, conflict = redeem._capture_resources(capture.get("captured", []), job["keyword"])
                if conflict or not found:
                    record["status"] = conflict or "no_resource_reply"
                    success[job["keyword_key"]] = False
                else:
                    policy = getattr(self, 'collection_policy', {})
                    if policy.get('mode') == 'native_forward':
                        captured = capture.get('captured', [])
                        record['status'] = 'save_started'
                        save_json(ledger_path, ledger)
                        forwarded = collection_forward.forward_rows(self.located, self.root, self.sources,
                            redeem.EXTRACTION_KEY, captured,
                            max((m['message_id'] for m in captured), default=0), policy=policy)
                        saved_rows = forwarded['target_rows']
                        saved_keys = {resources.resource_identity(r) for m in saved_rows
                                      for r in resources.canonical_resources(m)}
                        if not {resources.resource_identity(r) for r in found}.issubset(saved_keys):
                            raise ValueError('原始回复转发后缺少兑换资源，禁止记成功')
                        record['resources'].extend(saved_rows)
                        record['saved'] += len(saved_keys) if forwarded['verified_messages'] else 0
                        record['forwarded_messages'] = forwarded['verified_messages']
                        record['delivery_mode'] = 'native_forward'
                        save_json(ledger_path, ledger)
                    else:
                        self._save_legacy_redeem(found, known, record, ledger_path, ledger, target)
                    record["status"] = "success"
                    success[job["keyword_key"]] = True
                if self.collection_policy.get('mode') != 'collection_first':
                    pending_messages.extend(record["resources"])
            except (adapter.AdapterError, ValueError) as exc:
                code = getattr(exc, "code", "write_outcome_unknown")
                record["status"] = "write_outcome_unknown" if code in ("WRITE_OUTCOME_UNKNOWN", "write_outcome_unknown", "TGCTL_TIMEOUT") else "failed"
                record["error"] = str(exc)
                success[job["keyword_key"]] = False
                save_json(ledger_path, ledger)
                if record["status"] == "write_outcome_unknown" or "FLOOD" in (code + str(exc)).upper():
                    results.append({"keyword": job["keyword"], "status": record["status"], "saved": record["saved"]})
                    break
            save_json(ledger_path, ledger)
            results.append({"keyword": job["keyword"], "status": record["status"], "saved": record["saved"]})
            event("兑换结果", **results[-1])
            self.report['redeem_progress'] = {"planned":len(plan['jobs']), "completed_jobs":len(results),
                "successful_jobs":sum(success.values()), "last_keyword":job['keyword'], "last_status":record['status']}
            save_json(self.report_path, self.report)
        self._finish_redeem(groups, snapshots, state_paths, plan, confirmed_excluded, pending_messages, success, results)

    def _save_legacy_redeem(self, found, known, record, ledger_path, ledger, target):
        for item in found:
            key = resources.resource_identity(item)
            if key in known:
                record.setdefault("resource_message_ids", []).append(int(known[key]["message_id"]))
                continue
            record["status"] = "save_started"
            record["saving_url"] = item["url"]
            save_json(ledger_path, ledger)
            password = item.get("password") or "未提供"
            text = f"{item['title']}\n{item['url']}\n密码：{password}"
            sent = adapter.send_text(self.located, destination_chat=target, text=text,
                                     confirmation=adapter.REDEEM_CONFIRMATION, timeout=120)
            record["send_result"] = {k: sent[k] for k in ("message_id", "message_ids") if k in sent}
            save_json(ledger_path, ledger)
            recent = adapter.collect_pages(self.located, mode="history", query={"chat": target},
                                           total_limit=30, page_size=30, timeout=120)["items"]
            matched = [m for m in recent if any(resources.resource_identity(r) == key
                       for r in resources.canonical_resources(m))]
            if not matched:
                raise ValueError("写入后未能回读确认，禁止自动重发。")
            known[key] = matched[0]
            record.setdefault("resource_message_ids", []).append(int(matched[0]["message_id"]))
            record["saved"] += 1
            # 每条保存后立即落账，断点恢复可确认已完成的资源。
            save_json(ledger_path, ledger)

    def _finish_redeem(self, groups, snapshots, state_paths, plan, confirmed_excluded, pending_messages, success, results):
        collection = self.sources[redeem.COLLECTION_KEY]
        # 仅保留被接受的资源消息和最小关键词/来源元数据；通知正文不落盘。
        collection_first = getattr(self, 'collection_policy', {}).get('mode') == 'collection_first'
        archive_result = None if collection_first else persist_messages(self.root / "pikpak-redeem", pending_messages,
                                         collection.get("title", "PikPak兑换结果"), "redeem_history_merge")
        statuses = redeem._message_success_map({k: {"items": v} for k, v in groups}, plan, success)
        for (key, mid) in confirmed_excluded:
            statuses[key][mid] = True
        acks = {}
        for key, messages in groups:
            eligible = {mid for mid, ok in statuses[key].items() if ok}
            acks[key] = self.ack(snapshots[key], eligible)
            if len(eligible) == len(messages):
                save_json(state_paths[key], {"chat_id": str(self.sources[key]["chat_id"]), "until": self.until})
        result = {"plan": plan["summary"], "jobs": results, "review": plan["review"], "excluded": plan['excluded'],
                  "resources_saved": sum(r["saved"] for r in results), "local_library": archive_result,
                  "ack": acks, "unresolved_jobs": len(plan["jobs"]) - sum(success.values()),
                  "unresolved_messages": sum(not ok for source in statuses.values() for ok in source.values())}
        self.report["results"]["7:redeem"] = result
        save_json(self.report_path, self.report)
        event("兑换批次完成", saved=result["resources_saved"], unresolved_jobs=result["unresolved_jobs"])

    def run(self):
        settings = read_json(Path(os.environ["APPDATA"]) / "TelegramMultiChatExporter/settings.json")
        cfg = {"sources": self.sources}
        if 6 in self.args.features:
            policy = getattr(self, 'collection_policy', {})
            selected = ([{**self.sources[k], 'source_key': k} for k in policy['direct_source_keys']
                         if k not in policy.get('text_repost_source_keys', [])
                         and collection_forward.enabled(self.sources[k])]
                        if policy.get('mode') in ('native_forward', 'collection_first')
                        else cycle._category_sources(settings, cfg, "pikpak消息"))
            for src in selected:
                key = src["source_key"]
                self.attempt(f"6:{key}", lambda s=src: self.resource_source(6, s["source_key"],
                    self.root / "pikpak-messages" / s["source_key"], s.get("raindrop_folder") or s["title"]))
        if 7 in self.args.features:
            self.attempt("7:redeem", self.redeem_history)
        if 8 in self.args.features:
            # 包含刚刚兑换写入的收藏消息；每个来源读取时仍用固定上界时间。
            self.until = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
            idx = read_json(self.root / "config/pikpak-archive-sources.json")
            for entry in idx["sources"]:
                if entry.get("enabled") is False:
                    continue
                key = entry["source_key"]
                if self.collection_policy.get('mode') == 'collection_first' and key not in self.collection_policy.get('text_repost_source_keys', []):
                    continue
                self.attempt(f"8:{key}", lambda e=entry: self.resource_source(8, e["source_key"],
                    self.root / "pikpak" / e["output_slug"], e["raindrop_folder"]))
        redeem_result = self.report["results"].get("7:redeem", {})
        self.report["ok"] = not self.report["errors"] and not any(
            redeem_result.get(key) for key in ("unresolved_jobs", "unresolved_messages", "review"))
        self.report["completed_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
        save_json(self.report_path, self.report)
        event("运行结束", ok=self.report["ok"], report=str(self.report_path))

    def attempt(self, key, callback):
        try:
            callback()
        except Exception as exc:
            self.report["errors"].append({"source": key, "error": str(exc)})
            save_json(self.report_path, self.report)
            event("来源失败", source=key, error=str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=archive._data_root())
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--full-rescan", action="store_true", help="遍历全部可访问历史，再本地筛选设计日起的消息；忽略历史进度")
    parser.add_argument("--all-history", action="store_true", help="全部历史资源补入，包括设计日期之前；不设消息时间下界")
    parser.add_argument("--features", nargs="+", type=int, choices=(6, 7, 8), default=[6, 7, 8])
    parser.add_argument("--confirm-redeem")
    parser.add_argument("--mark-read", action="store_true")
    args = parser.parse_args()
    if args.all_history:
        args.full_rescan = True
    if args.full_rescan:
        args.backfill = True
    runner = Runner(args)
    runner.run()
    return 0 if runner.report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
