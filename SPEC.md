# Jarvy — Memory Architecture Spec

Status: **locked** as of 2026-08-12. Supersedes the parts of `plan.md` it contradicts
(the verbatim-span gate; salience as a float). `plan.md` stays as the origin thinking;
this file is what we build against.

Jarvy is a persistent-identity conversational companion — the user's **friend**, who
happens to co-host a podcast with them. He is *homie-shaped, not show-shaped*: the podcast
is one thing they do together, not what Jarvy is for. (This matters for memory: a friend
remembers you as a *person*, which is exactly what the subject rule in §6 already encodes —
"cohost" was a mislabel that pulled toward show-prep.) This spec covers how he remembers,
and how input reaches memory — the **epoch** (§3). His voice synthesis,
tools, and higher perception are out of scope except where they touch memory.

Terminology: **epoch** is the unit the memory system operates on. Earlier drafts said
"turn"; the words are interchangeable and much of this doc still reads "turn" — epoch is
the modality-general name (a typed message *or* a push-to-talk clip). See §3.

---

## 1. Retention classes (the layers)

Four layers, each with a **different job**. The architecture goes muddy the moment
one layer does another's job.

| Layer | Job | Retention | Size |
|---|---|---|---|
| **Raw transcript** | evidence — what was literally said | forever (disk is cheap) | unbounded |
| **Structured state** | knowledge — Jarvy's model of himself and his world | durable, maintained continuously | unbounded-ish |
| **Hot state** | the current situation — a live projection | disposable, overwritten constantly | tiny (~200–500 tok) |
| **Active context** | conversational working memory | bounded, but see invariant #3 | bounded |

Raw transcript and structured state are the two that persist meaning. Hot state and
active context are both projections — they hold what's *live*, not what's *known*.

**The UI is a third projection — the presentation surface.** React (or any front-end)
*renders* the durable state; it never *holds* it. The container is the evidence floor +
structured state, server-side; every interface is a disposable projection over it. React
is not the container, it's the projection surface. (Learned from a bake-off build that ran
the whole memory engine in the browser — a persistent identity cannot live in a tab that
closes.)

---

## 2. Invariants (the load-bearing rules)

These are the rules the whole thing leans on. Break one and the design stops working.

1. **Loss of active context ≠ loss of persistent knowledge.** If it mattered, the
   observer already put it in structured state before it fell off the desk.
2. **Provenance is a pointer, not a quote.** Every state object carries a source ref
   (`session.turn`) back to the transcript. It does **not** carry a verbatim span.
   The transcript is retained forever, so the exact words are rehydratable on demand;
   copying them onto the object is padding in the wrong layer. Anti-fabrication lives
   at read/repair time and in canonical/candidate promotion — never in a write-time
   gate. (This is the correction to `plan.md`. A verbatim gate is a pro-prose,
   anti-meaning rule; Jarvy preserves *meaning*, and conversational meaning is
   frequently not a quotable substring.)
3. **No eviction until capture.** A turn is not dropped from active context until the
   observer has acked it (handshake: §7.8). Eviction depends on capture, not on a fixed
   N. This closes the race where something important expires before it's recorded.
4. **The observer is an untrusted nominator.** It *proposes*. On any model or parse
   failure it produces nothing, never mutates state inline, never crashes or blocks
   foreground Jarvy. A missed capture is a measurable failure, not a corruption. The same
   principle governs the *speak* side (§8.5): Jarvy **declining to assert a memory he
   can't support is a correct outcome carrying a remedy** (hedge, or ask) — never a
   failure and never a reason to fabricate. A refusal must stay distinguishable from a bug
   (the chatbot `governance.rs` lesson: a refusal is not an error).
5. **Meaning is preserved, not prose.** Nothing summarizes transcript text. Structured
   state holds meaning as objects; hot state holds the live situation as a projection.
   Neither is a précis of what was said.
6. **No maintenance catastrophe.** There is no end-of-session "now Jarvy must remember"
   event. Capture streams continuously. You can turn Jarvy off at any token; everything
   important is already in the other layers.

---

## 3. Data shapes

### Epoch record (the unit)
An **epoch** is the atomic unit the whole memory system operates on: one bounded,
attributed, possibly-multimodal input. Append-only — the evidence floor.

```json
{
  "session": "ep7",
  "index": 184,                                       // was "turn"
  "speaker": "Brad",                                  // known: sender (text) or key/channel owner (PTT)
  "timestamp": "2026-08-12T...",
  "text": "Max bought another ridiculous RGB thing.", // typed, or ASR-derived from the clip
  "perception_refs": ["clip_9f2.wav", "img_3a.png"],  // raw audio/image evidence, kept for reprocessing
  "start": "...", "end": "...",
  "capture_status": "pending"                         // pending | captured | failed (§7.8)
}
```

**One boundary contract, any emitter.** The memory system never sees a raw stream — only
completed epochs. What *emits* an epoch is a swappable front-end, and every emitter
signals the boundary the same way:

| Emitter | Opens epoch | Closes epoch | Speaker |
|---|---|---|---|
| Typing | first keystroke | **Enter** | the sender |
| Push-to-talk | key-down | key-up / end key | key or channel owner |

Because PTT delimits an epoch with an explicit keypress *exactly as Enter does*, the
audio path inherits the **identical** boundary semantics as text — no voice-activity
detection, no endpoint guessing, no provisional boundaries, no acoustic diarization
(speaker = who held the key). The audio front-end reduces to: capture the bounded clip,
transcribe it — **E4B's native audio is viable with a disciplined transcription prompt**
(delimited output, stop-at-audio-end, `NO SPEECH` for non-speech; measured §5), so the
already-loaded model does it with zero extra VRAM; a Whisper-class ASR is the fallback if
accuracy on hard audio falls short — attach the clip as a `perception_ref`, emit the
epoch. Everything downstream (observer, salience, recall, promotion, capture-ack) reads
an epoch and is unchanged.

Multimodal input is E4B-native (vision + audio, verified capabilities), so the observer
sees the whole multimodal moment — words + image + tone — in **one** call, not fragments.
The subject rule (§6) still governs: perception becomes memory only when it yields a
`user/jarvy/relationship` fact; vision/audio are not a firehose. The trivial-epoch
pre-filter (§7.7) still applies but PTT makes it nearly moot — an epoch exists only
because a human intentionally created it.

### Structured state object
The unit of knowledge. Generic envelope, type-specific `content`.

```json
{
  "id": "obj_7f3a…",
  "type": "fact",
  "subject": "user",
  "status": "candidate",
  "content": "The user does their best coding late at night, around 2am.",
  "entities": [],
  "source": "ep7.turn184",
  "salience": { "level": "medium", "reasons": ["type:fact=medium"] },
  "links": [],
  "observed_count": 1,
  "sessions_seen": 1,
  "first_seen": "2026-08-12T...",
  "last_seen":  "2026-08-12T..."
}
```

Notes:
- `subject` ∈ `user | jarvy | relationship` — the anti-PRM guard (§6). What the memory
  is ABOUT. A third party is never a subject; the observer drops any object whose
  subject isn't one of these three.
- `content` is a natural-language statement (meaning, not a subject/predicate/object
  triple — structured triples fight invariant #5).
- `type` ∈ `event | running_bit | opinion | promise | open_question | fact |
  self_observation | interest | relationship`. Open-ended but controlled — add types
  deliberately, not per-observation.
- `entities` are normalized **strings** — *incidental mentions*, not subjects and not
  profiles. There is no person store.
- `source` is the only provenance. One ref per object; multi-source facts link.
- `observed_count` replaces `plan.md`'s `0.62`/`0.81` floats — a real, defensible
  *ranking* signal (how many times seen), not a model-invented number.
- `sessions_seen` counts **distinct sessions** the object appeared in. *Promotion* (§6)
  uses this, not `observed_count`, so one repetitive conversation can't harden a belief.
- `status` is `candidate` or `canonical` (see §6, promotion).

### Hot state
A single small object, overwritten every turn. A projection, never retained.

```json
{
  "current_topic": "Gemma 12B benchmark",
  "active_people": ["Brad", "Jarvy"],
  "open_threads": ["why dense 12B beats E4B", "premise-02 persistent failure"],
  "available_callbacks": [],
  "unresolved_reference": null
}
```

### Salience signal
Deterministic, no model call. Discrete level + why. (Shape borrowed from the halcyon
`salience.py` pattern; marker set retuned for a cohost — see §7.4.)

```json
{ "level": "high", "reasons": ["promise_made"] }
```
`level` ∈ `low | medium | high | critical`.

---

## 4. Flow

**Ingest (conversation → memory):**
```
epoch arrives (Enter, or a push-to-talk clip)
  → append to RAW TRANSCRIPT              (immediate, unconditional; clip/image kept as perception_refs)
  → foreground Jarvy responds             (from active context + hot state + recall)
  → OBSERVER runs (parallel slot)         (see §7; reads the full multimodal epoch)
  → epoch ACKed → now eligible for eviction from active context
```

**Recall (memory → Jarvy):**
```
RAW TRANSCRIPT ──source refs──▶ STRUCTURED STATE ──selective recall──▶ ACTIVE CONTEXT ──▶ JARVY
                                       │
                                 HOT STATE (live projection, always in context)
```

Active context assembled per turn:
```
identity kernel
+ current perception
+ last N turns (N not fixed — bounded by capture-ack, invariant #3)
+ hot state projection
+ objects recalled as relevant NOW
```

---

## 5. Runtime / compute

- **One model, loaded once: Gemma 3n E4B.** Foreground Jarvy and the observer are two
  **parallel calls to the same loaded weights** — the second call adds a second
  sequence's KV cache, not a second copy of the model. That's why it fits.
- **Asymmetric context budgets.** Jarvy gets the large window. The observer's job is
  "extract objects from the latest turn + a little retrieved state" — an 8–16k job, not
  64k. Do not pay for a 64k observer KV cache you won't use.
- **Slots, not a shared pool.** Parallel calls need slots enabled, and KV is
  partitioned across them. Size VRAM for `slots × per-slot context` and **measure
  resident VRAM with both slots hot** before trusting the fit. VRAM is the scarce
  resource; E4B's real footprint is not the clean 4 GB the label implies.
- **Plus a small embedding model** for recall Channel B (§8.4) — `nomic-embed` /
  `bge-small` class, ~a few hundred MB. Small, but include it in the measurement: the
  budget is `two E4B slots + embed model`, not just the two slots.

**Measured on the box — 2026-08-12, RTX 5060 Ti 16 GB, Ollama 0.30.11, `gemma4:e4b`
(local E4B tag), `nomic-embed-text`:**
- E4B loads to **3.4 GB VRAM** — *not* the 9.6 GB disk blob. The blob bundles Gemma 3n's
  vision/audio encoders a text cohost never loads. (The SPEC's earlier "9.6 GB won't
  fit" worry was wrong; measurement corrected it.)
- KV is cheap (sliding-window attention): single slot at 64k = **6.5 GB** total; going
  8k→64k adds only ~0.8 GB. A second 64k slot adds ~1.2 GB.
- **Full stack — 2× E4B slots @ 64k + nomic-embed resident = 7.7 GB / 16 GB, ~8.6 GB
  free.** Fits with large headroom. Asymmetric observer context (§7.7/§8) is now a
  speed nicety, **not** required for fit — 2×64k already fits comfortably.
- **Contention: solo 90 tok/s → ~79 tok/s per slot** when both generate simultaneously
  (~12% per-slot hit). The observer running does not meaningfully slow Jarvy.
- **REQUIRED deploy setting: `OLLAMA_NUM_PARALLEL≥2`** (and `OLLAMA_MAX_LOADED_MODELS≥2`
  for the embed model). Default is `1` — measured to **serialize** the observer behind
  Jarvy (foreground blocked, ~2× wall time). This single setting is what makes
  invariant "does not block the foreground" true.
- **Multimodal VRAM — MEASURED 2026-08-12, non-issue.** A real image (a meme, correctly
  described) and a real audio clip (correctly *ingested* — 232 audio prompt tokens) held
  VRAM at **~5.6–5.9 GB used, statistically identical to text-only.** Gemma 3n's vision
  (MobileNet-class) and audio encoders add **negligible** VRAM. Vision + audio are
  effectively free against the budget; 2 slots + embed + multimodal fits with large
  headroom. The earlier "9.6 GB blob won't fit" worry is fully retired.
- **E4B native ASR is viable WITH a disciplined prompt (measured 2026-08-12, corrected).**
  A first pass with a sloppy prompt *looked* like hallucination — a music clip "transcribed"
  as an invented podcast; clean speech padded with the prompt echoed back. Both were
  **prompt hygiene, not model limits.** With a delimited prompt — *output only spoken
  words between markers, stop when the audio ends, never repeat these instructions,
  output `NO SPEECH` for non-speech* — the SAME clips gave: music → `NO SPEECH` (correct
  rejection); clean speech → an accurate verbatim transcript that stopped clean, no leak.
  So E4B can be the transcriber too: **one model, zero extra VRAM.** Hard requirement: the
  disciplined transcription prompt. Still untested on hard audio (accents, noise,
  crosstalk, long-form); **Whisper is the fallback if real-world accuracy falls short —
  no longer a requirement.** (Lesson: the first "disqualifying" verdict was over-concluded
  from a bad prompt. Verify the prompt before blaming the model.)

**Harvested implementation decisions** (engineering, not architecture — adopt as you
build; provenance kept so the bake-off harvest stays traceable):
- *Thread-local DB connections* (Codex build, 2026-08-12): each request thread gets its
  own sqlite connection via `threading.local`, so the store is safe under a threaded
  server with no global lock. Cleaner than serializing every request on one connection.
- *Fail-fast model readiness* (Codex build): check the chat + embed model tags at startup
  and per request; return a 503 naming the missing models rather than a silent model-free
  fallback. Same spirit as the chatbot's deny-by-default — a refusal that names its
  remedy, never a degraded guess.
- *Async observer via a bounded worker* (Codex build): the foreground returns the reply
  immediately and submits `observe()` to a small background pool (bounded, so concurrent
  KV sequences don't multiply). This is the concrete realization of §7.1's "never blocks
  Jarvy" / §7.7's parallel slot — with the understood tradeoff that `/state` is then
  eventually-consistent (an epoch may still be `pending` for a beat after the reply).
- *Pluggable extraction provider* (Gemini build, 2026-08-12): put the model call behind an
  `ExtractionProvider` interface with two implementations — the live Ollama provider and a
  **deterministic simulator**. The whole observer → promotion → recall pipeline can then be
  tested end-to-end with no model (repeatable, no GPU), and the live path is a drop-in swap.
  This is the answer to "how do you test a nondeterministic memory system" that the rest of
  this spec was missing. (Caveat from the same build: keep the simulator a *test* seam —
  don't let it hardcode the spec's own examples into the shipping path.)
- *Auditability surfaces* (Gemini build): a **recall inspector** (what got recalled and why
  — score, channel, exact-vs-semantic) and **observer telemetry** (capture successes /
  failures, extraction counts). Both serve the "measurable failure" value — make the
  observer's and recall's *decisions* visible, not just their outputs.

---

## 6. Scope (what we are deliberately NOT building yet)

### What Jarvy remembers (the subject rule)

Jarvy's memory is **user-and-self-centric**. Every object is ABOUT exactly one of three
subjects:
- **user** — the human's facts, preferences, plans, promises, commitments.
- **jarvy** — Jarvy's own opinions, self-observations, stances.
- **relationship** — running bits, shared threads, open questions between the two of them.

A **third party is never a subject — only an incidental `entity`.** Max matters solely
as the object of *Brad's* promise; Jarvy stores the promise (`subject=user`), never a
fact about Max. This is enforced **structurally**, not by prompt goodwill: the observer
drops any candidate whose `subject` ∉ {user, jarvy, relationship}. Jarvy therefore
*cannot* accrete a person-profile.

**No PRM drift — hard line.** Jarvy is not, and must not become, a people-knowledge
base. The PRM-via-MCP boundary floated earlier is a **maybe, not a plan**; the
user-and-self core must hold on its own first. Do not build toward it. *(Demonstrated
2026-08-12: third-party trivia records as nothing; casual self-facts + marked
commitments are kept; the subject guard held with zero leaks.)*

- **No preseeded knowledge.** Jarvy starts empty and learns from lived turns.
- **No people-knowledge store.** Entities are incidental strings on objects, never
  subjects (the subject rule above is the structural guard). A PRM domain *might* later
  plug in via MCP — but only maybe, and only after this holds.
- **Dedup is handled as it arises**, not preemptively (see §7.5).
- **Candidate → canonical promotion** exists as a status but its *rule* is a
  deliberate stub (see §6-promotion + Open Questions).

**Promotion (candidate → canonical).** Canonical = Jarvy treats it as settled and
checks new candidates against it; a candidate is fully usable, just not yet settled and
unable to overwrite anything canonical. This lets Jarvy learn continuously without one
stochastic observation rewriting identity.

Promotion is **per type**, and counts **distinct sessions, not raw `observed_count`** —
five mentions in one rant is one signal, not five (objects track `sessions_seen`, §3).

Signals (any can fire):
- **Explicit confirmation** — the user directly affirms it. Strongest; promotes alone.
- **Distinct-session repetition** — seen across N separate sessions, no contradiction.
- **Survival** — a candidate that goes uncontradicted over time hardens passively.

Defaults (conservative, tunable):

| Type | Promotes when |
|---|---|
| `fact`, `relationship` | explicit confirmation, OR ≥2 distinct sessions with no contradiction |
| `running_bit` | recurs in ≥2 distinct sessions (a bit that comes back is a bit) |
| `opinion`, `self_observation`, `interest` | ≥3 distinct sessions — or stays candidate forever; soft is fine |
| `event` | n/a — a single-source record, canonical-as-logged; not a belief to promote |
| `promise`, `open_question` | n/a — lifecycle status (open → resolved / fulfilled / dropped), not candidate/canonical |

**Demotion is never automatic.** A contradicted canonical does not silently flip — it
raises a contradiction finding (§7.5); demotion is a deliberate repair outcome.

---

## 7. THE OBSERVER

The background worker. Everything above depends on it; it is the one piece `plan.md`
left as "plumbing," and it is not plumbing — it is the cognition. Foreground Jarvy
"just talks" precisely because the observer does all of this.

### 7.1 Contract

- Runs in a parallel model slot, small context, after each turn (cadence: §7.7).
- **Untrusted nominator** (invariant #4): degrades to *no objects* on any model/parse
  failure; never mutates state inline; never blocks Jarvy.
- **Write discipline:** it appends and links. It does not overwrite canonical state —
  a conflict becomes a flagged finding, not a silent edit.
- Emits a fresh **hot state** projection every turn.
- **Acks the turn** when done — the signal that releases the turn for eviction.

### 7.2 The loop

```
read: this turn (+ prior N in active context) + relevant current state
extract: candidate objects from the turn        (model call, JSON, untrusted)
for each candidate:
    resolve against existing state (match on entities + type + content)
      ├─ no match            → add as new candidate object
      ├─ matches existing    → update: bump observed_count, refresh last_seen,
      │                                 add source ref, maybe promote (§6)
      ├─ elaborates existing  → link (add to links[])
      └─ conflicts a canonical → FLAG contradiction finding (do NOT overwrite)
update hot state projection
ack turn
```

### 7.3 Extraction call

- Input: the turn text (+ small window), plus a compact view of state the turn might
  touch (entities mentioned, active threads).
- Output: a JSON array of candidate objects (the §3 shape, minus system-assigned
  fields like `id`/`observed_count`/timestamps).
- Tolerant parse: strip fences, take the outermost array, `json.loads`, require a list;
  anything else → `[]`. (Same posture as the halcyon extractor's parse.)
- No verbatim-span gate (invariant #2). The object carries `source` = this turn's ref.

### 7.4 Salience — deterministic, two sources

No model call. A level is the **max** of two deterministic sources, so it never depends
on the user saying a magic word.

**A. Type-derived baseline (structural — needs no tuning).** The object's `type`
implies a floor. Robust by construction: a promise is important because it's a promise.

| Baseline | Types |
|---|---|
| `high` | `promise` (actionable — you'll be reminded of it) |
| `medium` | `fact`, `relationship`, `opinion`, `self_observation`, `interest`, `running_bit`, `open_question` |
| `low` | `event` (high-volume, mostly trivial; rises via `observed_count` / reference) |

**B. Marker bumps (lexical — config-driven, tunable).** Explicit cues in the turn raise
the level above baseline. This is the only layer that wants tuning against real
transcripts — and because it only *bumps*, mis-tuning degrades gracefully instead of
dropping anything.

| Bump to | Cue (starting set) |
|---|---|
| `critical` | flagged identity-defining / "never forget this" |
| `high` | "remember this", "don't forget", explicit importance |

Markers live in **config, not code** — tuning is a data edit, verified by behavior,
never a code change. The halcyon governance markers (`destructive`, `refusal_capacity`)
do not transfer; they're replaced by this set.

Rationale: discrete + reason-coded = every score audits back to the rule that fired, at
zero compute. Three cheap axes that don't collide: `observed_count` = ranking over time,
`sessions_seen` = promotion, `salience` = importance at capture.

### 7.5 Dedup & contradiction — read/repair, non-blocking

Modeled on the halcyon `repair.py` posture: a **read-only findings emitter**, separate
from the write path. The observer writes freely; a maintenance pass surfaces findings
(`these two objects look like the same thread`, `this candidate conflicts with a
canonical fact`) with severity + evidence. Resolution is its own step, never inline.
This is what "deal with dedup as it comes up" means concretely — the write path stays
fast and simple, and reconciliation is a deliberate, auditable pass.

**Resolution — tiered by status, run off the hot path.** A **reconciliation pass**
(not the per-turn observer) consumes accumulated findings — triggered by finding
backlog (halcyon `find_repairs` threshold style) or at a session boundary, never
mid-turn. It applies:

| Conflict | Resolution |
|---|---|
| candidate vs candidate | Low stakes, nothing settled. Keep both, link as conflicting; **promotion (§6) decides** — whichever earns distinct-session support wins, the other ages out. No user, nothing canonical touched. |
| candidate vs canonical | Canonical **stands by default** (write discipline). The candidate can't overwrite it. But if the candidate keeps recurring and crosses its promotion bar, that's a signal the canonical may be stale → **escalate to the user**; demotion happens only on their confirmation (§6: never automatic). |
| canonical vs canonical | Serious and rare. Mark both **disputed** (neither trusted for recall) and **escalate immediately**. |

**Escalation surfaces as character, not a dialog.** When Jarvy needs the user to settle
a conflict, he raises it the way a person with continuous memory would — "wait, didn't
you used to hate RGB? now you're buying it." The epistemic machinery becomes persona:
the same event that resolves the contradiction is Jarvy *noticing the change*. Escalations
batch to natural boundaries or fire when the topic is already live — never an interrupt.

**A resolved correction is recorded, not just applied** (the humor-bot `memory.py` shape:
"things I had to have explained"). When a contradiction resolves, log a learning record —
*what Jarvy believed → what the user said → what Jarvy now understands* — append-only,
with the **wrong belief preserved alongside the fix** (a correction is a new entry, never
an edit). This turns a correction from a transient flag into a recallable memory with
provenance to both the mistake and the human's words: Jarvy can later say "last time I had
this wrong, you set me straight on X," and a future extractor can re-examine the whole
correction history. Never delete the superseded belief.

**A Repair Desk makes the reconciliation pass a *place*, not an abstraction** (Gemini
build, 2026-08-12). Findings shouldn't just accumulate in a table — they surface on a
review surface where each pending finding (dedup candidate, candidate-vs-canonical
conflict, capture failure) shows its evidence and its available resolutions. This keeps
"resolution is its own step" concrete and auditable: the off-hot-path pass has a home the
operator can actually look at, instead of findings quietly piling up unseen.

### 7.6 What the observer does NOT do

- Does not summarize or compress transcript text.
- Does not decide truth, or overwrite canonical state.
- Does not maintain people profiles.
- Does not block, gate, or slow the foreground.
- Does not invent salience numbers.

### 7.7 Cadence

Default: **every substantive turn, concurrent, pre-filtered.**
- The observer fires when a turn completes and runs in its own slot alongside Jarvy's
  next generation. Parallel slots share weights, so it does **not block** the foreground
  — it splits GPU throughput while it works.
- A **free deterministic pre-filter** skips the expensive extraction call on low-content
  turns (bare acks — "lol yeah", no entities, no verbs, below a length floor). Nothing
  to extract → skip. Per-turn freshness for turns that matter, zero cost for turns that
  don't.
- Per-turn cost when it *does* fire ≈ one E4B extraction call + one embed call. Salience
  is free; resolve/link is cheap DB work.

Fallback (only if measured contention hurts Jarvy's perceived latency): **batch every K
turns.** This raises the active-context floor to ≥K — invariant #3 forbids evicting an
uncaptured turn, so unevicted turns must fit — and adds up-to-K-turns lag to state. Pick
the smallest K that recovers latency.

Decision rule: measure with both slots hot (§5). Is Jarvy's response latency acceptable
while the observer runs? Yes → per-turn. No → batch, smallest K. The mechanism is
locked; only this branch is empirical.

### 7.8 Capture handshake (the eviction gate)

Invariant #3 (no eviction until capture) needs a concrete, durable signal.

- Each transcript turn carries a durable `capture_status`: `pending → captured | failed`,
  stored on the transcript record (like halcyon's `paper_extractions.state`, so a
  crash/resume knows exactly what's outstanding).
- The observer sets `captured` when it finishes a turn — **including a pre-filter skip.**
  "Nothing to extract" is a valid capture, not a gap; otherwise trivial turns pile up as
  `pending` and jam eviction.
- **On failure** (untrusted nominator, invariant #4): retry up to R times. Still failing
  → mark `failed`, emit a repair finding (the "measurable failure of memory capture"),
  and allow eviction anyway. The turn is **not lost** — raw transcript is forever and
  reprocessable, so a `failed` turn is recoverable by a future extractor. A miss is
  flagged and recoverable, never silent and never unbounded.
- **Eviction rule:** a turn leaves active context only when
  `capture_status ∈ {captured, failed}` **and** it is older than a small always-kept
  recent window (the last few turns stay for fluency regardless of capture).

This keeps the gate durable, bounded (a broken observer can't pin context forever), and
consistent with graceful degradation.

### 7.9 Ground-truth & calibration (background, passive — never gates anything)

Everything in §6 promotion and §7.4 salience is Jarvy's **self-report**: he assigns his
own confidence with no external referent, so none of it is falsifiable. This layer adds
the one signal that is — the user's own verdicts. (Borrowed from the humor-bot
`ratings.py` shape, whose lesson is that self-assessment is theatre until it's checked
against ground truth.)

**Strictly passive — harvested, never solicited.** Jarvy NEVER asks "was that right?"
A verdict is captured only when one occurs naturally, on the rare epoch where it does:
- a **contradiction the observer already flags** (§7.5) when the user says something
  conflicting — a natural *correction* verdict, logged with zero new interaction;
- an **incidental confirmation** ("yeah, exactly") or explicit correction ("no, I never
  said that") that happens to land in normal speech.
Nothing is prompted for. The ~99% of epochs carrying no verdict cost nothing.

**Stored separately, never mixed into Jarvy's own numbers** (`ratings.py` discipline).
Verdicts live in their own append-only log, keyed to object id + source epoch, so the
self-report (salience / status) and the ground truth stay independent and comparable.

**Calibration is an optional health metric, not a runtime dependency.** Periodically, or
on demand, ask: do Jarvy's high-confidence memories (canonical / high-salience) get
contradicted *less* than his low-confidence ones? If promoted and candidate memories are
contradicted at the same rate, promotion carries no information — a real, honest result,
and the first thing in this design that can be measurably *wrong*. Refuse to compute it
under a minimum (a handful of mixed verdicts — the humor bot's ≥4 rule): a calibration on
two data points is theatre.

**What it buys, for zero user effort:** it makes promotion/salience falsifiable and lets
the §6 thresholds (2 / 3 distinct sessions) be **tuned by evidence** instead of asserted
(e.g. if 2-session promotions get contradicted a lot, raise the bar). The system runs
fully with zero verdicts forever; this layer just turns accumulated conversational exhaust
into the one check that says whether the confidence machinery means anything. It is the
slowest, most optional layer in the design — glanced at after weeks, never fed.

---

## 8. Recall — assembling "objects relevant NOW"

Recall runs **before** Jarvy responds; the observer runs **after** (§4). So recall
cannot use the observer's reading of the *current* turn — that hasn't happened yet. Its
inputs are already-available and cheap:

- **Hot state** — written by the observer *last* turn. Its `active_people`,
  `current_topic`, and `open_threads` are pre-computed structured keys, free to reuse.
- **The current turn's surface** — literal tokens just spoken (proper nouns, known
  entity strings), matched directly.

Those two together **are** the "map the turn to a query" step the open question
worried about — and neither costs a model call. The embedding channel below is the
safety net for what they miss.

### 8.1 Two channels

**Channel A — structured (always on, no model call).**
- Keys = hot state `active_people` + `open_threads` + entity strings surface-matched in
  the current turn.
- **The user and Jarvy are never keys.** They are always "active," so they carry zero
  discriminating signal — keying on them was measured (2026-08-12) to dump every
  user-fact undifferentiated. Self-facts are entity-light by nature and are recalled by
  **Channel B** (semantic), ranked by relevance. Channel A keys only on genuine
  third-party / thread references.
- Query structured state: objects whose `entities` intersect the keys, or that link to
  an open-thread object. Filter by `type` and `salience` / `observed_count`.
- Precise, deterministic, cheap — for references that actually have a discriminating key.

**Channel B — semantic (additive, small model).**
- Embed the current turn (+ `current_topic`); nearest-neighbor over per-object
  embeddings.
- Catches oblique reference: "the light thing" → the RGB events; a callback that isn't
  lexically present.
- Object embeddings are maintained **incrementally by the observer** — each new/updated
  object's `content` is embedded once and stored (the halcyon `embeddings.sqlite`
  pattern). Recall-time cost is one turn-embed + a vector search, never re-embedding
  state.

### 8.2 Merge, rank, budget
- Union both channels, dedup by `id`.
- Rank by a cheap composite: `salience` level + `observed_count` + recency
  (`last_seen`) + retrieval score, with an **exact-entity (Channel A) precision boost**
  so a real entity hit always outranks a fuzzy neighbor.
- Cap to the active-context budget. Prefer an explicit **token budget** over a raw
  top-K (harvested from the Codex build): walk the ranked list, add each object's ~token
  cost, stop when the budget is hit. Top-K alone lets a few long objects blow the window.

### 8.3 Cold start & precision guard
- Empty state → recall returns nothing → Jarvy just talks. No special case.
- A semantic near-miss must never displace a structured exact hit (the precision boost
  guarantees this).

### 8.4 Runtime cost
Channel B needs a **small embedding model resident alongside E4B** (~a few hundred MB —
`nomic-embed` / `bge-small` class; fits comfortably, but counts against the §5 VRAM
budget and must be included when you measure). If v1 must be absolute-minimal VRAM,
Channel B can be deferred and recall runs on Channel A alone — at the cost of missing
oblique references until it's added. **Recommendation: include Channel B in v1** — a
cohost that only recalls when you say the exact name doesn't feel like it remembers.

### 8.5 Recalled ≠ supported (the assertion seam)

Recall returns objects that are **topically relevant** — Channel B is literally cosine
similarity, which measures relatedness, not support. That a memory was *retrieved* does
not mean it *supports* what Jarvy is about to assert. (The chatbot `governance.rs` proof
case: a pricing question scored 0.56 against a corpus that said nothing about pricing —
high similarity, zero support. A floor tuned to catch that would reject legitimate hits;
similarity simply cannot answer supportability.)

So there is a **seam between "recalled" and "asserted as memory,"** distinct from recall's
relevance ranking:
- **Recall stays generous.** Jarvy pulls topically-relevant memories freely to *color*
  conversation — associations, callbacks, vibe. No gate on that; a cohost should be
  reminded loosely, the way people are.
- **Assertion is gated.** When Jarvy states something *as memory* ("you told me you'd cut
  caffeine"), the claim must trace to an object that actually **supports** it, not merely
  one that scored near the topic. If recall returned only topically-near-but-unsupporting
  memories, Jarvy **declines to assert** — he hedges ("I *think* you mentioned…?") or asks,
  never confabulates. Declining is correct (invariant #4), carries a remedy (ask), and is
  distinct from an error.

Today the gate's predicate can be mechanical (does a recalled object's `content` actually
contain the asserted fact, vs. just share its topic). The point is that the **enforcement
point exists** and the assertion path routes through it — so a real support verdict (one
that *reads* the object instead of scoring it) can be swapped in later without re-plumbing.
This is the recall-side twin of invariant #2: #2 guarantees every memory *has* a source;
this guarantees a topically-retrieved memory isn't silently treated as *support* for a claim.

---

## 9. Decision ledger — all resolved

Every design question below is now answered in the sections above. The hardware
**measurements are done** (§5 measured block, 2026-08-12): the full stack fits in 7.7 GB
of 16 GB with mild contention, and `OLLAMA_NUM_PARALLEL≥2` is a hard requirement. What
remains is only **knobs** (values to tune once there are real transcripts). Nothing here
blocks starting the build.

1. **Recall mechanism.** ✅ RESOLVED — see §8. Two channels (structured always-on +
   additive semantic), keyed off hot state + the current turn's surface, merged with an
   exact-entity precision boost. Embedding model = `nomic-embed-text` (already on the
   box), negligible marginal VRAM (§5 measured block).
2. **Promotion thresholds.** ✅ RESOLVED — see §6. Per-type rules on distinct-session
   count + explicit confirmation; demotion only via repair, never automatic. The
   specific session counts (2 / 3) are the tunable knobs.
3. **Salience marker set.** ✅ RESOLVED — see §7.4. Robust baseline is now type-derived
   (no tuning); lexical markers only bump, live in config, and degrade gracefully.
   Remaining tuning is the bump cue list, and it's no longer load-bearing.
4. **Observer cadence.** ✅ RESOLVED — see §7.7. Per-substantive-turn + free
   pre-filter, batching only as a measured fallback. Only the empirical branch remains
   (does per-turn latency hold with both slots hot, §5) — needs hardware.
5. **Capture-ack mechanism.** ✅ RESOLVED — see §7.8. Durable per-turn `capture_status`
   (`pending → captured | failed`); pre-filter skips ack; failures retry then flag +
   evict (recoverable via reprocessing). Knob: retry count R.
6. **Contradiction resolution.** ✅ RESOLVED — see §7.5. Tiered by candidate/canonical
   status, run off the hot path by a reconciliation pass; user escalations surface as
   Jarvy noticing the change, not a dialog. Knobs: backlog trigger threshold, what
   counts as a natural escalation boundary.
```
