"""Retrieval: embeddings (sentence-transformers) + Chroma, shared by the chat and the commands."""
import os
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer

from .assistant import collection_name

# Multilingual by default: on the bundled Spanish eval sets it finds the right entry first in
# 24/28 questions, against 21/28 for the English-only all-mpnet-base-v2 (`manage.py evaluar
# --recuperacion`). Changing the model needs a re-index: vectors of different models don't mix.
EMBEDDING_MODEL = os.environ.get('EMBEDDING_MODEL', 'paraphrase-multilingual-mpnet-base-v2')
# Entries handed to the LLM as context; the first one is shown as the source.
TOP_K = int(os.environ.get('RAG_TOP_K', '3'))

_model = None
_client = None


def persist_path():
    # Next to this file: does not depend on the working directory.
    return str(Path(__file__).resolve().parent / 'appollo_chatbot_chroma2')


def embed(text):
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBEDDING_MODEL)
    return _model.encode([text.lower()])[0].tolist()


def open_collection(create=False, name=None):
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=persist_path())
    name = name or collection_name()
    if create:
        return _client.get_or_create_collection(
            name=name, metadata={'hnsw:space': 'cosine', 'embedding_model': EMBEDDING_MODEL})
    return _client.get_collection(name)


def search(query, top_k=TOP_K):
    """Closest entries as dicts: id, question, answer, distance (cosine, lower is closer)."""
    try:
        collection = open_collection()
    except Exception:
        return []
    indexed_with = (collection.metadata or {}).get('embedding_model')
    if indexed_with and indexed_with != EMBEDDING_MODEL:
        print(f"warning: collection '{collection.name}' was indexed with {indexed_with}, "
              f'querying with {EMBEDDING_MODEL}; run indexar_faq again')
    res = collection.query(query_embeddings=[embed(query)], n_results=top_k)
    ids = res.get('ids', [[]])[0]
    docs = res.get('documents', [[]])[0]
    metas = res.get('metadatas', [[]])[0] or [{}] * len(docs)
    dists = (res.get('distances') or [[None] * len(docs)])[0]
    return [
        {'id': i, 'question': (m or {}).get('question', (m or {}).get('source', '')), 'answer': d, 'distance': dist}
        for i, d, m, dist in zip(ids, docs, metas, dists)
    ]


def retrieve_documents(query, top_k=TOP_K):
    """(context for the LLM, question of the best entry), or (None, None) when nothing is indexed."""
    hits = search(query, top_k)
    if not hits:
        return None, None
    context = '\n\n'.join(f"Q: {h['question']}\nA: {h['answer']}" for h in hits)
    return context, hits[0]['question']
