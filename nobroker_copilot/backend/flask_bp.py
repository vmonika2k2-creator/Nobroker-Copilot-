"""Flask adapter: mounts the new copilot inside the existing NoBroker Flask site.
Routes added:  GET /copilot (new UI)  ·  GET /copilot-classic (old page)  ·  POST /api/turn (SSE)  ·  /copilot/agent + /api/agent/* (handover console)
Registered BEFORE the site's own routes, so the new /copilot wins over the old one."""
import hmac, os, pathlib, time
from flask import Blueprint, Response, jsonify, render_template, request, send_from_directory, stream_with_context
from . import common as K, copilot as C, guardrails as G, llm, router, store

FRONT = pathlib.Path(__file__).resolve().parent.parent / "frontend"
AGENT_KEY = os.getenv("AGENT_KEY", "dev-agent-key")
bp = Blueprint("copilot_v2", __name__)

def _page(name):
    html = (FRONT / name).read_text(encoding="utf-8").replace('href="styles.css"', 'href="/copilot-static/styles.css"').replace('src="app.js"', 'src="/copilot-static/app.js"')
    return Response(html, mimetype="text/html", headers={"Cache-Control": "no-store"})

@bp.get("/copilot")
def page(): return _page("index.html")
@bp.get("/copilot/agent")
def agent_page(): return _page("agent.html")
@bp.get("/copilot-classic")
def classic(): return render_template("copilot.html")
@bp.get("/copilot-static/<path:f>")
def static_files(f):
    r = send_from_directory(FRONT, f); r.headers["Cache-Control"] = "no-store"; return r

def understand(s, ev):
    """ML / Claude fallback for text the keyword router cannot place. Output is whitelisted, never trusted."""
    if ev.get("kind") != "text" or s["screen"] != "need" or G.check(ev.get("text", "")): return ev
    text = ev["text"][:300]
    if router.route(text)["category"]: return ev
    g = router.ml_route(text)
    if g and g[1] >= 0.8 and g[0] in router.LABELS: return dict(kind="choose", slot="category", value=g[0], _text=text)
    if llm.available():
        p = llm.parse_slots_sync(text, list(router.LABELS))
        if p and float(p.get("confidence", 0)) >= 0.6: return dict(kind="choose", slot="category", value=p["category"], _text=text)
    return ev

@bp.post("/api/turn")
def turn():
    body = request.get_json(silent=True)
    if not isinstance(body, dict): return jsonify(error="Please send a valid request."), 400
    s, expired = K.get_session(body.get("session"))
    raw = body.get("event") if isinstance(body.get("event"), dict) else {}
    ev = {k: v for k, v in raw.items() if k != "images"}
    if K.limited(s["id"] + (request.remote_addr or "")):
        return jsonify(error="You are going a little fast. Please wait a few seconds and try again."), 429

    def run():
        try:
            e = ev
            if raw.get("kind") == "photo": e = dict(ev, count=K.save_photos(s, raw.get("images")))
            reply = C.handle(s, understand(s, e))
            if expired: reply["notice"] = "Your earlier session had expired, so we are starting fresh."
            for st in reply.get("stages") or []:
                yield K.sse("stage", st); time.sleep(0.3 if not llm.available() else 0.1)     # paced so people can read each step
            a = reply.get("answer")
            if a and a["facts"] and llm.available():
                buf = ""
                try:
                    for tok in llm.stream_answer_sync(a["facts"], a["question"]): buf += tok; yield K.sse("token", tok)
                    if buf and llm.grounded(buf, a["facts"], a["question"]): a["text"] = buf
                    else: yield K.sse("replace", a["text"])              # price check failed: show the verified answer
                except Exception:
                    a["offer"] = True; yield K.sse("replace", a["text"])  # AI down: verified answer + offer a person
            if a: a.pop("facts", None)
            store.save_session(s); yield K.sse("final", reply)
        except Exception as ex:                                          # never show a stack trace to a homeowner
            yield K.sse("failure", dict(message="Something went wrong on our side. Your answers are saved. You can try again or talk to a person.", code=type(ex).__name__))

    if request.args.get("stream") == "false":
        final = next((c.split("data: ", 1)[1] for c in run() if c.startswith("event: final")), None)
        return (Response(final, mimetype="application/json") if final else (jsonify(error="Something went wrong. Please try again."), 500))
    return Response(stream_with_context(run()), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

def _agent_ok(): return hmac.compare_digest(request.headers.get("X-Agent-Key", ""), AGENT_KEY)
@bp.get("/api/agent/tickets")
def tickets():
    if not _agent_ok(): return jsonify(error="Agent key required"), 401
    return jsonify(store.list_tickets(request.args.get("status", "open")))
@bp.post("/api/agent/tickets/<tid>/resolve")
def resolve(tid):
    if not _agent_ok(): return jsonify(error="Agent key required"), 401
    b = request.get_json(silent=True) or {}; cat = b.get("correct_category"); cat = cat if cat in router.LABELS else None
    store.resolve_ticket(tid, str(b.get("note", ""))[:1000], cat); return jsonify(ok=True)
