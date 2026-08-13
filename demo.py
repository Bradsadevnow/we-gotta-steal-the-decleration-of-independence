"""Runnable demo: prove 'loss of active context != loss of knowledge' on the live model.

Plays a scripted episode. The observer streams each turn into structured state. Then a
question arrives whose answer lives in turn 1 — long since fallen off the bounded active
window — and recall pulls it back from state anyway.
"""
import os

from jarvy.model import Ollama
from jarvy.observer import Observer
from jarvy.recall import recall
from jarvy.store import Store
from jarvy.hotstate import project

SESSION = "ep1"
N_WINDOW = 4  # bounded active context: only the last 4 turns stay "on the desk"

# User-centric: the memorable content is about BRAD (the user) and the Brad<->Jarvy
# thread, not third-party trivia. The query targets a SELF-FACT stated in T1 — the hard
# case, because facts about "I/me" carry no named entity for structured recall to match.
CONV = [
    ("Brad",  "Yo Jarvy, heads up — I do my best coding dead late at night, like 2am is my zone."),
    ("Jarvy", "Night owl mode logged. Anything you write before noon I'm treating as a typo."),
    ("Brad",  "I want to benchmark Gemma 12B against E4B this weekend."),
    ("Brad",  "Important: remind me that I said I'd cut back on caffeine once this project ships."),
    ("Jarvy", "Dense 12B should win on reasoning, E4B on speed."),
    ("Brad",  "Ugh, my back is wrecked from sitting in this chair all day."),
    ("Brad",  "Honestly I think local models are finally good enough to daily-drive."),
    ("Brad",  "Hey, remind me — when do I usually get my best work done?"),  # QUERY -> T1
]


def main():
    db = "/tmp/claude-1000/jarvy_demo.db"
    if os.path.exists(db):
        os.remove(db)
    store = Store(db)
    model = Ollama()
    obs = Observer(store, model)
    hot = {"current_topic": "", "active_people": [], "open_threads": [],
           "available_callbacks": [], "unresolved_reference": None}

    print("=== INGEST (observer streams each turn into state) ===\n")
    for i, (spk, txt) in enumerate(CONV[:-1], 1):
        store.add_epoch(SESSION, i, spk, txt)
        written = obs.observe(SESSION, i, spk, txt)
        hot = project(written, hot)
        tag = "  ".join(
            f"[{w['type']} | {w['content']} | sal={_sal(store, w)}{' (upd)' if w.get('updated') else ''}]"
            for w in written) or "(nothing worth keeping)"
        print(f"T{i} {spk}: {txt}\n   observer -> {tag}\n")

    qi = len(CONV)
    qspk, qtxt = CONV[-1]
    store.add_epoch(SESSION, qi, qspk, qtxt)

    print("=" * 74)
    print(f"QUERY  T{qi} {qspk}: {qtxt}\n")
    window = store.recent_epochs(N_WINDOW)
    wsrcs = [f"{s}.e{t}" for (s, t, sp, tx, cs) in window]
    print(f"active context window (last {N_WINDOW} turns): {wsrcs}\n")

    hits = recall(qtxt, hot, store, model, k=3)
    print("recall surfaced:")
    if not hits:
        print("  (nothing)")
    for h in hits:
        loc = "OUTSIDE window — survived eviction" if h["source"] not in wsrcs else "in window"
        print(f"  ({h['channel']:10s} sal={h['salience']:6s}) {h['content']}")
        print(f"             <- {h['source']}  [{loc}]")

    # Honest checks.
    print("\n--- HONEST READOUT ---")
    objs = store.all_objects()
    # 1. Self-fact from T1 survived eviction and was recalled — and via which channel?
    t1_recalled = [h for h in hits if h["source"] == "ep1.e1"]
    if t1_recalled:
        print(f"T1 self-fact (2am) recalled for the query?          YES (via {t1_recalled[0]['channel']} channel)")
    else:
        print("T1 self-fact (2am) recalled for the query?          NO")
    # 2. The marked commitment in T4 — previously DROPPED — now captured as a promise?
    t4 = [o for o in objs if o["source"] == "ep1.e4"]
    if t4:
        print(f"T4 commitment ('remind me... caffeine') captured?    YES ({t4[0]['type']}, subject={t4[0]['subject']}, sal={t4[0]['salience_level']})")
    else:
        print("T4 commitment ('remind me... caffeine') captured?    NO — still dropped.")
    # 3. Anti-PRM guard: is anything stored whose subject isn't user/jarvy/relationship?
    bad = [o for o in objs if o.get("subject") not in ("user", "jarvy", "relationship")]
    print(f"Any object with a non-user/jarvy/relationship subject? {'YES — PRM leak!' if bad else 'NO — guard holds'}")


def _sal(store, w):
    for o in store.all_objects():
        if o["id"] == w["id"]:
            return o["salience_level"]
    return "?"


if __name__ == "__main__":
    main()
