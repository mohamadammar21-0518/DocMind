"""
rag_core.py — Advanced RAG Pipeline
Features:
  - Multi-PDF ingestion & chunking
  - Real semantic embeddings (sentence-transformers) with lightweight fallback
  - ChromaDB vector store
  - BM25 keyword search + Vector search (Hybrid)
  - Groq LLM-as-judge reranking (with dedup-only fallback)
  - Groq LLM (GPT-OSS 20B / 120B)
  - Map-Reduce summarization
  - Study notes generation
  - Suggested questions
  - RAGAS evaluation
"""

import os
import re
import json
import shutil
import time
import hashlib
import math
from dotenv import load_dotenv

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma
from langchain_community.retrievers import BM25Retriever
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough, RunnableLambda
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

load_dotenv()
os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")

# ── Constants ─────────────────────────────────────────────────────────────────
CHROMA_DIR      = os.getenv("CHROMA_PERSIST_DIR", "/data/chroma_db")

# ── Storage health ────────────────────────────────────────────────────────────
# Set to True at import time if PersistentClient cannot initialise.
# All /upload and /chat handlers must check this flag before proceeding.
STORAGE_UNAVAILABLE: bool = False
STORAGE_UNAVAILABLE_REASON: str = ""


def check_storage_health() -> None:
    """
    Verify that ChromaDB's PersistentClient can open/create the data directory.

    Called once at module import. On failure sets STORAGE_UNAVAILABLE = True
    and logs the storage path plus the error reason so operators can diagnose
    mount / permission problems without inspecting a stack trace.
    """
    global STORAGE_UNAVAILABLE, STORAGE_UNAVAILABLE_REASON
    import chromadb as _chromadb
    try:
        _chromadb.PersistentClient(path=CHROMA_DIR)
        print(f"[RAG] Storage health OK — chroma path: {CHROMA_DIR}")
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        STORAGE_UNAVAILABLE = True
        STORAGE_UNAVAILABLE_REASON = reason
        print(f"[RAG] Storage UNAVAILABLE — path: {CHROMA_DIR} — reason: {reason}")


# Run the check immediately when the module is imported.
check_storage_health()

# Real semantic embedding model (384-dim). Used by both the vector store and
# RAGAS evaluation. Defining it here fixes a previously-undefined NameError in
# evaluate_rag().
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# Reranking model used as the LLM-as-judge for scoring chunk relevance.
RERANK_MODEL    = "openai/gpt-oss-20b"


# ── 0. Embeddings ─────────────────────────────────────────────────────────────
# LightweightEmbedding is the zero-dependency fallback (no torch / onnxruntime).
# It maps text to a 64-dim vector via hashed character-trigram counts. Not truly
# semantic, but keeps the app working on the 512MB Render free tier where the
# real model would OOM. Kept at module scope so it can be reused as a fallback.
class LightweightEmbedding(Embeddings):
    """Hash-based 64-dim embedding — the dependency-free fallback path."""
    def __call__(self, input):
        results = []
        for text in input:
            vec = [0.0] * 64
            text_lower = text.lower()
            for i in range(len(text_lower) - 2):
                ngram = text_lower[i:i+3]
                h = int(hashlib.md5(ngram.encode()).hexdigest(), 16)
                vec[h % 64] += 1.0
            norm = math.sqrt(sum(x*x for x in vec)) or 1.0
            vec = [x / norm for x in vec]
            results.append(vec)
        return results

    def embed_documents(self, texts):
        return self(texts)

    def embed_query(self, text):
        return self([text])[0]


# Cache so the (slow) model load happens once per process.
_embeddings_cache = {"real": None, "fallback": None}


def get_embeddings() -> tuple:
    """
    Return a ``(embedding_function, is_fallback: bool)`` tuple.

    ``is_fallback`` is ``True`` when ``LightweightEmbedding`` is active and
    ``False`` when the real ``all-MiniLM-L6-v2`` model is used.

    Resolution order:
      1. If USE_LOCAL_MODELS == "false" (env), go straight to the fallback.
         Useful to force the lightweight path on memory-constrained deploys.
      2. Try to lazily import sentence-transformers via langchain_huggingface.
         On success, return ``(HuggingFaceEmbeddings, False)`` (cached).
      3. On any ImportError / load failure, warn and fall back to
         ``(LightweightEmbedding, True)`` (cached). The app keeps working, just
         less semantically accurate — never a hard crash (Req 3.6).

    This mirrors the existing RAGAS pattern: real when available, graceful
    degradation otherwise — never a hard crash.
    """
    use_local = os.getenv("USE_LOCAL_MODELS", "true").lower() == "true"

    if not use_local:
        if _embeddings_cache["fallback"] is None:
            print("[RAG] USE_LOCAL_MODELS=false → using LightweightEmbedding")
            _embeddings_cache["fallback"] = LightweightEmbedding()
        return (_embeddings_cache["fallback"], True)

    if _embeddings_cache["real"] is not None:
        return (_embeddings_cache["real"], False)

    try:
        from langchain_huggingface import HuggingFaceEmbeddings
        print(f"[RAG] Loading real embeddings: {EMBEDDING_MODEL} ...")
        _embeddings_cache["real"] = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
        print("[RAG] Real embeddings ready (sentence-transformers)")
        return (_embeddings_cache["real"], False)
    except Exception as e:
        print(f"[RAG] Real embeddings unavailable ({type(e).__name__}: {e}). "
              f"Falling back to LightweightEmbedding.")
        if _embeddings_cache["fallback"] is None:
            _embeddings_cache["fallback"] = LightweightEmbedding()
        return (_embeddings_cache["fallback"], True)

GROQ_MODELS = {
    "GPT-OSS 20B (Fast)"          : "openai/gpt-oss-20b",
    "GPT-OSS 120B (Best Quality)" : "openai/gpt-oss-120b",
}


# ── Cross-Encoder Reranker ────────────────────────────────────────────────────
class CrossEncoderReranker:
    """
    Local neural reranker using cross-encoder/ms-marco-MiniLM-L-6-v2.

    Scores query–document pairs without any external API call.  On load
    failure the instance marks itself unavailable (`self._available = False`)
    and `score()` returns documents unchanged so the pipeline degrades
    gracefully (Req 4.5).
    """
    MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    def __init__(self):
        self._available = False
        self._model = None
        try:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.MODEL)
            self._available = True
            print(f"[RAG] CrossEncoderReranker loaded: {self.MODEL}")
        except Exception as exc:
            print(
                f"[RAG] WARNING: CrossEncoderReranker failed to load "
                f"({type(exc).__name__}: {exc}). "
                f"Will fall back to LLM reranker."
            )

    def score(self, query: str, docs: list) -> list:
        """
        Score query–chunk pairs and return docs sorted by descending score.

        Each returned document has ``metadata["rerank_score"]`` set to a
        float in the 0–10 range (min-max scaled across the batch).

        If the model is unavailable or *docs* is empty, docs are returned
        unchanged.
        """
        if not self._available or not docs:
            return docs

        pairs = [(query, doc.page_content) for doc in docs]
        raw_scores = self._model.predict(pairs)  # numpy array of raw logits

        # Min-max normalise to 0–10 across the batch.
        min_s = float(raw_scores.min())
        max_s = float(raw_scores.max())
        scores_0_10 = (raw_scores - min_s) / (max_s - min_s + 1e-8) * 10

        for i, doc in enumerate(docs):
            doc.metadata["rerank_score"] = float(scores_0_10[i])

        return sorted(docs, key=lambda d: d.metadata["rerank_score"], reverse=True)


# Module-level singleton — lazily initialised on first call to rerank_documents.
# Using a sentinel so we only attempt the (potentially slow) model load once.
_cross_encoder_reranker: "CrossEncoderReranker | None" = None
_cross_encoder_loaded: bool = False


def _get_cross_encoder() -> "CrossEncoderReranker | None":
    """
    Return the module-level CrossEncoderReranker, loading it on first call.

    Returns None if the model failed to load (so callers skip to the LLM path).
    """
    global _cross_encoder_reranker, _cross_encoder_loaded
    if not _cross_encoder_loaded:
        _cross_encoder_loaded = True
        try:
            _cross_encoder_reranker = CrossEncoderReranker()
        except Exception as exc:
            print(f"[RAG] CrossEncoder singleton init failed: {exc}")
            _cross_encoder_reranker = None
    return _cross_encoder_reranker


# ── 1. PDF Loading ─────────────────────────────────────────────────────────────
def load_and_split_multiple_pdfs(pdf_files, chunk_size=1000, chunk_overlap=200):
    """
    pdf_files: list of {"path": str, "name": str}
    Returns (chunks, total_pages)
    """
    all_chunks = []
    total_pages = 0
    for pdf in pdf_files:
        loader = PyPDFLoader(pdf["path"])
        pages  = loader.load()
        for page in pages:
            page.metadata["source_file"] = pdf["name"]
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", " ", ""],
        )
        chunks = splitter.split_documents(pages)
        all_chunks.extend(chunks)
        total_pages += len(pages)
        print(f"[RAG] '{pdf['name']}' -> {len(pages)} pages -> {len(chunks)} chunks")
    return all_chunks, total_pages


# ── 2. Vector Store ────────────────────────────────────────────────────────────
class ChromaEmbeddingAdapter:
    def __init__(self, embedding):
        self.embedding = embedding

    def __call__(self, input):
        if hasattr(self.embedding, "embed_documents"):
            return self.embedding.embed_documents(input)
        return self.embedding(input)

    def name(self):
        return "docmind_embedding"


class SimpleVectorStore:
    def __init__(self, collection):
        self.col = collection

    def similarity_search(self, query, k=6):
        count = self.col.count()
        if not count:
            return []
        results = self.col.query(query_texts=[query], n_results=min(k, count))
        return [
            Document(page_content=doc, metadata=meta or {})
            for doc, meta in zip(results["documents"][0], results["metadatas"][0])
        ]

    def get(self):
        return self.col.get(include=["documents", "metadatas"])


def chroma_client():
    import chromadb

    return chromadb.PersistentClient(path=CHROMA_DIR)


def delete_vectorstore(collection_name):
    client = chroma_client()
    if collection_name in {collection.name for collection in client.list_collections()}:
        client.delete_collection(name=collection_name)


def build_vectorstore(chunks, session_id="default", collection_name=None, model_name="openai/gpt-oss-20b"):
    embedding, is_fallback = get_embeddings()
    name = collection_name or f"pdf_{session_id}"
    collection = chroma_client().create_collection(
        name=name,
        embedding_function=ChromaEmbeddingAdapter(embedding),
        metadata={"hnsw:space": "cosine", "model_name": model_name},
    )
    for start in range(0, len(chunks), 100):
        batch = chunks[start:start + 100]
        collection.add(
            documents=[chunk.page_content for chunk in batch],
            metadatas=[chunk.metadata for chunk in batch],
            ids=[str(i) for i in range(start, start + len(batch))],
        )
    return {"store": SimpleVectorStore(collection), "is_fallback": is_fallback}


def reopen_vectorstore(collection_name, is_fallback):
    if is_fallback:
        embedding = LightweightEmbedding()
    else:
        embedding, fell_back = get_embeddings()
        if fell_back:
            raise RuntimeError("The original embedding model is unavailable.")
    collection = chroma_client().get_collection(
        name=collection_name, embedding_function=ChromaEmbeddingAdapter(embedding),
    )
    store = SimpleVectorStore(collection)
    data = store.get()
    chunks = [
        Document(page_content=doc, metadata=meta or {})
        for doc, meta in zip(data["documents"], data["metadatas"])
    ]
    model_name = (collection.metadata or {}).get("model_name", "openai/gpt-oss-20b")
    return store, chunks, model_name


# ── 3. Hybrid Retriever (BM25 + Vector + Reranker) ────────────────────────────
def build_hybrid_retriever(vectorstore, chunks, k=6):
    bm25_retriever = BM25Retriever.from_documents(chunks)
    bm25_retriever.k = k

    class VectorRetriever:
        def invoke(self, query):
            return vectorstore.similarity_search(query, k=k)

    class HybridRetriever:
        def __init__(self):
            self.vectorstore = vectorstore
        def invoke(self, query):
            bm25_docs   = bm25_retriever.invoke(query)
            vector_docs = vectorstore.similarity_search(query, k=k)
            # Merge and deduplicate
            seen = set()
            merged = []
            for doc in bm25_docs + vector_docs:
                key = doc.page_content[:80]
                if key not in seen:
                    seen.add(key)
                    merged.append(doc)
            return merged[:k*2]

    print("[RAG] Hybrid retriever ready")
    return HybridRetriever()


def rerank_documents(query, docs, top_k=4, llm=None):
    """
    Two-stage reranking pipeline:

    Stage 1 — CrossEncoder (local, no API cost):
        Scores all deduplicated candidates using the cross-encoder neural model.
        Produces a coarse ranking with rerank_score set on each doc.
        Skipped gracefully if the model isn't available.

    Stage 2 — LLM-as-judge (Groq, best quality):
        Re-scores the top candidates from Stage 1 using an LLM prompt.
        Only runs when `llm` is provided. Overwrites rerank_score with the
        LLM's judgement. Falls back to the Stage 1 order on any error.

    Graceful fallback: if both stages fail/are unavailable, returns
    deduplicated docs in original retrieval order — never crashes.
    """
    if not docs:
        return docs

    # ── 1. Deduplicate (always) ────────────────────────────────────────────────
    seen = set()
    unique = []
    for doc in docs:
        key = doc.page_content[:100]
        if key not in seen:
            seen.add(key)
            unique.append(doc)

    # ── Stage 1: CrossEncoder local reranking ──────────────────────────────────
    cross_encoder = _get_cross_encoder() if len(unique) > 1 else None
    if cross_encoder is not None and cross_encoder._available:
        try:
            unique = cross_encoder.score(query, unique)
            print(f"[RAG] CrossEncoder stage-1: {len(unique)} chunks scored")
        except Exception as exc:
            print(f"[RAG] CrossEncoder stage-1 failed ({type(exc).__name__}: {exc}); skipping")

    # ── Stage 2: LLM-as-judge reranking (best effort) ─────────────────────────
    if llm is not None and len(unique) > 1:
        try:
            scored = _llm_rerank_scores(query, unique, llm)
            top = scored[:top_k]
            print(f"[RAG] LLM stage-2 reranked {len(unique)} → {len(top)} chunks "
                  f"(scores: {[round(d.metadata.get('rerank_score', 0), 1) for d in top]})")
            return top
        except Exception as e:
            print(f"[RAG] LLM stage-2 rerank failed ({type(e).__name__}: {e}); using stage-1 order")

    print(f"[RAG] Deduped {len(docs)} → {len(unique[:top_k])} chunks")
    return unique[:top_k]


def _llm_rerank_scores(query, docs, llm):
    """
    Score each doc's relevance to the query (0–10) in a single LLM call.

    Returns the docs reordered by descending score, with
    metadata["rerank_score"] populated. Uses one batched prompt + a robust
    regex parse so a slightly-off model response still yields usable scores.
    """
    # Build a compact, numbered candidate list. Truncate each chunk hard so
    # even 20 candidates stay within the fast model's comfortable window.
    MAX_CHARS = 350
    candidates = []
    for i, doc in enumerate(docs):
        snippet = " ".join(doc.page_content[:MAX_CHARS].split())
        candidates.append(f"[{i}] {snippet}")

    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are a relevance judge for a document search system. "
         "For each numbered text passage, score how relevant it is to the user's "
         "QUESTION on a scale of 0 to 10 (10 = directly answers it, 0 = unrelated). "
         "Be strict and concise.\n\n"
         "Respond with ONLY a JSON object mapping the passage index (as a string) "
         "to its integer score. Example: {{\"0\": 9, \"1\": 2}}.\n\n"
         "QUESTION: {question}\n\n"
         "PASSAGES:\n{passages}"),
        ("human", "Score each passage."),
    ])

    chain = prompt | llm | StrOutputParser()
    raw = chain.invoke({
        "question": query,
        "passages": "\n\n".join(candidates),
    })

    # ── Parse scores defensively (model may add prose / fence) ─────────────────
    scores = _parse_score_map(raw, expected=len(docs))

    # Attach scores and sort. Default missing/invalid scores to 0.
    for i, doc in enumerate(docs):
        doc.metadata["rerank_score"] = scores.get(i, 0)

    return sorted(docs, key=lambda d: d.metadata["rerank_score"], reverse=True)


def _parse_score_map(raw, expected):
    """
    Best-effort extraction of an {index: int score} map from the model output.

    Tries strict JSON first, then a lenient scan for '<number>: <number>' /
    '[<number>] <number>' patterns. Always returns a dict keyed by int index.
    """
    # 1) Strict JSON (possibly wrapped in ```json ... ``` fences)
    cleaned = raw.strip()
    fence = cleaned.find("```")
    if fence != -1:
        inner = cleaned[fence+3:]
        # skip an optional "json" language tag
        if inner.lstrip().lower().startswith("json"):
            inner = inner.lstrip()[4:]
        end = inner.find("```")
        if end != -1:
            inner = inner[:end]
        cleaned = inner.strip()

    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return {int(k): int(round(float(v))) for k, v in obj.items()}
    except Exception:
        pass

    # 2) Lenient regex: "<idx>: <score>" or "[idx] score"
    scores = {}
    for m in re.finditer(r'[\[\{"\']?(\d+)[\]"\']?\s*[:=]\s*([0-9]{1,2})', raw):
        idx = int(m.group(1))
        val = int(m.group(2))
        if 0 <= idx < expected and 0 <= val <= 10:
            scores[idx] = val
    return scores


# ── 4. QA Chain ───────────────────────────────────────────────────────────────
def build_qa_chain(vectorstore, chunks, groq_api_key, model_name="openai/gpt-oss-20b"):
    if model_name not in GROQ_MODELS.values():
        model_name = "openai/gpt-oss-20b"

    # Model order if client initialization fails
    fallback_models = [
        model_name,
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
    ]
    # Remove duplicates while preserving order
    seen = set()
    fallback_models = [m for m in fallback_models if not (m in seen or seen.add(m))]

    llm = None
    for model in fallback_models:
        try:
            test_llm = ChatGroq(model_name=model, temperature=0, groq_api_key=groq_api_key)
            llm = test_llm
            print(f"[RAG] Using model: {model}")
            break
        except Exception:
            continue

    if llm is None:
        raise ValueError("All models failed. Check your Groq API key.")

    # Dedicated lightweight model for reranking. Reranking is latency-sensitive
    # and called on every turn, so it always uses the fast 8B model regardless
    # of the answer-generation model the user picked. Falls back to the main
    # llm on any init error.
    try:
        rerank_llm = ChatGroq(
            model_name=RERANK_MODEL, temperature=0, groq_api_key=groq_api_key
        )
    except Exception:
        rerank_llm = llm

    hybrid_retriever = build_hybrid_retriever(vectorstore, chunks)

    qa_prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are a helpful assistant answering questions about a PDF document. "
         "Use ONLY the context below to answer accurately and in detail. "
         "If the answer is not in the context, say 'I could not find that in the document.'\n\n"
         "Context:\n{context}"),
        MessagesPlaceholder(variable_name="chat_history"),
        ("human", "{question}"),
    ])

    def retrieve_context(question):
        docs = hybrid_retriever.invoke(question)
        return rerank_documents(question, docs, top_k=4, llm=rerank_llm)

    answer_from_context = qa_prompt | llm | StrOutputParser()
    chain = (
        RunnablePassthrough.assign(
            context=RunnableLambda(lambda request: "\n\n".join(
                doc.page_content for doc in retrieve_context(request["question"])
            ))
        )
        | answer_from_context
    )

    print(f"[RAG] QA chain ready — model: {model_name} | Hybrid + LLM Reranking ON")
    return {
        "chain"           : chain,
        "retrieve_context": retrieve_context,
        "answer_from_context": answer_from_context,
        "retriever"       : hybrid_retriever,
        "vectorstore"     : vectorstore,
        "llm"             : llm,
        "rerank_llm"      : rerank_llm,
        "chunks"          : chunks,
    }


def _confidence_score(docs):
    """
    Map the top chunk's LLM-judge rerank score (0–10) to a 1–5 star rating.

    Falls back to the old chunk-count heuristic only when no rerank scores are
    present (e.g. the lightweight path with no LLM reranking), so confidence is
    always meaningful, never fabricated.
    """
    if docs:
        top = docs[0].metadata.get("rerank_score")
        if top is not None:
            if top >= 8: return 5
            if top >= 6: return 4
            if top >= 4: return 3
            if top >= 2: return 2
    # Fallback: chunk-count heuristic from the original implementation.
    n = len(docs)
    if n >= 4: return 5
    if n == 3: return 4
    if n == 2: return 3
    if n == 1: return 2
    return 1

# ── 5. Ask ────────────────────────────────────────────────────────────────────
def ask(chain_dict, question, chat_history):
    import time
    chain      = chain_dict["chain"]
    retriever  = chain_dict["retriever"]
    rerank_llm = chain_dict.get("rerank_llm")

    messages = []
    for msg in chat_history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "bot":
            messages.append(AIMessage(content=msg["content"]))

    # Retry once on rate limit with a short wait
    for attempt in range(2):
        try:
            answer = chain.invoke({"question": question, "chat_history": messages})
            break
        except Exception as e:
            if "429" in str(e) and attempt == 0:
                print("[RAG] Rate limit hit, waiting 10s...")
                time.sleep(10)
            else:
                raise e

    # Get sources with reranking (LLM-as-judge when available)
    raw_docs  = retriever.invoke(question)
    top_docs  = rerank_documents(question, raw_docs, top_k=4, llm=rerank_llm)
    sources   = []
    for doc in top_docs:
        sources.append({
            "page"       : doc.metadata.get("page", 0) + 1,
            "snippet"    : doc.page_content[:300].strip(),
            "source_file": doc.metadata.get("source_file", ""),
            "score"      : doc.metadata.get("rerank_score"),
        })

    return {"answer": answer, "sources": sources, "confidence": _confidence_score(top_docs)}


# ── 6. Map-Reduce Summarization ───────────────────────────────────────────────
def summarize_pdf(chain_dict, num_pages):
    """
    Summarization strategy for free Groq tier:
    - Groups chunks into large batches (fewer API calls)
    - Summarizes each batch in one call
    - Combines batch summaries into final structured summary
    """
    import time
    llm         = chain_dict["llm"]
    vectorstore = chain_dict["vectorstore"]

    all_docs  = vectorstore.get()
    all_texts = all_docs.get("documents", [])

    if not all_texts:
        return "Could not retrieve document content."

    print(f"[RAG] Summarizing {len(all_texts)} chunks across {num_pages} pages...")

    # ── Batch chunks to minimize API calls ───────────────────────────────────
    # Join every 8 chunks into one batch, cap each batch at 2500 chars
    BATCH_SIZE  = 8
    CHARS_LIMIT = 2500

    batches = []
    for i in range(0, len(all_texts), BATCH_SIZE):
        group = all_texts[i:i + BATCH_SIZE]
        combined = " ".join(t.strip() for t in group)
        batches.append(combined[:CHARS_LIMIT])

    print(f"[RAG] {len(all_texts)} chunks → {len(batches)} batches")

    batch_prompt = ChatPromptTemplate.from_messages([
        ("system",
         "Summarize the following text in 3-5 sentences. "
         "Focus on key facts, concepts, and important details.\n\nText:\n{text}"),
        ("human", "Summarize."),
    ])
    batch_chain = batch_prompt | llm | StrOutputParser()

    batch_summaries = []
    for idx, batch in enumerate(batches):
        try:
            s = batch_chain.invoke({"text": batch})
            batch_summaries.append(s)
            print(f"[RAG] Batch {idx+1}/{len(batches)} done")
            time.sleep(1.5)   # stay well under TPM limit
        except Exception as e:
            err = str(e)
            if "413" in err or "429" in err:
                print(f"[RAG] Rate limit on batch {idx+1}, waiting 20s...")
                time.sleep(20)
                try:
                    s = batch_chain.invoke({"text": batch[:1500]})
                    batch_summaries.append(s)
                except Exception as e2:
                    print(f"[RAG] Skipping batch {idx+1}: {e2}")
            else:
                print(f"[RAG] Batch error: {e}")

    if not batch_summaries:
        return "Could not generate summary — all batches failed."

    print(f"[RAG] {len(batch_summaries)} batch summaries → generating final summary...")

    # ── Final reduce: combine batch summaries ─────────────────────────────────
    combined = "\n\n".join(f"- {s}" for s in batch_summaries)
    # Cap to ~3000 chars for the reduce call
    if len(combined) > 3000:
        step     = max(1, len(batch_summaries) // 20)
        selected = batch_summaries[::step][:20]
        combined = "\n\n".join(f"- {s}" for s in selected)

    reduce_prompt = ChatPromptTemplate.from_messages([
        ("system",
         f"You are summarizing a {num_pages}-page document. "
         f"Below are summaries of sections. Write a comprehensive structured summary.\n\n"
         f"Format:\n"
         f"## Overview\n(2-3 sentences)\n\n"
         f"## Main Topics\n(bullet points)\n\n"
         f"## Key Points\n(detailed bullets)\n\n"
         f"## Conclusion\n(1-2 sentences)\n\n"
         f"Section summaries:\n{{combined_summaries}}"),
        ("human", "Write the final summary."),
    ])
    reduce_chain = reduce_prompt | llm | StrOutputParser()

    try:
        final_summary = reduce_chain.invoke({"combined_summaries": combined})
    except Exception as e:
        if "413" in str(e) or "429" in str(e):
            time.sleep(20)
            final_summary = reduce_chain.invoke({"combined_summaries": combined[:2000]})
        else:
            raise e

    print("[RAG] Summary done")
    return final_summary


# ── 7. Study Notes ────────────────────────────────────────────────────────────
def generate_study_notes(chain_dict, num_pages):
    import time
    llm         = chain_dict["llm"]
    vectorstore = chain_dict["vectorstore"]

    all_docs  = vectorstore.get()
    all_texts = all_docs.get("documents", [])

    if not all_texts:
        return "Could not retrieve document content."

    print(f"[RAG] Generating study notes from {len(all_texts)} chunks...")

    # Batch chunks — 8 per batch, 2500 chars max
    BATCH_SIZE  = 8
    CHARS_LIMIT = 2500
    batches = []
    for i in range(0, len(all_texts), BATCH_SIZE):
        group    = all_texts[i:i + BATCH_SIZE]
        combined = " ".join(t.strip() for t in group)
        batches.append(combined[:CHARS_LIMIT])

    print(f"[RAG] {len(all_texts)} chunks → {len(batches)} batches")

    map_prompt = ChatPromptTemplate.from_messages([
        ("system",
         "Extract key concepts, definitions, and examples from this text. "
         "Be concise.\n\nText:\n{text}"),
        ("human", "Extract."),
    ])
    map_chain   = map_prompt | llm | StrOutputParser()
    batch_notes = []

    for idx, batch in enumerate(batches):
        try:
            note = map_chain.invoke({"text": batch})
            batch_notes.append(note)
            print(f"[RAG] Notes batch {idx+1}/{len(batches)} done")
            time.sleep(1.5)
        except Exception as e:
            err = str(e)
            if "413" in err or "429" in err:
                print(f"[RAG] Rate limit, waiting 20s...")
                time.sleep(20)
                try:
                    note = map_chain.invoke({"text": batch[:1500]})
                    batch_notes.append(note)
                except Exception as e2:
                    print(f"[RAG] Skipping batch {idx+1}: {e2}")
            else:
                print(f"[RAG] Batch error: {e}")

    if not batch_notes:
        return "Could not generate study notes — all batches failed."

    combined = "\n\n".join(batch_notes)
    if len(combined) > 3000:
        step     = max(1, len(batch_notes) // 20)
        selected = batch_notes[::step][:20]
        combined = "\n\n".join(selected)

    notes_prompt = ChatPromptTemplate.from_messages([
        ("system",
         f"Create student-friendly study notes from a {num_pages}-page document.\n\n"
         f"FORMAT EXACTLY:\n\n"
         f"# 📚 Study Notes: [Document Title]\n\n"
         f"## 🎯 What This Document Is About\n(2-3 sentences)\n\n"
         f"## 📖 Section 1: [Topic]\n"
         f"### What is it?\n(3-5 sentence explanation)\n"
         f"### Key Points\n- point\n"
         f"### 💡 Example\n(concrete example)\n\n"
         f"(repeat for each major topic)\n\n"
         f"## 🔑 Key Terms\n| Term | Definition |\n|------|------------|\n\n"
         f"## ⚡ Must Remember\n(5-8 complete sentences)\n\n"
         f"## 🗺️ Visual Overview\n(ASCII diagram with boxes and arrows)\n\n"
         f"## 📝 Practice Questions\n1.?\n2.?\n3.?\n4.?\n5.?\n\n"
         f"Concepts:\n{{combined_notes}}"),
        ("human", "Generate the study notes."),
    ])
    notes_chain = notes_prompt | llm | StrOutputParser()

    try:
        study_notes = notes_chain.invoke({"combined_notes": combined})
    except Exception as e:
        if "413" in str(e) or "429" in str(e):
            time.sleep(20)
            study_notes = notes_chain.invoke({"combined_notes": combined[:2000]})
        else:
            raise e

    print("[RAG] Study notes done")
    return study_notes


# ── 8. Suggested Questions ────────────────────────────────────────────────────
def generate_suggested_questions(chain_dict):
    llm      = chain_dict["llm"]
    retriever= chain_dict["retriever"]

    docs    = retriever.invoke("main topics key concepts important information")
    context = "\n\n".join(doc.page_content for doc in docs)

    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "Generate exactly 5 specific questions a student might ask about this document. "
         "Return ONLY a numbered list (1. 2. 3. 4. 5.), nothing else.\n\nContext:\n{context}"),
        ("human", "Generate 5 questions."),
    ])
    chain  = prompt | llm | StrOutputParser()
    result = chain.invoke({"context": context})

    questions = []
    for line in result.strip().split("\n"):
        line = line.strip()
        if line and line[0].isdigit():
            q = line.split(". ", 1)[-1].strip()
            if q:
                questions.append(q)
    return questions[:5]


# ── 9. RAGAS Evaluation ───────────────────────────────────────────────────────
def evaluate_rag(chain_dict, test_questions: list) -> dict:
    from ragas import EvaluationDataset, SingleTurnSample, evaluate
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness, LLMContextPrecisionWithoutReference, ResponseRelevancy
    from ragas.run_config import RunConfig

    samples = []
    for question in test_questions:
        contexts = [doc.page_content for doc in chain_dict["retrieve_context"](question)]
        if not contexts:
            continue
        answer = chain_dict["answer_from_context"].invoke({
            "question": question,
            "chat_history": [],
            "context": "\n\n".join(contexts),
        })
        samples.append(SingleTurnSample(
            user_input=question, response=answer, retrieved_contexts=contexts,
        ))

    if not samples:
        return {"error": "No document passages were available for these questions."}

    metrics = {
        "faithfulness": Faithfulness(),
        # Groq usage metadata can differ between completions in a batch.
        "answer_relevancy": ResponseRelevancy(strictness=1),
        "context_precision": LLMContextPrecisionWithoutReference(),
    }
    result = evaluate(
        EvaluationDataset(samples=samples),
        metrics=list(metrics.values()),
        llm=LangchainLLMWrapper(chain_dict["llm"], bypass_n=True, bypass_temperature=True),
        embeddings=LangchainEmbeddingsWrapper(get_embeddings()[0]),
        run_config=RunConfig(max_workers=1, max_retries=2, timeout=45),
        show_progress=False,
    )

    rows = []
    for sample, scores in zip(samples, result.scores, strict=True):
        row = {"user_input": sample.user_input, "response": sample.response}
        for name, metric in metrics.items():
            score = scores.get(metric.name)
            row[name] = round(float(score), 3) if score is not None and math.isfinite(score) else None
        rows.append(row)

    summary = {}
    for name in metrics:
        values = [row[name] for row in rows if row[name] is not None]
        summary[name] = round(sum(values) / len(values), 3) if values else None
    if all(score is None for score in summary.values()):
        return {"error": "RAGAS did not return scores. Check the model connection and try again."}
    return {**summary, "per_question": rows}
