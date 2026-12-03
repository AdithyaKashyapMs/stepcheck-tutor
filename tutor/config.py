"""Configuration. Keys are read from the environment (.env), never hard-coded."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if GEMINI_API_KEY in ("", "your_key_here", "paste_real_key_here"):
    GEMINI_API_KEY = ""

# Confirm the exact model ID in AI Studio: Gemini model names changed several times in 2026.
MODEL_ID = os.getenv("MODEL_ID", "gemini-3.5-flash-lite")
# Tried in order if MODEL_ID is busy (503), retired (404) or out of quota (429).
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-flash-lite").split(",") if m.strip()]

# Wording: 1 = let Gemini rephrase the persona templates (guarded); 0 = templates only.
LLM_WORDING = os.getenv("LLM_WORDING", "1") == "1" and bool(GEMINI_API_KEY)

DATA_DIR = ROOT / "data"
SAMPLES_DIR = ROOT / "samples"

# Image handling
MAX_IMAGE_SIDE = 1024  # px, longest side, before sending to Gemini

# Struggle score (struggle.py)
STRUGGLE_THRESHOLD = 3       # score >= this moves the student up one help rung
WRONG_RETRY_POINTS = 2       # wrong retry on the same step
CONFUSED_POINTS = 1          # "pata nahi" / "gottilla" / "idk"
IDLE_POINTS = 1              # 90 s idle
IDLE_SECONDS = 90

# Guard
MAX_REGENERATIONS = 2        # LLM rewrites before falling back to the safe template

# Numeric probes used to double-check symbolic equivalence
PROBE_VALUES = (2, 3, -1, 5, 7)


def gemini_available() -> bool:
    return bool(GEMINI_API_KEY)
