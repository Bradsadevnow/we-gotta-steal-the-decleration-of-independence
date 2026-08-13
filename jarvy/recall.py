"""Recall (SPEC §8): assemble objects relevant NOW.

Channel A (structured, always on, no model call): keys = hot-state active_people /
open_threads + entity strings surfaced in the current turn. Exact-entity hits get a
precision boost so they always outrank a fuzzy neighbor.
Channel B (semantic, additive): embed the turn, cosine over per-object embeddings.
"""
from __future__ import annotations

import math
import re

_LEVEL = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_PRECISION_BOOST = 2.0


def _tokens(s):
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def _cos(a, b):
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _base_score(o):
    return _LEVEL[o["salience_level"]] + math.log1p(o["observed_count"])


def recall(turn_text, hotstate, store, model, k=5, use_semantic=True, sem_floor=0.5,
           self_names=("brad", "jarvy", "user"), token_budget=800):
    objs = store.all_objects()
    if not objs:
        return []
    # The user and Jarvy are ALWAYS "active" — so they carry zero discriminating signal
    # and must never be recall keys (measured: keying on them dumped every user-fact,
    # undifferentiated). Self-facts are entity-light by nature; Channel B (semantic)
    # ranks which one is relevant. Channel A keys only on third-party / thread tokens.
    selfn = {n.lower() for n in self_names}
    turn_toks = _tokens(turn_text)
    keys = {x.lower() for x in hotstate.get("open_threads", [])}
    keys |= {x.lower() for x in hotstate.get("active_people", [])} - selfn
    scored = {}

    # Channel A — structured (third-party / thread references only).
    for o in objs:
        ent_toks = set()
        for e in o["entities"]:
            ent_toks |= _tokens(e)
        surfaced = bool((ent_toks - selfn) & turn_toks)
        in_keys = any(e.lower() in keys for e in o["entities"])
        if surfaced or in_keys:
            scored[o["id"]] = (o, _base_score(o) + _PRECISION_BOOST, "structured")

    # Channel B — semantic (never displaces a structured hit; only adds).
    if use_semantic:
        q = model.embed(turn_text)
        if q:
            sims = sorted(((_cos(q, o["embed"]), o) for o in objs if o["embed"]),
                          key=lambda x: -x[0])[:k]
            for sim, o in sims:
                if sim >= sem_floor and o["id"] not in scored:
                    scored[o["id"]] = (o, _base_score(o) + sim, "semantic")

    # Budget by tokens, not just K (SPEC §8.2): walk ranked, add each object's ~token
    # cost, stop when the budget is hit. Always keep at least the top hit.
    out, used = [], 0
    for o, sc, ch in sorted(scored.values(), key=lambda x: -x[1]):
        if len(out) >= k:
            break
        cost = max(1, len(o["content"]) // 4)
        if out and used + cost > token_budget:
            break
        used += cost
        out.append({"content": o["content"], "type": o["type"], "salience": o["salience_level"],
                    "source": o["source"], "channel": ch, "score": round(sc, 2)})
    return out
