"""Hot state (SPEC §3/§7): a tiny live projection, rebuilt each turn. Not retained —
it holds what's LIVE, not what's known. Also the source of structured recall keys
(SPEC §8): the observer writes it last turn, recall reads it this turn.
"""
from __future__ import annotations


def project(written, prev):
    people = list(prev.get("active_people", []))
    threads = list(prev.get("open_threads", []))
    topic = prev.get("current_topic", "")
    for o in written:
        for e in o.get("entities", []):
            if e not in people:
                people.append(e)
        if o.get("type") == "open_question" and o["content"] not in threads:
            threads.append(o["content"])
        if o.get("type") in ("event", "interest", "opinion"):
            topic = o["content"]
    return {"current_topic": topic, "active_people": people[-5:], "open_threads": threads[-3:],
            "available_callbacks": [], "unresolved_reference": None}
