#!/usr/bin/env python3
"""回读完整收藏群，核对文字发送的未知回执；无匹配时才允许后续重试。"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pikpak_collection_text as delivery
import tag_message_forward as native
import tg_exporter_adapter as adapter


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--source-key", required=True)
    parser.add_argument("--allow-retry-absent", action="store_true")
    args = parser.parse_args()
    root = args.data_root.resolve()
    sources = json.loads((root / "config/telegram-sources.json").read_text(encoding="utf-8-sig"))["sources"]
    policy = json.loads((root / "config/pikpak-collection-policy.json").read_text(encoding="utf-8-sig"))
    source = str(sources[args.source_key]["chat_id"])
    destination = str(sources[policy["destination_key"]]["chat_id"])
    located = adapter.locate_tgctl(None, root / "config/tools.json")
    ledger_path = root / "pikpak-collection/text-ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
    prefix = f"{destination}:{source}:"
    unresolved = [(key, item) for key, item in ledger["messages"].items()
                  if key.startswith(prefix) and item.get("status") in ("sending", "sent_unverified")]
    if not unresolved:
        print(json.dumps({"unresolved": 0}, ensure_ascii=False))
        return 0
    result = adapter.collect_pages(located, mode="history", query={"chat": destination},
                                   total_limit=500000, timeout=180)
    if not result.get("source_exhausted") or result.get("complete") is False:
        raise ValueError("收藏群未完整回读，不能核实未知结果。")
    target_rows = result["items"]
    target_ids = sorted(int(row["message_id"]) for row in target_rows)
    audit_hash = hashlib.sha256(json.dumps(target_ids).encode()).hexdigest()
    findings = []
    for key, record in unresolved:
        ids = [int(item) for item in key.rsplit(":", 1)[1].split(",")]
        source_rows = native.get_rows(located, source, ids)
        text = delivery._format_unit(source_rows, source)
        matches = [row for row in target_rows if row.get("text") == text
                   and delivery._same_resources(source_rows, row)]
        if len(matches) == 1:
            record.update(status="verified", target_message_id=int(matches[0]["message_id"]),
                          recovery="full_target_history_exact_text_and_resource_match")
            findings.append({"message_ids": ids, "status": "verified", "target_message_id": record["target_message_id"]})
        elif len(matches) == 0 and args.allow_retry_absent:
            record.update(status="absent_verified", recovery="full_target_history_no_exact_match",
                          recovery_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
                          target_history_sha256=audit_hash)
            findings.append({"message_ids": ids, "status": "absent_verified"})
        else:
            findings.append({"message_ids": ids, "status": "unresolved", "matches": len(matches)})
    adapter._write_json_atomic(ledger_path, ledger)
    print(json.dumps({"target_messages": len(target_rows), "findings": findings}, ensure_ascii=False))
    return 1 if any(item["status"] == "unresolved" for item in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
