"""Raw memory vault: exact Unicode text, immutable except explicit deletion."""
from __future__ import annotations

import hashlib

from .db import Repository


class ValidationError(Exception):
    pass


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Vault:
    def __init__(self, repo: Repository, max_message_chars: int) -> None:
        self.repo = repo
        self.max_chars = max_message_chars

    def validate(self, role: str, content: str) -> None:
        if role not in ("user", "assistant"):
            raise ValidationError(f"Unsupported role '{role}'. Only user/assistant turns are stored; others must pass through.")
        if not isinstance(content, str) or not content.strip():
            raise ValidationError("Message content must be non-empty text.")
        try:
            content.encode("utf-8")
        except UnicodeEncodeError:
            raise ValidationError("Message contains malformed Unicode (e.g. unpaired surrogates).")
        if len(content) > self.max_chars:
            raise ValidationError(f"Message exceeds {self.max_chars} characters; refused before any external call.")

    def append(self, tenant: str, sid: str, items: list[tuple[str, str, dict]]) -> list[dict]:
        rows = []
        for role, content, meta in items:
            self.validate(role, content)
            rows.append({"role": role, "content": content, "content_hash": content_hash(content), "metadata": meta or {}})
        return self.repo.append_turns(tenant, sid, rows)

    def history(self, tenant: str, sid: str, limit: int = 100) -> list[dict]:
        """MVP cap: the most recent `limit` turns (ordered by seq)."""
        turns = self.repo.list_turns(tenant, sid)
        return turns[-limit:]

    def get(self, tenant: str, sid: str, turn_ids: list[str]) -> list[dict]:
        wanted = set(turn_ids)
        return [t for t in self.repo.list_turns(tenant, sid) if t["id"] in wanted]
