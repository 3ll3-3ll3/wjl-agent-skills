#!/usr/bin/env python3
"""移除旧兑换账本中的 Telegram 消息正文，只保留最小防重与目标消息 ID。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import tg_exporter_adapter as adapter


def compact(data: dict) -> tuple[dict, dict]:
    if not isinstance(data.get("jobs"), dict):
        raise ValueError("兑换账本缺少 jobs 对象。")
    summary = {"jobs": len(data["jobs"]), "removed_message_copies": 0}
    for record in data["jobs"].values():
        resources = record.get("resources", [])
        if not isinstance(resources, list):
            raise ValueError("兑换资源列表格式错误。")
        ids = [int(mid) for mid in record.get("resource_message_ids", [])]
        ids.extend(int(row["message_id"]) for row in resources if row.get("message_id"))
        receipt = record.get("send_result") or {}
        if receipt.get("message_id"):
            ids.append(int(receipt["message_id"]))
        if record.get("status") == "success" and not ids:
            raise ValueError("成功记录缺少目标消息 ID，不能清理其回执。")
        record["resource_message_ids"] = list(dict.fromkeys(ids))
        summary["removed_message_copies"] += len(resources)
        for key in ("resources", "saving_url", "send_result", "forwarded_messages"):
            record.pop(key, None)
    return data, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    root = args.data_root.resolve()
    path = root / "pikpak-redeem/state/jobs.json"
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    before = path.stat().st_size
    result, summary = compact(value)
    adapter._write_json_atomic(path, result)
    summary.update(before_bytes=before, after_bytes=path.stat().st_size, file=str(path))
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
