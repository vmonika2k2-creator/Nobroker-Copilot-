"""Conversation engine = state machine over a session dict. Deterministic: prices and policies come ONLY from data/*.json.
handle(session, event) -> reply dict the frontend renders. No network calls here (LLM wording is added by main.py)."""
import datetime as dt, re, time, zoneinfo
from . import guardrails as G, kb, router, store
from .kb import SERVICES, JOBS, RATES, inr

STEPS = {"need": 1, "question": 2, "processing": 3, "result": 3, "jobs": 3, "schedule": 4, "booked": 4, "handover": 1}
BR = [(b, b) for b in ["LG", "Samsung", "IFB", "Whirlpool", "Bosch", "Haier"]] + [("Other", "Other")]
PURI = [(b, b) for b in ["Kent", "Aquaguard", "Livpure", "Pureit"]] + [("Other", "Other")]
PHOTO = dict(slot="photo", title="Add a photo or video (optional)", help="It helps the technician come prepared.", kind="photo",
             opts=[("skipped", "Skip for now")])
CAT_LABEL = router.LABELS
USE_CASES = [("furnished", "Furnished apartment", "Deep cleaning packages: Essential, Premium, Elite", "From ₹3,349"),
             ("unfurnished", "Unfurnished or new apartment", "Deep cleaning and post-interior cleaning packages", "From ₹3,059"),
             ("fix", "Fix or service things", "AC, washing machine, fridge, water purifier, cooler, microwave", "Check-up from ₹193"),
             ("small_jobs", "Small jobs and assembly", "Drilling, hinges, switches, TV mounting, furniture assembly", "From ₹48")]
APPLIANCES = [("washing_machine", "Washing machine"), ("ac", "AC service"), ("fridge", "Fridge"), ("purifier", "Water purifier"),
              ("microwave", "Microwave"), ("cooler", "Air cooler"), ("plumbing", "Plumbing repair")]

def new_session():
    return dict(id=store.new_id("S").lower(), created=time.time(), screen="need", category=None, slots={}, queue=[], bundle=[], cart={},
                fails=0, transcript=[], ticket=None, photos=0, schedule={}, current=None)

# ------------------------------------------------------------------ questions
def questions(s):
    c, sl = s["category"], s["slots"]
    p = lambda *items: [dict(slot=i[0], title=i[1], help=i[2] if len(i) > 3 else "", opts=i[-1]) for i in items]
    if c == "washing_machine":
        if sl.get("problem") == "install": return []
        return p(("type", "Which type is it?", [("top", "Top load (fully automatic)"), ("front", "Front load (fully automatic)"), ("semi", "Semi-automatic")]),
                 ("problem", "What is the problem?", "Pick the closest one. I will use it to find likely parts and prices.",
                  [("spin", "Not spinning", "Drum does not turn or spin"), ("wash", "Not filling or washing", "Water does not fill or clean"), ("leakage", "Water leaking", "Water on the floor"),
                   ("power", "Will not start", "No power or display"), ("noise", "Loud noise", "Banging or humming"), ("unknown", "I am not sure", "A technician diagnoses it at the visit")]),
                 ("brand", "Which brand is it?", "Spare part prices vary by brand.", BR)) + [PHOTO]
    if c == "ac":
        q = p(("type", "Which kind of AC?", [("split", "Split AC"), ("window", "Window AC")]),
              ("problem", "What do you need?", "Pick the closest one.",
               [("cooling", "Not cooling well"), ("noise", "Making noise"), ("leak", "Dripping water"), ("service", "Regular cleaning or service"), ("install", "Install an AC"), ("uninstall", "Remove an AC (moving house)")]))
        if sl.get("problem") == "cooling":
            q += p(("serviced", "Was it serviced in the last year?", "Cooling loss after a long gap usually needs a service first. Gas is refilled only if a leak is confirmed.", [("yes", "Yes"), ("no", "No, or I am not sure")]))
        return q + ([PHOTO] if sl.get("problem") in ("cooling", "noise", "leak") else [])
    if c == "fridge":
        return p(("type", "Which kind of fridge?", [("single", "Single door"), ("other", "Double door or side by side")]),
                 ("problem", "What is the problem?", [("cooling", "Not cooling"), ("door", "Door or seal problem"), ("noise", "Noise"), ("unknown", "I am not sure")]),
                 ("brand", "Which brand is it?", "Spare part prices vary by brand.", BR)) + [PHOTO]
    if c == "microwave":
        return p(("type", "Which kind?", [("home", "Home microwave"), ("otg", "OTG or commercial oven")]),
                 ("problem", "What is the problem?", [("heating", "Not heating"), ("other", "Something else")])) + [PHOTO]
    if c == "purifier":
        return p(("problem", "What do you need?", "Pick the closest one.", [("flow", "Low water flow"), ("taste", "Bad taste or smell"), ("notworking", "Not working or leaking"),
                  ("service_due", "Service or filter change is due"), ("install", "Install a purifier"), ("uninstall", "Remove a purifier")]),
                 ("brand", "Which brand is it?", "Spare part prices vary by brand.", PURI)) + [PHOTO]
    if c == "cooler":
        return p(("problem", "What do you need?", [("check", "Not cooling, noisy or leaking"), ("service", "Seasonal cleaning and service")])) + [PHOTO]
    if c == "deep_cleaning":
        v = {x["label"]: x["price"] for x in SERVICES["CL-FURN"]["variants"]}
        q = p(("type", "What kind of home is it?", [("furnished", "Furnished apartment"), ("unfurnished", "Unfurnished or new apartment"), ("villa", "Furnished villa")]))
        t = sl.get("type")
        if t in ("furnished", "unfurnished"):
            sid = "CL-FURN" if t == "furnished" else "CL-UNFURN"
            q += p(("tier", "Which package?", "Prices are offer prices shown in the app.", [(x["label"], f'{x["label"]}  ·  {inr(x["price"])}') for x in SERVICES[sid]["variants"]]))
            if sl.get("tier") == "Post-Interior":
                q += p(("bhk", "How big is the home?", [(x["label"].split(" ·")[0][0], f'{x["label"]}  ·  {inr(x["price"])}') for x in SERVICES["CL-POST"]["variants"]]))
        if t == "villa":
            q += p(("size", "What is the built-up area?", "Essential package only. Premium and Elite villa prices are not available.", [(str(i), f'{x["label"]}  ·  {inr(x["price"])}') for i, x in enumerate(SERVICES["CL-VILLA"]["variants"])]))
        return q
    return []

def next_question(s):
    for q in questions(s):
        if q["slot"] not in s["slots"]: return q
    return None

def apply_slot(s, slot, value):
    q = next((x for x in questions(s) if x["slot"] == slot), None)
    if not q or value not in [o[0] for o in q["opts"]]: return False
    s["slots"][slot] = value
    keep = [x["slot"] for x in questions(s)]          # drop answers that no longer apply (e.g. after an edit)
    s["slots"] = {k: v for k, v in s["slots"].items() if k in keep or k == "category"}
    return True

# ------------------------------------------------------------------ resolve -> recommendation
def vindex(sid, label_part):
    for i, v in enumerate(SERVICES[sid]["variants"]):
        if label_part.lower() in v["label"].lower(): return i
    return 0

def resolve(s):
    c, sl = s["category"], s["slots"]
    if c == "plumbing": return ("handover", "plumbing_no_price")
    if c == "fridge" and sl.get("type") == "other": return ("handover", "out_of_catalog:double-door fridge")
    if c == "microwave" and sl.get("type") == "otg": return ("handover", "out_of_catalog:OTG or commercial oven")
    m = {"washing_machine": lambda: ({"top": "WM-CHECK-TOP", "front": "WM-CHECK-FRONT", "semi": "WM-CHECK-SEMI"}[sl.get("type", "top")], 0, None) if sl.get("problem") != "install" else ("WM-INSTALL", 0, None),
         "fridge": lambda: ("FR-CHECK", 0, None), "microwave": lambda: ("MW-CHECK", 0, None),
         "cooler": lambda: ("CO-CHECK", 0, "CO-FULL") if sl["problem"] == "check" else ("CO-FULL", 0, "CO-CHECK")}
    if c in m: sid, vi, alt = m[c](); return ("ok", sid, vi, alt)
    if c == "ac":
        vi, pr = (0 if sl["type"] == "split" else 1), sl["problem"]
        sid, alt = {"noise": ("AC-NOISE", None), "leak": ("AC-LEAK", None), "service": ("AC-FOAM", "AC-PREMIUM"), "install": ("AC-INSTALL", None), "uninstall": ("AC-UNINSTALL", None),
                    "cooling": ("AC-FOAM", "AC-PREMIUM") if sl.get("serviced") == "no" else ("AC-GAS", "AC-FOAM")}[pr]
        return ("ok", sid, vi, alt)
    if c == "purifier":
        sid, alt = {"flow": ("WP-CHECK", "WP-REGULAR"), "taste": ("WP-CHECK", "WP-REGULAR"), "notworking": ("WP-CHECK", None), "service_due": ("WP-REGULAR", "WP-FULL"),
                    "install": ("WP-INSTALL", None), "uninstall": ("WP-UNINSTALL", None)}[sl["problem"]]
        return ("ok", sid, 0, alt)
    if c == "deep_cleaning":
        t = sl["type"]
        if t == "villa": return ("ok", "CL-VILLA", int(sl["size"]), None)
        if sl["tier"] == "Post-Interior": return ("ok", "CL-POST", int(sl["bhk"]) - 1, None)
        sid = "CL-FURN" if t == "furnished" else "CL-UNFURN"
        return ("ok", sid, vindex(sid, sl["tier"]), None)
    return ("handover", "unroutable")

PROB_WORD = {"spin": "spin", "wash": "wash", "leakage": "water leakage", "power": "power", "noise": "noise", "cooling": "cooling", "door": "door", "flow": "low flow", "taste": "taste"}
def need_summary(s):
    sl, c = s["slots"], s["category"]
    if c == "deep_cleaning": return " · ".join(x for x in [{"furnished": "Furnished apartment", "unfurnished": "Unfurnished apartment", "villa": "Furnished villa"}.get(sl.get("type")), sl.get("tier")] if x)
    bits = [{"top": "Top load", "front": "Front load", "semi": "Semi-automatic", "split": "Split", "window": "Window", "single": "Single door"}.get(sl.get("type"), ""),
            CAT_LABEL.get(c, "").lower() if c != "ac" else "AC", {"spin": "not spinning", "wash": "not filling or washing", "leakage": "leaking", "power": "will not start", "noise": "making noise", "cooling": "not cooling",
            "leak": "dripping water", "service": "needs service", "install": "installation", "uninstall": "removal", "flow": "low water flow", "taste": "bad taste", "heating": "not heating"}.get(sl.get("problem"), ""), sl.get("brand", "")]
    return ", ".join(b for b in bits if b).capitalize()

def build_result(s, sid, vi, alt):
    sv, v, sl = SERVICES[sid], SERVICES[sid]["variants"][vi], s["slots"]
    charges, w = [], sv["warranty"]
    if sv["kind"] == "checkup": charges.append(f'{inr(v["price"])} check-up' + (", adjusted in the final bill when you approve the repair." if sv["adjusted_in_bill"] else "."))
    else: charges.append(f'{inr(v["price"])} for {v["label"]}.')
    if sv["kind"] in ("checkup", "repair", "service") and sv.get("rate_card"): charges.append("Parts at rate card.")
    if sv.get("labour_rule"): charges.append(sv["labour_rule"])
    if sv["adjusted_in_bill"] and sv["kind"] == "repair": charges.append("Repair charges are adjusted in the final bill if you go ahead with the repair.")
    time_ = ["Diagnosis happens at the visit.", "Repair time is shared in your quote."] if sv["kind"] == "checkup" else (
        [v["label"].split("·")[-1].strip()] if "·" in v["label"] and "hrs" in v["label"] else ["Time depends on the job. It is shared when you book."])
    warranty = [x for x in [w.get("note")] if x]
    parts = None
    rc = RATES.get(sv.get("rate_card") or "", {})
    key = sl.get("problem") if sv.get("rate_card", "").startswith(("wm", "fridge", "purifier")) else ("parts" if sv.get("rate_card") == "ac" else None)
    if key == "unknown": key = None
    if key in rc and sv["kind"] != "install":
        rows = rc[key]
        who = {"wm_top": "top load", "wm_front": "front load", "wm_semi": "semi-automatic"}.get(sv.get("rate_card"), "")
        parts = dict(title=f"Parts that can cause a {PROB_WORD.get(key, key)} problem" + (f" ({who})" if who else "") if key != "parts" else "Common AC spare parts (rate card)",
                     note="Final parts and prices are confirmed after inspection. Prices vary by brand.", rows=[[n, p] for n, p in rows])
    strike = sv.get("strike", {}).get(v["label"])
    nxt = ["Book a slot and pay in the app", "Technician visits and diagnoses", "You get the repair quote: approve it, or ask a person to explain it", "Repair with parts from the rate card, only after you approve", "Test, handover and warranty"] if sv["kind"] == "checkup" else \
          ["Book a slot and pay in the app", "Professional arrives at your chosen window", "Work is done and checked with you", "Report any issue within the warranty period"]
    a = None
    if alt:
        av = SERVICES[alt]["variants"][min(vi, len(SERVICES[alt]["variants"]) - 1)]
        a = dict(sid=alt, name=SERVICES[alt]["name"], price=av["price"], variant=vi)
    return dict(sid=sid, vi=vi, name=sv["name"] if sv["category"] != "ac" or len(sv["variants"]) == 1 else f'{sv["name"]} · {v["label"]}', price=v["price"], strike=strike,
                price_label="check-up fee" if sv["kind"] == "checkup" else "price", rating=sv.get("rating"), rating_count=sv.get("rating_count"),
                charges=charges, time=time_, warranty=warranty, parts=parts, next_steps=nxt, not_included=sv["excludes"], keep_ready=sv["keep_ready"], includes=sv["includes"],
                disclosures=kb.POLICY["mandatory_disclosures"] if sv["kind"] != "package" else [kb.POLICY["payment"]], alternative=a, need=need_summary(s))

# ------------------------------------------------------------------ replies
def request_rows(s):
    rows = [["Service", CAT_LABEL.get(s["category"], "")]] if s["category"] else []
    for q in questions(s):
        if q["slot"] in s["slots"] and q["slot"] != "photo":
            lab = next((o[1] for o in q["opts"] if o[0] == s["slots"][q["slot"]]), s["slots"][q["slot"]])
            rows.append([q["title"].rstrip("?"), lab.split("  ·")[0]])
    if s["photos"]: rows.append(["Photos", f'{s["photos"]} added'])
    return rows

def base(s, screen, **kw):
    s["screen"] = screen
    r = dict(session=s["id"], screen=screen, step=STEPS[screen], category=s["category"], request=request_rows(s),
             bundle=[dict(name=b["name"], price=b["price"]) for b in s["bundle"]], total=sum(b["price"] for b in s["bundle"]))
    r.update(kw); return r

def need_screen(s, notice=None):
    s["category"], s["slots"] = None, {}
    return base(s, "need", use_cases=USE_CASES, chips=["AC not cooling", "Washing machine not spinning", "Fridge not cooling", "Fan not working", "Door stuck", "Water purifier low flow"], notice=notice)

def question_screen(s, notice=None):
    q = next_question(s)
    if q is None: return result_screen(s)
    idx = [x["slot"] for x in questions(s)].index(q["slot"]) + 1
    return base(s, "question", question=q, number=idx, of=len(questions(s)), notice=notice,
                answered=[dict(slot=x["slot"], title=x["title"], value=next((o[1] for o in x["opts"] if o[0] == s["slots"][x["slot"]]), "")) for x in questions(s) if x["slot"] in s["slots"] and x["slot"] != "photo"])

def result_screen(s):
    r = resolve(s)
    if r[0] == "handover": return handover(s, r[1].split(":")[0], "normal", detail=r[1])
    _, sid, vi, alt = r
    s["current"] = build_result(s, sid, vi, alt)
    stages = [f'Understood your problem|{s["current"]["need"]}', f'Matched the service|{s["current"]["name"]}',
              "Looked up likely parts and prices|" + ("From the rate card" if s["current"]["parts"] else "Final parts are priced after inspection"),
              "Preparing price, warranty and what to keep ready|"]
    return base(s, "result", result=s["current"], stages=stages)

def jobs_screen(s):
    s["category"] = "small_jobs"
    lines = [dict(id=i["id"], name=i["name"], price=i["price"], qty=s["cart"][i["id"]]) for i in JOBS["items"] if s["cart"].get(i["id"])]
    return base(s, "jobs", jobs=dict(groups=JOBS["groups"], items=JOBS["items"], popular=JOBS["popular"], excludes=JOBS["excludes"], keep_ready=JOBS["keep_ready"], warranty=JOBS["warranty"]),
                lines=lines, list_total=sum(l["price"] * l["qty"] for l in lines))

def schedule_screen(s, errors=None):
    ist = dt.datetime.now(zoneinfo.ZoneInfo("Asia/Kolkata")).date()
    days = [dict(iso=(ist + dt.timedelta(d)).isoformat(), label=("Today" if d == 0 else (ist + dt.timedelta(d)).strftime("%a")), date=(ist + dt.timedelta(d)).strftime("%d %b")) for d in range(7)]
    return base(s, "schedule", days=days, starts=["9:00 AM", "11:00 AM", "1:00 PM", "3:00 PM"], errors=errors or {}, schedule=s["schedule"],
                totals_note="Sum of individual list prices. If NoBroker has an offer for these, it shows in the app at checkout.",
                notes=["Your start time is a preferred window. It is confirmed after booking.", "Cancel or reschedule in the app before the slot. Charges may apply.", "Pay inside the app so your support and warranty apply."])

# ------------------------------------------------------------------ handover
REASON_TEXT = {"plumbing": "I do not have a price for plumbing jobs yet, so I will not guess. A person can quote it properly.",
               "out_of_catalog": "That item is not in my price list, so I will not quote a repair price for it. A person can help.",
               "unroutable": "I could not work out what you need. A person can help.", "fails": "I am not getting this right. Let me bring in a person."}
def handover(s, reason, priority, message=None, detail=None, mode="auto"):
    summary = dict(category=s["category"], slots=s["slots"], need=need_summary(s) if s["category"] else "", bundle=s["bundle"], reason_detail=detail, transcript=s["transcript"][-12:])
    if mode == "auto":
        s["ticket"] = s["ticket"] or store.create_ticket(s["id"], detail or reason, priority, summary)
    msg = message or REASON_TEXT.get(reason, "A person will take this from here.")
    return base(s, "handover", handover=dict(ticket=s["ticket"], priority=priority, message=msg, reason=reason, mode=mode,
                shared=["What you told me", "Your answers so far", "The service I suggested"],
                note="You will not need to repeat yourself. I do not promise a time, so please keep your phone nearby."))

# ------------------------------------------------------------------ Q&A (grounded)
STOP = {"do", "you", "the", "a", "an", "for", "my", "i", "to", "how", "much", "is", "are", "price", "cost", "rate", "charge", "charges", "install", "installation", "repair", "fix", "replace", "assemble", "assembly", "can", "need", "want", "please", "of", "in", "and", "any", "have", "what", "with"}
stem = lambda w: w[:-1] if len(w) > 3 and w.endswith("s") else w

def job_hits(text):
    q = {stem(w) for w in kb.words(text) if w not in STOP and len(w) > 2}
    scored = [(len(q & {stem(w) for w in kb.words(j["name"])}), j) for j in JOBS["items"]]
    top = max((sc for sc, _ in scored), default=0)
    return [j for sc, j in scored if sc == top][:4] if top else []

def variant_for(sv, t, ex):
    labels = [v["label"].lower() for v in sv["variants"]]
    if ex.get("tier"):
        for i, l in enumerate(labels):
            if l.startswith(ex["tier"].lower()): return i
    if ex.get("bhk"):
        for i, l in enumerate(labels):
            if l.startswith(ex["bhk"] + " bhk"): return i
    m = re.search(r"([\d,]{3,6}) ?(sq\.? ?ft|sqft|square feet)", t)
    if m and sv["id"] == "CL-VILLA":
        n = int(m.group(1).replace(",", "")); edges = [1200, 2000, 3000, 4000, 5000, 6000, 7000]
        return next((i for i, e in enumerate(edges) if n <= e), len(edges) - 1)
    if ex.get("type") in ("split", "window"):
        for i, l in enumerate(labels):
            if ex["type"] in l: return i
    return 0

def answer(s, text):
    """Returns dict(text, facts, offer). 'facts' is all the LLM may use; 'text' is the deterministic answer."""
    t = text.lower(); f = kb.faq_match(text); r = router.route(text); cat = r["category"]
    if f and f.get("generic") and cat: f = None
    facts, out, sids = {}, [], []
    if f: facts["faq"] = [f["a"]]; out.append(f["a"])
    if "chimney" in t:
        out.append("No. Chimney and appliance cleaning is not part of deep cleaning. It has to be added separately and I do not have a price for it. A person can help with that.")
        return dict(text=" ".join(out), facts={"chimney": "not included, no price"}, offer=True)
    if r["multi"]:
        sids = [x for x in (pick_services(c, t, {})[0] if pick_services(c, t, {}) else None for c in r["multi"]) if x]
    elif cat and cat not in ("small_jobs", "plumbing") and not f:
        sids = pick_services(cat, t, router.extract(text, cat))
    if cat == "small_jobs" and not f:
        hits = job_hits(text)
        if hits:
            facts["jobs"] = [dict(name=j["name"], price=j["price"]) for j in hits]
            out.append("; ".join(f'{j["name"]}: {inr(j["price"])}' for j in hits) + f'. Labour only, parts and fixtures are extra. {JOBS["warranty"]} ' + ("Furniture cost is not included. " if "Furniture" in hits[0]["group"] else ""))
    for sid in sids:
        sv = SERVICES[sid]; ex = router.extract(text, sv["category"]); vi = variant_for(sv, t, ex); v = sv["variants"][vi]
        facts.setdefault("services", []).append(dict(name=sv["name"], variant=v["label"], price=v["price"], warranty=sv["warranty"].get("note"), includes=sv["includes"][:3],
                                                      not_included=sv["excludes"][:3], adjusted_in_bill=sv["adjusted_in_bill"], labour=sv.get("labour_rule")))
        out.append(f'{sv["name"]} ({v["label"]}): {inr(v["price"])}. ' + (sv["warranty"].get("note") or "") + (" Not included: " + "; ".join(sv["excludes"][:2]) + "." if sv["excludes"] else "")
                   + (" The fee is adjusted in the final bill if you approve the repair." if sv["adjusted_in_bill"] else ""))
    if len(sids) > 1:
        tot = sum(SERVICES[x]["variants"][0]["price"] for x in sids); facts["sum_of_list_prices"] = tot
        out.append(f"Sum of individual list prices: {inr(tot)}. I do not have a combo price. If NoBroker has an offer for these, it shows in the app at checkout.")
    if re.search(r"\b(package|combo|bundle)\b", t) and len(sids) < 2:
        out.append("I do not have package or combo data, so I cannot say one exists. For moving out I can add the individual services: AC uninstall, purifier uninstall, TV uninstall and fan uninstall.")
    if G.PAYMENT_QUESTION.search(t) and not f: out.append(kb.FAQ[9]["a"])
    if out and "₹" in " ".join(out):
        pkg = sids and all(SERVICES[x]["kind"] == "package" for x in sids)
        out.append(kb.POLICY["payment"] if pkg or "jobs" in facts else " ".join(kb.POLICY["mandatory_disclosures"]))
    if not out:
        s["fails"] += 1
        if s["fails"] >= 2: return dict(text=REASON_TEXT["fails"], facts={}, offer=True, handover="fails")
        return dict(text="I do not have that in my records, so I will not guess a price. If you tell me the appliance and the problem, I can book a check-up, or I can bring in a person.", facts={}, offer=True)
    s["fails"] = 0
    return dict(text=" ".join(out), facts=facts, offer=False)

def pick_services(cat, t, sl):
    if cat == "ac":
        for kw, sid in (("uninstall", "AC-UNINSTALL"), ("remove", "AC-UNINSTALL"), ("install", "AC-INSTALL"), ("gas", "AC-GAS"), ("noise", "AC-NOISE"), ("noisy", "AC-NOISE"), ("sound", "AC-NOISE"), ("leak", "AC-LEAK"), ("drip", "AC-LEAK"), ("foam", "AC-FOAM"), ("rust", "AC-ANTIRUST"), ("premium", "AC-PREMIUM")):
            if kw in t: return [sid]
        return ["AC-PREMIUM"]
    if cat == "washing_machine":
        return ["WM-INSTALL"] if "install" in t else [{"front": "WM-CHECK-FRONT", "semi": "WM-CHECK-SEMI"}.get(sl.get("type"), "WM-CHECK-TOP")]
    if cat == "purifier":
        return ["WP-FULL"] if "full" in t else ["WP-REGULAR"] if "regular" in t else ["WP-INSTALL"] if "install" in t else ["WP-CHECK"]
    if cat == "cooler": return ["CO-FULL"] if "service" in t else ["CO-CHECK"]
    if cat == "deep_cleaning":
        if "villa" in t: return ["CL-VILLA"]
        if sl.get("bhk") or re.search(r"post|renovat|interior", t): return ["CL-POST"] if sl.get("bhk") else ["CL-UNFURN"]
        return ["CL-UNFURN"] if sl.get("type") == "unfurnished" else ["CL-FURN"]
    return {"fridge": ["FR-CHECK"], "microwave": ["MW-CHECK"]}.get(cat, [])

# ------------------------------------------------------------------ main entry
def say(s, who, text): s["transcript"].append(dict(who=who, text=text[:400], t=int(time.time())))

def start_category(s, cat, text=""):
    s["category"] = cat; s["slots"] = {}
    if cat == "small_jobs": return jobs_screen(s)
    if cat == "plumbing": return handover(s, "plumbing", "normal", detail="plumbing_no_price")
    for slot, val in (router.extract(text, cat) if text else {}).items():
        apply_slot(s, slot, val)
    return question_screen(s)

def with_home(s, r):
    if r["screen"] == "need": r.update(use_cases=USE_CASES, chips=[])
    return r

def handle(s, ev):
    k = ev.get("kind")
    if k == "text":
        text = (ev.get("text") or "").strip()
        if not text: return base(s, s["screen"] if s["screen"] in STEPS else "need", notice="Please type or choose something so I can help.")
        text = text[:600]; say(s, "user", text)
        hits = G.check(text)
        for h in hits:
            if h.action == "auto": return handover(s, h.id, h.priority, h.reply, detail=h.id)
        oc = G.out_of_catalog(text)
        if oc: return handover(s, "out_of_catalog", "normal", detail="out_of_catalog:" + oc)
        soft = next((h for h in hits if h.action in ("refuse", "offer")), None)
        if soft:                                             # decline / offer a person, stay where we are
            say(s, "bot", soft.reply); r2 = base(s, s["screen"] if s["screen"] in STEPS else "need")
            r2["answer"] = dict(text=soft.reply, facts={}, offer=soft.action == "offer", question=text); return with_home(s, r2)
        r = router.route(text)
        in_flow = s["screen"] in ("question", "result", "jobs", "schedule")
        if in_flow and s["category"] and r["category"] and r["category"] != s["category"] and r["confidence"] >= 0.6 and not r["multi"] \
                and not re.search(r"\b(price|cost|how much|warranty|fee)\b", text, re.I) and not router.extract(text, s["category"]):
            return start_category(s, r["category"], text)                # customer changed topic mid-flow
        if in_flow and s["category"]:
            ex = router.extract(text, s["category"])
            if [slot for slot, val in ex.items() if apply_slot(s, slot, val)]: return question_screen(s)
        cat = r["category"]; has_problem = bool(cat and router.extract(text, cat).get("problem"))
        asks = bool(re.search(r"\b(how much|price|cost|rate|charges?|fee|warranty|cheap\w*|include\w*|how long|duration|hours)\b", text, re.I)) or text.rstrip().endswith("?") and not has_problem \
               or bool(re.match(r"\s*(do|does|can|could|is|are|what|which|will|should)\b", text, re.I)) and not has_problem
        if not asks and not kb.faq_match(text) and not G.PAYMENT_QUESTION.search(text.lower()) and (r["multi"] or (not in_flow and cat and r["confidence"] >= 0.4)):
            store.log_query(text, cat, r["confidence"], "routed")
            if r["multi"]: s["queue"] = r["multi"][1:]; return start_category(s, r["multi"][0], text)
            return start_category(s, cat, text)
        a = answer(s, text); store.log_query(text, cat, r["confidence"], "answered" if a["facts"] else "unanswered")
        if a.get("handover"): return handover(s, "fails", "normal", a["text"], detail="same_question_failed_twice")
        say(s, "bot", a["text"])
        r2 = base(s, s["screen"] if s["screen"] in STEPS else "need"); r2["answer"] = dict(text=a["text"], facts=a["facts"], offer=a["offer"], question=text)
        return with_home(s, r2)
    if k == "choose":
        slot, val = ev.get("slot"), ev.get("value")
        if slot == "category":
            if val not in router.LABELS and val not in ("fix", "furnished", "unfurnished"): return need_screen(s, "Please pick one of the options shown.")
            if val == "fix": return base(s, "need", use_cases=USE_CASES, chips=[], picker=APPLIANCES, notice=None)
            if val in ("furnished", "unfurnished"):
                s["category"] = "deep_cleaning"; s["slots"] = {}; apply_slot(s, "type", val); return question_screen(s)
            return start_category(s, val)
        if not apply_slot(s, slot, val): return question_screen(s, notice="Please pick one of the options shown.")
        return question_screen(s)
    if k == "multi":
        cats = [c for c in ev.get("categories", []) if c in dict(APPLIANCES) or c == "small_jobs"][:6]
        if not cats: return need_screen(s, "Pick at least one service.")
        s["queue"] = cats[1:]; return start_category(s, cats[0])
    if k == "photo":
        if ev.get("count", 0) > 0: s["photos"] = min(s["photos"] + ev["count"], 5)
        s["slots"]["photo"] = "added" if s["photos"] else "skipped"; return question_screen(s)
    if k == "edit":
        slot = ev.get("slot"); s["slots"].pop(slot, None)
        if slot == "type" and s["category"] == "deep_cleaning": s["slots"].clear()
        return question_screen(s)
    if k == "back":
        if s["screen"] == "schedule": return result_screen(s) if s["current"] else need_screen(s)
        if s["screen"] in ("result", "jobs"):
            ans = [x["slot"] for x in questions(s) if x["slot"] in s["slots"]]
            if ans: s["slots"].pop(ans[-1]); return question_screen(s)
        return need_screen(s)
    if k == "cart":
        s["cart"] = {i: min(max(int(q), 0), 20) for i, q in ev.get("items", {}).items() if i in {j["id"] for j in JOBS["items"]} and int(q) > 0}
        return jobs_screen(s)
    if k == "select":
        if s["screen"] == "jobs":
            if not s["cart"]: return jobs_screen(s)
            for i in JOBS["items"]:
                if s["cart"].get(i["id"]): s["bundle"].append(dict(name=f'{i["name"]} × {s["cart"][i["id"]]}', price=i["price"] * s["cart"][i["id"]], sid=i["id"]))
        elif s["current"]:
            c = s["current"]; s["bundle"].append(dict(name=c["name"], price=c["price"], sid=c["sid"])); s["current"] = None
        if s["queue"]: return start_category(s, s["queue"].pop(0))
        return schedule_screen(s)
    if k == "alternative" and s["current"] and s["current"]["alternative"]:
        a = s["current"]["alternative"]; s["current"] = build_result(s, a["sid"], a["variant"], None)
        return base(s, "result", result=s["current"], stages=[])
    if k == "schedule":
        d = {x: str(ev.get(x, "")).strip() for x in ("day", "start", "locality", "landmark", "phone")}
        days = {x["iso"] for x in schedule_screen(s)["days"]}; err = {}
        if d["day"] not in days: err["day"] = "Pick one of the days shown."
        if d["start"] not in ["9:00 AM", "11:00 AM", "1:00 PM", "3:00 PM"]: err["start"] = "Pick a start time."
        if not 2 <= len(d["locality"]) <= 80: err["locality"] = "Enter your locality in Pune, for example Wakad."
        if re.search(r"\b(mumbai|delhi|bengaluru|bangalore|hyderabad|chennai|kolkata|noida|gurgaon)\b", d["locality"], re.I): err["locality"] = "I can only book in Pune right now."
        if len(d["landmark"]) < 3: err["landmark"] = "Add your flat number and a landmark so the professional can find you."
        if not re.fullmatch(r"[6-9]\d{9}", re.sub(r"[ -]", "", d["phone"]).removeprefix("+91")): err["phone"] = "Enter a 10-digit mobile number."
        s["schedule"] = d
        if err: return schedule_screen(s, err)
        if not s["bundle"]: return need_screen(s, "Your request was empty. Let us start again.")
        bid = store.create_booking(s["id"], dict(bundle=s["bundle"], schedule=d, slots=s["slots"], photos=s["photos"]))
        return base(s, "booked", booking=dict(id=bid, schedule=d, status="Not confirmed until you pay inside the app"))
    if k == "contact":
        ph = re.sub(r"[ -]", "", str(ev.get("phone", ""))).removeprefix("+91")
        if not re.fullmatch(r"[6-9]\d{9}", ph): r = handover(s, "contact", "normal", "Enter a 10-digit mobile number."); r["handover"]["error"] = True; return r
        if s["ticket"]: store.update_contact(s["ticket"], dict(phone=ph, preferred=ev.get("preferred", "callback")))
        r = handover(s, "contact", "normal", "Thank you. A person has your number and your request."); r["handover"]["saved"] = True; return r
    if k == "handover":
        return handover(s, "human", "normal", detail=ev.get("reason", "user_requested"))
    if k == "restart": s.update(bundle=[], queue=[], cart={}, photos=0, current=None, ticket=None, fails=0); return need_screen(s)
    return need_screen(s) if s["screen"] == "need" else base(s, s["screen"], notice="I did not understand that action.")
