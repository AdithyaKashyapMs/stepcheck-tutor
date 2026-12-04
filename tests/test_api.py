"""HTTP layer: the browser can drive a full session and never receives the answer."""
import io
import json

from fastapi.testclient import TestClient
from PIL import Image

from server import app

client = TestClient(app)


def test_health_and_samples():
    assert client.get("/api/health").json()["ok"]
    samples = client.get("/api/samples").json()
    assert len(samples) >= 4
    r = client.get(f"/api/images/{samples[0]['image_id']}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_sample_session_flow_and_overlay():
    s = next(x for x in client.get("/api/samples").json() if x["id"] == "student1_sign_slip")
    v = client.post("/api/sessions", json={"lines": s["lines"], "persona": "bhai", "image_id": s["image_id"],
                                           "source": "sample"}).json()
    sid = v["id"]
    assert v["state"] == "CONFIRM" and v["image_size"]

    def ev(t, **p):
        return client.post(f"/api/sessions/{sid}/events", json={"type": t, "payload": p}).json()

    ev("confirm", lines=[l["latex"] for l in s["lines"]])
    ev("confidence", sure=True)
    v = ev("say", text="the signs in the brackets are wrong")
    assert v["state"] == "CONFLICT"
    blob = json.dumps(v)
    assert "(x - 2)(x - 3)" not in blob and "(x - 3)(x - 2)" not in blob
    png = client.get(f"/api/sessions/{sid}/overlay.png")
    assert png.status_code == 200


def test_parse_endpoint():
    r = client.post("/api/parse", json={"lines": ["x^2 - 5x + 6 = 0", "x = ?"]}).json()
    assert r["lines"][0]["ok"] and not r["lines"][1]["ok"]


def test_upload_without_key_falls_back_gracefully(monkeypatch):
    from tutor import config
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    buf = io.BytesIO()
    Image.new("RGB", (2000, 1000), "white").save(buf, format="PNG")
    r = client.post("/api/upload", files={"file": ("a.png", buf.getvalue(), "image/png")}).json()
    assert r["source"] == "none" and r["width"] == 1024 and r["warning"]


def test_unknown_session_404():
    assert client.get("/api/sessions/nope").status_code == 404
