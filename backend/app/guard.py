"""Deterministic integrity checks (pre-generation) and response checks (post-generation).

These checks detect specific, known failure modes. Passing them does NOT prove answer quality for open-ended
prose; such responses are reported as 'not_evaluated'.
"""
from __future__ import annotations

import re

from .assembler import TRUSTED_SYSTEM, Assembly
from .retrieval import is_referential
from .schemas import Check

_MISSING_INFO = re.compile(
    r"(haven'?t (mentioned|told|specified|shared)|not (been )?(mentioned|specified|provided)|"
    r"(don'?t|do not) (have|see) (any )?(information|details|context)|no (information|details|context) (about|on|regarding)|"
    r"could you (remind|tell) me|can you (remind|tell) me|aap ne (nahi|nahin) bataya|mujhe (nahi|nahin) pata|"
    r"maloom nahi|information nahi|معلوم نہیں|نہیں بتایا)",
    re.IGNORECASE,
)


def pre_checks(asm: Assembly, message: str, active_facts: list[dict], history_ids: set[str],
               weak_retrieval: bool) -> list[Check]:
    checks: list[Check] = []
    last = asm.messages[-1] if asm.messages else None
    checks.append(Check(name="current_message_unchanged",
                        passed=bool(last and last["role"] == "user" and last["content"] == message),
                        detail="latest user message is passed verbatim"))
    checks.append(Check(name="trusted_instructions_unchanged", passed=asm.system == TRUSTED_SYSTEM))
    pinned = set(asm.pinned_fact_ids)
    missing = [f["key"] for f in active_facts if f["id"] not in pinned]
    no_prov = [f["key"] for f in active_facts if f["source_turn_id"] not in history_ids]
    checks.append(Check(name="critical_facts_included", passed=not missing,
                        detail=("missing: " + ", ".join(missing)) if missing else f"{len(active_facts)} active/uncertain facts pinned"))
    checks.append(Check(name="fact_provenance_available", passed=not no_prov,
                        detail=("no stored source for: " + ", ".join(no_prov)) if no_prov else "all pinned facts link to stored raw turns"))
    ref = is_referential(message)
    detail = "weak retrieval scores (heuristic)" if weak_retrieval else "heuristic ok"
    if ref:
        detail += "; referential query (retrieval widened)"
    checks.append(Check(name="retrieval_confidence", passed=not weak_retrieval, detail=detail))
    return checks


def response_checks(answer: str, asm: Assembly) -> list[Check]:
    checks: list[Check] = []
    if not answer.strip():
        checks.append(Check(name="non_empty_answer", passed=False, detail="provider returned empty text"))
        return checks
    admits = bool(_MISSING_INFO.search(answer))
    if admits and asm.paged_out_ids:
        checks.append(Check(name="possible_retrieval_miss", passed=False,
                            detail="answer says information is missing while some history was paged out (heuristic)"))
    else:
        checks.append(Check(name="possible_retrieval_miss", passed=True, detail="heuristic; not proof of quality"))
    return checks


def failed(checks: list[Check]) -> list[Check]:
    return [c for c in checks if c.passed is False]


def json_answer_checks(parsed, expected_keys: list[str]) -> list[Check]:
    if not isinstance(parsed, dict):
        return [Check(name="json_schema", passed=False, detail="answer is not a JSON object")]
    missing = [k for k in expected_keys if k not in parsed]
    return [Check(name="json_schema", passed=not missing, detail=("missing keys: " + ", ".join(missing)) if missing else "all required keys present")]
