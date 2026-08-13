"""Deterministic salience — type baseline maxed with lexical marker bumps (SPEC §7.4).

No model call. The robust baseline comes from the object TYPE (a promise is important
because it's a promise); lexical markers only bump above it, so mis-tuned cues degrade
gracefully. Markers are data here, meant to move to config.
"""
from __future__ import annotations

_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}

_TYPE_BASELINE = {
    "promise": "high",
    "fact": "medium", "relationship": "medium", "opinion": "medium",
    "self_observation": "medium", "interest": "medium",
    "running_bit": "medium", "open_question": "medium",
    "event": "low",
}

# (level, cues) — the only tuning surface, and it's non-load-bearing (bump only).
_MARKERS = [
    ("critical", ("never forget", "do not forget", "don't ever forget", "don't let me forget")),
    ("high", ("remember this", "remember that", "don't forget", "remind me",
              "make sure", "important", "i promised", "i said i'd")),
]


def salience(obj_type: str, text: str):
    level = _TYPE_BASELINE.get(obj_type, "low")
    reasons = [f"type:{obj_type}={level}"]
    t = " ".join(text.lower().split())
    for lvl, cues in _MARKERS:
        for c in cues:
            if c in t:
                if _ORDER[lvl] > _ORDER[level]:
                    level = lvl
                reasons.append(f"marker:'{c}'->{lvl}")
                break
    return level, reasons
