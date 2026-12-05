import pytest

from app.vault import ValidationError, Vault, content_hash


def test_unicode_roundtrip_exact(repo):
    v = Vault(repo, 20000)
    s = repo.create_session("t1", "balanced", None)
    texts = ["ہمارا بجٹ ۵۰ ہزار روپے ہے", "mjhy used GPU nhi chahiye 🙏", "SQL Server error 18456 aa rha hai\n\n  spaces  "]
    rows = v.append("t1", s["session_id"], [("user", t, {}) for t in texts])
    back = v.history("t1", s["session_id"])
    assert [r["content"] for r in back] == texts
    assert [r["seq"] for r in back] == [0, 1, 2]
    assert all(r["content_hash"] == content_hash(r["content"]) for r in back)
    assert rows[0]["id"] != rows[1]["id"]


def test_rejects_unsupported_role_and_oversize(repo):
    v = Vault(repo, 10)
    s = repo.create_session("t1", "balanced", None)
    with pytest.raises(ValidationError):
        v.append("t1", s["session_id"], [("tool", "x", {})])
    with pytest.raises(ValidationError):
        v.append("t1", s["session_id"], [("user", "x" * 11, {})])
    with pytest.raises(ValidationError):
        v.append("t1", s["session_id"], [("user", "   ", {})])
