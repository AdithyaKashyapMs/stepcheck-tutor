"""Tests always run offline and deterministic, even when .env holds a real Gemini key."""
import os

os.environ["GEMINI_API_KEY"] = ""   # load_dotenv() does not override variables that are already set
os.environ["LLM_WORDING"] = "0"

import pytest  # noqa: E402

from tutor import config  # noqa: E402


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "LLM_WORDING", False)
