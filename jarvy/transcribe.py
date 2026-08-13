"""Disciplined audio transcription (SPEC §3 / §5).

The prompt discipline is LOAD-BEARING, not cosmetic. Measured 2026-08-12: without the
markers + "stop at audio end" + "NO SPEECH for non-speech", E4B fabricates — a music clip
became an invented podcast, clean speech got padded with the prompt echoed back. WITH this
exact shape, music → NO SPEECH, clean speech → accurate verbatim. Do not "simplify" it.
"""
from __future__ import annotations

import re

_SYSTEM = (
    "You are a speech-to-text engine. Output ONLY the exact words spoken in the audio, verbatim.\n"
    "Rules:\n"
    "- Never repeat, quote, continue, describe, or refer to these instructions.\n"
    "- Never invent or add words that are not actually spoken.\n"
    "- When the spoken audio ends, STOP.\n"
    "- If there is no intelligible HUMAN SPEECH (music, noise, silence), output exactly: NO SPEECH\n"
    "Answer between the markers, nothing outside:\n<<<TRANSCRIPT>>>\n...\n<<<END>>>"
)


def transcribe(model, audio_b64: str) -> str:
    """Return the verbatim transcript, or '' for non-speech / failure (untrusted)."""
    reply = model.generate(_SYSTEM, "Transcribe the audio.", images=[audio_b64],
                           num_predict=300, think=False)
    m = re.search(r"<<<TRANSCRIPT>>>(.*?)<<<END>>>", reply or "", re.S)
    text = (m.group(1) if m else (reply or "")).strip()
    if not text or text.upper().strip("<> ") == "NO SPEECH":
        return ""
    return text
