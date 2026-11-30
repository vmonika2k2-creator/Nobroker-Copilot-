"""Knowledge base access. The ONLY source of prices/warranties the copilot may speak from."""
import json, pathlib, re, difflib
D = pathlib.Path(__file__).resolve().parent.parent / "data"
_load = lambda n: json.loads((D / n).read_text(encoding="utf-8"))
SERVICES = {s["id"]: s for s in _load("services_catalog.json")}
JOBS = _load("small_jobs.json")
RATES = _load("rate_cards.json")
POLICY = _load("policies.json")
FAQ = _load("faq.json")

def inr(n) -> str:
    """Indian digit grouping: 1259 -> ₹1,259, 22859 -> ₹22,859, 100000 -> ₹1,00,000"""
    s, tail, parts = str(int(n)), "", []
    if len(s) > 3:
        s, tail = s[:-3], s[-3:]
        while len(s) > 2: parts.insert(0, s[-2:]); s = s[:-2]
        if s: parts.insert(0, s)
        return "₹" + ",".join(parts + [tail])
    return "₹" + s

def words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", t.lower())

def has(text: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text.lower()) is not None

_VOCAB = sorted({w for f in FAQ for k in f["k"] for w in words(k)} |
                {w for s in SERVICES.values() for k in s["synonyms"] for w in words(k)})
def normalise(text: str) -> str:
    """Light typo repair ('washin machin') against the catalog vocabulary."""
    out = []
    for w in words(text):
        if len(w) > 4 and w not in _VOCAB:
            m = difflib.get_close_matches(w, _VOCAB, n=1, cutoff=0.84)
            w = m[0] if m else w
        out.append(w)
    return " ".join(out)

def faq_match(text: str):
    t, best, score = text.lower(), None, 0
    for f in FAQ:
        sc = sum(len(k.split()) for k in f["k"] if has(t, k))
        if sc > score: best, score = f, sc
    return best

def service_prices(sid: str):
    return [(v["label"], v["price"]) for v in SERVICES[sid]["variants"]]
