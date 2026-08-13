# External decisions — Jarvy build

Choices **SPEC.md does not dictate**, with reasoning, so the bake-off can compare where
each builder diverged. This build was reworked 2026-08-12 to match the spec after it
absorbed harvests from the parallel builds; the decisions below reflect the current state.

Built by: Claude (Fable 5). Under the hood: `gemma4:e4b` + `nomic-embed-text` via Ollama.

---

## Stack & runtime

1. **Python stdlib only + Ollama. No web framework, no pip installs.** Reproducible
   artifact that runs anywhere with `python3` + `ollama`, zero dependency friction — the
   point being a *local, cheap* stack. Cost: hand-rolled HTTP.

2. **Threaded server + thread-local sqlite connections** (harvested from the Codex build).
   Each request thread gets its own connection via `threading.local` (WAL, autocommit), so
   there's no global lock and no thread-bound-connection crash. (The first version was
   single-threaded to dodge exactly that; this is the better answer.)

3. **Async observer on a bounded worker** (harvested from Codex). The foreground returns
   the reply immediately and submits `observe()` to a single-worker pool, so the observer
   never blocks Jarvy (SPEC §4/§7.1). Documented tradeoff: `/state` is eventually
   consistent — an epoch shows `pending` for a beat after the reply, then flips to
   `captured`. The UI polls once ~2.5s later to catch the async memory.

4. **Fail-fast model readiness** (harvested from Codex). Startup and every `/epoch` check
   Ollama + both model tags; the server refuses to start (or 503s) with the missing list,
   never a silent model-free fallback. `--allow-unready` inspects the UI only.

5. **`ExtractionProvider` seam** (harvested from Gemini). The observer talks to a
   duck-typed provider (`.generate` + `.embed`), so a deterministic simulator can replace
   Ollama for tests without touching observer logic. (The live Ollama provider is the only
   one shipped; the seam is the point.)

6. **`think=False` on every E4B call.** Measured: E4B's thinking otherwise eats the token
   budget and returns empty for structured/transcription tasks.

7. **Context 8192 for both foreground and observer.** SPEC §5 allows asymmetric; 8k fits
   trivially and the demo needs no 64k. One edit in `config.py` to change.

---

## Memory mechanics

8. **Dedup on embedding cosine ≥ 0.82, not token overlap.** Token Jaccard missed
   paraphrase ("codes best late at night, 2am" vs "best coding around 2am" = 0.46) and
   silently broke promotion. Cosine is the "meaning not prose" (invariant #5) way. In
   `config.py`.

9. **Promotion split:** `fact/relationship/running_bit` = 2 sessions,
   `opinion/self_observation/interest` = 3; `event/promise/open_question` never promote.

10. **`OBSERVE_JARVY = False`** — observe user epochs only in v1. Observing Jarvy's own
    quips turned every joke into a `self_observation`. Deliberate divergence from the
    spec's "jarvy is a subject," reversible in `config.py`.

11. **Assertion seam (§8.5) = prompt construction.** The MEMORY block handed to Jarvy
    contains *only* recalled objects; the identity kernel forbids asserting anything not
    in it. The mechanical support gate the spec allows for now.

12. **Findings / repair desk (§7.5).** Real findings now emit from two precise signals:
    a **capture failure** (observer got no model response after retries → `failed` +
    finding), and a **user contradiction of a canonical** memory (correction verdict +
    high-severity finding). A conservative object-vs-object `possible_conflict` also fires
    when a new candidate lands in the cosine band [0.55, 0.82) against a same-subject
    canonical. The UI Repair Desk lists open findings with a resolve button.

13. **Ground-truth harvest = marker lists + best-overlap target** (§7.9). Passive: detects
    natural corrections/confirmations by phrase, attaches the verdict to the highest
    content-overlap memory. Kept separate from objects' own numbers; calibration refuses
    under 4 verdicts.

14. **Token-budget recall** (harvested from Codex) — walk the ranked list by ~token cost,
    stop at the budget (800), hard cap K=4. Keeps a few long memories from blowing the
    window.

15. **Session = calendar date, overridable per request** (for simulating multiple days).

16. **Identity kernel: homie-shaped, not cohost-shaped.** Jarvy is the user's *friend* who
    happens to co-host a podcast — not a show persona. (Corrected 2026-08-12; the podcast
    was pulling the voice toward show-prep when the memory was always user-and-self
    centric.)

---

## Honest limitations (poke at these)

- **Recall precision on self-facts is soft.** Entity-light memories ("I code at 2am") are
  found by the semantic channel unreliably; a correct reply often rides the recent-epoch
  window rather than recall proper. The §8 nuance the spec already flags.
- **Redundant findings.** A single correction can raise both a `contradiction` and a
  `possible_conflict` (the negation gets extracted as its own candidate). Harmless — the
  repair desk shows both — but noisy; a dedup on findings would be the fix.
- **Verdict target is crude** (best content-token overlap) — will misattribute a verdict
  if two memories share vocabulary.
- **Extraction is prompt-sensitive** — measured to flip capture on casual self-facts with
  wording; few-shot helps, not benchmarked at scale.
- **Multimodal:** image observation works (E4B native); audio uses the disciplined ASR
  prompt (measured on clean speech + music), unbenchmarked on hard audio.

---

## Demonstrated working (live, `gemma4:e4b`, 2026-08-12, reworked build)

- Homie voice + async memory: reply returns immediately, telemetry shows the epoch
  `pending`, then `captured` a beat later.
- Same self-fact across two sessions (different words) → **deduped + auto-promoted to
  canonical** (1 object, 2 sessions).
- Correction ("no, I never said that") → `contradicted` verdict (high) + correction record
  + **two repair-desk findings**; Jarvy pushed back *in character*.
- Calibration correctly refused under the 4-verdict floor.
- Fail-fast `/ready` reports `{ready:true}` with both models present.
