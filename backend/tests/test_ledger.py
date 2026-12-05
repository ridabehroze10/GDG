from app.db import MemoryRepository
from app.ledger import Ledger, numbers_in, validate_fact
from app.provider import MeteredProvider
from app.accounting import PriceTable
from tests.conftest import TEST_PRICES, FakeBackend, make_settings, simple_facts


def setup():
    r, b = MemoryRepository(), FakeBackend()
    b.facts_fn = simple_facts
    p = MeteredProvider(b, r, PriceTable(TEST_PRICES), make_settings())
    s = r.create_session("t", "balanced", None)
    return r, b, Ledger(r, p), s["session_id"]


def test_correction_supersedes_with_provenance():
    r, b, led, sid = setup()
    rows = r.append_turns("t", sid, [
        {"role": "user", "content": "Project budget 50k PKR max.", "content_hash": "x", "metadata": {}},
        {"role": "assistant", "content": "ok", "content_hash": "y", "metadata": {}},
        {"role": "user", "content": "Update: budget 75k PKR now.", "content_hash": "z", "metadata": {}},
    ])
    out = led.extract("t", sid, rows, request_id="r1", arm="ingest")
    facts = r.list_facts("t", sid)
    active = [f for f in facts if f["status"] == "active"]
    old = [f for f in facts if f["status"] == "superseded"]
    assert len(active) == 1 and active[0]["value"]["amount"] == 75000
    assert active[0]["source_turn_id"] == rows[2]["id"] and active[0]["supersedes_id"] == old[0]["id"]
    assert old[0]["value"]["amount"] == 50000 and old[0]["superseded_by_id"] == active[0]["id"]
    assert out["receipts"][0]["purpose"] == "fact_extraction"


def test_only_user_turns_and_cue_filtering():
    r, b, led, sid = setup()
    rows = r.append_turns("t", sid, [
        {"role": "assistant", "content": "Budget 10k PKR is what I'd suggest.", "content_hash": "x", "metadata": {}},
        {"role": "user", "content": "hello", "content_hash": "y", "metadata": {}},
    ])
    out = led.extract("t", sid, rows, request_id="r", arm="a")
    assert out["skipped"] and b.gen_calls == []  # no billable call when nothing qualifies
    assert r.list_facts("t", sid) == []


def test_validation_rejects_fabricated_quote_and_flags_unverifiable_number():
    turn = {"id": "a", "role": "user", "seq": 0, "content": "Budget 50k PKR se zyada nahi"}
    bad, why = validate_fact({"key": "b", "text": "x", "polarity": "required", "source_turn_id": "a",
                              "source_quote": "budget is 60k", "action": "upsert"}, {"a": turn})
    assert bad is None and "verbatim" in why
    f, _ = validate_fact({"key": "Project Budget", "text": "50k", "amount": 60000, "polarity": "required",
                          "source_turn_id": "a", "source_quote": "Budget 50k PKR", "action": "upsert"}, {"a": turn})
    assert f["key"] == "project_budget" and "not verifiable" in f["ambiguity"]
    other, why = validate_fact({"key": "b", "text": "x", "polarity": "required", "source_turn_id": "zzz",
                                "source_quote": "Budget", "action": "upsert"}, {"a": turn})
    assert other is None


def test_numbers_in_handles_urdu_and_multipliers():
    assert 50000 in numbers_in("بجٹ ۵۰ ہزار روپے")
    assert 75000 in numbers_in("75k PKR")
    assert 200000 in numbers_in("2 lakh")


def test_older_turn_never_overrides_newer():
    r, b, led, sid = setup()
    newer = {"key": "project_budget", "value": {"text": "75k"}, "source_turn_id": "n", "source_quote": "75k",
             "action": "upsert", "ambiguity": None, "source_seq": 10}
    older = {**newer, "value": {"text": "50k"}, "source_turn_id": "o", "source_seq": 2}
    led.apply("t", sid, [newer], [])
    led.apply("t", sid, [older], led.active("t", sid))
    act = led.active("t", sid)
    assert len(act) == 1 and act[0]["value"]["text"] == "75k"
