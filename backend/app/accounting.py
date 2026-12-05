"""Pricing, conservative cost bounds, per-call receipts and net-savings arithmetic.

Prices are never invented: they come from an operator-maintained JSON price table with source and date.
If a model has no verified price, paid execution for that model is disabled (no speculative zero prices).
"""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import Any


class PricingError(Exception):
    pass


class PriceTable:
    def __init__(self, data: dict[str, Any] | None, path: str | None = None) -> None:
        import hashlib
        self.data = data or {}
        self.path = path
        digest = hashlib.sha256(json.dumps(self.data, sort_keys=True).encode()).hexdigest()[:12]
        self.version = f"{self.data.get('retrieved_at', 'none')}#{digest}" if self.data else None

    @classmethod
    def load(cls, path: str) -> "PriceTable":
        p = Path(path)
        if not p.is_absolute():
            p = (Path(__file__).resolve().parents[1] / path).resolve()
        if not p.exists():
            return cls(None, str(p))
        return cls(json.loads(p.read_text(encoding="utf-8")), str(p))

    @property
    def loaded(self) -> bool:
        return bool(self.data.get("models"))

    def meta(self) -> dict:
        return {
            "loaded": self.loaded,
            "currency": self.data.get("currency"),
            "source": self.data.get("source"),
            "retrieved_at": self.data.get("retrieved_at"),
            "version": self.version,
            "models": sorted((self.data.get("models") or {}).keys()),
            "valid_until": {m: e.get("valid_until") for m, e in (self.data.get("models") or {}).items() if e.get("valid_until")},
        }

    def model(self, model: str | None) -> dict | None:
        if not model:
            return None
        entry = (self.data.get("models") or {}).get(model)
        if not entry:
            return None
        return entry

    def require(self, model: str | None) -> dict:
        entry = self.model(model)
        if entry is None:
            raise PricingError(f"No verified price for model '{model}'. Paid execution disabled until the operator adds it to the price table.")
        if (self.data.get("currency") or "").upper() != "USD":
            raise PricingError("Price table currency must be USD for the budget guard.")
        valid_until = entry.get("valid_until")
        if valid_until and date.today().isoformat() > valid_until:
            raise PricingError(f"Verified price for '{model}' expired on {valid_until}; operator must re-verify pricing.")
        for k in ("input_per_1m", "output_per_1m", "per_1k_characters"):
            if k in entry and (entry[k] is None or entry[k] <= 0):
                raise PricingError(f"Price '{k}' for '{model}' is missing or non-positive; refusing speculative pricing.")
        return entry

    # ----- generation
    def generation_upper_bound(self, model: str, input_tokens_upper: int, max_output: int, thinking_reserve: int,
                               margin: float) -> float:
        p = self.require(model)
        inp = p["input_per_1m"]
        out = p["output_per_1m"]
        # Some models price long prompts higher; use the highest tier as the bound when declared.
        inp = max(inp, p.get("input_per_1m_long", inp))
        out = max(out, p.get("output_per_1m_long", out))
        cost = (input_tokens_upper * inp + (max_output + thinking_reserve) * out) / 1_000_000
        return round(cost * margin, 8)

    def generation_cost(self, model: str, usage: dict) -> float | None:
        p = self.model(model)
        if p is None:
            return None
        prompt = usage.get("input_tokens")
        out = usage.get("output_tokens")
        if prompt is None or out is None:
            return None
        thinking = usage.get("thinking_tokens") or 0
        cached = usage.get("cached_tokens") or 0
        threshold = p.get("long_context_threshold")
        long_ctx = threshold is not None and prompt > threshold
        inp_rate = p.get("input_per_1m_long", p["input_per_1m"]) if long_ctx else p["input_per_1m"]
        out_rate = p.get("output_per_1m_long", p["output_per_1m"]) if long_ctx else p["output_per_1m"]
        cached_rate = p.get("cached_input_per_1m", inp_rate)
        # cached tokens are a subset of prompt tokens; never count them twice
        cost = ((prompt - cached) * inp_rate + cached * cached_rate + (out + thinking) * out_rate) / 1_000_000
        return round(cost, 8)

    # ----- embeddings
    def embedding_upper_bound(self, model: str, texts: list[str], margin: float) -> float:
        p = self.require(model)
        chars = sum(len(t) for t in texts)
        if "input_per_1m" in p:  # token-priced
            return round(chars * p["input_per_1m"] / 1_000_000 * margin, 8)  # 1 token/char upper bound
        if "per_1k_characters" in p:
            return round(chars / 1000 * p["per_1k_characters"] * margin, 8)
        raise PricingError(f"Embedding price for '{model}' has no recognised unit.")

    def embedding_cost(self, model: str, tokens: int | None, billable_chars: int | None) -> float | None:
        p = self.model(model)
        if p is None:
            return None
        if "input_per_1m" in p and tokens is not None:
            return round(tokens * p["input_per_1m"] / 1_000_000, 8)
        if "per_1k_characters" in p and billable_chars is not None:
            return round(billable_chars / 1000 * p["per_1k_characters"], 8)
        return None


# ----- token estimates (labelled as estimates everywhere they appear)
def estimate_tokens(text: str) -> int:
    """Heuristic estimate: ~4 chars/token for Latin script, ~2 for others. Not provider-measured."""
    if not text:
        return 0
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    other = len(text) - ascii_chars
    return math.ceil(ascii_chars / 4 + other / 2)


def upper_bound_tokens(text: str) -> int:
    """Conservative upper bound used for budget reservations: one token per character, plus framing."""
    return len(text) + 64


def summarize_receipts(receipts: list[dict]) -> dict:
    """Aggregate receipts into comparable units. Missing usage stays missing."""
    seen: set = set()
    deduped = []
    for r in receipts:  # a duplicated receipt (same id) is counted once
        rid = r.get("id")
        if rid is not None and rid in seen:
            continue
        seen.add(rid)
        deduped.append(r)
    receipts = deduped
    gen_purposes = {"generation", "fallback_generation", "recall_generation", "shadow_generation"}
    overhead_gen_purposes = {"fact_extraction", "probe", "judge"}
    out = {
        "generation_tokens": 0, "overhead_tokens": 0, "embedding_tokens": 0,
        "estimated_cost_usd": 0.0, "calls": len(receipts), "unknown_usage_calls": 0, "cost_unknown_calls": 0,
    }
    for r in receipts:
        tot = r.get("total_tokens")
        if r.get("purpose") == "embedding":
            if r.get("input_tokens") is None:
                out["unknown_usage_calls"] += 1
            else:
                out["embedding_tokens"] += r["input_tokens"]
        elif tot is None:
            out["unknown_usage_calls"] += 1
        elif r.get("purpose") in gen_purposes:
            out["generation_tokens"] += tot
        elif r.get("purpose") in overhead_gen_purposes:
            out["overhead_tokens"] += tot
        c = r.get("estimated_cost_usd")
        if c is None:
            out["cost_unknown_calls"] += 1
        else:
            out["estimated_cost_usd"] += c
    out["estimated_cost_usd"] = round(out["estimated_cost_usd"], 8)
    return out


def net_savings(baseline_tokens: int | None, optimized_tokens: int | None) -> dict:
    if baseline_tokens is None or optimized_tokens is None or baseline_tokens <= 0:
        return {"net_saved": None, "net_savings_pct": None}
    saved = baseline_tokens - optimized_tokens
    return {"net_saved": saved, "net_savings_pct": round(100 * saved / baseline_tokens, 2)}


def aggregate_savings(pairs: list[tuple[int | None, int | None]]) -> dict:
    """Weighted aggregate (sum(B)-sum(O))/sum(B) plus per-case distribution. Any unknown -> aggregate unavailable."""
    import statistics

    if not pairs:
        return {"cases": 0, "weighted_pct": None, "reason": "no cases"}
    if any(b is None or o is None for b, o in pairs):
        return {"cases": len(pairs), "weighted_pct": None, "reason": "usage unknown for at least one case",
                "unknown_cases": sum(1 for b, o in pairs if b is None or o is None)}
    sb, so = sum(b for b, _ in pairs), sum(o for _, o in pairs)
    per = [round(100 * (b - o) / b, 2) for b, o in pairs if b > 0]
    return {
        "cases": len(pairs), "sum_baseline": sb, "sum_optimized": so, "net_saved": sb - so,
        "weighted_pct": round(100 * (sb - so) / sb, 2) if sb > 0 else None,
        "per_case_pct": per, "median_pct": statistics.median(per) if per else None,
        "min_pct": min(per) if per else None, "max_pct": max(per) if per else None,
        "negative_cases": sum(1 for p in per if p < 0), "zero_baseline_cases": sum(1 for b, _ in pairs if b <= 0),
    }
