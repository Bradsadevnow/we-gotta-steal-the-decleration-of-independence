"""Foreground Jarvy — the cohost that talks (SPEC §4).

Generates a response grounded in recalled memory, with the assertion seam (SPEC §8.5)
enforced by construction: the MEMORY block is the ONLY thing he may state as memory. If
recall returned nothing that supports a claim, there's nothing in the block to assert, and
the identity kernel tells him to hedge rather than fabricate. That's the mechanical support
gate — a real "does this object support the claim" verdict can slot in later.
"""
from __future__ import annotations

from .config import IDENTITY


def respond(model, recalled, recent_epochs) -> str:
    if recalled:
        mem = "\n".join(f"- {h['content']}" for h in recalled)
    else:
        mem = ("(nothing specific recalled — if the user refers to something you'd only "
               "know from memory, don't fake it; hedge or ask)")
    convo = "\n".join(f"{sp}: {tx}" for sp, tx in recent_epochs)
    prompt = (
        "MEMORY (things you actually have on record — you may state THESE as memory, and "
        f"nothing else):\n{mem}\n\n"
        f"CONVERSATION:\n{convo}\n\n"
        "Respond as Jarvy to the latest line. Short, in character."
    )
    return (model.generate(IDENTITY, prompt, num_predict=220, think=False) or "").strip()
