"""Bounded request orchestration: chat, three-arm compare, search, recall.

Online path: store raw turn -> (bypass if short) -> prepare embeddings/ledger once -> hybrid retrieval ->
assemble -> deterministic pre-checks (expand before generating if they fail) -> generate -> response checks
(expand + regenerate, bounded) -> store assistant turn -> receipts.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .accounting import PriceTable, estimate_tokens, net_savings, summarize_receipts
from .assembler import (ESCALATION, MODE_PARAMS, TRUSTED_SYSTEM, Assembly, assemble_full, assemble_optimized,
                        assemble_truncated, recent_window)
from .db import Repository, now_iso
from .guard import failed, pre_checks, response_checks
from .ledger import Ledger
from .provider import LiveDisabled, MeteredProvider, ProviderError
from .retrieval import hybrid_rank, is_referential
from .schemas import Check, ContextInfo, QualityInfo
from .vault import ValidationError, Vault

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MAX_GENERATIONS_PER_REQUEST = 3
# Heuristics calibrated on 2026-12-05 against gemini-embedding-2 cosine scores on the 10 default benchmark
# histories (source turns 0.63-0.79, median non-source ~0.50-0.57). Not calibrated certainty; tune per model.
WEAK_COSINE = 0.60
COSINE_MARGIN = 0.08
WEAK_LEXICAL = 1.0
REFERENTIAL_EXTRA_K = 3


class GatewayError(Exception):
    def __init__(self, status: int, code: str, message: str, receipts: list[dict] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.receipts = status, code, message, receipts or []


def provider_error_status(e: ProviderError) -> int:
    return {"live_disabled": 503, "budget_rejected": 503, "rate_limited": 429, "timeout": 504,
            "permission_denied": 502, "model_not_found": 502}.get(e.kind, 502)


def body_hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


@dataclass
class ArmOutcome:
    arm: str
    answer: str | None = None
    parsed: Any = None
    assembly: Assembly | None = None
    context: ContextInfo = field(default_factory=ContextInfo)
    quality: QualityInfo = field(default_factory=QualityInfo)
    receipts: list[dict] = field(default_factory=list)
    latency_ms: int | None = None
    mode_used: str | None = None
    error: dict | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        s = summarize_receipts(self.receipts)
        return {
            "arm": self.arm, "answer": self.answer, "parsed": self.parsed, "mode_used": self.mode_used,
            "context": self.context.model_dump(), "quality": self.quality.model_dump(),
            "usage": {**s, "input_tokens": _sum(self.receipts, "input_tokens", {"generation", "fallback_generation"}),
                      "output_tokens": _sum(self.receipts, "output_tokens", {"generation", "fallback_generation"})},
            "receipts": self.receipts, "latency_ms": self.latency_ms, "error": self.error, "warnings": self.warnings,
        }


def _sum(receipts: list[dict], field_: str, purposes: set[str]) -> int | None:
    vals = [r.get(field_) for r in receipts if r.get("purpose") in purposes]
    if not vals or any(v is None for v in vals):
        return None
    return sum(vals)


class Gateway:
    def __init__(self, settings, repo: Repository, provider: MeteredProvider, prices: PriceTable) -> None:
        self.s = settings
        self.repo = repo
        self.provider = provider
        self.prices = prices
        self.vault = Vault(repo, settings.max_message_chars)
        self.ledger = Ledger(repo, provider)
        self._locks: dict[tuple, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._vec_cache: dict[tuple, dict[str, list[float]]] = {}

    # ------------------------------------------------------------------ helpers
    def lock(self, tenant: str, sid: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault((tenant, sid), threading.Lock())

    def session_or_404(self, tenant: str, sid: str) -> dict:
        # Strict UUID: a session_id is used as a Firestore document path, so "/" must never reach the repository.
        if not isinstance(sid, str) or not _UUID.fullmatch(sid):
            raise GatewayError(404, "session_not_found", "Session not found for this tenant.")
        doc = self.repo.get_session(tenant, sid)
        if doc is None:
            raise GatewayError(404, "session_not_found", "Session not found for this tenant.")
        return doc

    def save_receipts(self, tenant: str, sid: str, receipts: list[dict]) -> None:
        for r in receipts:
            self.repo.add_receipt(tenant, sid, r)

    def clear_caches(self, tenant: str, sid: str) -> None:
        for k in [k for k in self._vec_cache if k[0] == tenant and k[1] == sid]:
            del self._vec_cache[k]
        with self._locks_guard:
            self._locks.pop((tenant, sid), None)

    def vectors(self, tenant: str, sid: str) -> dict[str, list[float]]:
        model = self.s.gemini_embed_model
        if not model:
            return {}
        key = (tenant, sid, model)
        if key not in self._vec_cache:
            self._vec_cache[key] = {r["turn_id"]: r["vector"] for r in self.repo.list_embeddings(tenant, sid, model)}
        return self._vec_cache[key]

    def preflight_budget(self) -> None:
        """Fail closed BEFORE any write: kill switch, call caps and committed spend (SEC09/SEC16)."""
        try:
            b = self.repo.budget_get()
        except Exception as e:
            raise GatewayError(503, "budget_store_unavailable", f"Budget store unavailable ({type(e).__name__}); paid operations refused.")
        if not b.get("enabled", True):
            raise GatewayError(503, "budget_rejected", "Kill switch is engaged; live inference disabled.")
        if b.get("generation_calls", 0) >= self.s.max_generation_calls:
            raise GatewayError(503, "budget_rejected", f"Generation call cap reached ({self.s.max_generation_calls}).")
        if b.get("reserved_usd", 0) + b.get("settled_usd", 0) >= self.s.ai_budget_usd:
            raise GatewayError(503, "budget_rejected", "AI budget cap reached.")

    def idempotent(self, tenant: str, scope: str, request_id: str, body: dict) -> dict | None:
        rec = self.repo.get_request(tenant, scope, request_id)
        if rec is None:
            return None
        if rec.get("body_hash") != body_hash(body):
            raise GatewayError(409, "idempotency_conflict", "request_id was already used with a different body.")
        if rec.get("status") == "completed":
            return rec.get("response")
        raise GatewayError(409, "request_in_progress_or_failed",
                           f"request_id already used (status={rec.get('status')}); use a new request_id to retry.")

    # ------------------------------------------------------------------ preparation (metered, once per turn)
    def prepare(self, tenant: str, sid: str, history: list[dict], request_id: str) -> dict:
        receipts: list[dict] = []
        warnings: list[str] = []
        mode = "lexical"
        ok, why = self.provider.embeddings_available()
        vecs = self.vectors(tenant, sid) if ok else {}
        if ok:
            missing = [t for t in history if t["id"] not in vecs]
            if missing:
                try:
                    res = self.provider.embed([t["content"] for t in missing], request_id=request_id, arm="ingest")
                    receipts += res.receipts
                    rows = [{"turn_id": t["id"], "model": self.s.gemini_embed_model, "vector": v,
                             "content_hash": t["content_hash"]} for t, v in zip(missing, res.vectors)]
                    self.repo.put_embeddings(tenant, sid, rows)
                    for r in rows:
                        vecs[r["turn_id"]] = r["vector"]
                except ProviderError as e:
                    partial = getattr(e, "partial", None)
                    if partial is not None:
                        receipts += partial.receipts
                    elif e.receipt:
                        receipts.append(e.receipt)
                    if partial is not None and partial.vectors:
                        rows = [{"turn_id": t["id"], "model": self.s.gemini_embed_model, "vector": v,
                                 "content_hash": t["content_hash"]} for t, v in zip(missing, partial.vectors)]
                        self.repo.put_embeddings(tenant, sid, rows)
                        for r in rows:
                            vecs[r["turn_id"]] = r["vector"]
                    warnings.append(f"Embedding failed ({e}); unembedded turns use lexical retrieval only (degraded).")
            mode = "hybrid" if vecs else "lexical"
        else:
            warnings.append(f"Lexical-only retrieval (degraded): {why}")
        # Ledger: batch once over user turns not yet processed.
        sess = self.repo.get_session(tenant, sid) or {}
        through = sess.get("ledger_through_seq", -1)
        pending = [t for t in history if t["seq"] > through]
        if pending:
            try:
                out = self.ledger.extract(tenant, sid, pending, request_id=request_id, arm="ingest")
                receipts += out["receipts"]
                if out.get("warning"):
                    warnings.append(out["warning"])
                if out["rejected"]:
                    warnings.append(f"{len(out['rejected'])} proposed fact(s) rejected by server-side validation.")
                self.repo.update_session(tenant, sid, {"ledger_through_seq": max(t["seq"] for t in pending)})
            except ProviderError as e:
                if e.receipt:
                    receipts.append(e.receipt)
                warnings.append(f"Fact extraction failed ({e}); raw evidence only, ledger incomplete.")
        return {"receipts": receipts, "warnings": warnings, "retrieval_mode": mode, "vectors": vecs}

    def query_vector(self, message: str, request_id: str, arm: str) -> tuple[list[float] | None, list[dict], str | None]:
        ok, why = self.provider.embeddings_available()
        if not ok:
            return None, [], None
        try:
            res = self.provider.embed([message], request_id=request_id, arm=arm, task_type="RETRIEVAL_QUERY")
            return (res.vectors[0] if res.vectors else None), res.receipts, None
        except ProviderError as e:
            partial = getattr(e, "partial", None)
            recs = partial.receipts if partial is not None else ([e.receipt] if e.receipt else [])
            return None, recs, f"Query embedding failed ({e}); lexical fallback (degraded)."

    # ------------------------------------------------------------------ selection
    def select(self, history: list[dict], message: str, mode: str, query_vec, vecs, facts: list[dict],
               fault: str | None) -> tuple[Assembly, bool, dict]:
        if mode == "full":
            asm = assemble_full(history, message)
            asm.pinned_fact_ids = [f["id"] for f in facts]  # full history contains every source turn verbatim
            return asm, False, {"top_cosine": None, "top_lexical": None}
        p = MODE_PARAMS[mode]
        recent = recent_window(history, p["recent"])
        recent_ids = {t["id"] for t in recent}
        candidates = [t for t in history if t["id"] not in recent_ids]
        last_user = next((t["content"] for t in reversed(recent) if t["role"] == "user"), "")
        ranked = hybrid_rank(message + "\n" + last_user, candidates, query_vec, vecs)
        # Explicitly referenced turn IDs first.
        refs = {m.lower() for m in re.findall(r"\b[0-9a-f]{8}\b", message, re.IGNORECASE)}
        explicit = [t["id"] for t in candidates if t["id"][:8] in refs]
        top_cos = max((r.cosine for r in ranked if r.cosine is not None), default=None)
        top_lex = max((r.lexical for r in ranked), default=0.0)
        top_k = p["top_k"] + (REFERENTIAL_EXTRA_K if is_referential(message) else 0)
        if top_cos is not None:
            floor = max(WEAK_COSINE, top_cos - COSINE_MARGIN)
            qualified = [r for r in ranked if (r.cosine is not None and r.cosine >= floor) or r.exact_hits > 0]
        else:  # lexical-only (degraded) mode
            qualified = [r for r in ranked if r.lexical >= WEAK_LEXICAL]
        if mode == "strict":  # strict mode = widest net: keep top_k regardless of thresholds
            qualified = ranked
        chosen = explicit + [r.turn_id for r in qualified if r.turn_id not in explicit]
        chosen = chosen[:top_k]
        by_seq = {t["seq"]: t for t in history}
        by_id = {t["id"]: t for t in history}
        with_neighbours: list[str] = []
        for tid in chosen:
            t = by_id[tid]
            if t["role"] == "assistant":
                prev = by_seq.get(t["seq"] - 1)
                if prev and prev["id"] not in recent_ids and prev["id"] not in with_neighbours:
                    with_neighbours.append(prev["id"])
            if tid not in with_neighbours:
                with_neighbours.append(tid)
        weak = bool(candidates) and ((top_cos is not None and top_cos < WEAK_COSINE) or
                                     (top_cos is None and top_lex < WEAK_LEXICAL))
        pinned = facts
        if fault == "retrieval_miss":
            with_neighbours, pinned = [], []
        asm = assemble_optimized(history, message, recent_n=p["recent"], retrieved_ids=with_neighbours, facts=pinned,
                                 max_input_tokens=self.s.max_context_tokens - self.s.max_output_tokens)
        return asm, weak, {"top_cosine": top_cos, "top_lexical": round(top_lex, 3)}

    # ------------------------------------------------------------------ one optimized arm (bounded ladder)
    def run_optimized(self, *, tenant: str, sid: str, history: list[dict], message: str, mode: str,
                      request_id: str, arm: str, fault: str | None = None, json_schema: dict | None = None,
                      max_output: int | None = None, prepared: dict | None = None) -> ArmOutcome:
        out = ArmOutcome(arm=arm)
        t0 = time.perf_counter()
        full_asm = assemble_full(history, message)
        out.context.full_input_estimate = full_asm.estimate
        # Short histories bypass optimisation: overhead would likely exceed savings.
        if mode != "full" and full_asm.estimate <= self.s.bypass_history_tokens:
            out.context.bypassed = True
            out.context.bypass_reason = (f"history estimate {full_asm.estimate} <= {self.s.bypass_history_tokens} tokens; "
                                         "sent full context, skipped embedding/extraction")
            mode = "full"
            prep = {"receipts": [], "warnings": [], "retrieval_mode": "none (bypass)", "vectors": {}}
        else:
            prep = prepared if prepared is not None else self.prepare(tenant, sid, history, request_id)
            out.receipts += prep["receipts"] if prepared is None else []
            out.warnings += prep["warnings"]
        facts = self.ledger.active(tenant, sid)
        qvec = None
        if mode != "full" and prep["retrieval_mode"] == "hybrid":
            qvec, qrec, qwarn = self.query_vector(message, request_id, arm)
            out.receipts += qrec
            if qwarn:
                out.warnings.append(qwarn)
        out.context.retrieval_mode = ("hybrid" if qvec is not None else
                                      ("lexical (degraded)" if mode != "full" else prep["retrieval_mode"] if out.context.bypassed else "full context"))
        history_ids = {t["id"] for t in history}
        attempts: list[dict] = []
        current_mode = mode
        injected = fault
        retrieval_escalated = False
        asm = None
        all_checks: list[Check] = []
        # ---- pre-generation expansion (no generation cost)
        for _ in range(4):
            asm, weak, scores = self.select(history, message, current_mode, qvec, prep["vectors"], facts, injected)
            checks = pre_checks(asm, message, facts, history_ids, weak)
            if retrieval_escalated:
                checks = [c if c.name != "retrieval_confidence" else Check(name=c.name, passed=None, detail=c.detail + " (already expanded)") for c in checks]
            bad = failed(checks)
            attempts.append({"stage": "pre_check", "mode": current_mode, "fault_injected": injected,
                             "failed_checks": [c.name for c in bad], "scores": scores, "assembled_estimate": asm.estimate})
            all_checks = checks
            if any(c.name in ("current_message_unchanged", "trusted_instructions_unchanged") for c in bad):
                raise GatewayError(500, "integrity_error", "Assembler altered the user message or trusted instructions.")
            if not bad:
                break
            nxt = ESCALATION.get(current_mode)
            if nxt is None:
                break
            if nxt == "full" and full_asm.estimate > self.s.max_context_tokens - self.s.max_output_tokens:
                out.warnings.append("Full context does not fit the context budget; cannot fall back to full history.")
                out.quality.reason = "checks failed and full context does not fit"
                break
            if any(c.name == "retrieval_confidence" for c in bad):
                retrieval_escalated = True
            current_mode = nxt
            injected = None  # the fault models a single retrieval miss; expansion re-selects cleanly
            out.quality.fallback_used = True
        # ---- generation with bounded response-check fallback
        gens = 0
        parent_id = None
        while True:
            gens += 1
            purpose = "generation" if gens == 1 else "fallback_generation"
            try:
                res = self.provider.generate(system=asm.system, messages=asm.messages, request_id=request_id, arm=arm,
                                             purpose=purpose, json_schema=json_schema, max_output=max_output,
                                             parent_call_id=parent_id)
            except ProviderError as e:
                if e.receipt:
                    out.receipts.append(e.receipt)
                out.error = {"code": e.kind, "message": str(e), "status": provider_error_status(e)}
                break
            out.receipts.append(res.receipt)
            parent_id = res.receipt["id"]
            out.answer, out.parsed = res.text, res.parsed
            if json_schema is None:
                rchecks = response_checks(res.text, asm)
            else:
                rchecks = [Check(name="json_answer_parsed", passed=isinstance(res.parsed, dict),
                                 detail="valid JSON object" if isinstance(res.parsed, dict) else "empty or invalid JSON answer")]
            bad = failed(rchecks)
            attempts.append({"stage": "generation", "purpose": purpose, "mode": current_mode, "receipt_id": res.receipt["id"],
                             "failed_checks": [c.name for c in bad], "usage": res.usage,
                             "parsed": res.parsed if json_schema is not None else None,
                             "retrieved_ids": list(asm.retrieved_ids), "pinned_fact_ids": list(asm.pinned_fact_ids)})
            all_checks = [c for c in all_checks if c.name not in {x.name for x in rchecks}] + rchecks
            if not bad:
                break
            nxt = ESCALATION.get(current_mode)
            fits_full = full_asm.estimate <= self.s.max_context_tokens - self.s.max_output_tokens
            if gens >= MAX_GENERATIONS_PER_REQUEST or nxt is None or (nxt == "full" and not fits_full):
                out.quality.status = "uncertain"
                out.quality.reason = "response check still failing after bounded expansion; answer may lack context"
                break
            current_mode = nxt
            out.quality.fallback_used = True
            asm, weak, _ = self.select(history, message, current_mode, qvec, prep["vectors"], facts, None)
        out.assembly = asm
        out.mode_used = current_mode
        out.latency_ms = int((time.perf_counter() - t0) * 1000)
        out.quality.checks = all_checks
        out.quality.attempts = attempts
        if out.error is None and out.quality.status != "uncertain":
            out.quality.status = "failed" if failed(all_checks) else "not_evaluated"
        if asm is not None:
            out.context.recent_ids = asm.recent_ids
            out.context.retrieved_ids = asm.retrieved_ids
            out.context.pinned_fact_ids = asm.pinned_fact_ids
            out.context.paged_out_ids = asm.paged_out_ids
            out.context.assembled_input_estimate = asm.estimate
        return out

    def run_plain(self, *, asm: Assembly, arm: str, request_id: str, json_schema=None, max_output=None,
                  label_mode: str) -> ArmOutcome:
        out = ArmOutcome(arm=arm, assembly=asm, mode_used=label_mode)
        t0 = time.perf_counter()
        try:
            res = self.provider.generate(system=asm.system, messages=asm.messages, request_id=request_id, arm=arm,
                                         json_schema=json_schema, max_output=max_output)
            out.receipts.append(res.receipt)
            out.answer, out.parsed = res.text, res.parsed
        except ProviderError as e:
            if e.receipt:
                out.receipts.append(e.receipt)
            out.error = {"code": e.kind, "message": str(e), "status": provider_error_status(e)}
        out.latency_ms = int((time.perf_counter() - t0) * 1000)
        out.context = ContextInfo(recent_ids=asm.recent_ids, paged_out_ids=asm.paged_out_ids,
                                  retrieval_mode="none", assembled_input_estimate=asm.estimate,
                                  full_input_estimate=None)
        out.quality = QualityInfo(status="not_evaluated")
        return out

    # ------------------------------------------------------------------ public operations
    def append_history(self, tenant: str, sid: str, turns: list[dict], request_id: str) -> dict:
        """Load a scripted (fixture) history. Stores raw turns only; no billable calls."""
        self.session_or_404(tenant, sid)
        body = {"turns": turns}
        scope = f"session:{sid}"
        with self.lock(tenant, sid):
            prior = self.idempotent(tenant, scope, request_id, body)
            if prior is not None:
                return prior
            try:
                rows = self.vault.append(tenant, sid, [(t.get("role", ""), t.get("content", ""), {"source": "scripted"}) for t in turns])
            except ValidationError as e:
                raise GatewayError(422, "validation_error", str(e))
            resp = {"session_id": sid, "appended": [{"id": r["id"], "seq": r["seq"]} for r in rows]}
            self.repo.put_request(tenant, scope, request_id, {"body_hash": body_hash(body), "status": "completed",
                                                              "response": resp, "created_at": now_iso()})
            return resp

    def chat(self, tenant: str, req) -> dict:
        self.session_or_404(tenant, req.session_id)
        sid = req.session_id
        body = {"message": req.message, "mode": req.mode, "inject_fault": req.inject_fault, "kind": "chat"}
        scope = f"session:{sid}"
        try:
            self.vault.validate("user", req.message)
        except ValidationError as e:
            raise GatewayError(422, "validation_error", str(e))
        live, why = self.provider.live_status()
        if not live:
            raise GatewayError(503, "live_disabled", f"Live inference disabled: {why}")
        with self.lock(tenant, sid):
            self.preflight_budget()
            prior = self.idempotent(tenant, scope, req.request_id, body)
            if prior is not None:
                return prior
            self.repo.put_request(tenant, scope, req.request_id, {"body_hash": body_hash(body), "status": "started",
                                                                  "created_at": now_iso()})
            t0 = time.perf_counter()
            history = self.vault.history(tenant, sid, limit=100)
            user_row = self.vault.append(tenant, sid, [("user", req.message, {"request_id": req.request_id})])[0]
            outcome = self.run_optimized(tenant=tenant, sid=sid, history=history, message=req.message, mode=req.mode,
                                         request_id=req.request_id, arm="online", fault=req.inject_fault)
            if outcome.error:
                self.save_receipts(tenant, sid, outcome.receipts)
                self.repo.put_request(tenant, scope, req.request_id, {"body_hash": body_hash(body), "status": "failed",
                                                                      "error": outcome.error, "created_at": now_iso()})
                raise GatewayError(outcome.error["status"], outcome.error["code"], outcome.error["message"], outcome.receipts)
            asst = self.vault.append(tenant, sid, [("assistant", outcome.answer or "",
                                                    {"request_id": req.request_id, "mode_used": outcome.mode_used})])[0] \
                if (outcome.answer or "").strip() else None
            # Ledger update for the new user turn (after generation; it is already verbatim in this prompt).
            if not outcome.context.bypassed:
                sess = self.repo.get_session(tenant, sid) or {}
                if sess.get("ledger_through_seq", -1) < user_row["seq"]:
                    try:
                        ex = self.ledger.extract(tenant, sid, [user_row], request_id=req.request_id, arm="online")
                        outcome.receipts += ex["receipts"]
                        self.repo.update_session(tenant, sid, {"ledger_through_seq": user_row["seq"]})
                    except ProviderError as e:
                        if e.receipt:
                            outcome.receipts.append(e.receipt)
                        outcome.warnings.append(f"Fact extraction for this turn failed ({e}).")
            self.save_receipts(tenant, sid, outcome.receipts)
            s = summarize_receipts(outcome.receipts)
            net = (s["generation_tokens"] + s["overhead_tokens"]) if s["unknown_usage_calls"] == 0 else None
            if req.inject_fault:
                outcome.warnings.insert(0, "DELIBERATE FAULT INJECTION: first context selection dropped retrieved turns and pinned facts.")
            if outcome.context.full_input_estimate is not None:
                outcome.warnings.append("full_input_estimate is a local heuristic estimate of baseline input, not a measured baseline run.")
            resp = {
                "request_id": req.request_id, "session_id": sid, "answer": outcome.answer,
                "mode_used": outcome.mode_used, "context": outcome.context.model_dump(),
                "quality": outcome.quality.model_dump(),
                "usage": {"generation_tokens": s["generation_tokens"], "overhead_tokens": s["overhead_tokens"],
                          "embedding_tokens": s["embedding_tokens"], "net_total_tokens": net,
                          "estimated_cost_usd": s["estimated_cost_usd"] if s["cost_unknown_calls"] == 0 else None,
                          "receipts": outcome.receipts},
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "warnings": outcome.warnings,
                "turn_ids": {"user": user_row["id"], "assistant": asst["id"] if asst else None},
            }
            self.repo.put_request(tenant, scope, req.request_id, {"body_hash": body_hash(body), "status": "completed",
                                                                  "response": resp, "created_at": now_iso()})
            return resp

    def compare(self, tenant: str, req) -> dict:
        sess = self.session_or_404(tenant, req.session_id)
        sid = req.session_id
        body = {"message": req.message, "mode": req.mode, "inject_fault": req.inject_fault, "kind": "compare"}
        scope = f"compare:{sid}"
        try:
            self.vault.validate("user", req.message)
        except ValidationError as e:
            raise GatewayError(422, "validation_error", str(e))
        live, why = self.provider.live_status()
        if not live:
            raise GatewayError(503, "live_disabled", f"Live inference disabled: {why}")
        with self.lock(tenant, sid):
            self.preflight_budget()
            prior = self.idempotent(tenant, scope, req.request_id, body)
            if prior is not None:
                return prior
            self.repo.put_request(tenant, scope, req.request_id, {"body_hash": body_hash(body), "status": "started",
                                                                  "created_at": now_iso()})
            snapshot = self.vault.history(tenant, sid, limit=100)  # immutable canonical history snapshot
            result = self.compare_on_history(tenant, sid, snapshot, req.message, req.mode, req.request_id,
                                             fault=req.inject_fault)
            self.repo.put_request(tenant, scope, req.request_id, {"body_hash": body_hash(body), "status": "completed",
                                                                  "response": result, "created_at": now_iso()})
            return result

    def compare_on_history(self, tenant: str, sid: str, snapshot: list[dict], message: str, mode: str, request_id: str,
                           fault: str | None = None, json_schema: dict | None = None, max_output: int | None = None,
                           arms: tuple = ("full", "truncated", "optimized")) -> dict:
        warnings: list[str] = []
        outcomes: dict[str, ArmOutcome] = {}
        n = MODE_PARAMS.get(mode, MODE_PARAMS["balanced"])["recent"]
        if "full" in arms:
            outcomes["full"] = self.run_plain(asm=assemble_full(snapshot, message), arm="full", request_id=request_id,
                                              json_schema=json_schema, max_output=max_output, label_mode="full")
        if "truncated" in arms:
            outcomes["truncated"] = self.run_plain(asm=assemble_truncated(snapshot, message, n), arm="truncated",
                                                   request_id=request_id, json_schema=json_schema,
                                                   max_output=max_output, label_mode=f"last-{n}")
        prep_receipts: list[dict] = []
        prep = None
        if "optimized" in arms:
            t0 = time.perf_counter()
            prep = None
            if assemble_full(snapshot, message).estimate > self.s.bypass_history_tokens or mode == "full":
                prep = self.prepare(tenant, sid, snapshot, request_id)
                prep_receipts = prep["receipts"]
            o = self.run_optimized(tenant=tenant, sid=sid, history=snapshot, message=message, mode=mode,
                                   request_id=request_id, arm="optimized", fault=fault, json_schema=json_schema,
                                   max_output=max_output, prepared=prep)
            o.latency_ms = int((time.perf_counter() - t0) * 1000)  # includes preprocessing and retrieval
            outcomes["optimized"] = o
            if fault:
                o.warnings.insert(0, "DELIBERATE FAULT INJECTION on the optimized arm (first selection dropped retrieved turns and facts).")
        all_receipts = prep_receipts + [r for o in outcomes.values() for r in o.receipts]
        self.save_receipts(tenant, sid, all_receipts)
        savings = self.savings(tenant, sid, outcomes, prep_receipts)
        return {
            "request_id": request_id, "session_id": sid, "history_turns": len(snapshot),
            "canonical_history_ids": [t["id"] for t in snapshot], "message": message, "mode": mode,
            "arms": {k: v.to_dict() for k, v in outcomes.items()},
            "prep": {"receipts": prep_receipts, "summary": summarize_receipts(prep_receipts),
                     "warnings": (prep or {}).get("warnings", []) if "optimized" in arms else []},
            "savings": savings, "warnings": warnings,
            "note": "Answers are not appended to the canonical history. Full-context answer is a reference, not ground truth.",
        }

    def savings(self, tenant: str, sid: str, outcomes: dict[str, ArmOutcome], prep_receipts: list[dict]) -> dict:
        full = outcomes.get("full")
        opt = outcomes.get("optimized")
        if not full or not opt or full.error or opt.error:
            return {"available": False, "reason": "baseline or optimized arm missing/failed; savings unavailable (not zero)"}
        fs, os_ = summarize_receipts(full.receipts), summarize_receipts(opt.receipts)
        if fs["unknown_usage_calls"] or os_["unknown_usage_calls"]:
            return {"available": False, "reason": "some calls lack usage metadata; savings unavailable"}
        b = fs["generation_tokens"]
        o_req = os_["generation_tokens"] + os_["overhead_tokens"]
        prep = summarize_receipts(prep_receipts)
        # Amortise one-time prep for this session over actual measured optimized requests (no hypothetical traffic).
        session_receipts = self.repo.list_receipts(tenant, sid)
        session_prep = summarize_receipts([r for r in session_receipts if r.get("arm") == "ingest"])
        measured = {r["request_id"] for r in session_receipts
                    if r.get("arm") in ("optimized", "online") and r.get("purpose") in ("generation", "fallback_generation")}
        n_measured = max(1, len(measured))
        amort = session_prep["overhead_tokens"] / n_measured
        full_in = _sum(full.receipts, "input_tokens", {"generation"})
        opt_in = _sum(opt.receipts, "input_tokens", {"generation", "fallback_generation"})
        return {
            "available": True,
            "baseline_generation_tokens": b,
            "optimized_generation_tokens": os_["generation_tokens"],
            "optimized_request_overhead_tokens": os_["overhead_tokens"],
            "prep_overhead_tokens_this_request": prep["overhead_tokens"],
            "session_prep_overhead_tokens_total": session_prep["overhead_tokens"],
            "measured_optimized_requests_in_session": n_measured,
            "amortized_prep_overhead_tokens": round(amort, 2),
            "gross_input_reduction": net_savings(full_in, opt_in),
            "net_excluding_prep": net_savings(b, o_req),
            "net_with_amortized_prep": net_savings(b, round(o_req + amort)),
            "net_with_all_session_prep": net_savings(b, o_req + session_prep["overhead_tokens"]),
            "embedding_tokens": {"optimized_request": os_["embedding_tokens"], "prep_this_request": prep["embedding_tokens"],
                                 "note": "embedding tokens are not comparable generation units; reported separately, included in cost"},
            "cost_usd": {"full": fs["estimated_cost_usd"], "optimized_request": os_["estimated_cost_usd"],
                         "prep_this_request": prep["estimated_cost_usd"],
                         "unknown_cost_calls": fs["cost_unknown_calls"] + os_["cost_unknown_calls"] + prep["cost_unknown_calls"]},
        }

    def search(self, tenant: str, sid: str, query: str, limit: int, request_id: str) -> dict:
        self.session_or_404(tenant, sid)
        turns = self.vault.history(tenant, sid, limit=100)
        vecs = self.vectors(tenant, sid)
        qvec, receipts, warn = (None, [], None)
        if vecs:
            qvec, receipts, warn = self.query_vector(query, request_id, "search")
            self.save_receipts(tenant, sid, receipts)
        ranked = hybrid_rank(query, turns, qvec, vecs)[:limit]
        by_id = {t["id"]: t for t in turns}
        return {
            "retrieval_mode": "hybrid" if qvec is not None else "lexical (degraded)" if not vecs else "lexical (query embedding failed)",
            "results": [{"turn": by_id[r.turn_id], "score": r.score, "semantic_rank": r.semantic_rank,
                         "lexical_rank": r.lexical_rank, "cosine": r.cosine} for r in ranked],
            "receipts": receipts, "warnings": [warn] if warn else [],
        }

    def recall(self, tenant: str, sid: str, turn_ids: list[str]) -> dict:
        self.session_or_404(tenant, sid)
        turns = self.vault.get(tenant, sid, turn_ids)
        found = {t["id"] for t in turns}
        denied = [i for i in turn_ids if i not in found]
        if denied:
            raise GatewayError(404, "turn_not_found", "One or more turn IDs do not exist in this session (access denied).")
        return {"turns": turns}

    def delete_session(self, tenant: str, sid: str) -> dict:
        self.session_or_404(tenant, sid)
        with self.lock(tenant, sid):
            existed = self.repo.delete_session(tenant, sid)
        self.clear_caches(tenant, sid)
        return {"deleted": existed, "session_id": sid}
