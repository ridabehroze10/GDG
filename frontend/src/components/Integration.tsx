import type { Health } from "../types";

export default function Integration({ health }: { health: Health | null }) {
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return (
    <section className="panel">
      <h3>Integration</h3>
      <p>TokenEquity is a REST middleware in front of Gemini on Vertex AI. Your app sends user messages; the gateway stores them verbatim,
        assembles a smaller context (recent window + retrieved original turns + source-linked facts), checks it, and calls Gemini.</p>
      <h4>Endpoints</h4>
      <pre className="answer mono small">{`curl -X POST ${origin}/api/sessions -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{}'

curl -X POST ${origin}/api/chat -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \\
  -d '{"session_id":"<uuid>","message":"Bhai final plan banao, budget yaad rakhna","mode":"balanced","request_id":"<uuid>"}'

curl -X POST ${origin}/api/compare ...same body...      # full vs last-N vs TokenEquity, no history writes
GET  /api/memory/<session_id>   GET /api/facts/<session_id>   GET /api/stats/<session_id>
POST /api/memory/search {"session_id","query"}   POST /api/recall {"session_id","turn_ids":[...]}
POST /api/benchmark {"case_ids":["L01","L02"],"request_id":"<uuid>"}
DELETE /api/sessions/<session_id>   GET /health   GET /api/budget   POST /api/admin/kill`}</pre>
      <h4>Supported requests</h4>
      <ul>
        <li>Text-only user/assistant conversations. Tool calls, images and other roles are rejected (not silently optimised).</li>
        <li><code>request_id</code> is an idempotency key; reusing it with a different body returns 409.</li>
        <li>Short histories (below the bypass threshold) are sent in full with no embedding/extraction overhead.</li>
      </ul>
      <h4>Current configuration</h4>
      <pre className="answer mono small">{JSON.stringify(health?.provider ?? {}, null, 1)}{"\n"}pricing: {JSON.stringify(health?.pricing ?? {}, null, 1)}</pre>
      <h4>Limitations</h4>
      <ul>
        <li>Retrieval and fact extraction can miss information; checks detect only specific failure modes. Open-ended answers are reported as “not_evaluated”.</li>
        <li>Token estimates in the inspector are local heuristics; measured numbers come only from provider usage metadata.</li>
        <li>Savings are only measured by the compare/benchmark endpoints, which deliberately run a full-context baseline.</li>
        <li>The budget guard is application-level; it is not an account-wide hard cap and cannot see other project spend.</li>
        <li>Single Cloud Run instance; per-session write serialisation is in-process.</li>
      </ul>
    </section>
  );
}
