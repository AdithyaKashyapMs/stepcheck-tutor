"""server.py — FastAPI backend for the React UI.

    uvicorn server:app --reload --port 8000

The browser only ever receives Session.view(): the true answer and the corrected line
stay in this process.
"""
from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from tutor import checker, config, overlay, vision
from tutor.llm import personas
from tutor.tutor import SESSIONS, new_session

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("stepcheck")

app = FastAPI(title="StepCheck Math Tutor", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

IMAGES: dict[str, dict] = {}   # image_id -> {"bytes", "mime", "width", "height"}
MAX_UPLOAD = 12 * 1024 * 1024


def _samples() -> list[dict]:
    path = config.SAMPLES_DIR / "samples.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["samples"]


def _load_sample_images() -> None:
    for s in _samples():
        f = config.SAMPLES_DIR / s["file"]
        if f.exists():
            IMAGES[f"sample-{s['id']}"] = {"bytes": f.read_bytes(), "mime": "image/png",
                                           "width": s["width"], "height": s["height"]}


_load_sample_images()


# ------------------------------------------------------------------ models
class LineIn(BaseModel):
    latex: str
    box_2d: list[int] = Field(default_factory=list)
    confidence: Optional[float] = None


class SessionIn(BaseModel):
    lines: list[LineIn]
    persona: str = "bhai"
    lang: Optional[str] = None
    image_id: Optional[str] = None
    source: str = "typed"


class EventIn(BaseModel):
    type: str
    payload: dict = Field(default_factory=dict)


class ParseIn(BaseModel):
    lines: list[str]


# ------------------------------------------------------------------ routes
@app.get("/api/health")
def health():
    return {"ok": True, "gemini": config.gemini_available(), "model": config.MODEL_ID,
            "llm_wording": config.LLM_WORDING}


@app.get("/api/meta")
def meta():
    p = personas()
    return {
        "personas": {k: {"name": v["name"], "tagline": v["tagline"], "default_lang": v["default_lang"]}
                     for k, v in p["personas"].items()},
        "langs": {k: {"name": v["name"], "available": not v.get("needs_llm") or config.LLM_WORDING}
                  for k, v in p["langs"].items()},
        "gemini": config.gemini_available(),
    }


@app.get("/api/samples")
def samples():
    return [{k: s[k] for k in ("id", "title", "demo", "width", "height", "synthetic")} |
            {"image_id": f"sample-{s['id']}", "lines": s["lines"]} for s in _samples()]


@app.get("/api/images/{image_id}")
def image(image_id: str):
    img = IMAGES.get(image_id)
    if not img:
        raise HTTPException(404, "image not found")
    return Response(img["bytes"], media_type=img["mime"], headers={"Cache-Control": "max-age=3600"})


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Photo is too large (max 12 MB).")
    try:
        jpeg, w, h = vision.prepare_image(data)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That file doesn't look like a photo.") from None
    image_id = uuid.uuid4().hex[:12]
    IMAGES[image_id] = {"bytes": jpeg, "mime": "image/jpeg", "width": w, "height": h}
    try:
        lines = vision.transcribe(jpeg)
    except vision.VisionUnavailable as exc:
        return {"image_id": image_id, "width": w, "height": h, "lines": [], "source": "none", "warning": str(exc)}
    except Exception as exc:  # noqa: BLE001
        log.exception("vision failed")
        return {"image_id": image_id, "width": w, "height": h, "lines": [], "source": "none",
                "warning": f"Couldn't read the photo ({type(exc).__name__}). Type your lines instead."}
    return {"image_id": image_id, "width": w, "height": h, "lines": lines, "source": "gemini"}


@app.post("/api/parse")
def parse(body: ParseIn):
    """Live check for the confirm screen: does each line parse? (Says nothing about correctness.)"""
    out = []
    for t in body.lines:
        line = checker.parse_line(t)
        out.append({"ok": line.ok, "kind": line.kind, "error": line.error})
    return {"lines": out, "mode": checker.detect_mode([checker.parse_line(t) for t in body.lines if t.strip()])}


@app.post("/api/sessions")
def create_session(body: SessionIn):
    img = IMAGES.get(body.image_id) if body.image_id else None
    s = new_session(lines=[l.model_dump() for l in body.lines], persona=body.persona, lang=body.lang,
                    image_id=body.image_id if img else None,
                    image_size=(img["width"], img["height"]) if img else None, source=body.source)
    return s.view()


def _get(sid: str):
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "Session expired. Start again.")
    return s


@app.get("/api/sessions/{sid}")
def get_session(sid: str):
    return _get(sid).view()


@app.post("/api/sessions/{sid}/events")
def event(sid: str, body: EventIn):
    ev = body.model_dump()
    if ev["type"] == "new_attempt":  # a photo uploaded in the chat: attach its size from the server's copy
        img = IMAGES.get(ev["payload"].get("image_id") or "")
        if img:
            ev["payload"]["image_size"] = [img["width"], img["height"]]
        else:
            ev["payload"].pop("image_id", None)
    return _get(sid).handle(ev)


@app.get("/api/sessions/{sid}/overlay.png")
def overlay_png(sid: str):
    s = _get(sid)
    img = IMAGES.get(s.image_id or "")
    if not img:
        raise HTTPException(404, "no photo for this session")
    lines = [{"box_2d": l["box_2d"], "status": l["status"]} for l in s.lines]
    return Response(overlay.draw_overlay(img["bytes"], lines), media_type="image/png")


# ------------------------------------------------------------------ built frontend (production)
DIST = Path(__file__).resolve().parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
