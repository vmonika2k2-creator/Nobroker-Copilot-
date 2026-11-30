"""Intent routing: nouns pick the category, symptoms fill slots. Lexical first (fast, explainable);
an optional semi-supervised embedding model (ml/pipeline.py) is consulted only when lexical confidence is low."""
import re, pathlib
from .kb import has, normalise

CAT_KW = {  # weight 2 for appliance nouns, 1 for generic jobs
 "washing_machine": ["washing machine","washer","top load","front load","semi automatic","twin tub","वॉशिंग मशीन"],
 "ac": ["ac","air conditioner","split ac","window ac","एसी"],
 "fridge": ["fridge","refrigerator","freezer","फ्रिज"],
 "microwave": ["microwave","माइक्रोवेव"],
 "purifier": ["water purifier","purifier","ro","aquaguard","kent","pureit","livpure"],
 "cooler": ["air cooler","cooler","desert cooler"],
 "deep_cleaning": ["deep cleaning","deep clean","house cleaning","home cleaning","flat cleaning","post interior","post renovation","after renovation","cleaning","villa","सफाई"],
 "plumbing": ["plumber","plumbing","tap","flush","toilet","commode","basin"],
}
JOB_KW = ["drill","drilling","hinge","hinges","door","curtain","curtain rod","switch","socket","fan","mcb","tv","television","assemble","assembly","bed","wardrobe","sofa","shelf","towel rod","doorbell","lock","handle","ikea","bookshelf"]
LABELS = {"washing_machine":"Washing machine","ac":"AC","fridge":"Fridge","microwave":"Microwave","purifier":"Water purifier",
          "cooler":"Air cooler","deep_cleaning":"Deep cleaning","small_jobs":"Small jobs and assembly","plumbing":"Plumbing"}

def route(text: str) -> dict:
    t = normalise(text)
    scores = {c: sum(2 * len(k.split()) for k in kws if has(t, k) or has(text.lower(), k)) for c, kws in CAT_KW.items()}
    scores["small_jobs"] = sum(1 + (len(k.split()) > 1) for k in JOB_KW if has(t, k))
    ranked = sorted(((s, c) for c, s in scores.items() if s), reverse=True)
    if not ranked: return dict(category=None, confidence=0.0, candidates=[], multi=[])
    best, second = ranked[0], (ranked[1] if len(ranked) > 1 else (0, None))
    conf = round(best[0] / (best[0] + second[0]) * min(1, best[0] / 2), 2)
    multi = [c for s, c in ranked if s >= 2 and s >= best[0] / 2] if len(ranked) > 1 else []
    return dict(category=best[1], confidence=conf, candidates=[c for _, c in ranked[:3]], multi=multi if len(multi) > 1 else [])

# --- slot extraction (free text -> slots). Values are validated against option lists by the engine.
P = lambda p: re.compile(p, re.I)
TYPE = {"washing_machine": [("front",P(r"front")),("semi",P(r"semi|twin tub")),("top",P(r"top"))],
        "ac": [("split",P(r"split")),("window",P(r"window"))],
        "fridge": [("other",P(r"double|side[- ]by|french")),("single",P(r"single"))]}
PROBLEM = {
 "washing_machine": [("install",P(r"install|relocat|shift (my|the)? ?(washing|machine)")),("spin",P(r"spin|shak|vibrat|drum (does not|not|won't) turn|clothes (wet|soaked)")),("leakage",P(r"leak|water on (the )?floor")),
     ("power",P(r"not start|won't start|no power|dead|no display|not turning on|won't turn on")),("noise",P(r"nois|loud|bang|hum")),("wash",P(r"not (fill|wash|drain)|no water|won't fill"))],
 "ac": [("noise",P(r"nois|sound|vibrat|rattl")),("leak",P(r"drip|leak|water (coming|falling)")),("cooling",P(r"not cool|cooling|warm air|hot air|weak air")),
        ("uninstall",P(r"uninstall|remove|shift|moving")),("install",P(r"install|new ac|fit")),("service",P(r"service|clean|dust|smell"))],
 "fridge": [("cooling",P(r"not cool|cooling|warm|ice|freez")),("door",P(r"door|gasket|seal")),("noise",P(r"nois|sound"))],
 "purifier": [("flow",P(r"low flow|slow|less water|flow")),("taste",P(r"taste|smell|tds|bad water")),("service_due",P(r"service|filter|due|membrane")),
              ("install",P(r"install|new")),("uninstall",P(r"uninstall|remove|shift")),("notworking",P(r"not working|stopped|leak"))],
 "microwave": [("heating",P(r"not heat|cold|heating")),("other",P(r"spark|nois|door|turntable|display"))],
 "cooler": [("check",P(r"not cool|nois|leak|pump|not working")),("service",P(r"service|clean|summer|season"))],
}
BRANDS = ["LG","Samsung","IFB","Whirlpool","Bosch","Haier","Kent","Aquaguard","Livpure","Pureit","Godrej","Voltas","Daikin","Hitachi","Blue Star","Carrier","Panasonic"]

def extract(text: str, category: str) -> dict:
    out = {}
    for slot, tbl in (("type", TYPE), ("problem", PROBLEM)):
        for val, rx in tbl.get(category, []):
            if rx.search(text): out[slot] = val; break
    for b in BRANDS:
        if has(text, b.lower()): out["brand"] = b; break
    if category == "deep_cleaning":
        if has(text, "villa"): out["type"] = "villa"
        elif re.search(r"unfurnish|new flat|empty flat|post[- ]?(interior|renovation)|after (interior|renovation)", text, re.I): out["type"] = "unfurnished"
        elif re.search(r"furnish", text, re.I): out["type"] = "furnished"
        m = re.search(r"\b([1-5]) ?bhk\b", text, re.I)
        if m: out["bhk"] = m.group(1)
        for tier in ("essential", "premium", "elite"):
            if has(text, tier): out["tier"] = tier.capitalize()
    return out

# optional semi-supervised fallback (trained offline by backend/ml/pipeline.py)
_MODEL = None
def ml_route(text: str):
    global _MODEL
    p = pathlib.Path(__file__).parent / "ml" / "routing_model.joblib"
    if _MODEL is None:
        try:
            import joblib; _MODEL = joblib.load(p) if p.exists() else False
        except Exception: _MODEL = False
    if not _MODEL: return None
    try:
        from .ml.pipeline import predict
        return predict(_MODEL, text)   # -> (category, probability)
    except Exception:
        return None
