"""API and internal contracts. Null means 'unavailable', never zero by assumption."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Role = Literal["user", "assistant"]
Mode = Literal["efficient", "balanced", "strict", "full"]


class Turn(BaseModel):
    id: str
    seq: int
    role: Role
    content: str
    created_at: str
    content_hash: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class Fact(BaseModel):
    id: str
    key: str
    value: Any
    source_turn_id: str
    source_quote: str
    status: Literal["active", "superseded", "uncertain"] = "active"
    supersedes_id: str | None = None
    superseded_by_id: str | None = None
    ambiguity: str | None = None
    created_at: str


class Receipt(BaseModel):
    id: str
    request_id: str
    arm: str  # online | full | truncated | optimized | ingest | benchmark:<case>:<arm>
    purpose: str  # generation | fact_extraction | embedding | fallback_generation | count | ...
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    cached_tokens: int | None = None
    total_tokens: int | None = None
    billable_characters: int | None = None
    latency_ms: int | None = None
    estimated_cost_usd: float | None = None
    reserved_usd: float | None = None
    status: Literal["ok", "error", "unknown_usage"] = "ok"
    error: str | None = None
    created_at: str


class SessionCreate(BaseModel):
    mode: Mode = "balanced"
    title: str | None = Field(default=None, max_length=200)


class SessionOut(BaseModel):
    session_id: str
    created_at: str
    mode: str
    next_seq: int
    title: str | None = None


class ChatRequest(BaseModel):
    session_id: str
    message: str = Field(min_length=1, max_length=20_000)
    mode: Mode = "balanced"
    request_id: str = Field(min_length=8, max_length=100)
    inject_fault: Literal["retrieval_miss"] | None = None  # deliberate, labeled fault injection for demos


class AppendRequest(BaseModel):
    """Append a scripted history without generation (fixture loading). No billable calls."""
    session_id: str
    turns: list[dict[str, str]] = Field(min_length=1, max_length=200)
    request_id: str = Field(min_length=8, max_length=100)


class CompareRequest(BaseModel):
    session_id: str
    message: str = Field(min_length=1, max_length=20_000)
    mode: Mode = "balanced"
    request_id: str = Field(min_length=8, max_length=100)
    inject_fault: Literal["retrieval_miss"] | None = None


class SearchRequest(BaseModel):
    session_id: str
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)


class RecallRequest(BaseModel):
    session_id: str
    turn_ids: list[str] = Field(min_length=1, max_length=5)


class BenchmarkRequest(BaseModel):
    case_ids: list[str] = Field(min_length=1, max_length=25)
    request_id: str = Field(min_length=8, max_length=100)
    arms: list[Literal["full", "truncated", "optimized"]] = Field(default_factory=lambda: ["full", "truncated", "optimized"])


class ContextInfo(BaseModel):
    recent_ids: list[str] = Field(default_factory=list)
    retrieved_ids: list[str] = Field(default_factory=list)
    pinned_fact_ids: list[str] = Field(default_factory=list)
    paged_out_ids: list[str] = Field(default_factory=list)
    retrieval_mode: str = "none"
    full_input_estimate: int | None = None
    assembled_input_estimate: int | None = None
    bypassed: bool = False
    bypass_reason: str | None = None


class Check(BaseModel):
    name: str
    passed: bool | None  # None = not evaluated
    detail: str | None = None


class QualityInfo(BaseModel):
    checks: list[Check] = Field(default_factory=list)
    status: Literal["passed", "failed", "not_evaluated", "uncertain"] = "not_evaluated"
    fallback_used: bool = False
    reason: str | None = None
    attempts: list[dict[str, Any]] = Field(default_factory=list)


class UsageInfo(BaseModel):
    generation_tokens: int | None = None
    overhead_tokens: int | None = None
    embedding_tokens: int | None = None
    net_total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    receipts: list[Receipt] = Field(default_factory=list)


class ChatResponse(BaseModel):
    request_id: str
    session_id: str
    answer: str | None
    mode_used: str
    context: ContextInfo
    quality: QualityInfo
    usage: UsageInfo
    latency_ms: int | None = None
    warnings: list[str] = Field(default_factory=list)
