import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compact_pikpak_redeem_ledger import compact


def test_legacy_message_body_removed_and_receipt_retained():
    source = {"jobs": {"job": {"status": "success", "keyword": "示例",
                              "resources": [{"message_id": 72, "text": "私有资源正文"}],
                              "send_result": {"message_id": 72}, "saving_url": "https://mypikpak.com/s/x"}}}
    result, summary = compact(source)
    assert result["jobs"]["job"]["resource_message_ids"] == [72]
    assert "私有资源正文" not in str(result)
    assert "https://mypikpak.com/s/x" not in str(result)
    assert summary["removed_message_copies"] == 1
