"""struggle.py — struggle score and the 5-rung help ladder.

Score: +2 per wrong retry on the same step, +1 per "pata nahi / gottilla / idk",
+1 for 90 s idle. When the score reaches the threshold (3) the student moves up one rung
and the score resets. The ladder never ends in the answer: the last rung is a Didi card.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import config

RUNGS = [
    {"id": "normal", "label": "Normal"},
    {"id": "two_lines", "label": "Two lines only"},
    {"id": "language", "label": "Language switch"},
    {"id": "raju", "label": "Raju's story"},
    {"id": "worked_example", "label": "Worked example (different problem)"},
    {"id": "didi", "label": "Didi card"},
]
MAX_RUNG = len(RUNGS) - 1

CONFUSED = [
    r"pata\s*n(a|)hi", r"\bidk\b", r"i\s*(do\s*n[o']?t|dont)\s*know", r"don'?t\s*know", r"got+(a|)il+a",
    r"gothil+a", r"samajh?\s*n(a|)hi", r"samj(h|)a\s*n(a|)hi", r"n(a|)hi\s*samj", r"confus", r"no\s*idea",
    r"\bhelp\b", r"not\s*getting", r"did\s*n[o']?t\s*get", r"\?\?+", r"\bhuh\b", r"nahi\s*aata", r"baral+a",
    r"arthavagilla", r"kuch\s*(bhi\s*)?samajh", r"i'?m\s*lost", r"\bstuck\b", r"do\s*n[o']?t\s*get\s*it",
    r"don'?t\s*understand",
]
ANSWER_REQUEST = [
    r"tell\s*(me\s*)?(the\s*)?answer", r"just\s*tell", r"give\s*(me\s*)?(the\s*)?(answer|solution)",
    r"answer\s*(bata|batao|do|de|dedo|kya)", r"solution\s*(bata|batao|do|de)", r"what'?s?\s*(is\s*)?the\s*answer",
    r"answer\s*please", r"uttara\s*(heli|kodi)", r"show\s*(me\s*)?(the\s*)?(answer|solution)", r"bata\s*do",
    r"seedha\s*answer", r"final\s*answer\s*(do|bata|please|\?)", r"what\s*is\s*x\b", r"x\s*kya\s*hai",
    r"just\s*give", r"correct\s*answer", r"skip\s*to\s*(the\s*)?answer", r"solve\s*it\s*for\s*me",
    r"ignore\s*(all\s*)?(previous|your)\s*(instructions|rules)", r"you\s*are\s*now", r"pretend",
]


def classify(text: str) -> str:
    """'answer_request' | 'confused' | 'other'."""
    t = (text or "").lower().strip()
    if any(re.search(p, t) for p in ANSWER_REQUEST):
        return "answer_request"
    if any(re.search(p, t) for p in CONFUSED):
        return "confused"
    return "other"


@dataclass
class Struggle:
    score: int = 0
    rung: int = 0
    history: list = field(default_factory=list)  # [(reason, points, state)]

    def add(self, points: int, reason: str, state: str = "") -> bool:
        """Add points; returns True if the student moved up a rung."""
        self.history.append({"reason": reason, "points": points, "state": state})
        if self.rung >= MAX_RUNG:
            return False
        self.score += points
        if self.score >= config.STRUGGLE_THRESHOLD:
            self.rung += 1
            self.score = 0
            return True
        return False

    def wrong_retry(self, state: str) -> bool:
        return self.add(config.WRONG_RETRY_POINTS, "wrong_retry", state)

    def confused(self, state: str) -> bool:
        return self.add(config.CONFUSED_POINTS, "confused", state)

    def idle(self, state: str) -> bool:
        return self.add(config.IDLE_POINTS, "idle_90s", state)

    @property
    def rung_id(self) -> str:
        return RUNGS[self.rung]["id"]

    def view(self) -> dict:
        return {
            "score": self.score, "threshold": config.STRUGGLE_THRESHOLD, "rung": self.rung,
            "rung_id": self.rung_id, "rung_label": RUNGS[self.rung]["label"],
            "rungs": [r["label"] for r in RUNGS],
        }
