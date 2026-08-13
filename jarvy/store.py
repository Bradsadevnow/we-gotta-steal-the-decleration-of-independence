"""SQLite stores (SPEC §3).

- epochs      : raw evidence — what was said, + perception_refs, + capture_status
- objects     : structured knowledge — the memories (subject/salience/status/counts)
- verdicts    : ground-truth log (SPEC §7.9), kept SEPARATE from objects' own numbers
- corrections : learning records (SPEC §7.5), append-only, wrong belief preserved
- findings    : repair-desk queue (SPEC §7.5) — dedup/conflict/capture-failure, resolvable

Concurrency: **thread-local connections** (harvested from the Codex build, SPEC §5) so a
threaded server is safe with no global lock. WAL + autocommit. Append-only in spirit:
objects bump counts and promote, never rewrite content; a correction is a new row.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class Store:
    def __init__(self, path="jarvy.db"):
        self.path = str(path)
        self._local = threading.local()
        self._init()

    def db(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn = conn
        return conn

    def _init(self):
        self.db().executescript("""
        CREATE TABLE IF NOT EXISTS epochs(
            session TEXT, idx INTEGER, speaker TEXT, ts TEXT, text TEXT,
            perception_refs_json TEXT, capture_status TEXT DEFAULT 'pending',
            PRIMARY KEY(session, idx));
        CREATE TABLE IF NOT EXISTS objects(
            id TEXT PRIMARY KEY, type TEXT, subject TEXT, status TEXT, content TEXT,
            entities_json TEXT, source TEXT, salience_level TEXT, salience_reasons_json TEXT,
            links_json TEXT, observed_count INTEGER, sessions_json TEXT,
            first_seen TEXT, last_seen TEXT, embed_json TEXT);
        CREATE TABLE IF NOT EXISTS verdicts(
            id TEXT PRIMARY KEY, object_id TEXT, verdict TEXT, confidence TEXT, source TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS corrections(
            id TEXT PRIMARY KEY, object_id TEXT, believed TEXT, said TEXT, understood TEXT, source TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS findings(
            id TEXT PRIMARY KEY, kind TEXT, severity TEXT, object_ids_json TEXT,
            evidence TEXT, status TEXT, at TEXT);
        """)

    # --- epochs (evidence) -----------------------------------------------------
    def add_epoch(self, session, idx, speaker, text, perception_refs=()):
        self.db().execute(
            "INSERT OR REPLACE INTO epochs(session,idx,speaker,ts,text,perception_refs_json,capture_status)"
            " VALUES(?,?,?,?,?,?,'pending')",
            (session, idx, speaker, _now(), text, json.dumps(list(perception_refs))))

    def set_capture(self, session, idx, status):
        self.db().execute("UPDATE epochs SET capture_status=? WHERE session=? AND idx=?",
                          (status, session, idx))

    def recent_epochs(self, n):
        cur = self.db().execute(
            "SELECT session,idx,speaker,text,capture_status FROM epochs ORDER BY rowid DESC LIMIT ?", (n,))
        return list(reversed([tuple(r) for r in cur.fetchall()]))

    def next_index(self, session):
        row = self.db().execute("SELECT MAX(idx) FROM epochs WHERE session=?", (session,)).fetchone()
        return (row[0] or 0) + 1

    # --- objects (knowledge) ---------------------------------------------------
    def add_object(self, o):
        self.db().execute(
            "INSERT INTO objects(id,type,subject,status,content,entities_json,source,salience_level,"
            "salience_reasons_json,links_json,observed_count,sessions_json,first_seen,last_seen,embed_json)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (o["id"], o["type"], o["subject"], o["status"], o["content"], json.dumps(o["entities"]),
             o["source"], o["salience_level"], json.dumps(o["salience_reasons"]), json.dumps(o["links"]),
             o["observed_count"], json.dumps(o["sessions"]), o["first_seen"], o["last_seen"],
             json.dumps(o.get("embed") or [])))

    def update_object(self, oid, observed_count, sessions, last_seen, source):
        self.db().execute(
            "UPDATE objects SET observed_count=?,sessions_json=?,last_seen=?,source=? WHERE id=?",
            (observed_count, json.dumps(sessions), last_seen, source, oid))

    def promote_object(self, oid):
        self.db().execute("UPDATE objects SET status='canonical' WHERE id=?", (oid,))

    def get_object(self, oid):
        cur = self.db().execute("SELECT * FROM objects WHERE id=?", (oid,))
        row = cur.fetchone()
        return self._row(dict(row)) if row else None

    def all_objects(self):
        cur = self.db().execute("SELECT * FROM objects")
        return [self._row(dict(r)) for r in cur.fetchall()]

    # --- verdicts / corrections (ground truth) ---------------------------------
    def add_verdict(self, object_id, verdict, confidence, source):
        self.db().execute("INSERT INTO verdicts VALUES(?,?,?,?,?,?)",
                          (_id("v"), object_id, verdict, confidence, source, _now()))

    def all_verdicts(self):
        cur = self.db().execute("SELECT object_id,verdict,confidence,source,at FROM verdicts")
        return [{"object_id": r[0], "verdict": r[1], "confidence": r[2], "source": r[3], "at": r[4]}
                for r in cur.fetchall()]

    def add_correction(self, object_id, believed, said, understood, source):
        self.db().execute("INSERT INTO corrections VALUES(?,?,?,?,?,?,?)",
                          (_id("c"), object_id, believed, said, understood, source, _now()))

    def all_corrections(self):
        cur = self.db().execute("SELECT object_id,believed,said,understood,source,at FROM corrections")
        return [{"object_id": r[0], "believed": r[1], "said": r[2], "understood": r[3],
                 "source": r[4], "at": r[5]} for r in cur.fetchall()]

    # --- findings (repair desk, SPEC §7.5) -------------------------------------
    def add_finding(self, kind, severity, object_ids, evidence):
        self.db().execute("INSERT INTO findings VALUES(?,?,?,?,?,?,?)",
                          (_id("f"), kind, severity, json.dumps(list(object_ids)), evidence, "open", _now()))

    def all_findings(self, status=None):
        q = "SELECT id,kind,severity,object_ids_json,evidence,status,at FROM findings"
        args = ()
        if status:
            q += " WHERE status=?"; args = (status,)
        cur = self.db().execute(q + " ORDER BY at DESC", args)
        return [{"id": r[0], "kind": r[1], "severity": r[2], "object_ids": json.loads(r[3] or "[]"),
                 "evidence": r[4], "status": r[5], "at": r[6]} for r in cur.fetchall()]

    def resolve_finding(self, fid):
        self.db().execute("UPDATE findings SET status='resolved' WHERE id=?", (fid,))

    # --- telemetry (auditability, SPEC §5 / §7.9) — computed, never a drifting counter
    def telemetry(self):
        d = self.db()
        cap = dict(d.execute("SELECT capture_status,COUNT(*) FROM epochs GROUP BY capture_status").fetchall())
        return {
            "epochs": d.execute("SELECT COUNT(*) FROM epochs").fetchone()[0],
            "captured": cap.get("captured", 0), "pending": cap.get("pending", 0), "failed": cap.get("failed", 0),
            "objects": d.execute("SELECT COUNT(*) FROM objects").fetchone()[0],
            "canonical": d.execute("SELECT COUNT(*) FROM objects WHERE status='canonical'").fetchone()[0],
            "verdicts": d.execute("SELECT COUNT(*) FROM verdicts").fetchone()[0],
            "open_findings": d.execute("SELECT COUNT(*) FROM findings WHERE status='open'").fetchone()[0],
        }

    @staticmethod
    def _row(d):
        d["entities"] = json.loads(d.pop("entities_json") or "[]")
        d["salience_reasons"] = json.loads(d.pop("salience_reasons_json") or "[]")
        d["links"] = json.loads(d.pop("links_json") or "[]")
        d["sessions"] = json.loads(d.pop("sessions_json") or "[]")
        d["embed"] = json.loads(d.pop("embed_json") or "[]")
        return d
