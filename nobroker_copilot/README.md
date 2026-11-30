# NoBroker Home Services Copilot (Pune)

Functional copilot: FastAPI backend, vanilla-JS frontend, rules-first understanding, Claude for phrasing, human handover, and an offline unsupervised/semi-supervised learning layer.

## Use it inside the existing NoBroker Flask site (what most people want)
1. Copy the `nobroker_copilot/` folder into the repo root, next to `app.py`.
2. From the repo root run: `python nobroker_copilot/install.py` (adds 4 lines to `app.py`, keeps `app.py.bak`).
3. Optional: `pip install anthropic` and set `ANTHROPIC_API_KEY` (without it the copilot runs on rules only; prices are identical).
4. Restart `python app.py`, open http://127.0.0.1:5000 and click **Need Help? Ask Copilot**. Hard-refresh (Ctrl+Shift+R) if you still see the old page.

Added routes: `/copilot` (new), `/copilot-classic` (your old page, untouched), `/copilot/agent` (human handover queue), `/api/turn`, `/api/agent/*`.
Manual install: put these 4 lines right after `app = Flask(...)` in `app.py`:
```python
import sys as _sys; _sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "nobroker_copilot"))
from backend.flask_bp import bp as _copilot_v2_bp
app.register_blueprint(_copilot_v2_bp)
```

## Run standalone (FastAPI)
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional: set ANTHROPIC_API_KEY; empty = rules-only mode
export $(grep -v '^#' .env | xargs) 2>/dev/null
uvicorn backend.main:app --reload     # http://localhost:8000   agent console: /agent.html
python -m unittest tests.test_eval -v # no network needed
```
Edit knowledge in `data/build_data.py`, then `python data/build_data.py`.

## Golden rule
Prices, warranties and inclusions come only from `data/*.json`. Claude never decides them: it receives facts, and any number in its reply that is not in those facts discards the reply in favour of the verified text. Unknowns (plumbing, geyser, double-door fridge, chimney, combo prices) go to a person.

## Learning layer (`backend/ml`)
`python -m backend.ml.pipeline` (add `pip install -r requirements-ml.txt` for UMAP, HDBSCAN, BERTopic, multilingual embeddings; falls back to TF-IDF + sklearn HDBSCAN without them). Embeds logged queries, discovers clusters (Claude names them), propagates seed labels with `LabelSpreading`, has Claude audit low-confidence predictions into `runtime/ml_out/review_queue.json`, and saves `routing_model.joblib` used only as a fallback (≥0.8 confidence). Seed labels come from agent resolutions, `data/seed_labels.jsonl` and high-confidence rules. First run uses synthetic queries; replace with real traffic.

## Status
Tested: engine, guardrails, grounding check, booking validation, ML pipeline (fallback path), frontend rendering against real replies (`tests/`, stubbed DOM). **Not tested here:** `uvicorn` serving and the live Claude calls (no network in the build sandbox). Payment is not implemented: requests are saved as "awaiting payment in app". Hindi/Marathi: Claude replies in the customer's language; template answers are English. Known data gaps are listed in the knowledge pack section 9 and 13.5.
