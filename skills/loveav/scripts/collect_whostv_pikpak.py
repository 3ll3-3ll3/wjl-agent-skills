#!/usr/bin/env python3
"""把已经整理的 Whos.tv 批次中的 PikPak 链接逐条收藏到 Telegram。"""

import argparse
import asyncio
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import archive_pikpak_channel as archive
import pikpak_resources as resources
import tag_message_forward as tg
import tg_exporter_adapter as adapter


VAULT = Path(r"E:\Desktop\codex项目\whostv-current")
BATCH_SIZE = 20


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def fingerprint(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def plan_links(entries):
    items = {}
    for row in entries:
        source = urlsplit(row["url"])
        if (source.scheme not in ("http", "https") or source.hostname != "whos.tv"
                or not re.fullmatch(r"/helps/\d+/?", source.path)):
            raise ValueError("Whos.tv 整理结果含无效的原帖地址。")
        for resource in resources.canonical_resources({"text": row["answer"]}):
            key = resource["canonical_url"]
            item = items.setdefault(key, {"url": key, "source": "https://whos.tv" + source.path.rstrip("/"),
                                           "passwords": [], "occurrences": 0})
            item["occurrences"] += 1
            password = resource.get("password")
            if password and password not in item["passwords"]:
                item["passwords"].append(password)
    return items.values()


def message_text(item):
    lines = [item["url"]]
    if len(item["passwords"]) == 1:
        lines.append(f"密码：{item['passwords'][0]}")
    elif item["passwords"]:
        lines.append("密码候选：" + "、".join(item["passwords"]))
    lines.append(f"Whos.tv 原帖：{item['source']}")
    result = "\n".join(lines)
    if len(result.encode("utf-16-le")) // 2 > 4096:
        raise ValueError("一个链接的收藏文字超过 Telegram 单条长度限制。")
    return result


def organized_batch(vault):
    state = read_json(vault / ".loveav/whostv-state.json")
    name, date = state["updatedFrom"], state["lastProcessedDate"]
    if not re.fullmatch(r"whos_tv_solved_answers[\w-]*\.json", name) or not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
        raise ValueError("Whos.tv 状态中的批次文件名或日期无效。")
    source = vault / ".loveav/imports" / name
    markdown = vault / "已解决答案" / f"{date}.md"
    if not markdown.is_file() or not markdown.stat().st_size:
        raise ValueError("请先完成本批 Markdown 整理。")
    raw = source.read_bytes()
    batch = json.loads(raw.decode("utf-8-sig"))
    entries = batch if isinstance(batch, list) else batch["entries"]
    if not entries or (isinstance(batch, dict) and batch.get("count") != len(entries)):
        raise ValueError("Whos.tv 输入记录数与整理批次不符。")
    if urlsplit(entries[0]["url"]).path.rstrip("/") != state["cutoffPath"]:
        raise ValueError("来源 JSON 与已整理截止点不一致。")
    return source, markdown, hashlib.sha256(raw).hexdigest(), entries


async def deliver(items, target_chat, records, persist, send, get_rows, *, interval=0.6):
    """按发送回执分批回读，失败后从已记账的目标消息继续。"""
    pending = []

    async def verify():
        if not pending:
            return
        ids = [entry[1]["target_id"] for entry in pending]
        rows = await get_rows(ids)
        by_id = {row["message_id"]: row for row in rows}
        if len(rows) != len(ids) or set(ids) != set(by_id):
            raise ValueError("收藏群回读消息数量或 ID 不一致。")
        for text, record in pending:
            row = by_id[record["target_id"]]
            if str(row.get("source_chat_id", row.get("chat_id"))) != target_chat or row.get("text") != text:
                raise ValueError(f"收藏群消息 {record['target_id']} 回读内容不一致。")
        for _, record in pending:
            record["status"] = "verified"
        pending.clear()
        persist()

    for text, key in items:
        record = records.get(key)
        if record is None:
            record = records[key] = {"status": "sending"}
            persist()
            try:
                receipt = await send(text)
            except Exception as error:
                if getattr(error, "code", None) in {"FLOOD_WAIT", "EXPORT_IN_PROGRESS"}:
                    # 后台明确拒绝了本次写入，未来可以从这一条恢复。
                    del records[key]
                    persist()
                await verify()
                raise
            mid = receipt.get("message_id")
            if (str(receipt.get("destination_chat_id")) != target_chat or receipt.get("dry_run") is not False
                    or type(mid) is not int or mid <= 0):
                raise ValueError("Telegram 收藏发送回执无效。")
            record.update(status="sent", target_id=mid)
            persist()
            await asyncio.sleep(interval)
        elif record["status"] not in ("sent", "verified"):
            await verify()
            raise ValueError("存在未知发送结果，核对收藏群后再恢复，避免重复发送。")
        pending.append((text, record))
        if len(pending) == BATCH_SIZE:
            await verify()
    await verify()


async def run(args):
    source, markdown, digest, entries = organized_batch(args.vault)
    planned = list(plan_links(entries))
    items = [(message_text(item), fingerprint(item["url"])) for item in planned]
    summary = {"source": str(source), "markdown": str(markdown), "unique_links": len(items),
               "occurrences": sum(item["occurrences"] for item in planned)}
    if not args.send or not items:
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return

    config = args.data_root / "config"
    policy = read_json(config / "pikpak-collection-policy.json")
    if policy.get("mode") != "collection_first" or not policy.get("auto_forward"):
        raise ValueError("PikPak 收藏群策略未启用。")
    target = read_json(config / "telegram-sources.json")["sources"][policy["destination_key"]]
    chat = str(target["chat_id"])
    located = adapter.locate_tgctl(None, config / "tools.json")
    health = adapter.health_check(located)
    adapter.require_capabilities(health, {"send", "messages.get", "dialogs.list"})
    if not health.get("authorized") or not health.get("compatible") or health.get("export_active"):
        raise ValueError("Telegram 尚未就绪，或正在执行导出。")
    tg.validate_destination(located, {"chat_id": chat, "title": target["title"]})

    try:
        from telegram_exporter.telegram_proxy import DaemonTelegramProxy
    except ImportError:
        DaemonTelegramProxy = None
    proxy = DaemonTelegramProxy(client_kind="tgctl") if DaemonTelegramProxy else None

    async def send(text):
        if proxy is not None:
            if "send.capture" in health.get("capabilities", []):
                # 复用后台已解析的群身份，单条发送不必重复枚举整个会话列表。
                reply = await proxy.ipc.request("send.capture", {
                    "destination_chat": chat, "text": text, "dry_run": False,
                    "first_reply_timeout_seconds": 0.1, "settle_seconds": 0.1,
                    "max_messages": 1, "url_domain": resources.TARGET_DOMAIN,
                }, side_effect_after_send=True, retry_read_once=False)
                return {**reply, "message_id": reply.get("sent_message_id")}
            return await proxy.ipc.request("send", {"destination_chat": chat, "text": text, "dry_run": False},
                                           side_effect_after_send=True, retry_read_once=False)
        return adapter.send_text(located, destination_chat=chat, text=text,
                                 confirmation=adapter.REDEEM_CONFIRMATION, timeout=120)

    async def get_rows(ids):
        if proxy is not None:
            result = await proxy.ipc.request("messages.get", {"chat": chat, "ids": ids, "schema": "v3"})
            return result["items"] if isinstance(result, dict) else result
        return tg.get_rows(located, chat, ids)

    ledger = args.data_root / "pikpak-collection/whostv" / f"{digest}.json"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    lock = ledger.with_suffix(".lock")
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        progress = read_json(ledger) if ledger.exists() else {"target_chat": chat, "records": {}}
        if progress["target_chat"] != chat:
            raise ValueError("本批收藏群与现有回执不一致。")
        records = progress["records"]
        before = {key for key, record in records.items() if "target_id" in record}
        last_count = 0

        def persist():
            nonlocal last_count
            adapter._write_json_atomic(ledger, progress)
            count = sum(r["status"] == "verified" for r in records.values())
            if count >= last_count + BATCH_SIZE or count == len(items) and count != last_count:
                print(json.dumps({"verified": count, "total": len(items)}), flush=True)
                last_count = count

        print(json.dumps({**summary, "target": target["title"], "already_recorded": len(before)}, ensure_ascii=False), flush=True)
        try:
            await deliver(items, chat, records, persist, send, get_rows)
        finally:
            report = {**summary, "target": target["title"], "verified": sum(r["status"] == "verified" for r in records.values()),
                      "new_receipts": sum(key not in before and "target_id" in record for key, record in records.items()),
                      "ledger": str(ledger)}
            stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d_%H%M%S")
            report_path = args.data_root / "reports/whostv" / f"{stamp}-pikpak.json"
            adapter._write_json_atomic(report_path, report)
            print(json.dumps({**report, "report": str(report_path)}, ensure_ascii=False), flush=True)
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, default=VAULT)
    parser.add_argument("--data-root", type=Path, default=archive._data_root())
    parser.add_argument("--send", action="store_true", help="向已绑定的收藏群发送并回读")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
