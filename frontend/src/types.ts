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

export interface Aggregate { cases: number; sum_baseline?: number; sum_optimized?: number; net_saved?: number;
  weighted_pct: number | null; median_pct?: number | null; min_pct?: number | null; max_pct?: number | null;
  negative_cases?: number; per_case_pct?: number[]; reason?: string }
export interface EvidenceCase {
  id: string; kind: string; category: string; language: string; history_turns: number | null;
  pass: Record<string, boolean | null>; error: Record<string, string>;
  baseline_tokens: number | null; optimized_tokens_incl_prep: number | null; optimized_tokens_excl_prep: number | null;
  prep_overhead_tokens: number; embedding_tokens: number;
  net_pct_incl_prep: number | null; net_pct_excl_prep: number | null;
  cost_full_usd: number | null; cost_optimized_incl_prep_usd: number | null;
  latency_ms: Record<string, number | null>; fallback_used: boolean; evidence_recall: number | null; run: string;
}
export interface CostBreakdown { cases: number; full_usd: number; answer_only_usd: number; answer_only_pct: number | null;
  fact_extraction_usd: number; history_embedding_usd: number; setup_usd: number; total_usd: number; total_pct: number | null }
export interface Evidence {
  source: string; exported_at: string; exported_from_commit: string; measured: boolean; model: string; embed_model: string;
  definition: string;
  per_arm: Record<string, { cases: number; errors: number; task_pass_final: number; task_pass_first_attempt: number;
    critical_correct: number; critical_total: number; input_tokens: number; generation_tokens: number;
    estimated_cost_usd: number; median_latency_ms: number | null; mean_latency_ms: number | null; fallbacks: number;
    unknown_usage_calls: number }>;
  savings: { cold_start_including_all_prep: Aggregate; cold_start_excluding_prep: Aggregate; cold_start_gross_input_reduction: Aggregate;
    warm_session_including_all_prep: Aggregate; warm_session_excluding_prep: Aggregate; embedding_tokens_total: number; definition: string };
  cost: Record<string, { full_usd: number; optimized_incl_prep_and_embeddings_usd: number; net_usd_saved: number; net_pct: number | null }>;
  cost_breakdown?: Record<string, CostBreakdown>;
  quality: { regressions_full_pass_optimized_fail: string[]; optimized_critical_failures: { id: string }[];
    mean_evidence_recall: number | null; mean_raw_turn_recall: number | null; fallback_rate_optimized: number | null;
    answer_disagreements_full_vs_optimized: string[] };
  cases: EvidenceCase[]; case_count: number; limitations: string[];
}
