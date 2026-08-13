# Jarvy

A persistent-identity conversational companion — your **friend** who remembers, who
happens to co-host a podcast with you. Built from [SPEC.md](SPEC.md); choices not in the
spec are in [DECISIONS.md](DECISIONS.md).

Jarvy talks like a homie. Behind the conversation an **observer** watches every turn (on a
background worker, so it never blocks his reply), extracts durable memories about *you* —
and only you; it can't build profiles on other people — promotes them to canonical once
they hold across sessions, recalls them when relevant, and **refuses to fabricate**: no
memory → he hedges instead of inventing one.

## Run

Needs [Ollama](https://ollama.com) with two models. The server **fails fast** if either is
missing (no silent fallback):

```bash
OLLAMA_NUM_PARALLEL=2 ollama serve      # ≥2 so the observer doesn't serialize behind Jarvy
ollama pull gemma4:e4b                   # or set config.MODEL to your local Gemma 3n E4B tag
ollama pull nomic-embed-text
python3 -m jarvy.server                  # -> http://127.0.0.1:8770  (--allow-unready to just see the UI)
```

Open the URL. Type, **hold 🎙 to talk**, or **🖼 to show him something**. The right panel is
a live memory console:

- **Telemetry** — epochs, capture states, memories, canonical count, verdicts, open findings.
- **Hot state** — the live projection.
- **Repair desk** — open findings (contradictions, capture failures) with a resolve button.
- **Memory** — objects as candidates → ★ canonical, with subject / type / salience / counts.
- **Ground truth · calibration** — verdicts and the falsifiability check.

Memory lands a *beat after* his reply (the observer is async) — the panel polls to catch it.

Things to try:
- Tell him a habit ("I do my best work at 2am") → watch it become a memory.
- Ask something you never told him → he hedges, doesn't invent.
- Say the habit again on a new **session** date (top-right box) → it dedupes and promotes to canonical.
- Correct him ("no, I never said that") → a verdict + a repair-desk finding land, and he pushes back in character.

## Layout

```
SPEC.md            the architecture (what this is built to)
DECISIONS.md       choices not dictated by the spec, with why
jarvy/
  config.py        every knob + the homie identity kernel
  model.py         Ollama client (generate + embed + readiness; images = vision AND audio)
  store.py         sqlite (thread-local): epochs, objects, verdicts, corrections, findings
  observer.py      §7 — extract (via ExtractionProvider seam), resolve/dedupe, promote,
                   harvest verdicts, emit findings
  salience.py      §7.4 — deterministic salience
  recall.py        §8 — structured + semantic, token-budgeted
  hotstate.py      §3 — the live projection
  jarvy.py         §4 — foreground response + assertion seam (§8.5)
  transcribe.py    §5 — disciplined ASR prompt (do not simplify)
  calibration.py   §7.9 — ground-truth calibration health metric
  server.py        threaded stdlib HTTP; async observer worker; fail-fast readiness
  ui.html          chat + live memory console (telemetry, repair desk, memory, calibration)
demo.py            headless script proving "loss of context ≠ loss of knowledge"
```

Stdlib + Ollama. No pip install, no build step.
