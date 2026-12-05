"""Validated environment configuration. No secret values are ever returned by /health."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

try:  # .env is optional; Cloud Run uses real env vars.
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except Exception:  # pragma: no cover
    pass


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    v = os.getenv(name)
    return int(v) if v not in (None, "") else default


def _float(name: str, default: float) -> float:
    v = os.getenv(name)
    return float(v) if v not in (None, "") else default


def _opt(name: str) -> str | None:
    v = os.getenv(name)
    return v.strip() if v and v.strip() else None


class Settings(BaseModel):
    app_env: str = "local"  # local | cloud
    project: str | None = None
    location: str = "global"
    run_region: str | None = None
    firestore_database: str = "(default)"
    storage_backend: str = "firestore"  # firestore | memory (memory = tests / offline UI work only)
    gemini_model: str | None = None
    gemini_embed_model: str | None = None
    embed_batch_size: int = 1
    embed_dimensions: int | None = None
    thinking_budget: int | None = None
    thinking_level: str | None = None

    ai_budget_usd: float = 2.75
    max_generation_calls: int = 100
    max_embed_calls: int = 150
    max_benchmark_cases: int = 10
    live_enabled: bool = False
    price_table_path: str = "./pricing.json"
    reservation_safety_margin: float = 1.5
    thinking_reserve_tokens: int = 2048

    api_keys: dict[str, str] = Field(default_factory=dict)  # key -> tenant
    operator_tenants: set[str] = Field(default_factory=set)  # tenants allowed to run paid comparison/admin ops
    allowed_origins: list[str] = Field(default_factory=list)

    recent_messages: int = 6
    retrieval_top_k: int = 5
    max_context_tokens: int = 12000
    max_output_tokens: int = 1024
    benchmark_output_tokens: int = 256
    max_recall_rounds: int = 2
    shadow_sample_rate: float = 0.0
    request_timeout_seconds: int = 30
    max_request_bytes: int = 1_000_000
    max_message_chars: int = 20_000
    bypass_history_tokens: int = 1500
    rate_limit_per_minute: int = 30
    max_concurrent_provider_calls: int = 2
    static_dir: str | None = None

    def is_operator(self, tenant: str) -> bool:
        if self.auth_disabled:
            return tenant == "local"
        return tenant in self.operator_tenants

    @property
    def auth_disabled(self) -> bool:
        return not self.api_keys and self.app_env == "local"


def load_settings() -> Settings:
    keys: dict[str, str] = {}
    operators: set[str] = set()
    single = _opt("APP_API_KEY")
    if single:
        keys[single] = _opt("APP_TENANT") or "demo"
        operators.add(keys[single])  # the primary key is the single operator of this MVP
    # Optional extra keys "key1:tenantA,key2:tenantB" (used to demonstrate tenant isolation).
    for pair in (os.getenv("APP_TENANT_KEYS") or "").split(","):
        if ":" in pair:
            k, t = pair.split(":", 1)
            if k.strip() and t.strip():
                keys[k.strip()] = t.strip()
    s = Settings(
        app_env=os.getenv("APP_ENV", "local"),
        project=_opt("GOOGLE_CLOUD_PROJECT"),
        location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        run_region=_opt("CLOUD_RUN_REGION"),
        firestore_database=os.getenv("FIRESTORE_DATABASE", "(default)"),
        storage_backend=os.getenv("STORAGE_BACKEND", "firestore"),
        gemini_model=_opt("GEMINI_MODEL"),
        gemini_embed_model=_opt("GEMINI_EMBED_MODEL"),
        embed_batch_size=_int("EMBED_BATCH_SIZE", 1),
        embed_dimensions=int(os.environ["EMBED_DIMENSIONS"]) if _opt("EMBED_DIMENSIONS") else None,
        thinking_budget=int(os.environ["GEMINI_THINKING_BUDGET"]) if _opt("GEMINI_THINKING_BUDGET") else None,
        thinking_level=_opt("GEMINI_THINKING_LEVEL"),
        ai_budget_usd=_float("APP_AI_BUDGET_USD", 2.75),
        max_generation_calls=_int("APP_MAX_GENERATION_CALLS", 100),
        max_embed_calls=_int("APP_MAX_EMBED_CALLS", 150),
        max_benchmark_cases=_int("APP_MAX_BENCHMARK_CASES", 10),
        live_enabled=_bool("APP_LIVE_ENABLED", False),
        price_table_path=os.getenv("PRICE_TABLE_PATH", "./pricing.json"),
        reservation_safety_margin=_float("RESERVATION_SAFETY_MARGIN", 1.5),
        thinking_reserve_tokens=_int("THINKING_RESERVE_TOKENS", 2048),
        api_keys=keys,
        operator_tenants=operators,
        allowed_origins=[o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
        recent_messages=_int("RECENT_MESSAGES", 6),
        retrieval_top_k=_int("RETRIEVAL_TOP_K", 5),
        max_context_tokens=_int("MAX_CONTEXT_TOKENS", 12000),
        max_output_tokens=_int("MAX_OUTPUT_TOKENS", 1024),
        benchmark_output_tokens=_int("BENCHMARK_OUTPUT_TOKENS", 256),
        max_recall_rounds=_int("MAX_RECALL_ROUNDS", 2),
        shadow_sample_rate=_float("SHADOW_SAMPLE_RATE", 0.0),
        request_timeout_seconds=_int("REQUEST_TIMEOUT_SECONDS", 30),
        max_request_bytes=_int("MAX_REQUEST_BYTES", 1_000_000),
        bypass_history_tokens=_int("BYPASS_HISTORY_TOKENS", 1500),
        rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 30),
        static_dir=_opt("STATIC_DIR"),
    )
    if s.app_env != "local" and not s.api_keys:
        raise RuntimeError("APP_API_KEY is required when APP_ENV is not 'local'.")
    return s


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
