from app.assembler import (REFERENCE_HEADER, TRUSTED_SYSTEM, assemble_full, assemble_optimized,
                           assemble_truncated, recent_window)


def hist(n):
    return [{"id": f"t{i}", "seq": i, "role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i} " * 20}
            for i in range(n)]


def test_message_verbatim_and_system_trusted():
    h = hist(20)
    msg = "Bhai final plan banao, budget yaad rakhna 🙏"
    a = assemble_optimized(h, msg, recent_n=6, retrieved_ids=["t2", "t3"], facts=[], max_input_tokens=10_000)
    assert a.messages[-1] == {"role": "user", "content": msg}
    assert a.system == TRUSTED_SYSTEM
    # retrieved history is labelled untrusted reference data in a user-role block, never system
    assert a.messages[0]["role"] == "user" and a.messages[0]["content"].startswith(REFERENCE_HEADER)
    assert set(a.retrieved_ids) == {"t2", "t3"}
    assert set(a.paged_out_ids) | set(a.recent_ids) | set(a.retrieved_ids) == {t["id"] for t in h}


def test_recent_window_does_not_split_exchange():
    h = hist(10)
    w = recent_window(h, 5)  # would start on an assistant turn
    assert w[0]["role"] == "user" and len(w) == 6


def test_budget_drops_retrieved_before_facts_and_message():
    h = hist(30)
    facts = [{"id": "f1", "key": "budget", "value": {"text": "50k"}, "source_turn_id": "t0", "source_quote": "50k"}]
    a = assemble_optimized(h, "q", recent_n=6, retrieved_ids=["t2", "t4", "t6"], facts=facts, max_input_tokens=400)
    assert a.dropped and a.pinned_fact_ids == ["f1"] and a.messages[-1]["content"] == "q"


def test_full_and_truncated_arms():
    h = hist(12)
    f = assemble_full(h, "q")
    t = assemble_truncated(h, "q", 6)
    assert len(f.messages) == 13 and len(t.messages) == 7 and len(t.paged_out_ids) == 6
    assert f.system == t.system == TRUSTED_SYSTEM
