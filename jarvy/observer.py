"""The observer (SPEC §7): extract candidate objects, resolve into state, promote on
evidence, harvest ground-truth verdicts, feed the repair desk, ack.

Untrusted nominator — degrades to nothing, never blocks, never overwrites canonical.
Provenance is a source ref (session.idx), NOT a verbatim span. Subject rule (§6) is a
structural drop. Multimodal: an image rides the same extraction call (E4B native).

The model is accessed through an `ExtractionProvider` seam (SPEC §5, Gemini harvest): any
object exposing `.generate(system, prompt, images=, think=)` and `.embed(text)` works, so a
deterministic simulator can replace Ollama for tests without touching this file.
"""
from __future__ import annotations

import json
import math
import re
from typing import Protocol

from .config import CONFLICT_LOW, DEDUP_COS, OBSERVER_RETRIES, PROMOTE_SESSIONS
from .salience import salience
from .store import _id, _now


class ExtractionProvider(Protocol):
    def generate(self, system: str, prompt: str, num_predict: int = ..., images=..., think: bool = ...) -> str: ...
    def embed(self, text: str) -> list: ...


def _cos(a, b):
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


TYPES = {"event", "running_bit", "opinion", "promise", "open_question", "fact",
         "self_observation", "interest", "relationship"}
SUBJECTS = {"user", "jarvy", "relationship"}

_CORRECTION = ("i never said", "no i never", "that's wrong", "thats wrong", "i didn't say",
               "i did not say", "not true", "you're wrong", "youre wrong",
               "that's not right", "thats not right", "never told you")
_CONFIRM = ("yeah exactly", "yes exactly", "exactly right", "that's right", "thats right",
            "you remembered", "good memory", "spot on")

_SYSTEM = """You are the memory of a conversational companion named Jarvy — the user's friend. Read ONE turn of conversation and extract atomic memory objects worth remembering long-term.

Jarvy's memory is about THREE subjects and nothing else:
- "user": the human's facts, preferences, plans, promises, commitments.
- "jarvy": Jarvy's own opinions, self-observations, stances.
- "relationship": running jokes, shared threads, open questions BETWEEN Jarvy and the user.

Return ONLY a JSON array, nothing else. Each object:
{"subject": "user|jarvy|relationship", "type": "...", "content": "<short third-person statement>", "entities": ["Name", ...]}

Hard rules:
- Do NOT record standalone facts about other people or the outside world. Another person may appear only as an incidental entity inside a user/jarvy/relationship memory. If a turn is ONLY about a third party, record NOTHING.
- ALWAYS capture the user's commitments and reminders. "remind me...", "I promised...", "I said I'd...", "don't let me forget...", "I want to..." are promise or open_question memories with subject "user". Never drop these.
- type is one of: event, running_bit, opinion, promise, open_question, fact, self_observation, interest, relationship.
- content: a tight standalone statement, no pronouns that need the turn to resolve.
- entities: proper names / specific things incidentally mentioned; [] if none.
- Skip greetings and acknowledgements. If nothing is worth remembering, return [].

Examples:
Turn — Brad: "heads up, I usually crash hard around 3pm and need coffee."
[{"subject":"user","type":"fact","content":"The user usually crashes around 3pm and relies on coffee.","entities":[]}]
Turn — Brad: "my buddy Max bought another keyboard."
[]
Turn — Brad: "remind me I said I'd email the report Friday."
[{"subject":"user","type":"promise","content":"The user committed to emailing the report by Friday.","entities":[]}]

Casual first-person preferences and habits ARE worth remembering. A turn only about someone else is NOT. Return [] rather than invent. JSON array only."""


def _parse(reply):
    if not reply:
        return []
    r = reply.strip()
    if r.startswith("```"):
        r = r.strip("`")
        if r[:4].lower() == "json":
            r = r[4:]
    a, b = r.find("["), r.rfind("]")
    if a == -1 or b == -1 or b < a:
        return []
    try:
        v = json.loads(r[a:b + 1])
    except ValueError:
        return []
    return v if isinstance(v, list) else []


def _tokens(s):
    return set(re.findall(r"[a-z0-9]+", (s or "").lower()))


class Observer:
    def __init__(self, store, provider: ExtractionProvider, embed=True):
        self.store = store
        self.model = provider
        self.embed = embed

    def observe(self, session, idx, speaker, text, image_b64=None):
        src = f"{session}.e{idx}"
        self._harvest_verdict(text, src)  # passive ground-truth (SPEC §7.9)

        if len(text.split()) < 4 and not image_b64:  # pre-filter (§7.7) — still acks (§7.8)
            self.store.set_capture(session, idx, "captured")
            return []

        prompt = (f'Turn — {speaker} shared an image, saying: "{text}"' if image_b64
                  else f'Turn — {speaker}: "{text}"')
        reply = None
        for _ in range(OBSERVER_RETRIES + 1):  # retry transport/model failure (§7.8)
            reply = self.model.generate(_SYSTEM, prompt, num_predict=400,
                                        images=[image_b64] if image_b64 else None, think=False)
            if reply:
                break
        if not reply:  # exhausted -> measurable failure, not silent loss
            self.store.set_capture(session, idx, "failed")
            self.store.add_finding("capture_failure", "high", [],
                                   f"observer got no model response for {src} after retries")
            return []

        cands = [c for c in _parse(reply)
                 if isinstance(c, dict) and c.get("type") in TYPES and c.get("content")
                 and c.get("subject") in SUBJECTS]
        written = [self._resolve_or_add(session, idx, c, text) for c in cands]
        self.store.set_capture(session, idx, "captured")
        return written

    def _resolve_or_add(self, session, idx, c, turn_text):
        ctype, subject = c["type"], c["subject"]
        content = str(c["content"]).strip()
        ents = [str(e).strip() for e in c.get("entities", []) if str(e).strip()]
        src = f"{session}.e{idx}"
        ctoks = _tokens(content)
        emb = self.model.embed(content) if self.embed else []
        for o in self.store.all_objects():
            if o["type"] != ctype:
                continue
            if ents and not ({e.lower() for e in ents} & {e.lower() for e in o["entities"]}):
                continue
            sim = _cos(emb, o["embed"]) if (emb and o["embed"]) else None
            same = sim >= DEDUP_COS if sim is not None else \
                (len(ctoks & _tokens(o["content"])) / max(1, len(ctoks | _tokens(o["content"]))) >= 0.5)
            if same:
                sessions = o["sessions"] + ([session] if session not in o["sessions"] else [])
                self.store.update_object(o["id"], o["observed_count"] + 1, sessions, _now(), src)
                self._maybe_promote(o["id"], ctype, sessions, o["status"])
                return {"id": o["id"], "type": ctype, "subject": o.get("subject"),
                        "content": o["content"], "status": o["status"], "updated": True}
            # related-but-divergent vs a canonical of the same subject -> repair finding (§7.5)
            if (sim is not None and CONFLICT_LOW <= sim < DEDUP_COS
                    and o["status"] == "canonical" and o["subject"] == subject):
                self.store.add_finding("possible_conflict", "medium", [o["id"]],
                                       f"new: '{content}' is close-but-different to canonical: '{o['content']}'")
        level, reasons = salience(ctype, content + " " + turn_text)
        obj = {"id": _id("obj"), "type": ctype, "subject": subject, "status": "candidate",
               "content": content, "entities": ents, "source": src, "salience_level": level,
               "salience_reasons": reasons, "links": [], "observed_count": 1,
               "sessions": [session], "first_seen": _now(), "last_seen": _now(), "embed": emb}
        self.store.add_object(obj)
        obj["updated"] = False
        return obj

    def _maybe_promote(self, oid, ctype, sessions, status):
        if status == "canonical":
            return
        threshold = PROMOTE_SESSIONS.get(ctype)
        if threshold and len(set(sessions)) >= threshold:
            self.store.promote_object(oid)

    def _harvest_verdict(self, text, src):
        low = " ".join(text.lower().split())
        is_correction = any(m in low for m in _CORRECTION)
        is_confirm = any(m in low for m in _CONFIRM)
        if not (is_correction or is_confirm):
            return
        target = self._best_target(text)
        if not target:
            return
        canon = target["status"] == "canonical"
        confidence = "high" if (canon or target["salience_level"] in ("high", "critical")) else "low"
        if is_correction:
            self.store.add_verdict(target["id"], "contradicted", confidence, src)
            self.store.add_correction(target["id"], target["content"], text, "(pending re-extraction)", src)
            if canon:  # a user contradicting a canonical belief is a real repair-desk item
                self.store.add_finding("contradiction", "high", [target["id"]],
                                       f"user contradicted canonical: '{target['content']}'")
        else:
            self.store.add_verdict(target["id"], "confirmed", confidence, src)

    def _best_target(self, text):
        toks = _tokens(text)
        best, best_ov = None, 0
        for o in self.store.all_objects():
            ov = len(toks & _tokens(o["content"]))
            if ov > best_ov:
                best, best_ov = o, ov
        return best if best_ov >= 2 else None
