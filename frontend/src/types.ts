export type Mode = "efficient" | "balanced" | "strict" | "full";

export interface Turn {
  id: string; seq: number; role: "user" | "assistant"; content: string;
  created_at: string; content_hash: string; metadata: Record<string, unknown>;
}
export interface FactValue { text?: string | null; amount?: number | null; unit?: string | null;
  operator?: string | null; polarity?: string | null; retracted?: boolean }
export interface Fact {
  id: string; key: string; value: FactValue; source_turn_id: string; source_quote: string;
  status: "active" | "superseded" | "uncertain"; supersedes_id: string | null; superseded_by_id: string | null;
  ambiguity: string | null; created_at: string;
}
export interface Receipt {
  id: string; request_id: string; arm: string; purpose: string; model: string | null;
  input_tokens: number | null; output_tokens: number | null; thinking_tokens: number | null;
  cached_tokens: number | null; total_tokens: number | null; billable_characters: number | null;
  latency_ms: number | null; estimated_cost_usd: number | null; reserved_usd: number | null;
  status: string; error: string | null; created_at: string;
}
export interface ContextInfo {
  recent_ids: string[]; retrieved_ids: string[]; pinned_fact_ids: string[]; paged_out_ids: string[];
  retrieval_mode: string; full_input_estimate: number | null; assembled_input_estimate: number | null;
  bypassed: boolean; bypass_reason: string | null;
}
export interface Check { name: string; passed: boolean | null; detail: string | null }
export interface Quality {
  checks: Check[]; status: string; fallback_used: boolean; reason: string | null;
  attempts: Record<string, unknown>[];
}
export interface ChatResponse {
  request_id: string; session_id: string; answer: string | null; mode_used: string;
  context: ContextInfo; quality: Quality;
  usage: { generation_tokens: number | null; overhead_tokens: number | null; embedding_tokens: number | null;
    net_total_tokens: number | null; estimated_cost_usd: number | null; receipts: Receipt[] };
  latency_ms: number | null; warnings: string[];
}
export interface Savings { net_saved: number | null; net_savings_pct: number | null }
export interface ArmUsage {
  generation_tokens: number; overhead_tokens: number; embedding_tokens: number; estimated_cost_usd: number;
  unknown_usage_calls: number; cost_unknown_calls: number; input_tokens: number | null; output_tokens: number | null;
}
export interface Arm {
  arm: string; answer: string | null; parsed: unknown; mode_used: string | null; context: ContextInfo;
  quality: Quality; usage: ArmUsage; receipts: Receipt[]; latency_ms: number | null;
  error: { code: string; message: string } | null; warnings: string[];
}
export interface CompareResponse {
  request_id: string; session_id: string; history_turns: number; message: string; mode: string;
  arms: Record<string, Arm>;
  prep: { receipts: Receipt[]; summary: ArmUsage };
  savings: Record<string, any>;
  warnings: string[]; note: string;
}
export interface Health {
  status: string;
  storage: { backend: string; ok: boolean; error: string | null; database: string };
  provider: { project_configured: boolean; location: string; model: string | null; embed_model: string | null;
    backend_ready: boolean; backend_error: string | null; live_enabled: boolean; live_reason: string | null;
    embeddings_enabled: boolean; embeddings_reason: string | null };
  pricing: { loaded: boolean; source: string | null; retrieved_at: string | null; models: string[] };
  auth: string;
}
export interface SessionDoc { session_id: string; created_at: string; mode: string; next_seq: number; title: string | null }
export interface FixtureCase { id: string; category: string; language: string; question: string;
  expected: Record<string, unknown>; critical_keys: string[]; notes: string; history_turns: number }
export interface Fixtures { default_cases: string[]; cases: FixtureCase[];
  demo: { history: { role: string; content: string }[]; suggested_message: string; suggested_fault_message: string; description: string } }
