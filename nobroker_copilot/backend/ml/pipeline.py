"""Unsupervised + semi-supervised learning layer (offline; the app runs without it).
  1. embed customer queries      sentence-transformers (multilingual)  | fallback: TF-IDF char n-grams + SVD
  2. UMAP -> HDBSCAN             discover clusters with no k to guess  | fallback: SVD -> sklearn HDBSCAN
  3. BERTopic / term labelling   Claude names each cluster             | fallback: top terms
  4. LabelSpreading              seed labels (agent decisions + high-confidence rules + data/seed_labels.jsonl)
                                 propagate to the rest of the queries
  5. Claude audit                low-confidence predictions are checked by Claude, then queued for a human
Outputs (runtime/ml_out/): clusters.json, review_queue.json ; and backend/ml/routing_model.joblib used by router.ml_route().
Run:  python -m backend.ml.pipeline            (add --no-claude to skip API calls)"""
import argparse, json, os, pathlib, random, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]
RUN, OUT = ROOT / "runtime", ROOT / "runtime" / "ml_out"
MODEL_PATH = pathlib.Path(__file__).with_name("routing_model.joblib")
ST_NAME = os.getenv("EMBED_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")   # covers Hindi + Marathi

def read_jsonl(p): return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []

def synthetic(n=400, seed=7):
    """Day-one bootstrap so the pipeline runs before real traffic exists. Flagged synthetic; replaced as queries.jsonl grows."""
    rnd = random.Random(seed)
    T = {"washing_machine": ["washing machine {x}", "washer {x}", "kapde nahi ghoom rahe washing machine", "वॉशिंग मशीन {x}"],
         "ac": ["ac {x}", "split ac {x}", "ac kharab hai {x}", "एसी {x}"], "fridge": ["fridge {x}", "refrigerator {x}", "फ्रिज {x}"],
         "purifier": ["water purifier {x}", "ro {x}", "aquaguard {x}", "kent ro {x}"], "microwave": ["microwave {x}"], "cooler": ["air cooler {x}"],
         "deep_cleaning": ["deep cleaning {x}", "house cleaning {x}", "post renovation cleaning {x}"], "small_jobs": ["drill holes {x}", "curtain rod {x}", "tv mounting {x}", "assemble bed {x}", "door hinge {x}", "fan not working {x}"],
         "plumbing": ["plumber {x}", "tap leaking {x}", "flush tank {x}"]}
    X = ["not working", "problem", "price", "please help", "urgent", "today", "kitna lagega", "need service", "", "how much"]
    return [dict(text=rnd.choice(v).format(x=rnd.choice(X)).strip(), label=k, synthetic=True) for _ in range(n) for k, v in [rnd.choice(list(T.items()))]]

def load_corpus():
    q = [dict(text=r["text"]) for r in read_jsonl(RUN / "queries.jsonl")]
    seeds = read_jsonl(RUN / "labels.jsonl") + read_jsonl(ROOT / "data" / "seed_labels.jsonl")
    if len(q) < 100: q += synthetic()
    return q, seeds

def fit_embedder(texts):
    try:
        from sentence_transformers import SentenceTransformer
        m = SentenceTransformer(ST_NAME); return dict(kind="st", name=ST_NAME), m.encode(texts, normalize_embeddings=True)
    except Exception:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        v = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True).fit(texts)
        svd = TruncatedSVD(min(64, max(2, len(texts) // 4)), random_state=0).fit(v.transform(texts))
        Z = svd.transform(v.transform(texts)); Z /= (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-9)
        return dict(kind="tfidf", v=v, svd=svd), Z

def embed(emb, texts):
    if emb["kind"] == "st":
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer(emb["name"]).encode(texts, normalize_embeddings=True)
    Z = emb["svd"].transform(emb["v"].transform(texts)); return Z / (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-9)

def cluster(E):
    try:
        import umap, hdbscan
        Z = umap.UMAP(n_components=5, metric="cosine", random_state=0).fit_transform(E)
        return hdbscan.HDBSCAN(min_cluster_size=max(5, len(E) // 60)).fit_predict(Z)
    except Exception:
        from sklearn.cluster import HDBSCAN
        return HDBSCAN(min_cluster_size=max(5, len(E) // 60)).fit_predict(E)

def name_clusters(texts, labels, use_claude):
    out = []
    for c in sorted(set(labels) - {-1}):
        ex = [t for t, l in zip(texts, labels) if l == c]; sample = random.Random(int(c)).sample(ex, min(8, len(ex))); name = None
        if use_claude and os.getenv("ANTHROPIC_API_KEY"):
            try:
                import anthropic
                r = anthropic.Anthropic().messages.create(model=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=30,
                    messages=[{"role": "user", "content": "Name this group of home-service customer queries in 3 to 5 plain words. Reply with the name only.\n" + "\n".join(sample)}])
                name = r.content[0].text.strip()
            except Exception: pass
        out.append(dict(cluster=int(c), size=len(ex), label=name or "unnamed", examples=sample))
    return out

def seed_labels(texts, seeds):
    """-1 = unlabelled. Seeds: agent decisions + data/seed_labels.jsonl + rule-router matches with confidence >= 0.9 (programmatic labelling)."""
    sys.path.insert(0, str(ROOT)); from backend import router
    y = {t: l["label"] for l in seeds for t in [l["text"]]}
    cats = sorted(router.LABELS); idx = {c: i for i, c in enumerate(cats)}; out = []
    for t in texts:
        lab = y.get(t)
        if lab is None:
            r = router.route(t); lab = r["category"] if r["category"] and r["confidence"] >= 0.9 else None
        out.append(idx.get(lab, -1))
    return np.array(out), cats

def audit(text, pred, use_claude):
    if not (use_claude and os.getenv("ANTHROPIC_API_KEY")): return None
    try:
        import anthropic
        r = anthropic.Anthropic().messages.create(model=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=20,
            messages=[{"role": "user", "content": f'Customer query: "{text}"\nProposed category: {pred}\nReply AGREE or the better category from: washing_machine, ac, fridge, microwave, purifier, cooler, deep_cleaning, small_jobs, plumbing, none.'}])
        return r.content[0].text.strip()
    except Exception: return None

def predict(model, text):
    from sklearn.semi_supervised import LabelSpreading
    p = model["spread"].predict_proba(embed(model["emb"], [text]))[0]; i = int(p.argmax()); return model["cats"][i], float(p[i])

def run(use_claude=True):
    import joblib
    from sklearn.semi_supervised import LabelSpreading
    OUT.mkdir(parents=True, exist_ok=True)
    corpus, seeds = load_corpus(); texts = [r["text"] for r in corpus]
    emb, E = fit_embedder(texts)
    cl = cluster(E); clusters = name_clusters(texts, cl, use_claude)
    y, cats = seed_labels(texts, seeds)
    if (y >= 0).sum() < 5 or len(set(y[y >= 0])) < 2: print("Not enough seed labels yet; skipping semi-supervised step."); (OUT / "clusters.json").write_text(json.dumps(clusters, ensure_ascii=False, indent=1), encoding="utf-8"); return
    spread = LabelSpreading(kernel="knn", n_neighbors=7, alpha=0.2, max_iter=50).fit(E, y)
    P = spread.predict_proba(E); conf = P.max(1); pred = P.argmax(1)
    queue = [dict(text=t, predicted=cats[p], confidence=round(float(c), 2), claude=audit(t, cats[p], use_claude)) for t, p, c, lab in zip(texts, pred, conf, y) if lab < 0 and c < 0.6][:200]
    (OUT / "clusters.json").write_text(json.dumps(clusters, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "review_queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")
    joblib.dump(dict(emb=emb, spread=spread, cats=cats), MODEL_PATH)
    print(f"{len(texts)} queries | {len(clusters)} clusters | seeds {(y>=0).sum()} ({(y>=0).mean():.0%}) | review queue {len(queue)} | model -> {MODEL_PATH.name}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--no-claude", action="store_true"); run(not ap.parse_args().no_claude)
