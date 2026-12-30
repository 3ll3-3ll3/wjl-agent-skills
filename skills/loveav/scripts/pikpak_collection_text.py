"""受保护 PikPak 资源帖的文字重发、回读和防重账本。"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

import pikpak_collection_forward as original_forward
import pikpak_resources as resources
import tag_message_forward as native
import tg_exporter_adapter as adapter


SCHEMA = "loveav.pikpak-text-delivery.v1"
MAX_TEXT_LENGTH = 4096


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _message_url(chat_id: str, message_id: int) -> str:
    chat = str(chat_id)
    if not chat.startswith("-100") or not chat[4:].isdigit():
        raise ValueError("无法构造稳定原帖链接。")
    return f"https://t.me/c/{chat[4:]}/{message_id}"


def _unit_key(target_chat: str, source_chat: str, message_ids: list[int]) -> str:
    return f"{target_chat}:{source_chat}:{','.join(map(str, sorted(message_ids)))}"


def _unit_resources(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        for resource in resources.canonical_resources(row):
            identity = resources.resource_identity(resource)
            if identity not in seen:
                seen.add(identity)
                found.append(resource)
    return found


def _format_unit(rows: list[dict[str, Any]], chat_id: str) -> str:
    found = _unit_resources(rows)
    if not found:
        raise ValueError("消息没有合法 PikPak 链接。")
    links = "\n".join(str(item["copy_text"]) for item in found)
    bodies = []
    for row in rows:
        for field in ("text", "caption"):
            value = row.get(field)
            if isinstance(value, str) and value.strip():
                bodies.append(value.strip())
    body = "\n\n".join(bodies)
    source = "\n".join(_message_url(chat_id, int(row["message_id"])) for row in rows)
    media_count = sum(
        (row.get("media") or {}).get("media_type") not in (None, "webpage")
        for row in rows
    )
    sections = [links]
    if body and body != links:
        sections.append("原消息：\n" + body)
    if media_count:
        sections.append(f"原帖另含 {media_count} 项媒体；此处仅保存文字，媒体请查看原帖。")
    sections.append("原帖：\n" + source)
    text = "\n\n".join(sections)
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError("资源帖文字超过 Telegram 单条消息上限，未截断。")
    return text


def _target_row(located: adapter.LocatedTgctl, chat: str, message_id: int) -> dict[str, Any]:
    return native.get_rows(located, chat, [message_id])[0]


def _same_resources(source_rows: list[dict[str, Any]], target: dict[str, Any]) -> bool:
    source = {resources.resource_identity(x) for x in _unit_resources(source_rows)}
    saved = {resources.resource_identity(x) for x in resources.canonical_resources(target)}
    return bool(source) and source.issubset(saved)


def _verify_record(
    located: adapter.LocatedTgctl,
    destination: str,
    source_rows: list[dict[str, Any]],
    text: str,
    record: dict[str, Any],
    target_row: dict[str, Any] | None = None,
) -> bool:
    message_id = record.get("target_message_id")
    if not isinstance(message_id, int) or message_id <= 0:
        return False
    target = target_row if target_row is not None else _target_row(located, destination, message_id)
    if int(target.get("message_id", 0)) != message_id:
        return False
    return target.get("text") == text and _same_resources(source_rows, target)


def deliver_rows(
    located: adapter.LocatedTgctl,
    root: Path,
    sources: dict[str, dict[str, Any]],
    source_key: str,
    rows: list[dict[str, Any]],
    *,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """每个资源帖/相册发送一条文字消息；发送结果未知时绝不重放。"""
    if policy.get("mode") != "collection_first" or policy.get("auto_forward") is not True:
        raise ValueError("尚未启用收藏群优先的文字发送策略。")
    if source_key not in policy.get("direct_source_keys", []):
        raise ValueError("来源不在私人白名单。")
    if source_key in policy.get("excluded_source_keys", []) or not original_forward.enabled(sources[source_key]):
        raise ValueError("来源已停用。")
    target_key = policy["destination_key"]
    source_chat = str(sources[source_key]["chat_id"])
    destination = str(sources[target_key]["chat_id"])
    if source_chat == destination:
        raise ValueError("不能把收藏目标当来源。")
    if any(str(row.get("source_chat_id", row.get("chat_id"))) != source_chat for row in rows):
        raise ValueError("原帖稳定来源不符。")
    health = adapter.health_check(located)
    adapter.require_capabilities(health, {"send", "messages.get", "dialogs.list"})
    if not health.get("authorized") or not health.get("compatible"):
        raise ValueError("Telegram 尚未就绪。")
    native.validate_destination(located, {"chat_id": destination, "title": sources[target_key]["title"]})
    ledger_path = Path(root) / "pikpak-collection/text-ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {
        "schema": SCHEMA, "messages": {}
    }
    if ledger.get("schema") != SCHEMA or not isinstance(ledger.get("messages"), dict):
        raise ValueError("文字收藏账本格式错误。")
    original_path = Path(root) / "pikpak-collection/forward-ledger.json"
    original = json.loads(original_path.read_text(encoding="utf-8")) if original_path.exists() else {
        "messages": {}
    }
    report: dict[str, Any] = {"source": source_key, "selected_units": 0, "sent": 0,
                               "verified_existing": 0, "blocked": []}
    by_id = {int(row["message_id"]): row for row in rows}
    units = original_forward.select_units(rows)
    existing_count = sum(_unit_key(destination, source_chat, [int(mid) for mid in unit['message_ids']])
                         in ledger['messages'] for unit in units)
    target_cache: dict[int, dict[str, Any]] = {}
    if existing_count >= 5:
        history = adapter.collect_pages(located, mode="history", query={"chat": destination},
                                        total_limit=500000, timeout=180)
        if history.get("complete") is False or not history.get("source_exhausted"):
            raise ValueError("收藏群回读不完整，无法核实旧消息。")
        target_cache = {int(row['message_id']): row for row in history['items']}
    for unit in units:
        ids = [int(value) for value in unit["message_ids"]]
        members = [by_id[mid] for mid in ids]
        report["selected_units"] += 1
        key = _unit_key(destination, source_chat, ids)
        try:
            text = _format_unit(members, source_chat)
            fingerprint = _digest({"rows": [native.fingerprint(row) for row in members], "text": text})
            existing = ledger["messages"].get(key)
            if existing:
                if existing.get("fingerprint") != fingerprint:
                    raise ValueError("原帖内容变化，旧回执不能复用。")
                if existing.get("status") == "verified":
                    cached = target_cache.get(int(existing.get('target_message_id') or 0))
                    if not _verify_record(located, destination, members, text, existing, cached):
                        raise ValueError("已保存消息回读不符。")
                    report["verified_existing"] += 1
                    continue
                if existing.get("status") == "sent_unverified" and _verify_record(
                    located, destination, members, text, existing,
                    target_cache.get(int(existing.get('target_message_id') or 0))
                ):
                    existing["status"] = "verified"
                    adapter._write_json_atomic(ledger_path, ledger)
                    report["verified_existing"] += 1
                    continue
                if existing.get("status") != "absent_verified":
                    raise ValueError("存在未知写入状态，禁止自动重发。")

            # 原生回执可用且正文/资源一致时接受网页预览卡片的差异，不另发一条。
            if len(ids) == 1 and (members[0].get("media") or {}).get("media_type") == "webpage":
                prior = original.get("messages", {}).get(native.ledger_key(destination, source_chat, ids[0]))
                if prior and prior.get("target_message_id"):
                    target = _target_row(located, destination, int(prior["target_message_id"]))
                    if (target.get("text") == members[0].get("text")
                            and target.get("caption") == members[0].get("caption")
                            and _same_resources(members, target)):
                        ledger["messages"][key] = {"status": "verified", "fingerprint": fingerprint,
                            "target_message_id": int(prior["target_message_id"]),
                            "delivery_mode": "existing_native_text_verified",
                            "webpage_preview_not_preserved": True}
                        adapter._write_json_atomic(ledger_path, ledger)
                        report["verified_existing"] += 1
                        continue

            ledger["messages"][key] = {"status": "sending", "fingerprint": fingerprint,
                                       "delivery_mode": "text_repost"}
            adapter._write_json_atomic(ledger_path, ledger)
            sent = adapter.send_text(located, destination_chat=destination, text=text,
                                     confirmation=adapter.REDEEM_CONFIRMATION, timeout=120)
            target_id = sent.get("message_id")
            if sent.get("dry_run") is not False or not isinstance(target_id, int) or target_id <= 0:
                raise ValueError("Telegram 发送回执缺少目标消息 ID。")
            current = ledger["messages"][key]
            current.update(status="sent_unverified", target_message_id=target_id)
            adapter._write_json_atomic(ledger_path, ledger)
            if not _verify_record(located, destination, members, text, current):
                raise ValueError("目标消息文字或 PikPak 资源与原帖不符。")
            current["status"] = "verified"
            adapter._write_json_atomic(ledger_path, ledger)
            report["sent"] += 1
            time.sleep(1.5)
        except (adapter.AdapterError, OSError, ValueError) as exc:
            current = ledger["messages"].get(key)
            if current and current.get("status") in ("sending", "sent_unverified"):
                current["error"] = str(exc)
                adapter._write_json_atomic(ledger_path, ledger)
            report["blocked"].append({"message_ids": ids, "reason": str(exc)})
            # 发送异常可能是限流或结果未知；停止后续发送，先核对目标群。
            break
    return report
