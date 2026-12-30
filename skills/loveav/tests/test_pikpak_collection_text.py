import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pikpak_collection_text as delivery
import run_pikpak_history_cycle as history


def source_row(mid=1):
    return {"message_id": mid, "source_chat_id": "-1001", "text":
            "资源名称\nhttps://mypikpak.com/s/example 密码：abc", "media":
            {"media_type": "photo"}}


def policy():
    return {"mode": "collection_first", "auto_forward": True,
            "destination_key": "target", "direct_source_keys": ["source"]}


def sources():
    return {"source": {"chat_id": "-1001", "title": "来源"},
            "target": {"chat_id": "-1002", "title": "收藏"}}


def test_protected_resource_text_has_link_password_source_and_media_limit():
    result = delivery._format_unit([source_row()], "-1001")
    assert "https://mypikpak.com/s/example" in result
    assert "密码：abc" in result
    assert "https://t.me/c/1/1" in result
    assert "媒体请查看原帖" in result


def test_send_receipt_rechecked_without_duplicate(tmp_path, monkeypatch):
    row = source_row()
    sent = []
    monkeypatch.setattr(delivery.adapter, "health_check", lambda *_: {
        "authorized": True, "compatible": True,
        "capabilities": ["send", "messages.get", "dialogs.list"]})
    monkeypatch.setattr(delivery.native, "validate_destination", lambda *_: None)
    def send(*_, **kwargs):
        sent.append(kwargs["text"])
        return {"message_id": 9, "dry_run": False}
    monkeypatch.setattr(delivery.adapter, "send_text", send)
    monkeypatch.setattr(delivery.native, "get_rows", lambda *_: [{
        "message_id": 9, "source_chat_id": "-1002", "text": sent[0]}])
    first = delivery.deliver_rows(None, tmp_path, sources(), "source", [row], policy=policy())
    second = delivery.deliver_rows(None, tmp_path, sources(), "source", [row], policy=policy())
    assert (first["sent"], second["verified_existing"], len(sent)) == (1, 1, 1)
    ledger = json.loads((tmp_path / "pikpak-collection/text-ledger.json").read_text())
    assert all("资源名称" not in json.dumps(item, ensure_ascii=False)
               for item in ledger["messages"].values())


def test_unknown_send_result_is_not_replayed(tmp_path, monkeypatch):
    monkeypatch.setattr(delivery.adapter, "health_check", lambda *_: {
        "authorized": True, "compatible": True,
        "capabilities": ["send", "messages.get", "dialogs.list"]})
    monkeypatch.setattr(delivery.native, "validate_destination", lambda *_: None)
    attempts = []
    def send(*_, **__):
        attempts.append(True)
        raise ValueError("发送结果未知")
    monkeypatch.setattr(delivery.adapter, "send_text", send)
    first = delivery.deliver_rows(None, tmp_path, sources(), "source", [source_row()], policy=policy())
    second = delivery.deliver_rows(None, tmp_path, sources(), "source", [source_row()], policy=policy())
    assert len(first["blocked"]) == len(second["blocked"]) == 1
    assert len(attempts) == 1


def test_cloud_first_cycle_does_not_recreate_local_resource_library(tmp_path, monkeypatch):
    runner = object.__new__(history.Runner)
    runner.sources = sources()
    runner.root, runner.located = tmp_path, None
    runner.collection_policy = {**policy(), "text_repost_source_keys": ["source"]}
    runner.args = type("Args", (), {"backfill": False})()
    runner.until = "2026-11-27T12:00:00+08:00"
    runner.report_path = tmp_path / "report.json"
    runner.report = {"results": {}, "errors": []}
    runner.bounds = lambda *_: (tmp_path / "state.json", None)
    runner.snapshot = lambda *_: None
    runner.fetch = lambda *_: {"items": [source_row()], "pages": 1}
    runner.ack = lambda *_: {"confirmed": False}
    monkeypatch.setattr(history.collection_text, "deliver_rows", lambda *a, **k: {
        "selected_units": 1, "sent": 1, "verified_existing": 0, "blocked": []})
    monkeypatch.setattr(history, "persist_messages", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("云端模式不能写本地资源库")))
    runner.resource_source(8, "source", tmp_path / "old-library", "old-folder")
    assert (tmp_path / "state.json").exists()
    assert not (tmp_path / "old-library").exists()
