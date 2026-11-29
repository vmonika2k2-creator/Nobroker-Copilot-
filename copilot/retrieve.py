# retrieve.py
from rank_bm25 import BM25Okapi
def search(q, category=None, k=4):
    vec = db.query(query_embeddings=emb.encode([q]).tolist(), n_results=8,
                   where={"category": category} if category else None)
    # merge with BM25 scores over the same docs, keep the top k
    ...