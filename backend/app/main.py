"""REST routes, auth, errors, static SPA serving."""
from __future__ import annotations

import hmac
import logging
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .accounting import PriceTable, summarize_receipts
from .benchmark import load_demo, load_fixtures, run_benchmark
from .config import Settings, get_settings
from .db import Repository, make_repository
from .gateway import Gateway, GatewayError, body_hash
from .provider import MeteredProvider, make_backend
from .schemas import (AppendRequest, BenchmarkRequest, ChatRequest, CompareRequest, RecallRequest, SearchRequest,
                      SessionCreate)

log = logging.getLogger("tokenequity")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@dataclass
class AppState:
    settings: Settings
    repo: Repository
    prices: PriceTable
    provider: MeteredProvider
    gateway: Gateway
    backend_error: str | None


def build_app_state(settings: Settings | None = None, repo: Repository | None = None, backend=None,
                    prices: PriceTable | None = None) -> AppState:
    s = settings or get_settings()
    repo = repo or make_repository(s)
    prices = prices or PriceTable.load(s.price_table_path)
    err = None
    if backend is None:
        backend = make_backend(s)
        if backend is None:
            err = "GOOGLE_CLOUD_PROJECT missing or Gen AI client could not be created (check ADC)."
    provider = MeteredProvider(backend, repo, prices, s)
    return AppState(s, repo, prices, provider, Gateway(s, repo, provider, prices), err)


def create_app(state: AppState | None = None) -> FastAPI:
    st = state or build_app_state()
    s = st.settings
    app = FastAPI(title="TokenEquity", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.te = st
    if s.allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.allowed_origins, allow_methods=["*"],
                           allow_headers=["Authorization", "Content-Type", "X-API-Key"])

    rate: dict[str, deque] = {}
    rate_lock = threading.Lock()

    @app.middleware("http")
    async def guard_middleware(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > s.max_request_bytes:
            return JSONResponse({"error": {"code": "payload_too_large", "message": "Request body too large."},
                                 "request_id": rid}, status_code=413)
        t0 = time.perf_counter()
        resp = await call_next(request)
        resp.headers["x-request-id"] = rid
        # No prompts or bodies in logs.
        log.info("%s %s %s %dms", request.method, request.url.path, resp.status_code, int((time.perf_counter() - t0) * 1000))
        return resp

    @app.exception_handler(GatewayError)
    async def gw_error(_: Request, e: GatewayError):
        return JSONResponse({"error": {"code": e.code, "message": e.message}, "receipts": e.receipts},
                            status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, e: RequestValidationError):
        # Never echo request input back (it may contain private text or malformed Unicode).
        msgs = ["/".join(str(x) for x in err.get("loc", ())) + ": " + str(err.get("msg", "")) for err in e.errors()]
        return JSONResponse({"error": {"code": "validation_error", "message": "; ".join(msgs)[:500]}}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, e: StarletteHTTPException):
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 429: "rate_limited"}.get(e.status_code, "http_error")
        return JSONResponse({"error": {"code": code, "message": str(e.detail)}}, status_code=e.status_code)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, e: Exception):
        log.error("unhandled error: %s", type(e).__name__)
        return JSONResponse({"error": {"code": "internal_error", "message": f"Internal error ({type(e).__name__})."}},
                            status_code=500)

    def tenant(authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> str:
        if s.auth_disabled:
            t = "local"
        else:
            # X-API-Key lets the app key coexist with Cloud Run IAM, which owns the Authorization header
            # when the service is reached through `gcloud run services proxy` or an identity token.
            if x_api_key:
                token = x_api_key.strip()
            elif authorization and authorization.lower().startswith("bearer "):
                token = authorization.split(" ", 1)[1].strip()
            else:
                raise HTTPException(401, "Missing API key (X-API-Key header or Authorization: Bearer).")
            t = None
            for k, ten in s.api_keys.items():
                if hmac.compare_digest(k.encode(), token.encode()):
                    t = ten
            if t is None:
                raise HTTPException(401, "Invalid bearer token.")
        now = time.monotonic()
        with rate_lock:
            q = rate.setdefault(t, deque())
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= s.rate_limit_per_minute:
                raise HTTPException(429, "Rate limit exceeded for this key.")
            q.append(now)
        return t

    def operator(t: str = Depends(tenant)) -> str:
        if not s.is_operator(t):
            raise HTTPException(403, "Operator-only endpoint.")
        return t

    gw = st.gateway

    # ------------------------------------------------------------------ health / config
    @app.get("/health")
    def health():
        db_ok, db_err = True, None
        try:
            st.repo.ping()
        except Exception as e:
            db_ok, db_err = False, type(e).__name__
        live, why = st.provider.live_status()
        emb, emb_why = st.provider.embeddings_available()
        return {
            "status": "ok" if db_ok else "degraded",
            "storage": {"backend": s.storage_backend, "ok": db_ok, "error": db_err, "database": s.firestore_database},
            "provider": {"project_configured": bool(s.project), "location": s.location, "model": s.gemini_model,
                         "embed_model": s.gemini_embed_model, "backend_ready": st.provider.backend is not None,
                         "backend_error": st.backend_error, "live_enabled": live, "live_reason": why,
                         "embeddings_enabled": emb, "embeddings_reason": emb_why},
            "pricing": st.prices.meta(),
            "auth": "disabled (local only)" if s.auth_disabled else "bearer",
        }

    @app.get("/api/config")
    def config(t: str = Depends(tenant)):
        return {"tenant": t, "model": s.gemini_model, "embed_model": s.gemini_embed_model, "location": s.location,
                "recent_messages": s.recent_messages, "retrieval_top_k": s.retrieval_top_k,
                "max_context_tokens": s.max_context_tokens, "max_output_tokens": s.max_output_tokens,
                "bypass_history_tokens": s.bypass_history_tokens, "pricing": st.prices.meta(),
                "limits": {"ai_budget_usd": s.ai_budget_usd, "max_generation_calls": s.max_generation_calls,
                           "max_embed_calls": s.max_embed_calls, "max_benchmark_cases": s.max_benchmark_cases}}

    @app.get("/api/budget")
    def budget(t: str = Depends(operator)):
        b = st.repo.budget_get()
        return {**b, "cap_usd": s.ai_budget_usd, "max_generation_calls": s.max_generation_calls,
                "max_embed_calls": s.max_embed_calls, "live_enabled_env": s.live_enabled,
                "note": "Application-level guard only; not an account-wide hard cap. Cloud Billing data can lag."}

    @app.post("/api/admin/kill")
    def kill(t: str = Depends(operator)):
        return st.repo.budget_set_enabled(False)

    @app.post("/api/admin/resume")
    def resume(t: str = Depends(operator)):
        if s.app_env != "local":
            raise HTTPException(403, "Resume is operator-only: set budget/current.enabled=true in Firestore after review.")
        return st.repo.budget_set_enabled(True)

    # ------------------------------------------------------------------ sessions
    @app.post("/api/sessions")
    def create_session(body: SessionCreate, t: str = Depends(tenant)):
        return st.repo.create_session(t, body.mode, body.title)

    @app.get("/api/sessions")
    def list_sessions(t: str = Depends(tenant)):
        return {"sessions": [x for x in st.repo.list_sessions(t) if not (x.get("title") or "").startswith("benchmark:")]}

    @app.delete("/api/sessions/{session_id}")
    def delete_session(session_id: str, t: str = Depends(tenant)):
        return gw.delete_session(t, session_id)

    @app.post("/api/sessions/{session_id}/append")
    def append(session_id: str, body: AppendRequest, t: str = Depends(tenant)):
        if body.session_id != session_id:
            raise HTTPException(400, "session_id mismatch")
        return gw.append_history(t, session_id, body.turns, body.request_id)

    # ------------------------------------------------------------------ chat / compare
    @app.post("/api/chat")
    def chat(body: ChatRequest, t: str = Depends(tenant)):
        return gw.chat(t, body)

    @app.post("/api/compare")
    def compare(body: CompareRequest, t: str = Depends(operator)):
        return gw.compare(t, body)

    # ------------------------------------------------------------------ memory
    @app.get("/api/memory/{session_id}")
    def memory(session_id: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), t: str = Depends(tenant)):
        gw.session_or_404(t, session_id)
        turns = st.repo.list_turns(t, session_id)
        limit = max(1, min(limit, 200))
        return {"total": len(turns), "offset": offset, "limit": limit, "turns": turns[offset:offset + limit]}

    @app.post("/api/memory/search")
    def search(body: SearchRequest, t: str = Depends(tenant)):
        return gw.search(t, body.session_id, body.query, body.limit, f"search-{uuid.uuid4().hex[:12]}")

    @app.post("/api/recall")
    def recall(body: RecallRequest, t: str = Depends(tenant)):
        return gw.recall(t, body.session_id, body.turn_ids)

    @app.get("/api/facts/{session_id}")
    def facts(session_id: str, t: str = Depends(tenant)):
        gw.session_or_404(t, session_id)
        fs = st.repo.list_facts(t, session_id)
        return {"active": [f for f in fs if f["status"] in ("active", "uncertain")],
                "superseded": [f for f in fs if f["status"] == "superseded"]}

    @app.get("/api/stats/{session_id}")
    def stats(session_id: str, t: str = Depends(tenant)):
        gw.session_or_404(t, session_id)
        rs = st.repo.list_receipts(t, session_id)
        by_arm: dict[str, list] = {}
        for r in rs:
            by_arm.setdefault(r["arm"], []).append(r)
        return {"receipts": rs, "summary": summarize_receipts(rs),
                "by_arm": {k: summarize_receipts(v) for k, v in by_arm.items()}}

    # ------------------------------------------------------------------ fixtures / benchmark
    @app.get("/api/fixtures")
    def fixtures(t: str = Depends(tenant)):
        fx = load_fixtures()
        return {"default_cases": fx["default_cases"],
                "cases": [{k: c[k] for k in ("id", "category", "language", "question", "expected", "critical_keys", "notes")}
                          | {"history_turns": len(c["history"])} for c in fx["cases"]],
                "demo": load_demo()}

    @app.post("/api/benchmark")
    def benchmark(body: BenchmarkRequest, t: str = Depends(operator)):
        live, why = st.provider.live_status()
        if not live:
            raise GatewayError(503, "live_disabled", f"Live inference disabled: {why}")
        scope = "benchmark"
        bh = body_hash(body.model_dump(exclude={"request_id"}))
        rec = st.repo.get_request(t, scope, body.request_id)
        if rec:
            if rec.get("body_hash") != bh:
                raise GatewayError(409, "idempotency_conflict", "request_id reused with a different body.")
            if rec.get("status") == "completed":
                return rec["response"]
            raise GatewayError(409, "request_in_progress_or_failed", "request_id already used.")
        st.repo.put_request(t, scope, body.request_id, {"body_hash": bh, "status": "started"})
        try:
            out = run_benchmark(gw, t, body.case_ids, body.request_id, tuple(body.arms))
        except ValueError as e:
            st.repo.put_request(t, scope, body.request_id, {"body_hash": bh, "status": "failed"})
            raise GatewayError(422, "validation_error", str(e))
        st.repo.put_request(t, scope, body.request_id, {"body_hash": bh, "status": "completed", "response": out})
        return out

    # ------------------------------------------------------------------ static SPA (after API routes)
    static_dir = Path(s.static_dir) if s.static_dir else Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if static_dir.exists():
        assets = static_dir / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/") or path == "health":
                raise HTTPException(404)
            f = (static_dir / path).resolve()
            if path and f.is_file() and static_dir.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
