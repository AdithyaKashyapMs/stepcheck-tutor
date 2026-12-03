"""One place that calls Gemini: tries MODEL_ID, then the fallbacks if a model is busy or retired."""
from __future__ import annotations

import logging

from tutor import config

log = logging.getLogger("stepcheck.gemini")


def generate(contents, gen_config):
    from google import genai
    from google.genai import errors

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    models = [config.MODEL_ID] + [m for m in config.FALLBACK_MODELS if m != config.MODEL_ID]
    last: Exception | None = None
    for model in models:
        try:
            return client.models.generate_content(model=model, contents=contents, config=gen_config)
        except errors.APIError as exc:  # 503 busy / 404 retired / 429 quota -> try the next model
            if exc.code not in (404, 429, 500, 503):
                raise
            log.warning("Gemini model %s failed (%s); trying next", model, exc.code)
            last = exc
    raise last  # type: ignore[misc]
