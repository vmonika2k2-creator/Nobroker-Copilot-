"""Helpers shared by the FastAPI (main.py) and Flask (flask_bp.py) adapters."""
import base64, json, pathlib, re, time
from . import copilot as C, store

ROOT = pathlib.Path(__file__).resolve().parent.parent
UPLOADS = ROOT / "runtime" / "uploads"
SESSIONS: dict[str, dict] = {}
BUCKET: dict[str, list[float]] = {}

def sse(name, data): return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

def limited(key, n=12, per=10.0):
    now = time.time(); q = [t for t in BUCKET.get(key, []) if now - t < per]
    BUCKET[key] = q + [now]; return len(q) >= n

def get_session(sid):
    """-> (session, expired). expired=True when the client sent an id we no longer have."""
    s = SESSIONS.get(sid) or (store.load_session(sid) if sid else None)
    if s: SESSIONS[sid] = s; return s, False
    s = C.new_session(); SESSIONS[s["id"]] = s; return s, bool(sid)

def save_photos(s, images):
    ok = 0; d = UPLOADS / s["id"]; d.mkdir(parents=True, exist_ok=True)
    for img in (images or [])[:5]:
        m = re.match(r"data:image/(jpeg|png|webp);base64,(.+)", img or "", re.S)
        if not m: continue
        try: raw = base64.b64decode(m.group(2), validate=False)
        except Exception: continue
        if len(raw) > 1_500_000 or not (raw[:3] == b"\xff\xd8\xff" or raw[:4] == b"\x89PNG" or raw[8:12] == b"WEBP"): continue
        (d / f"{int(time.time()*1000)}_{ok}.{m.group(1)}").write_bytes(raw); ok += 1
    return ok
