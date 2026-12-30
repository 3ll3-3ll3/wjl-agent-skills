import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from collect_whostv_pikpak import deliver, message_text, plan_links


def test_multiple_links_in_one_answer_become_separate_items_and_keep_later_password():
    first = {"url": "https://whos.tv/helps/106", "answer":
             "https://mypikpak.com/s/ShareA https://example.com/ https://mypikpak.com/s/shareB"}
    repeated = {"url": "https://whos.tv/helps/105", "answer":
                "http://mypikpak.com/s/ShareA/ 密码：abcd"}
    items = list(plan_links([first, repeated]))
    assert [item["url"] for item in items] == ["https://mypikpak.com/s/ShareA", "https://mypikpak.com/s/shareB"]
    assert message_text(items[0]).splitlines() == [
        "https://mypikpak.com/s/ShareA", "密码：abcd", "Whos.tv 原帖：https://whos.tv/helps/106",
    ]


def test_resume_verifies_existing_receipt_and_does_not_resend():
    records = {"a": {"status": "sent", "target_id": 1}}
    target = {1: "A"}

    async def send(body):
        assert body == "B"
        target[2] = body
        return {"message_id": 2, "destination_chat_id": 7, "dry_run": False}

    async def get_rows(ids):
        return [{"message_id": mid, "chat_id": 7, "text": target[mid]} for mid in ids]

    asyncio.run(deliver([("A", "a"), ("B", "b")], "7", records, lambda: None, send, get_rows, interval=0))
    assert records == {"a": {"status": "verified", "target_id": 1}, "b": {"status": "verified", "target_id": 2}}


def test_unknown_write_is_not_replayed():
    async def unexpected(*_):
        pytest.fail("未知回执不得自动重发")

    with pytest.raises(ValueError, match="未知发送结果"):
        asyncio.run(deliver([("A", "a")], "7", {"a": {"status": "sending"}}, lambda: None,
                            unexpected, unexpected))
