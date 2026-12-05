"""Hybrid retrieval: semantic cosine (when embeddings are available) + local lexical scoring, fused by RRF.

Lexical scoring is Unicode-aware, uses character n-grams (helps Romanized spelling variation, no guarantee),
a consonant 'skeleton' match for Roman Urdu variants (mjhy / mujhay), and exact identifier/number matches.
No translation is performed. Thresholds are heuristics, not calibrated certainty.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

import numpy as np

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_WORD = re.compile(r"\w+", re.UNICODE)
_IDENT = re.compile(r"[A-Za-z]*\d[\w\-./]*|[A-Z]{2,}[\w\-]*")
_VOWELS = set("aeiouy")
_STOP = {
    "the", "a", "an", "is", "are", "to", "of", "and", "or", "in", "on", "for", "it", "this", "that", "with", "be",
    "i", "you", "we", "me", "my", "your", "what", "how", "can", "do", "please", "hai", "ka", "ki", "ke", "ko",
    "se", "mein", "main", "aur", "ye", "yeh", "wo", "woh", "bhi", "to", "ho", "kya", "na",
}
REFERENTIAL = [
    "wohi", "wahi", "woh wala", "wo wala", "wohi wala", "as before", "same as", "as discussed", "earlier",
    "previous", "pehle", "pehlay", "upar wala", "jo maine", "jaisa maine", "that one", "like i said", "mentioned",
    "remember", "yaad", "original wording", "exact words",
]


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_DIGITS).lower()


def tokens(text: str) -> list[str]:
    return [t for t in _WORD.findall(normalize(text)) if t not in _STOP]


def skeleton(tok: str) -> str:
    if not tok.isascii() or len(tok) < 3:
        return tok
    return tok[0] + "".join(c for c in tok[1:] if c not in _VOWELS)


def ngrams(tok: str, n: int) -> list[str]:
    s = f"#{tok}#"
    return [s[i:i + n] for i in range(len(s) - n + 1)]


def identifiers(text: str) -> set[str]:
    return {m.group(0).lower().translate(_DIGITS) for m in _IDENT.finditer(unicodedata.normalize("NFKC", text).translate(_DIGITS))}


def is_referential(query: str) -> bool:
    q = normalize(query)
    return any(p in q for p in REFERENTIAL)


@dataclass
class Ranked:
    turn_id: str
    score: float
    semantic_rank: int | None
    lexical_rank: int | None
    cosine: float | None
    lexical: float
    exact_hits: int = 0  # shared identifiers/numbers (e.g. 18456, TE-4471-KHI)


class LexicalIndex:
    def __init__(self, turns: list[dict]) -> None:
        self.turns = turns
        self.docs = []
        df: Counter = Counter()
        for t in turns:
            toks = tokens(t["content"])
            grams = Counter(g for tok in toks for n in (2, 3) for g in ngrams(tok, n))
            skel = {skeleton(tok) for tok in toks}
            ids = identifiers(t["content"])
            self.docs.append((Counter(toks), grams, skel, ids, len(toks)))
            df.update(set(toks))
        self.df = df
        self.n = max(1, len(turns))
        self.avg_len = (sum(d[4] for d in self.docs) / self.n) if self.docs else 1.0

    def exact_hits(self, query: str) -> list[int]:
        qids = identifiers(query)
        return [len(qids & d[3]) for d in self.docs]

    def score(self, query: str) -> list[float]:
        qt = tokens(query)
        qgrams = Counter(g for tok in qt for n in (2, 3) for g in ngrams(tok, n))
        qskel = {skeleton(tok) for tok in qt}
        qids = identifiers(query)
        out = []
        for tf, grams, skel, ids, length in self.docs:
            bm25 = 0.0
            for tok in set(qt):
                if tf.get(tok):
                    idf = math.log(1 + (self.n - self.df[tok] + 0.5) / (self.df[tok] + 0.5))
                    f = tf[tok]
                    bm25 += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * length / max(self.avg_len, 1)))
            inter = sum((qgrams & grams).values())
            gram_sim = inter / max(1, sum(qgrams.values()))
            skel_hits = len({s for s in qskel if len(s) >= 2} & skel)
            id_hits = len(qids & ids)
            out.append(bm25 + 2.0 * gram_sim + 0.5 * skel_hits + 3.0 * id_hits)
        return out


def cosine_scores(query_vec: list[float] | None, vectors: dict[str, list[float]], turn_ids: list[str]) -> dict[str, float]:
    if query_vec is None or not vectors:
        return {}
    q = np.asarray(query_vec, dtype=np.float32)
    qn = np.linalg.norm(q)
    if qn == 0:
        return {}
    out = {}
    for tid in turn_ids:
        v = vectors.get(tid)
        if v is None or len(v) != len(q):  # dimension mismatch -> skip, never invent
            continue
        a = np.asarray(v, dtype=np.float32)
        n = np.linalg.norm(a)
        if n == 0:
            continue
        out[tid] = float(np.dot(q, a) / (qn * n))
    return out


def hybrid_rank(query: str, turns: list[dict], query_vec: list[float] | None,
                vectors: dict[str, list[float]]) -> list[Ranked]:
    if not turns:
        return []
    ids = [t["id"] for t in turns]
    index = LexicalIndex(turns)
    lex = index.score(query)
    exact = index.exact_hits(query)
    lex_order = sorted(range(len(ids)), key=lambda i: -lex[i])
    lex_rank = {ids[i]: r + 1 for r, i in enumerate(lex_order) if lex[i] > 0}
    cos = cosine_scores(query_vec, vectors, ids)
    sem_order = sorted(cos.items(), key=lambda kv: -kv[1])
    sem_rank = {tid: r + 1 for r, (tid, _) in enumerate(sem_order)}
    ranked = []
    for i, tid in enumerate(ids):
        s = 0.0
        if tid in sem_rank:
            s += 1 / (60 + sem_rank[tid])
        if tid in lex_rank:
            s += 1 / (60 + lex_rank[tid])
        if s > 0:
            ranked.append(Ranked(tid, s, sem_rank.get(tid), lex_rank.get(tid), cos.get(tid), lex[i], exact[i]))
    ranked.sort(key=lambda r: -r.score)
    return ranked
