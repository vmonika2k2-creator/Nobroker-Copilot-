"""FastAPI app. Streams the copilot's turn as Server-Sent Events: stage* -> token* -> final.
Run:  uvicorn backend.main:app --reload      (needs: pip install -r requirements.txt)"""
import asyncio, base64, json, os, pathlib, re, secrets, time
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from . import copilot as C, guardrails as G, llm, router, store
from .common import sse, limited, get_session, save_photos

ROOT = pathlib.Path(__file__).resolve().parent.parent
AGENT_KEY = os.getenv("AGENT_KEY", "dev-agent-key")
app = FastAPI(title="NoBroker Home Services Copilot", docs_url="/api/docs")

async def understand(s, ev):
    """Semi-supervised / LLM fallback for text the keyword router cannot place. Output is whitelisted, never trusted."""
    if ev.get("kind") != "text" or s["screen"] != "need" or G.check(ev.get("text", "")): return ev
    text = ev["text"][:300]
    if router.route(text)["category"]: return ev
    guess = await run_in_threadpool(router.ml_route, text)
    if guess and guess[1] >= 0.8 and guess[0] in router.LABELS: return dict(kind="choose", slot="category", value=guess[0], _text=text)
    if llm.available():
        p = await llm.parse_slots(text, list(router.LABELS))
        if p and float(p.get("confidence", 0)) >= 0.6: return dict(kind="choose", slot="category", value=p["category"], _text=text)
    return ev

@app.get("/api/health")
def health(): return dict(ok=True, llm=llm.available(), model=llm.MODEL if llm.available() else None, mode="claude+rules" if llm.available() else "rules-only")

@app.post("/api/turn")
async def turn(req: Request, stream: bool = True):
    try: body = await req.json()
    except Exception: return JSONResponse(dict(error="Please send a valid request."), status_code=400)
    if not isinstance(body, dict): return JSONResponse(dict(error="Please send a valid request."), status_code=400)
    s, expired = get_session(body.get("session"))
    ev = {k: v for k, v in (body.get("event") or {}).items() if k != "images"}
    if limited(s["id"] + (req.client.host if req.client else "")):
        return JSONResponse(dict(error="You are going a little fast. Please wait a few seconds and try again."), status_code=429)

    async def run():
        try:
            e = ev
            if (body.get("event") or {}).get("kind") == "photo": e = dict(ev, count=await run_in_threadpool(save_photos, s, body["event"].get("images")))
            e = await understand(s, e)
            reply = await run_in_threadpool(C.handle, s, e)
            if expired: reply["notice"] = "Your earlier session had expired, so we are starting fresh."
            for st in reply.get("stages") or []:
                yield sse("stage", st); await asyncio.sleep(0.3 if not llm.available() else 0.1)    # paced so people can read each step
            a = reply.get("answer")
            if a and a["facts"] and llm.available():
                buf = ""
                try:
                    async for tok in llm.stream_answer(a["facts"], a["question"]):
                        buf += tok; yield sse("token", tok)
                    if buf and llm.grounded(buf, a["facts"], a["question"]): a["text"] = buf
                    else: yield sse("replace", a["text"])                # price check failed: swap in the verified answer
                except Exception:
                    a["offer"] = True; yield sse("replace", a["text"])   # AI down or timed out: verified answer + offer a person
            a and a.pop("facts", None)
            store.save_session(s); yield sse("final", reply)
        except Exception as ex:                                          # never show a stack trace to a homeowner
            yield sse("failure", dict(message="Something went wrong on our side. Your answers are saved. You can try again or talk to a person.", code=type(ex).__name__))
    if not stream:
        out = None
        async for chunk in run():
            if chunk.startswith("event: final"): out = json.loads(chunk.split("data: ", 1)[1])
        return JSONResponse(out or dict(error="Something went wrong. Please try again."), status_code=200 if out else 500)
    return StreamingResponse(run(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

# ---- human agent console (handover queue). Resolving with a corrected category teaches the router.
def auth(key):
    if not key or not secrets.compare_digest(key, AGENT_KEY): raise HTTPException(401, "Agent key required")
@app.get("/api/agent/tickets")
def tickets(status: str = "open", x_agent_key: str = Header(None)): auth(x_agent_key); return store.list_tickets(status)
@app.post("/api/agent/tickets/{tid}/resolve")
async def resolve(tid: str, req: Request, x_agent_key: str = Header(None)):
    auth(x_agent_key); b = await req.json()
    cat = b.get("correct_category"); cat = cat if cat in router.LABELS else None
    store.resolve_ticket(tid, str(b.get("note", ""))[:1000], cat); return dict(ok=True)

app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="web")
