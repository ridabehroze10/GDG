"""Persistence: Firestore repository (live) and an in-memory repository (unit tests / offline UI work only).

Layout under tenants/{tenant_id}: sessions/{sid}/{turns,embeddings,facts,receipts,requests}.
Budget state lives at budget/current and is shared by ALL sessions/tenants of this deployment.
"""
from __future__ import annotations

import copy
import hashlib
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

import numpy as np


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex


class BudgetRejected(Exception):
    pass


class Repository:
    """Interface. All methods are tenant-scoped; tenant comes from server-side auth, never the client."""

    # sessions
    def create_session(self, tenant: str, mode: str, title: str | None) -> dict: ...
    def get_session(self, tenant: str, sid: str) -> dict | None: ...
    def list_sessions(self, tenant: str, limit: int = 50) -> list[dict]: ...
    def update_session(self, tenant: str, sid: str, fields: dict) -> None: ...
    def delete_session(self, tenant: str, sid: str) -> bool: ...
    # turns
    def append_turns(self, tenant: str, sid: str, turns: list[dict]) -> list[dict]: ...
    def list_turns(self, tenant: str, sid: str, limit: int | None = None, after_seq: int = -1) -> list[dict]: ...
    # embeddings
    def put_embeddings(self, tenant: str, sid: str, rows: list[dict]) -> None: ...
    def list_embeddings(self, tenant: str, sid: str, model: str) -> list[dict]: ...
    # facts
    def put_fact(self, tenant: str, sid: str, fact: dict) -> None: ...
    def list_facts(self, tenant: str, sid: str) -> list[dict]: ...
    # receipts
    def add_receipt(self, tenant: str, sid: str, receipt: dict) -> None: ...
    def list_receipts(self, tenant: str, sid: str) -> list[dict]: ...
    # idempotency
    def get_request(self, tenant: str, scope: str, request_id: str) -> dict | None: ...
    def put_request(self, tenant: str, scope: str, request_id: str, record: dict) -> None: ...
    # budget
    def budget_get(self) -> dict: ...
    def budget_reserve(self, upper_usd: float, kind: str, cap_usd: float, max_gen: int, max_embed: int) -> dict: ...
    def budget_settle(self, reserved_usd: float, actual_usd: float | None) -> dict: ...
    def budget_set_enabled(self, enabled: bool) -> dict: ...
    def ping(self) -> bool: ...


def _budget_default() -> dict:
    return {
        "reserved_usd": 0.0,
        "settled_usd": 0.0,
        "unreconciled_usd": 0.0,
        "generation_calls": 0,
        "embedding_calls": 0,
        "enabled": True,
        "updated_at": now_iso(),
    }


def _apply_reserve(state: dict, upper_usd: float, kind: str, cap_usd: float, max_gen: int, max_embed: int) -> dict:
    if not state.get("enabled", True):
        raise BudgetRejected("Kill switch is engaged (budget/current.enabled=false).")
    if upper_usd is None or upper_usd < 0:
        raise BudgetRejected("No defensible cost bound for this call.")
    if kind == "generation" and state["generation_calls"] >= max_gen:
        raise BudgetRejected(f"Generation call limit reached ({max_gen}).")
    if kind == "embedding" and state["embedding_calls"] >= max_embed:
        raise BudgetRejected(f"Embedding call limit reached ({max_embed}).")
    committed = state["reserved_usd"] + state["settled_usd"]
    if committed + upper_usd > cap_usd:
        raise BudgetRejected(
            f"AI budget cap would be exceeded: committed ${committed:.4f} + upper bound ${upper_usd:.4f} > cap ${cap_usd:.2f}."
        )
    state["reserved_usd"] += upper_usd
    if kind == "generation":
        state["generation_calls"] += 1
    else:
        state["embedding_calls"] += 1
    state["updated_at"] = now_iso()
    return state


def _apply_settle(state: dict, reserved_usd: float, actual_usd: float | None) -> dict:
    state["reserved_usd"] = max(0.0, state["reserved_usd"] - reserved_usd)
    if actual_usd is None:
        # Unknown usage: keep the conservative reservation as spend until reconciled.
        state["settled_usd"] += reserved_usd
        state["unreconciled_usd"] = state.get("unreconciled_usd", 0.0) + reserved_usd
    else:
        state["settled_usd"] += actual_usd
    state["updated_at"] = now_iso()
    return state


# --------------------------------------------------------------------------- in-memory
class MemoryRepository(Repository):
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.tenants: dict[str, dict] = {}
        self.budget = _budget_default()
        self.requests: dict[tuple, dict] = {}

    def _sessions(self, tenant: str) -> dict:
        return self.tenants.setdefault(tenant, {})

    def ping(self) -> bool:
        return True

    def create_session(self, tenant, mode, title):
        with self._lock:
            sid = str(uuid.uuid4())
            doc = {"session_id": sid, "created_at": now_iso(), "mode": mode, "next_seq": 0, "owner": tenant,
                   "revision": 0, "title": title}
            self._sessions(tenant)[sid] = {"doc": doc, "turns": [], "embeddings": {}, "facts": {}, "receipts": []}
            return copy.deepcopy(doc)

    def get_session(self, tenant, sid):
        s = self._sessions(tenant).get(sid)
        return copy.deepcopy(s["doc"]) if s else None

    def list_sessions(self, tenant, limit=50):
        docs = [copy.deepcopy(s["doc"]) for s in self._sessions(tenant).values()]
        return sorted(docs, key=lambda d: d["created_at"], reverse=True)[:limit]

    def update_session(self, tenant, sid, fields):
        with self._lock:
            self._sessions(tenant)[sid]["doc"].update(fields)

    def delete_session(self, tenant, sid):
        with self._lock:
            existed = self._sessions(tenant).pop(sid, None) is not None
            for k in [k for k in self.requests if k[0] == tenant and k[1].split(":", 1)[-1] == sid]:
                del self.requests[k]
            return existed

    def append_turns(self, tenant, sid, turns):
        with self._lock:
            s = self._sessions(tenant)[sid]
            out = []
            for t in turns:
                seq = s["doc"]["next_seq"]
                s["doc"]["next_seq"] = seq + 1
                row = {"id": new_id(), "seq": seq, "created_at": now_iso(), **t}
                s["turns"].append(row)
                out.append(copy.deepcopy(row))
            s["doc"]["revision"] += 1
            return out

    def list_turns(self, tenant, sid, limit=None, after_seq=-1):
        s = self._sessions(tenant).get(sid)
        if not s:
            return []
        rows = [copy.deepcopy(t) for t in s["turns"] if t["seq"] > after_seq]
        return rows[:limit] if limit else rows

    def put_embeddings(self, tenant, sid, rows):
        with self._lock:
            store = self._sessions(tenant)[sid]["embeddings"]
            for r in rows:
                store[(r["turn_id"], r["model"])] = copy.deepcopy(r)

    def list_embeddings(self, tenant, sid, model):
        s = self._sessions(tenant).get(sid)
        return [copy.deepcopy(r) for (tid, m), r in s["embeddings"].items() if m == model] if s else []

    def put_fact(self, tenant, sid, fact):
        with self._lock:
            self._sessions(tenant)[sid]["facts"][fact["id"]] = copy.deepcopy(fact)

    def list_facts(self, tenant, sid):
        s = self._sessions(tenant).get(sid)
        return sorted((copy.deepcopy(f) for f in s["facts"].values()), key=lambda f: f["created_at"]) if s else []

    def add_receipt(self, tenant, sid, receipt):
        with self._lock:
            s = self._sessions(tenant).get(sid)
            if s is not None:
                s["receipts"].append(copy.deepcopy(receipt))

    def list_receipts(self, tenant, sid):
        s = self._sessions(tenant).get(sid)
        return [copy.deepcopy(r) for r in s["receipts"]] if s else []

    def get_request(self, tenant, scope, request_id):
        return copy.deepcopy(self.requests.get((tenant, scope, request_id)))

    def put_request(self, tenant, scope, request_id, record):
        with self._lock:
            self.requests[(tenant, scope, request_id)] = copy.deepcopy(record)

    def budget_get(self):
        return copy.deepcopy(self.budget)

    def budget_reserve(self, upper_usd, kind, cap_usd, max_gen, max_embed):
        with self._lock:
            state = copy.deepcopy(self.budget)
            self.budget = _apply_reserve(state, upper_usd, kind, cap_usd, max_gen, max_embed)
            return copy.deepcopy(self.budget)

    def budget_settle(self, reserved_usd, actual_usd):
        with self._lock:
            self.budget = _apply_settle(self.budget, reserved_usd, actual_usd)
            return copy.deepcopy(self.budget)

    def budget_set_enabled(self, enabled):
        with self._lock:
            self.budget["enabled"] = enabled
            self.budget["updated_at"] = now_iso()
            return copy.deepcopy(self.budget)


# --------------------------------------------------------------------------- Firestore
class FirestoreRepository(Repository):
    """Firestore Native mode. Uses transactions for sequence allocation and budget reservation."""

    def __init__(self, project: str | None, database: str) -> None:
        from google.cloud import firestore  # imported lazily so tests don't need credentials

        self._fs = firestore
        self.client = firestore.Client(project=project, database=database)

    # paths
    def _tenant(self, tenant: str):
        return self.client.collection("tenants").document(tenant)

    def _session(self, tenant: str, sid: str):
        return self._tenant(tenant).collection("sessions").document(sid)

    def _budget(self):
        return self.client.collection("budget").document("current")

    def ping(self) -> bool:
        self._budget().get(timeout=10)
        return True

    def create_session(self, tenant, mode, title):
        sid = str(uuid.uuid4())
        doc = {"session_id": sid, "created_at": now_iso(), "mode": mode, "next_seq": 0, "owner": tenant,
               "revision": 0, "title": title}
        self._session(tenant, sid).set(doc)
        return doc

    def get_session(self, tenant, sid):
        snap = self._session(tenant, sid).get()
        return snap.to_dict() if snap.exists else None

    def list_sessions(self, tenant, limit=50):
        q = self._tenant(tenant).collection("sessions").order_by("created_at", direction="DESCENDING").limit(limit)
        return [d.to_dict() for d in q.stream()]

    def update_session(self, tenant, sid, fields):
        self._session(tenant, sid).update(fields)

    def delete_session(self, tenant, sid):
        ref = self._session(tenant, sid)
        existed = ref.get().exists
        # Explicit recursive deletion: deleting a parent doc does not delete subcollections.
        self.client.recursive_delete(ref)
        return existed

    def append_turns(self, tenant, sid, turns):
        sref = self._session(tenant, sid)
        fs = self._fs
        transaction = self.client.transaction()

        @fs.transactional
        def _txn(tx):
            snap = sref.get(transaction=tx)
            if not snap.exists:
                raise KeyError("session not found")
            seq = snap.get("next_seq")
            rows = []
            for t in turns:
                row = {"id": new_id(), "seq": seq, "created_at": now_iso(), **t}
                tx.set(sref.collection("turns").document(row["id"]), row)
                rows.append(row)
                seq += 1
            tx.update(sref, {"next_seq": seq, "revision": fs.Increment(1)})
            return rows

        return _txn(transaction)

    def list_turns(self, tenant, sid, limit=None, after_seq=-1):
        q = self._session(tenant, sid).collection("turns").where(filter=self._fs.FieldFilter("seq", ">", after_seq)).order_by("seq")
        if limit:
            q = q.limit(limit)
        return [d.to_dict() for d in q.stream()]

    def put_embeddings(self, tenant, sid, rows):
        batch = self.client.batch()
        col = self._session(tenant, sid).collection("embeddings")
        for r in rows:
            data = dict(r)
            data["vector"] = np.asarray(r["vector"], dtype=np.float32).tobytes()  # bytes: not array-indexed
            data["dims"] = len(r["vector"])
            batch.set(col.document(f"{r['turn_id']}__{hashlib.sha1(r['model'].encode(), usedforsecurity=False).hexdigest()[:10]}"), data)
        batch.commit()

    def list_embeddings(self, tenant, sid, model):
        q = self._session(tenant, sid).collection("embeddings").where(filter=self._fs.FieldFilter("model", "==", model))
        out = []
        for d in q.stream():
            r = d.to_dict()
            r["vector"] = np.frombuffer(r["vector"], dtype=np.float32).tolist()
            out.append(r)
        return out

    def put_fact(self, tenant, sid, fact):
        self._session(tenant, sid).collection("facts").document(fact["id"]).set(fact)

    def list_facts(self, tenant, sid):
        return sorted((d.to_dict() for d in self._session(tenant, sid).collection("facts").stream()),
                      key=lambda f: f["created_at"])

    def add_receipt(self, tenant, sid, receipt):
        self._session(tenant, sid).collection("receipts").document(receipt["id"]).set(receipt)

    def list_receipts(self, tenant, sid):
        return sorted((d.to_dict() for d in self._session(tenant, sid).collection("receipts").stream()),
                      key=lambda r: r["created_at"])

    def _request_ref(self, tenant, scope, request_id):
        if ":" in scope:  # session-bound scopes (session:<sid>, compare:<sid>) live under the session -> deleted with it
            kind, sid = scope.split(":", 1)
            return self._session(tenant, sid).collection("requests").document(f"{kind}__{request_id}")
        return self._tenant(tenant).collection("requests").document(f"{scope}__{request_id}")

    def get_request(self, tenant, scope, request_id):
        snap = self._request_ref(tenant, scope, request_id).get()
        return snap.to_dict() if snap.exists else None

    def put_request(self, tenant, scope, request_id, record):
        self._request_ref(tenant, scope, request_id).set(record)

    def budget_get(self):
        snap = self._budget().get()
        return snap.to_dict() if snap.exists else _budget_default()

    def _budget_txn(self, mutate):
        ref = self._budget()
        fs = self._fs

        @fs.transactional
        def _txn(tx):
            snap = ref.get(transaction=tx)
            state = snap.to_dict() if snap.exists else _budget_default()
            for k, v in _budget_default().items():
                state.setdefault(k, v)
            state = mutate(state)
            tx.set(ref, state)
            return state

        return _txn(self.client.transaction())

    def budget_reserve(self, upper_usd, kind, cap_usd, max_gen, max_embed):
        return self._budget_txn(lambda s: _apply_reserve(s, upper_usd, kind, cap_usd, max_gen, max_embed))

    def budget_settle(self, reserved_usd, actual_usd):
        return self._budget_txn(lambda s: _apply_settle(s, reserved_usd, actual_usd))

    def budget_set_enabled(self, enabled):
        def m(s):
            s["enabled"] = enabled
            s["updated_at"] = now_iso()
            return s
        return self._budget_txn(m)


def make_repository(settings) -> Repository:
    if settings.storage_backend == "memory":
        return MemoryRepository()
    return FirestoreRepository(settings.project, settings.firestore_database)
