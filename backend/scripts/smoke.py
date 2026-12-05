"""Live smoke test (explicit opt-in). Verifies Firestore read/write and, with --live, ONE tiny generation call,
ONE structured-output call and ONE embedding request - all through the budget circuit breaker.

    cd backend && .venv/bin/python -m scripts.smoke            # Firestore only (no AI spend)
    cd backend && .venv/bin/python -m scripts.smoke --live     # + 3 tiny billable calls
"""
import argparse
import json
import sys
import uuid

from app.main import build_app_state


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    st = build_app_state()
    s = st.settings
    print("project:", s.project, "| location:", s.location, "| db:", s.firestore_database, "| storage:", s.storage_backend)
    print("model:", s.gemini_model, "| embed:", s.gemini_embed_model, "| pricing:", json.dumps(st.prices.meta()))
    # Firestore round trip on a throwaway session
    sess = st.repo.create_session("smoke", "balanced", "smoke-test")
    text = "Smoke ✓ — بجٹ ۵۰ ہزار — mjhy used GPU nhi chahiye"
    st.repo.append_turns("smoke", sess["session_id"], [{"role": "user", "content": text, "content_hash": "-", "metadata": {}}])
    back = st.repo.list_turns("smoke", sess["session_id"])
    if not back or back[0]["content"] != text:
        raise SystemExit("Unicode round trip failed")
    st.repo.delete_session("smoke", sess["session_id"])
    if st.repo.get_session("smoke", sess["session_id"]) is not None:
        raise SystemExit("recursive delete failed")
    print("firestore: write/read/recursive-delete OK; budget doc:", json.dumps(st.repo.budget_get(), default=str))
    if not args.live:
        return 0
    live, why = st.provider.live_status()
    if not live:
        print("LIVE DISABLED:", why)
        return 2
    rid = f"smoke-{uuid.uuid4().hex[:8]}"
    g = st.provider.generate(system="Reply briefly.", messages=[{"role": "user", "content": "Say OK in one word."}],
                             request_id=rid, arm="smoke", max_output=32)
    print("generation:", repr(g.text[:80]), "| receipt:", json.dumps(g.receipt))
    j = st.provider.generate(system="Return JSON only.", messages=[{"role": "user", "content": "Is 2 greater than 1?"}],
                             request_id=rid, arm="smoke", max_output=64,
                             json_schema={"type": "object", "properties": {"answer": {"type": "boolean"}}, "required": ["answer"]})
    print("structured:", j.parsed, "| receipt:", json.dumps(j.receipt))
    ok, why = st.provider.embeddings_available()
    if ok:
        e = st.provider.embed(["hello world", "سلام دنیا"], request_id=rid, arm="smoke")
        print("embedding: dims", [len(v) for v in e.vectors], "| receipts:", json.dumps(e.receipts))
    else:
        print("embeddings unavailable:", why)
    print("budget after:", json.dumps(st.repo.budget_get(), default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
