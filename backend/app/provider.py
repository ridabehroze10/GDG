"""Provider adapter. The rest of the app never imports google-genai objects.

MeteredProvider wraps a backend with the P0 budget circuit breaker:
  reserve conservative upper bound (Firestore txn) -> call -> settle with reported usage -> emit receipt.
Every call, including failures, yields a receipt. No silent retries, no silent model switching.
"""
from __future__ import annotations

import json
import re
import threading
import time
import contextvars
from dataclasses import dataclass, field
from typing import Any

from .accounting import PriceTable, PricingError, upper_bound_tokens
from .db import BudgetRejected, Repository, new_id, now_iso


# Per-request accounting context (run/case IDs) attached to every receipt without threading it through callers.
CALL_CONTEXT: contextvars.ContextVar[dict] = contextvars.ContextVar("te_call_context", default={})


class ProviderError(Exception):
    def __init__(self, message: str, receipt: dict | None = None, kind: str = "provider_error") -> None:
        super().__init__(message)
        self.receipt = receipt
        self.kind = kind


class LiveDisabled(ProviderError):
    pass


@dataclass
class GenResult:
    text: str
    usage: dict
    latency_ms: int
    receipt: dict
    parsed: Any = None


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    receipts: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- backends
class GeminiBackend:
    """google-genai (v3.x) against Vertex AI / Gemini Enterprise Agent Platform using ADC."""

    def __init__(self, project: str, location: str, timeout_s: int) -> None:
        from google import genai
        from google.genai import types

        self.types = types
        self.client = genai.Client(
            enterprise=True, project=project, location=location,
            http_options=types.HttpOptions(timeout=timeout_s * 1000,
                                           retry_options=types.HttpRetryOptions(attempts=1)),
        )

    def _contents(self, messages: list[dict]):
        t = self.types
        contents: list = []
        for m in messages:
            role = "model" if m["role"] == "assistant" else "user"
            part = t.Part(text=m["content"])
            if contents and contents[-1].role == role:
                contents[-1].parts.append(part)  # merge consecutive same-role turns, order preserved
            else:
                contents.append(t.Content(role=role, parts=[part]))
        return contents

    def generate(self, model: str, system: str, messages: list[dict], max_output: int,
                 json_schema: dict | None, thinking_budget: int | None, thinking_level: str | None) -> dict:
        t = self.types
        cfg: dict[str, Any] = dict(system_instruction=system, max_output_tokens=max_output, temperature=0.0)
        if json_schema is not None:
            cfg["response_mime_type"] = "application/json"
            cfg["response_json_schema"] = json_schema
        if thinking_budget is not None:
            cfg["thinking_config"] = t.ThinkingConfig(thinking_budget=thinking_budget)
        elif thinking_level:
            cfg["thinking_config"] = t.ThinkingConfig(thinking_level=thinking_level)
        resp = self.client.models.generate_content(model=model, contents=self._contents(messages),
                                                   config=t.GenerateContentConfig(**cfg))
        u = resp.usage_metadata
        raw_usage = u.model_dump(mode="json", exclude_none=True) if u is not None else None
        usage = {
            "input_tokens": getattr(u, "prompt_token_count", None) if u else None,
            "output_tokens": getattr(u, "candidates_token_count", None) if u else None,
            "thinking_tokens": getattr(u, "thoughts_token_count", None) if u else None,
            "cached_tokens": getattr(u, "cached_content_token_count", None) if u else None,
            "total_tokens": getattr(u, "total_token_count", None) if u else None,
        }
        if usage["output_tokens"] is None and usage["total_tokens"] is not None and usage["input_tokens"] is not None:
            usage["output_tokens"] = 0  # provider omits candidates count when the model produced no text
        finish = None
        try:
            finish = str(resp.candidates[0].finish_reason) if resp.candidates else None
        except Exception:
            pass
        return {"text": resp.text or "", "usage": usage, "finish_reason": finish, "raw_usage": raw_usage}

    def embed(self, model: str, texts: list[str], task_type: str, dims: int | None) -> dict:
        t = self.types
        cfg: dict[str, Any] = {"task_type": task_type}
        if dims:
            cfg["output_dimensionality"] = dims
        # One Content per text: multimodal embedding models otherwise aggregate a list of parts into ONE vector.
        contents = [t.Content(role="user", parts=[t.Part(text=x)]) for x in texts]
        resp = self.client.models.embed_content(model=model, contents=contents, config=t.EmbedContentConfig(**cfg))
        vectors, tokens = [], 0
        tokens_known = True
        for e in resp.embeddings or []:
            vectors.append(list(e.values or []))
            tc = getattr(getattr(e, "statistics", None), "token_count", None)
            if tc is None:
                tokens_known = False
            else:
                tokens += int(tc)
        um = getattr(resp, "usage_metadata", None)
        if not tokens_known and um is not None and getattr(um, "prompt_token_count", None) is not None:
            tokens, tokens_known = int(um.prompt_token_count), True
        billable = getattr(getattr(resp, "metadata", None), "billable_character_count", None)
        raw_usage = um.model_dump(mode="json", exclude_none=True) if um is not None else None
        return {"vectors": vectors, "input_tokens": tokens if tokens_known else None, "billable_characters": billable,
                "raw_usage": raw_usage}


# --------------------------------------------------------------------------- metered wrapper
class MeteredProvider:
    def __init__(self, backend, repo: Repository, prices: PriceTable, settings) -> None:
        self.backend = backend
        self.repo = repo
        self.prices = prices
        self.s = settings
        self._sem = threading.BoundedSemaphore(settings.max_concurrent_provider_calls)

    # ----- status
    def live_status(self) -> tuple[bool, str | None]:
        if not self.s.live_enabled:
            return False, "APP_LIVE_ENABLED is false (operator kill switch)."
        if self.backend is None:
            return False, "Provider backend not configured (missing project or credentials)."
        if not self.s.gemini_model:
            return False, "GEMINI_MODEL not configured."
        try:
            self.prices.require(self.s.gemini_model)
        except PricingError as e:
            return False, str(e)
        return True, None

    def embeddings_available(self) -> tuple[bool, str | None]:
        ok, why = self.live_status()
        if not ok:
            return ok, why
        if not self.s.gemini_embed_model:
            return False, "GEMINI_EMBED_MODEL not configured."
        try:
            self.prices.require(self.s.gemini_embed_model)
        except PricingError as e:
            return False, str(e)
        return True, None

    def _receipt(self, request_id, arm, purpose, model, usage, latency_ms, cost, reserved, status="ok", error=None,
                 parent_call_id=None, raw_usage=None):
        ctx = CALL_CONTEXT.get()
        missing = usage.get("total_tokens") is None and usage.get("input_tokens") is None and usage.get("billable_characters") is None
        return {
            "run_id": ctx.get("run_id", request_id), "case_id": ctx.get("case_id"), "parent_call_id": parent_call_id,
            "price_version": self.prices.version, "usage_missing": missing, "raw_usage": raw_usage,
            "id": new_id(), "request_id": request_id, "arm": arm, "purpose": purpose, "model": model,
            "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
            "thinking_tokens": usage.get("thinking_tokens"), "cached_tokens": usage.get("cached_tokens"),
            "total_tokens": usage.get("total_tokens"), "billable_characters": usage.get("billable_characters"),
            "latency_ms": latency_ms, "estimated_cost_usd": cost, "reserved_usd": reserved,
            "status": status, "error": error, "created_at": now_iso(),
        }

    # ----- generation
    def generate(self, *, system: str, messages: list[dict], request_id: str, arm: str, purpose: str = "generation",
                 max_output: int | None = None, json_schema: dict | None = None,
                 thinking_level: str | None = None, parent_call_id: str | None = None) -> GenResult:
        """thinking_level overrides the configured level for this call only (used for overhead calls such as
        fact extraction; compared arms always use the configured settings)."""
        ok, why = self.live_status()
        if not ok:
            raise LiveDisabled(why or "live disabled", kind="live_disabled")
        model = self.s.gemini_model
        max_output = max_output or self.s.max_output_tokens
        prompt_text = system + "".join(m["content"] for m in messages) + (json.dumps(json_schema) if json_schema else "")
        thinking_reserve = self.s.thinking_budget if self.s.thinking_budget is not None else self.s.thinking_reserve_tokens
        upper = self.prices.generation_upper_bound(model, upper_bound_tokens(prompt_text) + 16 * len(messages),
                                                   max_output, thinking_reserve, self.s.reservation_safety_margin)
        try:
            self.repo.budget_reserve(upper, "generation", self.s.ai_budget_usd, self.s.max_generation_calls,
                                     self.s.max_embed_calls)
        except BudgetRejected as e:
            raise ProviderError(f"Budget circuit breaker: {e}", kind="budget_rejected") from e
        t0 = time.perf_counter()
        with self._sem:
            try:
                tb = None if thinking_level else self.s.thinking_budget
                raw = self.backend.generate(model, system, messages, max_output, json_schema,
                                            tb, thinking_level or self.s.thinking_level)
            except Exception as e:  # unknown usage: keep conservative reservation as spend
                latency = int((time.perf_counter() - t0) * 1000)
                self.repo.budget_settle(upper, None)
                rec = self._receipt(request_id, arm, purpose, model, {}, latency, None, upper, "error",
                                    _safe_error(e), parent_call_id=parent_call_id)
                raise ProviderError(f"Generation failed: {_safe_error(e)}", rec, kind=_error_kind(e)) from e
        latency = int((time.perf_counter() - t0) * 1000)
        usage = raw["usage"]
        cost = self.prices.generation_cost(model, usage)
        self.repo.budget_settle(upper, cost)
        status = "ok" if usage.get("total_tokens") is not None else "unknown_usage"
        rec = self._receipt(request_id, arm, purpose, model, usage, latency, cost, upper, status,
                            parent_call_id=parent_call_id, raw_usage=raw.get("raw_usage"))
        parsed = None
        if json_schema is not None:
            try:
                parsed = json.loads(raw["text"])
            except Exception:
                parsed = None
        return GenResult(raw["text"], usage, latency, rec, parsed)

    # ----- embeddings
    def embed(self, texts: list[str], *, request_id: str, arm: str, task_type: str = "RETRIEVAL_DOCUMENT") -> EmbedResult:
        ok, why = self.embeddings_available()
        if not ok:
            raise LiveDisabled(why or "embeddings unavailable", kind="live_disabled")
        model = self.s.gemini_embed_model
        result = EmbedResult(vectors=[])
        bs = max(1, self.s.embed_batch_size)
        for i in range(0, len(texts), bs):
            chunk = texts[i:i + bs]
            upper = self.prices.embedding_upper_bound(model, chunk, self.s.reservation_safety_margin)
            try:
                self.repo.budget_reserve(upper, "embedding", self.s.ai_budget_usd, self.s.max_generation_calls,
                                         self.s.max_embed_calls)
            except BudgetRejected as e:
                err = ProviderError(f"Budget circuit breaker: {e}", kind="budget_rejected")
                err.partial = result  # type: ignore[attr-defined]
                raise err from e
            t0 = time.perf_counter()
            with self._sem:
                try:
                    raw = self.backend.embed(model, chunk, task_type, self.s.embed_dimensions)
                except Exception as e:
                    latency = int((time.perf_counter() - t0) * 1000)
                    self.repo.budget_settle(upper, None)
                    rec = self._receipt(request_id, arm, "embedding", model, {}, latency, None, upper, "error",
                                        _safe_error(e))
                    result.receipts.append(rec)
                    err = ProviderError(f"Embedding failed: {_safe_error(e)}", rec, kind=_error_kind(e))
                    err.partial = result  # type: ignore[attr-defined]
                    raise err from e
            latency = int((time.perf_counter() - t0) * 1000)
            if len(raw["vectors"]) != len(chunk):
                cost = self.prices.embedding_cost(model, raw.get("input_tokens"), raw.get("billable_characters"))
                self.repo.budget_settle(upper, cost)
                rec = self._receipt(request_id, arm, "embedding", model,
                                    {"input_tokens": raw.get("input_tokens"), "total_tokens": raw.get("input_tokens")},
                                    latency, cost, upper, "error",
                                    f"expected {len(chunk)} vectors, got {len(raw['vectors'])}")
                result.receipts.append(rec)
                err = ProviderError("Embedding response size mismatch", rec, kind="provider_error")
                err.partial = result  # type: ignore[attr-defined]
                raise err
            cost = self.prices.embedding_cost(model, raw.get("input_tokens"), raw.get("billable_characters"))
            self.repo.budget_settle(upper, cost)
            usage = {"input_tokens": raw.get("input_tokens"), "total_tokens": raw.get("input_tokens"),
                     "billable_characters": raw.get("billable_characters")}
            status = "ok" if raw.get("input_tokens") is not None or raw.get("billable_characters") is not None else "unknown_usage"
            result.receipts.append(self._receipt(request_id, arm, "embedding", model, usage, latency, cost, upper, status,
                                                 raw_usage=raw.get("raw_usage")))
            result.vectors.extend(raw["vectors"])
        return result


def _safe_error(e: Exception) -> str:
    """Short, non-secret error description (no stack traces, no prompt text)."""
    name = type(e).__name__
    code = getattr(e, "code", None) or getattr(e, "status_code", None)
    msg = str(getattr(e, "message", "") or "")[:200]
    msg = re.sub(r"projects/[^/\s`'\"]+", "projects/<redacted>", msg)
    return f"{name}{f' {code}' if code else ''}{': ' + msg if msg else ''}"


def _error_kind(e: Exception) -> str:
    code = getattr(e, "code", None) or getattr(e, "status_code", None)
    if code == 429:
        return "rate_limited"
    if "timeout" in type(e).__name__.lower() or code in (408, 504):
        return "timeout"
    if code in (401, 403):
        return "permission_denied"
    if code == 404:
        return "model_not_found"
    return "provider_error"


def make_backend(settings):
    if not settings.project:
        return None
    try:
        return GeminiBackend(settings.project, settings.location, settings.request_timeout_seconds)
    except Exception:
        return None
