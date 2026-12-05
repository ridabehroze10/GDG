"""Test harness: in-memory repository + fake provider backend. No network, no billable calls.

Prices below are TEST-ONLY placeholders used to exercise arithmetic; they are not real Vertex AI prices.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("STORAGE_BACKEND", "memory")
os.environ.setdefault("APP_ENV", "local")
os.environ.pop("GOOGLE_CLOUD_PROJECT", None)
os.environ["PRICE_TABLE_PATH"] = "/nonexistent/pricing.json"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.accounting import PriceTable  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import MemoryRepository  # noqa: E402
from app.main import build_app_state, create_app  # noqa: E402

TEST_PRICES = {
    "currency": "USD", "source": "TEST ONLY - not real prices", "retrieved_at": "n/a",
    "models": {"fake-gen": {"input_per_1m": 1.0, "output_per_1m": 4.0},
               "fake-embed": {"input_per_1m": 0.1}},
}


def fake_vec(text: str, dims: int = 64) -> list[float]:
    v = np.zeros(dims, dtype=np.float32)
    for tok in re.findall(r"\w+", text.lower()):
        v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % dims] += 1.0
    return v.tolist()


class FakeBackend:
    """Deterministic stand-in for Gemini. `answer_fn(system, messages, schema)` can be overridden per test."""

    def __init__(self):
        self.gen_calls: list[dict] = []
        self.embed_calls: list[list[str]] = []
        self.answer_fn = None
        self.facts_fn = None
        self.fail_generate: Exception | None = None
        self.fail_embed: Exception | None = None

    def generate(self, model, system, messages, max_output, json_schema, thinking_budget, thinking_level):
        self.gen_calls.append({"system": system, "messages": messages, "schema": json_schema})
        if self.fail_generate:
            raise self.fail_generate
        if json_schema and "facts" in json_schema.get("properties", {}):
            payload = json.loads(messages[-1]["content"].split("\n", 1)[1])
            facts = self.facts_fn(payload) if self.facts_fn else []
            text = json.dumps({"facts": facts}, ensure_ascii=False)
        elif self.answer_fn:
            text = self.answer_fn(system, messages, json_schema)
        else:
            text = "OK: " + messages[-1]["content"][:40]
        inp = sum(len(m["content"]) for m in messages) // 4 + len(system) // 4
        out = max(1, len(text) // 4)
        return {"text": text, "usage": {"input_tokens": inp, "output_tokens": out, "thinking_tokens": None,
                                        "cached_tokens": None, "total_tokens": inp + out}, "finish_reason": "STOP"}

    def embed(self, model, texts, task_type, dims):
        self.embed_calls.append(list(texts))
        if self.fail_embed:
            raise self.fail_embed
        return {"vectors": [fake_vec(t) for t in texts], "input_tokens": sum(len(t) // 4 + 1 for t in texts),
                "billable_characters": None}


def make_settings(**kw) -> Settings:
    base = dict(app_env="local", storage_backend="memory", project="test-project", gemini_model="fake-gen",
                gemini_embed_model="fake-embed", embed_batch_size=50, live_enabled=True, bypass_history_tokens=300,
                rate_limit_per_minute=10_000)
    base.update(kw)
    return Settings(**base)


@pytest.fixture
def backend():
    return FakeBackend()


@pytest.fixture
def repo():
    return MemoryRepository()


@pytest.fixture
def state(backend, repo):
    return build_app_state(make_settings(), repo=repo, backend=backend, prices=PriceTable(TEST_PRICES))


@pytest.fixture
def client(state):
    from fastapi.testclient import TestClient

    return TestClient(create_app(state))


def simple_facts(payload):
    """A rule-based fake extractor: emits a fact only for recognised patterns, quoting exact text."""
    out = []
    for t in payload["turns"]:
        txt = t["text"]
        m = re.search(r"(budget(?: \w+)? \d+k PKR)", txt, re.IGNORECASE)
        if m:
            amt = float(re.search(r"(\d+)k", m.group(1)).group(1)) * 1000 if re.search(r"\d+k", m.group(1)) else None
            out.append({"key": "project_budget", "text": m.group(1), "amount": amt, "unit": "PKR", "operator": "max",
                        "polarity": "required", "source_turn_id": t["turn_id"], "source_quote": m.group(1),
                        "action": "upsert", "ambiguity": None})
        m = re.search(r"(no paid APIs)", txt, re.IGNORECASE)
        if m:
            out.append({"key": "paid_apis", "text": m.group(1), "amount": None, "unit": None, "operator": None,
                        "polarity": "prohibited", "source_turn_id": t["turn_id"], "source_quote": m.group(1),
                        "action": "upsert", "ambiguity": None})
    return out
