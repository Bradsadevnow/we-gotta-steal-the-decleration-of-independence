"""Ollama client — generate + embeddings. stdlib only.

Foreground Jarvy and the observer are parallel calls to the SAME loaded weights
(SPEC §5). Deploy with OLLAMA_NUM_PARALLEL>=2 or the observer serializes behind
Jarvy (measured 2026-08-12).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class Ollama:
    def __init__(self, host="http://localhost:11434", model="gemma4:e4b",
                 embed_model="nomic-embed-text", num_ctx=16384):
        self.host = host.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self.num_ctx = num_ctx

    def _post(self, path, payload):
        req = urllib.request.Request(
            self.host + path, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())

    def readiness(self):
        """Fail-fast (SPEC §5, Codex harvest): is Ollama up and are both models pulled?
        Returns {ready, missing, error} — the server 503s / refuses to start on not-ready
        rather than silently degrading."""
        try:
            with urllib.request.urlopen(self.host + "/api/tags", timeout=3) as r:
                data = json.loads(r.read().decode())
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            return {"ready": False, "missing": [self.model, self.embed_model],
                    "error": f"Ollama unreachable at {self.host}: {e}"}
        names = {m.get("name") for m in data.get("models", [])} | {m.get("model") for m in data.get("models", [])}
        aliases = names | {n.removesuffix(":latest") for n in names if n}
        missing = [m for m in (self.model, self.embed_model) if m not in aliases]
        return {"ready": not missing, "missing": missing,
                "error": (f"missing models: {', '.join(missing)}" if missing else None)}

    def generate(self, system, prompt, num_predict=512, temperature=0.0,
                 images=None, think=False):
        """Untrusted nominator: returns '' on any failure, never raises (SPEC §7.1).

        `images` is a list of base64 payloads — Ollama routes both image AND audio
        through this field for E4B (measured). `think` defaults off: E4B's thinking
        otherwise eats the token budget and returns empty (measured)."""
        payload = {
            "model": self.model, "system": system, "prompt": prompt,
            "stream": False, "think": think,
            "options": {"num_ctx": self.num_ctx, "num_predict": num_predict,
                        "temperature": temperature},
        }
        if images:
            payload["images"] = images
        try:
            return self._post("/api/generate", payload).get("response", "")
        except (urllib.error.URLError, TimeoutError, ValueError):
            return ""

    def embed(self, text):
        """Returns [] on failure — recall degrades to Channel A only (SPEC §8)."""
        try:
            d = self._post("/api/embeddings", {"model": self.embed_model, "prompt": text})
            return d.get("embedding") or []
        except (urllib.error.URLError, TimeoutError, ValueError):
            return []
