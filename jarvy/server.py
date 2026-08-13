"""Jarvy app server — stdlib http only (SPEC §4 flow, made a web app).

Per-epoch flow, in the SPEC's order — and now genuinely non-blocking (SPEC §4/§5):
  epoch arrives -> append -> RECALL (prior hot state) -> Jarvy responds -> RETURN
  ...then the OBSERVER runs on a background worker (extract/promote/harvest/repair,
  updates hot state, acks). So `/state` is eventually-consistent: an epoch may be
  `pending` for a beat after the reply (the documented tradeoff).

Threaded server + thread-local store (SPEC §5, Codex harvest). Fails fast if Ollama or
either model is missing — no silent model-free fallback.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config
from .calibration import calibration
from .hotstate import project
from .jarvy import respond
from .model import Ollama
from .observer import Observer
from .recall import recall
from .store import Store

HERE = Path(__file__).resolve().parent
MODEL = Ollama(model=config.MODEL, embed_model=config.EMBED_MODEL, num_ctx=config.JARVY_CTX)
STORE = Store(config.DB_PATH)
OBS = Observer(STORE, MODEL)
POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="observer")  # bounded: one at a time
HOT_LOCK = threading.Lock()
HOT = {"current_topic": "", "active_people": [], "open_threads": [],
       "available_callbacks": [], "unresolved_reference": None}


def _today():
    return time.strftime("%Y-%m-%d")


def _observe_task(session, idx, speaker, text, image):
    """Background: observe the epoch, then fold the result into hot state (SPEC §4)."""
    global HOT
    try:
        written = OBS.observe(session, idx, speaker, text, image_b64=image)
        with HOT_LOCK:
            HOT = project(written, HOT)
    except Exception:  # a broken observer must never take the server down
        STORE.set_capture(session, idx, "failed")


def handle_epoch(body: dict) -> dict:
    ready = MODEL.readiness()
    if not ready["ready"]:
        return {"error": ready["error"], "ready": False}

    session = body.get("session") or _today()
    text = (body.get("text") or "").strip()
    image = body.get("image")
    audio = body.get("audio")
    prefs = []

    if audio:
        from .transcribe import transcribe
        prefs.append("audio")
        spoken = transcribe(MODEL, audio)
        if not spoken:
            return {"reply": "(didn't catch any speech there)", "recall": [], "transcript": ""}
        text = spoken
    if image:
        prefs.append("image")
    if not text and not image:
        return {"error": "empty epoch"}

    idx = STORE.next_index(session)
    STORE.add_epoch(session, idx, "Brad", text, prefs)

    with HOT_LOCK:
        hot_snapshot = dict(HOT)
    hits = recall(text, hot_snapshot, STORE, MODEL, k=config.RECALL_K,
                  sem_floor=config.SEM_FLOOR, self_names=config.SELF_NAMES,
                  token_budget=config.RECALL_TOKEN_BUDGET)
    recent = [(sp, tx) for (s, i, sp, tx, cs) in STORE.recent_epochs(config.RECENT_WINDOW)]

    reply = respond(MODEL, hits, recent) or "(…)"

    j_idx = STORE.next_index(session)
    STORE.add_epoch(session, j_idx, "Jarvy", reply)
    STORE.set_capture(session, j_idx, "captured")  # OBSERVE_JARVY=False: ack without extraction

    # Observer runs AFTER the response, on the worker (SPEC §4 non-blocking).
    POOL.submit(_observe_task, session, idx, "Brad", text, image)

    return {"reply": reply, "transcript": text if audio else None, "recall": hits,
            "session": session, "telemetry": STORE.telemetry()}


def state_dump(session=None) -> dict:
    objs = sorted(STORE.all_objects(), key=lambda o: (o["status"] != "canonical", o["type"]))
    with HOT_LOCK:
        hot = dict(HOT)
    return {
        "objects": [{k: o[k] for k in ("id", "type", "subject", "status", "content",
                                       "salience_level", "observed_count", "sessions",
                                       "source", "entities")} for o in objs],
        "verdicts": STORE.all_verdicts(),
        "corrections": STORE.all_corrections(),
        "findings": STORE.all_findings(status="open"),
        "calibration": calibration(STORE),
        "telemetry": STORE.telemetry(),
        "hotstate": hot,
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = urlparse(self.path)
        if p.path in ("/", "/index.html"):
            self._send(200, (HERE / "ui.html").read_bytes(), "text/html; charset=utf-8")
        elif p.path == "/state":
            self._send(200, state_dump())
        elif p.path == "/ready":
            self._send(200, MODEL.readiness())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        if self.path == "/epoch":
            try:
                self._send(200, handle_epoch(body))
            except Exception as e:
                self._send(200, {"reply": f"(server error: {e})", "recall": []})
        elif self.path == "/resolve_finding":
            STORE.resolve_finding(body.get("id", ""))
            self._send(200, {"ok": True})
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-unready", action="store_true", help="serve UI even if models missing")
    args = ap.parse_args()
    ready = MODEL.readiness()
    if not ready["ready"] and not args.allow_unready:
        raise SystemExit(
            f"{ready['error']}\nStart Ollama with OLLAMA_NUM_PARALLEL=2 and pull "
            f"{config.MODEL} + {config.EMBED_MODEL}, or pass --allow-unready to inspect the UI.")
    srv = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    print(f"Jarvy live at http://{config.HOST}:{config.PORT}  (model={config.MODEL}, "
          f"ready={ready['ready']}, db={config.DB_PATH})")
    srv.serve_forever()


if __name__ == "__main__":
    main()
