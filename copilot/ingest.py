# ingest.py
import json, chromadb
from sentence_transformers import SentenceTransformer
emb = SentenceTransformer("BAAI/bge-m3")
db = chromadb.PersistentClient("index").get_or_create_collection("kb")

docs = json.load(open("data/services.json"))
texts = [d["chunk_text"] for d in docs]
db.add(ids=[d["id"] for d in docs], documents=texts,
       embeddings=emb.encode(texts).tolist(),
       metadatas=[{"category": d["category"], "type": "service"} for d in docs])