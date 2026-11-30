"""Run:  python -m unittest tests.test_eval -v     (no network, no API key needed)
Mirrors Knowledge Pack section 10 metrics: price accuracy 100%, hallucinated price 0, correct escalation >= 95%."""
import json, os, pathlib, re, tempfile, unittest
os.environ["COPILOT_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
from backend import copilot as C, kb, llm
ROOT = pathlib.Path(__file__).resolve().parent.parent
CASES = [json.loads(l) for l in (ROOT / "data" / "eval_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
T = lambda s, text: C.handle(s, dict(kind="text", text=text))
def flow_to_result(first, picks):
    s = C.new_session(); r = T(s, first)
    for slot, val in picks: r = C.handle(s, dict(kind="choose", slot=slot, value=val))
    return s, r

class Eval(unittest.TestCase):
    def test_eval_set(self):
        fails = []
        for c in CASES:
            s = C.new_session(); r = T(s, c["q"])
            if "handover" in c:
                ok = r["screen"] == "handover" and r["handover"]["reason"] == c["handover"] and (c.get("priority") in (None, r["handover"]["priority"])) and r["handover"]["ticket"]
            else:
                a = r.get("answer"); txt = a["text"] if a else ""
                ok = a is not None and all(h in txt for h in c["has"]) and (not c.get("offer") or a["offer"])
            if not ok: fails.append((c["q"], r.get("answer") or r.get("handover")))
        self.assertFalse(fails, "\n".join(map(str, fails)))

    def test_no_hallucinated_prices_in_answers(self):
        allowed = {n for s in kb.SERVICES.values() for v in s["variants"] for n in [v["price"]]} | {j["price"] for j in kb.JOBS["items"]} | {299, 399, 10000, 628} | {n for s in kb.SERVICES.values() for v in s["variants"] for n in llm.nums(v["label"])}
        for c in CASES:
            a = T(C.new_session(), c["q"]).get("answer")
            if a: self.assertTrue(llm.nums(a["text"]) <= allowed | {10, 24, 30, 60, 90, 112, 180}, a["text"])

    def test_washing_machine_flow_matches_figma_w6(self):
        s, r = flow_to_result("washing machine not spinning", [("type", "top"), ("brand", "Whirlpool"), ("photo", "skipped")])
        res = r["result"]; self.assertEqual(r["screen"], "result"); self.assertEqual(res["price"], 199)
        rows = dict(map(tuple, res["parts"]["rows"])); self.assertEqual(rows["Clutch assembly"], 3450); self.assertEqual(rows["Whirlpool TSP"], 4250)
        self.assertIn("180 days", res["warranty"][0]); self.assertIn("Spare parts are extra", " ".join(res["disclosures"]))

    def test_front_load_shaking_mentions_shocker_set(self):
        s, r = flow_to_result("my front load machine is shaking", [("brand", "LG"), ("photo", "skipped")])
        self.assertEqual(r["result"]["price"], 199); self.assertIn("Shocker set (2 pcs)", [x[0] for x in r["result"]["parts"]["rows"]])

    def test_ac_not_cooling_asks_service_history(self):
        s = C.new_session(); r = T(s, "AC not cooling"); self.assertEqual(r["question"]["slot"], "type")
        r = C.handle(s, dict(kind="choose", slot="type", value="split")); r = C.handle(s, dict(kind="choose", slot="serviced", value="no"))
        r = C.handle(s, dict(kind="choose", slot="photo", value="skipped")); self.assertEqual(r["result"]["price"], 669); self.assertEqual(r["result"]["alternative"]["price"], 429)

    def test_full_booking_and_validation(self):
        s, r = flow_to_result("fridge not cooling", [("type", "single"), ("brand", "LG"), ("photo", "skipped")])
        r = C.handle(s, dict(kind="select")); self.assertEqual(r["screen"], "schedule"); self.assertEqual(r["total"], 193)
        day = r["days"][1]["iso"]
        bad = C.handle(s, dict(kind="schedule", day=day, start="11:00 AM", locality="Wakad", landmark="", phone="12345"))
        self.assertEqual(set(bad["errors"]), {"landmark", "phone"})
        ok = C.handle(s, dict(kind="schedule", day=day, start="11:00 AM", locality="Wakad", landmark="Flat 4, near Dange Chowk", phone="98765 43210"))
        self.assertEqual(ok["screen"], "booked"); self.assertTrue(ok["booking"]["id"].startswith("NB-"))

    def test_multi_service_bundle_is_sum_of_list_prices(self):
        s = C.new_session(); C.handle(s, dict(kind="multi", categories=["ac", "fridge"]))
        for slot, v in [("type", "split"), ("problem", "service"), ("photo", "skipped")]: r = C.handle(s, dict(kind="choose", slot=slot, value=v))
        r = C.handle(s, dict(kind="select")); self.assertEqual(r["question"]["slot"], "type")
        for slot, v in [("type", "single"), ("problem", "cooling"), ("brand", "Other"), ("photo", "skipped")]: r = C.handle(s, dict(kind="choose", slot=slot, value=v))
        r = C.handle(s, dict(kind="select")); self.assertEqual(r["total"], 669 + 193)

    def test_small_jobs_cart(self):
        s = C.new_session(); r = C.handle(s, dict(kind="choose", slot="category", value="small_jobs")); ids = {j["name"]: j["id"] for j in r["jobs"]["items"]}
        r = C.handle(s, dict(kind="cart", items={ids["Wall drill (per hole)"]: 4, ids["Regular switch replacement"]: 1, "BAD": 3}))
        self.assertEqual(r["list_total"], 71 * 4 + 72)

    def test_exceptions(self):
        s = C.new_session()
        self.assertIn("notice", T(s, "   "))                                                 # empty input
        self.assertEqual(T(s, "x" * 5000)["screen"], "need")                                # oversized input is clipped, no crash
        r = C.handle(s, dict(kind="choose", slot="category", value="ac")); r = C.handle(s, dict(kind="choose", slot="type", value="rocket"))
        self.assertIn("pick one", r["notice"].lower())                                      # invalid option rejected
        self.assertEqual(C.handle(s, dict(kind="nonsense"))["screen"], "question")          # unknown action tolerated
        s2 = C.new_session(); T(s2, "blah blah"); r = T(s2, "what is the weather"); self.assertEqual(r["screen"], "handover")  # fails twice -> human
        r = C.handle(C.new_session(), dict(kind="schedule", day="x"))                       # schedule with no bundle can't book
        self.assertNotEqual(r["screen"], "booked")

    def test_grounding_check_rejects_invented_price(self):
        facts = {"services": [{"price": 669}]}
        self.assertTrue(llm.grounded("Foam service is ₹669.", facts, "price?")); self.assertFalse(llm.grounded("Foam service is ₹499.", facts, "price?"))
if __name__ == "__main__": unittest.main()
