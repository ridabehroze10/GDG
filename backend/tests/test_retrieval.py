from app.retrieval import hybrid_rank, identifiers, is_referential, skeleton, tokens
from tests.conftest import fake_vec


def turns(texts):
    return [{"id": f"id{i}", "seq": i, "role": "user", "content": t} for i, t in enumerate(texts)]


def test_exact_identifier_and_number_rank_first():
    ts = turns(["random chat about chai", "SQL Server error 18456 aa rha hai", "error handling in JS is hard"])
    ranked = hybrid_rank("woh 18456 wala error", ts, None, {})
    assert ranked[0].turn_id == "id1"


def test_urdu_digits_normalised():
    assert "50" in tokens("بجٹ ۵۰ ہزار")


def test_roman_urdu_spelling_variants_share_skeleton():
    assert skeleton("mujhay") == skeleton("mjhy") == "mjh"
    ts = turns(["mujhay dark mode wali UI chahiye", "Docker images explained", "git branching tips"])
    ranked = hybrid_rank("mje UI theme kaunsi chahiye thi", ts, None, {})
    assert ranked[0].turn_id == "id0"


def test_rrf_uses_semantic_when_available_and_skips_dimension_mismatch():
    ts = turns(["alpha beta", "gamma delta"])
    vecs = {"id0": fake_vec("alpha beta"), "id1": [1.0, 0.0]}  # id1 has wrong dims -> ignored, never invented
    ranked = hybrid_rank("alpha", ts, fake_vec("alpha"), vecs)
    assert ranked[0].turn_id == "id0" and ranked[0].semantic_rank == 1
    assert all(r.cosine is None for r in ranked if r.turn_id == "id1")


def test_referential_detection_and_identifiers():
    assert is_referential("wohi wala plan bhejo")
    assert not is_referential("new question about css")
    assert "te-4471-khi" in identifiers("project TE-4471-KHI here")
