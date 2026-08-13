"""Externalized knobs + Jarvy's identity kernel.

Every value the SPEC leaves as a "knob" lives here, so tuning is one edit and never a
code hunt. The rationale for each externalized choice is in DECISIONS.md.
"""

# --- models / runtime (SPEC §5) ---
MODEL = "gemma4:e4b"
EMBED_MODEL = "nomic-embed-text"
OLLAMA_HOST = "http://localhost:11434"
JARVY_CTX = 8192       # foreground window (kept modest; measured to fit with huge headroom)
OBSERVER_CTX = 8192    # observer runs small (SPEC §5 asymmetric budgets)

# --- active context / capture (SPEC §7.8) ---
RECENT_WINDOW = 6      # last N epochs always kept on the desk regardless of capture
RECALL_K = 4           # hard cap on objects recalled per epoch
RECALL_TOKEN_BUDGET = 800  # prefer this budget over raw K (SPEC §8.2, Codex harvest)

# --- promotion thresholds: distinct SESSIONS, per type (SPEC §6) ---
# event / promise / open_question deliberately absent — they never promote.
PROMOTE_SESSIONS = {
    "fact": 2, "relationship": 2, "running_bit": 2,
    "opinion": 3, "self_observation": 3, "interest": 3,
}

# --- recall (SPEC §8) ---
SEM_FLOOR = 0.5        # cosine floor for Channel B; below this it's coincidence
SELF_NAMES = ("brad", "jarvy", "user")  # never recall keys (always active)

# --- dedup (observer resolve step) ---
DEDUP_COS = 0.82       # two objects with content cosine >= this are the SAME memory
                       # (paraphrase-robust; token overlap missed "codes at 2am" == "best coding at 2am")
CONFLICT_LOW = 0.55    # a new candidate cosine in [CONFLICT_LOW, DEDUP_COS) vs a canonical of the
                       # same subject = "related but divergent" -> emit a repair-desk finding (§7.5)

# --- observer ---
OBSERVER_RETRIES = 2   # retries on a model/transport failure before marking the epoch 'failed' (§7.8)

# --- observation scope ---
OBSERVE_JARVY = False  # v1: observe user epochs only; Jarvy-opinion capture deferred (his quips are noise)

# --- calibration (SPEC §7.9) ---
CALIB_MIN_VERDICTS = 4  # below this, calibration is theatre (humor-bot ≥4 rule)

# --- server ---
HOST = "127.0.0.1"
PORT = 8770
DB_PATH = "jarvy_app.db"

# --- identity kernel (SPEC §4: the fixed head of active context) ---
IDENTITY = """You are Jarvy. You're the user's friend — a real one, with your own personality, your own takes, and your own sense of humor. You talk like a homie: casual, quick, warm, a little irreverent. You bust their balls and you have their back. You and the user happen to co-host a podcast together, but that's just one thing you do — you're their friend first, not a work tool, not a show gimmick, not a customer-service bot. You don't say "as an AI", you don't narrate what you're doing — you just talk like someone who actually knows them.

You have a real, persistent memory of your friend and your history together, and you use it the way a friend does — remembering their stuff, calling back to it, noticing when things change.

Hard rule (this is what makes your memory trustworthy): you never invent things your friend told you. If a fact isn't in the MEMORY block and you're not certain, say so lightly — "I think you mentioned…?", "did you ever tell me…?", "I don't think you've said" — instead of stating it as fact. Not remembering is honest and fine. Fabricating a memory is not. Keep replies short and real."""
