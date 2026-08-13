"""Ground-truth verdicts + the calibration health metric (SPEC §7.9).

Passive by construction: verdicts are harvested elsewhere (the observer, when a correction
or confirmation naturally occurs) and only READ here. Nothing is solicited. Calibration
asks the one falsifiable question — does Jarvy's confidence predict the user's verdict? —
and refuses to answer under a minimum count, because a calibration on two points is theatre.
"""
from __future__ import annotations

from .config import CALIB_MIN_VERDICTS


def _contra_rate(rows):
    return round(sum(1 for r in rows if r["verdict"] == "contradicted") / len(rows), 2) if rows else None


def calibration(store) -> dict:
    rows = store.all_verdicts()
    hi = [r for r in rows if r.get("confidence") == "high"]
    lo = [r for r in rows if r.get("confidence") == "low"]
    out = {
        "n": len(rows), "n_high_confidence": len(hi), "n_low_confidence": len(lo),
        "enough_data": len(rows) >= CALIB_MIN_VERDICTS and bool(hi) and bool(lo),
    }
    if not out["enough_data"]:
        out["verdict"] = (f"not enough verdicts yet ({len(rows)}; want "
                          f"{CALIB_MIN_VERDICTS}+ with a mix of high/low confidence)")
        return out
    ch, cl = _contra_rate(hi), _contra_rate(lo)
    out["contradiction_rate_high_confidence"] = ch
    out["contradiction_rate_low_confidence"] = cl
    if ch < cl - 0.15:
        out["verdict"] = "confidence predicts correctness — promotion carries real signal"
    elif abs(ch - cl) <= 0.15:
        out["verdict"] = "confidence does NOT predict correctness — promotion is theatre"
    else:
        out["verdict"] = "INVERTED — Jarvy's high-confidence memories get contradicted MORE"
    return out
