"""SQLite persistence: sessions (survive restarts), handover tickets, booking requests, query log (ML input)."""
import json, os, pathlib, sqlite3, threading, time, uuid
DB = pathlib.Path(os.getenv("COPILOT_DB", pathlib.Path(__file__).resolve().parent.parent / "runtime" / "copilot.db"))
DB.parent.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()
_c = sqlite3.connect(DB, check_same_thread=False)
_c.executescript("""
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, data TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, session_id TEXT, reason TEXT, priority TEXT, status TEXT,
  summary TEXT, contact TEXT, created REAL, resolved_note TEXT, correct_category TEXT);
CREATE TABLE IF NOT EXISTS bookings(id TEXT PRIMARY KEY, session_id TEXT, payload TEXT, status TEXT, created REAL);
""")
def _q(sql, args=(), one=False, commit=False):
    with _lock:
        cur = _c.execute(sql, args)
        if commit: _c.commit()
        return (cur.fetchone() if one else cur.fetchall())
def save_session(s): _q("REPLACE INTO sessions VALUES(?,?,?)", (s["id"], json.dumps(s), time.time()), commit=True)
def load_session(sid):
    r = _q("SELECT data FROM sessions WHERE id=?", (sid,), one=True)
    return json.loads(r[0]) if r else None
def new_id(prefix): return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"
def create_ticket(sid, reason, priority, summary, contact=None):
    tid = new_id("HT")
    _q("INSERT INTO tickets VALUES(?,?,?,?,?,?,?,?,?,?)", (tid, sid, reason, priority, "open", json.dumps(summary), json.dumps(contact or {}), time.time(), None, None), commit=True)
    return tid
def update_contact(tid, contact): _q("UPDATE tickets SET contact=? WHERE id=?", (json.dumps(contact), tid), commit=True)
def list_tickets(status="open"):
    order = "CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, created"
    rows = _q(f"SELECT id,session_id,reason,priority,status,summary,contact,created FROM tickets WHERE status=? ORDER BY {order}", (status,))
    return [dict(id=r[0], session_id=r[1], reason=r[2], priority=r[3], status=r[4], summary=json.loads(r[5]), contact=json.loads(r[6]), created=r[7]) for r in rows]
def resolve_ticket(tid, note, correct_category=None):
    _q("UPDATE tickets SET status='resolved', resolved_note=?, correct_category=? WHERE id=?", (note, correct_category, tid), commit=True)
    if correct_category:   # human decision becomes a seed label for the semi-supervised router
        r = _q("SELECT summary FROM tickets WHERE id=?", (tid,), one=True)
        text = " ".join(m["text"] for m in json.loads(r[0]).get("transcript", []) if m["who"] == "user")
        with open(DB.parent / "labels.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(text=text, label=correct_category, source="agent", ticket=tid), ensure_ascii=False) + "\n")
def create_booking(sid, payload):
    bid = new_id("NB")
    _q("INSERT INTO bookings VALUES(?,?,?,?,?)", (bid, sid, json.dumps(payload), "awaiting_payment_in_app", time.time()), commit=True)
    return bid
def log_query(text, category, confidence, outcome):
    with open(DB.parent / "queries.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(t=time.time(), text=text[:500], category=category, conf=confidence, outcome=outcome), ensure_ascii=False) + "\n")
