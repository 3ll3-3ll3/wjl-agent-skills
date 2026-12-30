from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
SCRIPT = SCRIPTS / "run_confirmed_unread_cycle.py"
SPEC = importlib.util.spec_from_file_location("run_confirmed_unread_cycle", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_category_sources_follow_settings_and_require_private_identity() -> None:
    settings = {"group_export_categories": {"-1001": "av", "-1002": "pikpak消息"}}
    config = {
        "sources": {
            "first": {"chat_id": "-1001", "title": "AV一号"},
            "second": {"chat_id": "-1002", "title": "资源群"},
        }
    }
    assert [row["source_key"] for row in MODULE._category_sources(settings, config, "av")] == ["first"]
    with unittest.TestCase().assertRaises(MODULE.CycleError):
        MODULE._category_sources(
            {"group_export_categories": {"-1999": "av"}}, config, "av"
        )


def test_missav_extraction_deduplicates_normalized_codes_and_ignores_noise() -> None:
    messages = [
        {"text": "ABP-123 与 abp 123 https://missav.ai/cn/fc2-ppv-123456"},
        {"text": "普通分辨率 1920x1080，链接 https://example.com/ABC-999"},
    ]
    assert MODULE.extract_missav_codes(messages) == ["FC2-PPV-123456", "ABP-123"]


def test_missav_potential_codes_are_separate_and_accept_known_underscores() -> None:
    messages = [
        {
            "text": (
                "MIDA-805 CARIBBEAN-092725 110223-001 PONDO-030326_001 OCTOBER-2026 "
                "https://missav.ai/dm14/caribbean-092725-english-subtitle"
            )
        }
    ]
    accepted = MODULE.extract_missav_codes(messages)
    assert accepted == ["MIDA-805"]
    assert MODULE.extract_missav_potential_codes(messages, accepted) == [
        "CARIBBEAN-092725",
        "110223-001",
        "PONDO-030326_001",
    ]


def test_browser_script_seed_codes_are_loaded_and_normalized() -> None:
    with tempfile.TemporaryDirectory() as directory:
        script = Path(directory) / "previous.js"
        script.write_text(
            "const CODE_TEXT = `\nABP-123\nfc2 ppv 123456\nABP-123\n`.trim();\n",
            encoding="utf-8",
        )
        assert MODULE._codes_from_browser_script(script) == ["ABP-123", "FC2-PPV-123456"]


def test_incremental_merge_keeps_old_and_new_source_messages() -> None:
    old = {
        "canonical_url": "https://mypikpak.com/s/a",
        "source_messages": [
            {
                "message_id": 1,
                "created": "2026-09-01T00:00:00+08:00",
                "message_url": "https://t.me/c/1/1",
                "full_message": "旧消息",
                "password": "",
                "tags": [],
            }
        ],
    }
    new = {
        "canonical_url": "https://mypikpak.com/s/a",
        "source_messages": [
            {
                "message_id": 2,
                "created": "2026-09-10T00:00:00+08:00",
                "message_url": "https://t.me/c/1/2",
                "full_message": "新消息",
                "password": "abcd",
                "tags": ["合集"],
            }
        ],
    }
    merged = MODULE._merge_channel_record(old, new)
    assert merged["source_message_ids"] == [1, 2]
    assert merged["password"] == "abcd"
    assert merged["password_tag"] == "#有密码"
    assert merged["note"] == "新消息"


def test_haijiao_is_silent_in_batch_parser_unless_explicitly_enabled() -> None:
    parser = MODULE.parser()
    default = parser.parse_args(["--confirm-mark-read", MODULE.MARK_READ_CONFIRMATION])
    explicit = parser.parse_args(
        ["--confirm-mark-read", MODULE.MARK_READ_CONFIRMATION, "--include-haijiao"]
    )
    assert default.include_haijiao is False
    assert explicit.include_haijiao is True


def test_missav_targeted_batch_options_are_available() -> None:
    parser = MODULE.parser()
    value = parser.parse_args(
        [
            "--confirm-mark-read",
            MODULE.MARK_READ_CONFIRMATION,
            "--only-missav",
            "--missav-source-key",
            "missav_unread_whostv_chat",
            "--merge-missav-script",
            "previous.js",
        ]
    )
    assert value.only_missav is True
    assert value.missav_source_key == ["missav_unread_whostv_chat"]
    assert value.merge_missav_script == [Path("previous.js")]


class TestConfirmedUnreadCycle(unittest.TestCase):
    def test_contract_cases(self) -> None:
        cases = [value for name, value in globals().items() if name.startswith("test_") and callable(value)]
        for case in cases:
            with self.subTest(case=case.__name__):
                case()


class TestPublishedHistory:
    def test_published_history_boundary_and_resume(self, tmp_path, monkeypatch):
        source = {"chat_id": "-10", "start_date": "2026-01-01T08:00:00+08:00", "start_message_id": 5}
        path = tmp_path / "cursor.json"
        now = MODULE.datetime.fromisoformat("2026-01-01T08:00:02.600+08:00")
        calls = []
        def fetch(loc, **kw):
            calls.append(kw)
            return {"complete": True, "source_exhausted": True, "pages": 2,
                    "items": [{"message_id": mid, "chat_id": -10, "date": f"2026-01-01T00:00:0{sec}+00:00"}
                              for mid, sec in [(8, 2), (7, 1), (6, 0), (5, 0), (4, 0)]]}
        monkeypatch.setattr(MODULE.adapter, "collect_pages", fetch)
        first = MODULE._published_batch(None, source, path, now)
        assert [m["message_id"] for m in first["items"]] == [5, 6, 7]
        assert not path.exists()
        assert calls[0]["mode"] == "history"
        assert calls[0]["query"]["until"] == "2026-01-01T08:00:02+08:00"
        path.write_text(MODULE.json.dumps(dict(chat_id="-10", date=source["start_date"], message_id=5)))
        second = MODULE._published_batch(None, source, path, now)
        assert [m["message_id"] for m in second["items"]] == [6, 7]
        path.write_text(MODULE.json.dumps(second["published"]["cursor"]))
        assert MODULE._published_batch(None, source, path, now)["count"] == 0
        assert calls[-1]["query"]["since"] == "2026-01-01T08:00:01+08:00"


    def test_published_rejects_incomplete_or_foreign_history(self, tmp_path, monkeypatch):
        import pytest
        src = {"chat_id": "-10", "start_date": "2026-01-01T08:00:00+08:00", "start_message_id": 5}
        path = tmp_path / "cursor.json"
        now = MODULE.datetime.fromisoformat("2026-01-02T08:00:00+08:00")
        for page in [{"complete": True, "source_exhausted": False},
                     {"complete": True, "source_exhausted": True, "items": [{"chat_id": -11}]}]:
            monkeypatch.setattr(MODULE.adapter, "collect_pages", lambda *a, **k: page)
            with pytest.raises(MODULE.CycleError):
                MODULE._published_batch(None, src, path, now)
            assert not path.exists()

    def test_daily_seven_sources(self, tmp_path, monkeypatch):
        args = MODULE.parser().parse_args(["--only-missav", "--confirm-mark-read", MODULE.MARK_READ_CONFIRMATION])
        args.data_root = tmp_path
        config = {"sources": {f"av{i}": {"chat_id": str(i)} for i in range(6)}}
        config["sources"]["missav_manual"] = {"chat_id": "99", "start_date": "2026-01-01T00:00:00+08:00", "start_message_id": 1}
        settings = {"group_export_categories": {str(i): "av" for i in range(6)}}
        for key, value in [("config", config), ("settings", settings), ("archive_index", {})]:
            target = tmp_path / (key + ".json")
            target.write_text(MODULE.json.dumps(value))
            setattr(args, key, target)
        monkeypatch.setattr(MODULE.adapter, "locate_tgctl", lambda *a: None)
        monkeypatch.setattr(MODULE.adapter, "health_check", lambda *a: {"authorized": True})
        monkeypatch.setattr(MODULE.adapter, "require_capabilities", lambda *a: None)
        monkeypatch.setattr(MODULE, "_library_keys", lambda *a: set())
        def collect(loc, source):
            return dict(lower=0, upper=1, count=1, unread_count=1, chat=source["chat_id"], items=[{"text":"ABC-123"}])
        monkeypatch.setattr(MODULE, "_collect", collect)
        ack = []
        monkeypatch.setattr(MODULE, "_ack", lambda loc, snap: ack.append(snap["chat"]))
        page = dict(complete=True, source_exhausted=True, pages=1,
                    items=[dict(chat_id=99, message_id=3, date="2026-01-01T01:00:00+08:00", text="ABC-123 DEF-456")])
        monkeypatch.setattr(MODULE.adapter, "collect_pages", lambda *a, **kw: page)
        def write(codes, library, output):
            assert codes == ["ABC-123", "DEF-456"]
            MODULE._atomic_text(output, "const CODE_TEXT = `" + "\n".join(codes) + "`.trim();")
            return {"output": str(output)}
        monkeypatch.setattr(MODULE, "_write_missav_script", write)
        result = MODULE.execute(args)
        assert result["ok"] and result["missav"]["summary"]["messages"] == 7
        assert ack == list(map(str, range(6)))
        assert MODULE._load_json(tmp_path / "missav/state/missav_manual.json")["message_id"] == 3
