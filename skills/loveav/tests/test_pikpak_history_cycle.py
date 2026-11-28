import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_pikpak_history_cycle as history


def message(mid, url, text="资源"):
    return {"message_id": mid, "source_chat_id": -1001234,
            "date": "2026-10-08T00:00:00+00:00", "text": f"{text}\n{url}"}


def test_merge_retains_old_resources_and_idempotent(tmp_path):
    url = "https://mypikpak.com/s/abcd"
    first = history.persist_messages(tmp_path, [message(1, url)], "收藏夹A", "history_backfill_merge")
    assert first["delta"]["added"] == 1
    again = history.persist_messages(tmp_path, [message(1, url)], "收藏夹A", "history_backfill_merge")
    assert again["delta"]["added"] == 0
    assert again["delta"]["updated"] == 0
    third = history.persist_messages(tmp_path, [message(2, "https://mypikpak.com/s/efgh")], "收藏夹A", "history_cursor_merge")
    assert third["current_resources"] == 2
    assert third["delta"]["removed"] == 0
    assert Path(third["snapshot"]).is_dir()


def test_multiple_posts_same_resource_keep_both_sources(tmp_path):
    url = "https://mypikpak.com/s/abcd"
    history.persist_messages(tmp_path, [message(1, url)], "A", "history_backfill_merge")
    history.persist_messages(tmp_path, [message(2, url, "更新说明")], "A", "history_cursor_merge")
    rows = history.archive._read_jsonl(tmp_path / "current/resource-library.jsonl")
    assert len(rows) == 1
    assert rows[0]["source_message_ids"] == [1, 2]


def test_redeem_ledger_duplicate_message_does_not_duplicate_source(tmp_path):
    row = message(1, "https://mypikpak.com/s/abcd")
    history.persist_messages(tmp_path, [row, row], "收藏夹", "redeem_history_merge")
    records = history.archive._read_jsonl(tmp_path / "current/resource-library.jsonl")
    assert records[0]["source_message_ids"] == [1]


def test_job_identity_ignores_reference_order_but_tracks_new_messages():
    refs = [{"source_key": "a", "chat_id": -1001, "message_id": 1},
            {"source_key": "b", "chat_id": -1002, "message_id": 2}]
    job = {"keyword_key": "test", "source_messages": refs}
    key = history.job_identity(job, -1003)
    assert key == history.job_identity({**job, "source_messages": list(reversed(refs))}, -1003)
    assert key != history.job_identity(job, -1004)
    assert key != history.job_identity({**job, "source_messages": refs[:1]}, -1003)


def test_failed_page_does_not_write_progress(tmp_path, monkeypatch):
    runner = object.__new__(history.Runner)
    runner.sources = {"a": {"chat_id": -1001234}}
    runner.located = None
    runner.until = "2026-10-08T00:00:00+08:00"
    monkeypatch.setattr(history.adapter, "collect_pages", lambda *a, **k: {
        "source_exhausted": False, "items": [message(1, "https://mypikpak.com/s/abcd")]})
    import pytest
    with pytest.raises(ValueError, match="未完整"):
        runner.fetch("a")


def test_preserve_accepted_csv_without_fabricating_telegram_identity(tmp_path):
    import csv
    directory = tmp_path / "pikpak-messages/svip/outputs/2026-09-01"
    directory.mkdir(parents=True)
    with (directory / "old_raindrop-import.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["url", "title", "note", "created"])
        writer.writeheader()
        writer.writerow({"url": "https://mypikpak.com/s/abcd", "title": "已接受的旧资源",
                         "note": "密码：abc", "created": "2026-08-01T00:00:00Z"})
    rows = history.legacy_export_records(tmp_path, "svip", "Svip")
    assert len(rows) == 1
    assert rows[0]["password"] == "abc"
    assert rows[0]["message_id"] == 0
    assert rows[0]["message_url"] == ""
    assert rows[0]["legacy_export_sources"][0]["row"] == 1
    assert "层楼VIP" not in history.archive._raindrop_row(rows[0])["tags"]


def test_migrated_source_requires_telegram_evidence(monkeypatch):
    from types import SimpleNamespace
    import pytest
    runner = object.__new__(history.Runner)
    runner.sources = {"a": {"chat_id": -1001234}}
    runner.located = SimpleNamespace(path=Path("tgctl"))
    runner.until = "2026-10-08T00:00:00+08:00"
    old = {**message(1, "https://mypikpak.com/s/abcd"), "source_chat_id": -5678}
    monkeypatch.setattr(history.adapter, "collect_pages", lambda *a, **k: {
        "source_exhausted": True, "items": [old]})
    monkeypatch.setattr(history.adapter, "run_tgctl_json", lambda *a, **k: {
        "data": {"chat_id": -1001234, "migrated_from_chat_id": -5678}})
    assert runner.fetch("a")["items"] == [old]
    monkeypatch.setattr(history.adapter, "run_tgctl_json", lambda *a, **k: {
        "data": {"chat_id": -1001234, "migrated_from_chat_id": -9999}})
    with pytest.raises(ValueError, match="来源不匹配"):
        runner.fetch("a")


def test_unresolved_notification_cannot_report_batch_success(tmp_path, monkeypatch):
    from types import SimpleNamespace
    runner = object.__new__(history.Runner)
    runner.args = SimpleNamespace(features=[])
    runner.sources = {}
    runner.report_path = tmp_path / "report.json"
    runner.report = {"errors": [], "results": {"7:redeem": {
        "unresolved_jobs": 0, "unresolved_messages": 1, "review": []}}}
    monkeypatch.setattr(history, "read_json", lambda *args: {})
    runner.run()
    assert runner.report["ok"] is False


def test_full_history_range_does_not_filter_read_messages():
    rows = [{**message(1, "https://mypikpak.com/s/old"), "date": "2026-08-01T00:00:00Z"},
            {**message(2, "https://mypikpak.com/s/read"), "date": "2026-09-09T00:00:00+08:00", "unread": False},
            {**message(3, "https://mypikpak.com/s/new"), "date": "2026-10-08T12:00:00+08:00"}]
    selected, stamps = history.select_history_range(rows, "2026-09-09T00:00:00+08:00", "2026-10-08T10:00:00+08:00")
    assert [r["message_id"] for r in selected] == [2]
    assert len(stamps) == 3


def test_full_rescan_omits_since_and_records_coverage(tmp_path, monkeypatch):
    from types import SimpleNamespace
    runner = object.__new__(history.Runner)
    runner.args = SimpleNamespace(full_rescan=True)
    runner.sources = {"a": {"chat_id": -1001234}}
    runner.located = None
    runner.until = "2026-10-09T00:00:00+08:00"
    runner.report = {}
    runner.report_path = tmp_path / "report.json"
    calls = []
    old = {**message(1, "https://mypikpak.com/s/old"), "date": "2026-08-01T00:00:00Z"}
    def collect(*args, **kwargs):
        calls.append(kwargs)
        return {"source_exhausted": True, "complete": True, "pages": 1,
                "items": [old, message(2, "https://mypikpak.com/s/current")] if len(calls) == 1 else []}
    monkeypatch.setattr(history.adapter, "collect_pages", collect)
    result = runner.fetch("a", "2026-09-09T00:00:00+08:00")
    assert "since" not in calls[0]["query"]
    assert [m["message_id"] for m in result["items"]] == [2]
    assert result["history_audit"]["history_messages"] == 2
    assert result["history_audit"]["older_history_probe_count"] == 0


def test_all_history_ignores_design_date_and_checkpoint(tmp_path):
    from types import SimpleNamespace
    runner = object.__new__(history.Runner)
    runner.args = SimpleNamespace(all_history=True, backfill=True)
    runner.progress = tmp_path
    runner.sources = {"a": {"chat_id": -1001234}}
    runner.policy = {"since": {"6": "2026-08-31T00:00:00+08:00"}}
    history.save_json(tmp_path / "6-a.json", {"chat_id": "-1001234", "until": "2026-10-08T00:00:00+08:00"})
    assert runner.bounds(6, "a")[1] is None
    old = {**message(1, "https://mypikpak.com/s/old"), "date": "2026-02-01T00:00:00Z"}
    selected, _ = history.select_history_range([old], None, "2026-10-08T00:00:00+08:00")
    assert selected == [old]


def test_reuse_only_older_added_references_and_verified_collection():
    resource = message(3,'https://mypikpak.com/s/verified')
    ref = {'source_key':'a','chat_id':-1001,'message_id':20,'date':'2026-10-01T00:00:00Z'}
    older = {**ref,'message_id':1,'date':'2025-10-01T00:00:00Z'}
    job = {'keyword_key':'alpha','source_messages':[ref,older]}
    ledger = {'jobs':{'x':{'keyword':'Alpha','status':'success','source_messages':[ref],'resources':[resource]}}}
    known = {history.resources.resource_identity(x):resource for x in history.resources.canonical_resources(resource)}
    assert history.reusable_historical_success(job,ledger,known) == [resource]
    assert history.reusable_historical_success(job,ledger,{}) is None
    later = {**older,'date':'2026-10-08T00:00:00Z'}
    assert history.reusable_historical_success({**job,'source_messages':[ref,later]},ledger,known) is None


def test_nonresource_decision_invalidates_when_message_changes():
    row={'text':'安装说明','entities':[{'url':'https://example.org'}]}
    assert history.notification_fingerprint(row) != history.notification_fingerprint({**row,'text':'回复关键词：#Alpha'})
    assert history.notification_fingerprint(row) != history.notification_fingerprint({**row,'entities':[{'url':'https://mypikpak.com/s/resource'}]})
