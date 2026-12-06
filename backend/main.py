import os
import uuid
import tempfile
import logging
from datetime import datetime, timedelta, timezone
from threading import RLock
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Depends, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel
from typing import List
from apscheduler.schedulers.background import BackgroundScheduler
from auth import OwnedSession, require_admin
from rag_core import (
    load_and_split_multiple_pdfs, build_vectorstore, build_qa_chain,
    ask, summarize_pdf, generate_suggested_questions,
    generate_study_notes, evaluate_rag, GROQ_MODELS,
    chroma_client, delete_vectorstore, reopen_vectorstore,
)
from session_store import SessionStore, StorageUnavailableError
from rate_limiter import RateLimitMiddleware
from query_logger import query_logger

logger = logging.getLogger(__name__)
session_store = SessionStore()
_session_lock = RLock()
_qa_chains = {}
_pending_collections = {}
MAX_FILE_SIZE_MB = 15
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
MAX_FILES = 10


def remove_session(session_id, record):
    if record and record["collection_name"]:
        delete_vectorstore(record["collection_name"])
    _qa_chains.pop(session_id, None)
    session_store.delete(session_id)


def purge_expired_sessions():
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
    with _session_lock:
        deleted = 0
        for record in session_store.load_all():
            if record["updated_at"] < cutoff:
                remove_session(record["session_id"], record)
                deleted += 1
        referenced = {
            record["collection_name"] for record in session_store.load_all()
        } | _pending_collections.keys()
        # Only collect orphans created by the current upload implementation.
        for collection in chroma_client().list_collections():
            if collection.name.startswith("docmind_upload_") and collection.name not in referenced:
                delete_vectorstore(collection.name)
        return deleted


@asynccontextmanager
async def lifespan(app):
    scheduler = BackgroundScheduler()
    scheduler.add_job(purge_expired_sessions, trigger="cron", hour=0, minute=0)
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(title="DocMind API", version="2.0.0", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv("CLERK_AUTHORIZED_PARTIES", "").split(",")
        if origin.strip()
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StorageUnavailableError)
async def storage_unavailable_handler(request: Request, exc: StorageUnavailableError):
    logger.error("Session storage operation failed")
    return JSONResponse(status_code=503, content={"error": "Storage unavailable"})


def load_chain(session_id):
    with _session_lock:
        record = session_store.load(session_id)
        if record is None:
            raise HTTPException(400, "No document loaded. Upload a PDF first.")
        chain = _qa_chains.get(session_id)
        if chain is None:
            try:
                key = os.environ["GROQ_API_KEY"]
                store, chunks, model = reopen_vectorstore(record["collection_name"], record["is_fallback"])
                chain = build_qa_chain(store, chunks, key, model)
            except Exception as exc:
                logger.exception("Failed to restore QA chain")
                raise HTTPException(503, "Document processing is temporarily unavailable.") from exc
            _qa_chains[session_id] = chain
        return record, chain


# ── Request models ────────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    question    : str
    chat_history: List[dict] = []

class EvalRequest(BaseModel):
    questions : List[str]

# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/")
def root():
    return {"status": "DocMind API running", "version": "2.0.0"}

@app.get("/ping")
def ping():
    """Lightweight endpoint to wake up the server and check if it's alive."""
    return {"alive": True}


@app.get("/ready")
def ready():
    if not all(os.getenv(name) for name in ("CLERK_ISSUER", "CLERK_AUTHORIZED_PARTIES", "GROQ_API_KEY", "ADMIN_API_KEY")):
        raise HTTPException(503, "Required application configuration is missing.")
    try:
        chroma_client().heartbeat()
        session_store.check_connection()
    except Exception as exc:
        raise HTTPException(503, "Storage unavailable.") from exc
    return {"ready": True}

@app.get("/models")
def get_models():
    return {"models": list(GROQ_MODELS.keys())}

@app.post("/upload")
def upload_pdfs(
    session_id: OwnedSession,
    files        : List[UploadFile] = File(...),
    model_label  : str = Form("GPT-OSS 20B (Fast)"),
    chunk_size   : int = Form(800),
    chunk_overlap: int = Form(100),
):
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, f"Upload between 1 and {MAX_FILES} PDFs.")
    if not 0 <= chunk_overlap < chunk_size <= 10000:
        raise HTTPException(400, "Invalid chunk size or overlap.")

    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise HTTPException(503, "Document processing is temporarily unavailable.")

    model_name = GROQ_MODELS.get(model_label, "openai/gpt-oss-20b")
    tmp_files = []
    collection_name = f"docmind_upload_{session_id[:24]}_{uuid.uuid4().hex[:20]}"
    committed = False
    with _session_lock:
        _pending_collections[collection_name] = True

    try:
        for f in files:
            # ── File size check ───────────────────────────────────────────
            content = f.file.read(MAX_FILE_SIZE_BYTES + 1)
            if len(content) > MAX_FILE_SIZE_BYTES:
                raise HTTPException(
                    413,
                    f"'{f.filename}' is too large ({len(content)//1024//1024}MB). "
                    f"Maximum allowed size is {MAX_FILE_SIZE_MB}MB."
                )

            # ── File type check ───────────────────────────────────────────
            if not f.filename or not f.filename.lower().endswith(".pdf"):
                raise HTTPException(400, f"'{f.filename}' is not a PDF file.")

            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                tmp_files.append({"path": tmp.name, "name": f.filename})
                tmp.write(content)

        chunks, total_pages = load_and_split_multiple_pdfs(
            tmp_files, chunk_size, chunk_overlap)

        if not chunks:
            raise HTTPException(400, "Could not extract text from the PDF. Make sure it's not a scanned image-only PDF.")

        result = build_vectorstore(chunks, collection_name=collection_name, model_name=model_name)
        is_fallback = result["is_fallback"]
        qa_chain = build_qa_chain(result["store"], chunks, key, model_name)
        with _session_lock:
            if not _pending_collections[collection_name]:
                raise HTTPException(409, "The session was cleared while the PDF was being indexed.")
            previous = session_store.load(session_id)
            session_store.save(session_id, {
                "pdf_names": [f["name"] for f in tmp_files],
                "num_pages": total_pages,
                "num_chunks": len(chunks),
                "chat_history": [],
                "collection_name": collection_name,
                "is_fallback": is_fallback,
            })
            committed = True
            _qa_chains[session_id] = qa_chain
            if previous and previous["collection_name"]:
                try:
                    delete_vectorstore(previous["collection_name"])
                except Exception:
                    logger.exception("Failed to remove the previous document index")

        return {
            "success"           : True,
            "pdf_names"         : [f["name"] for f in tmp_files],
            "num_pages"         : total_pages,
            "num_chunks"        : len(chunks),
            "fallback_embedding": is_fallback,
            "message"           : f"{len(files)} document(s) indexed successfully",
        }
    except (HTTPException, StorageUnavailableError):
        raise
    except Exception as exc:
        logger.exception("PDF indexing failed")
        raise HTTPException(500, "Could not index the uploaded documents.") from exc
    finally:
        with _session_lock:
            _pending_collections.pop(collection_name, None)
            if not committed:
                try:
                    delete_vectorstore(collection_name)
                except Exception:
                    logger.exception("Failed to clean up incomplete upload")
        for file in tmp_files:
            try:
                os.unlink(file["path"])
            except OSError:
                logger.warning("Failed to clean up temporary PDF")


@app.post("/chat")
def chat(req: ChatRequest, session_id: OwnedSession):
    _, qa_chain = load_chain(session_id)
    return ask(qa_chain, req.question, req.chat_history)


@app.post("/chat/stream")
def chat_stream(req: ChatRequest, session_id: OwnedSession):
    record, qa_chain = load_chain(session_id)

    import json
    from langchain_core.messages import HumanMessage, AIMessage

    chain_dict = qa_chain
    chain      = chain_dict["chain"]
    retriever  = chain_dict["retriever"]
    rerank_llm = chain_dict.get("rerank_llm")

    messages = []
    for msg in req.chat_history:
        if msg.get("role") == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg.get("role") == "bot":
            messages.append(AIMessage(content=msg["content"]))

    # Get sources first (LLM-judge reranked), with a real confidence score.
    from rag_core import rerank_documents, _confidence_score
    raw_docs   = retriever.invoke(req.question)
    top_docs   = rerank_documents(req.question, raw_docs, top_k=4, llm=rerank_llm)
    confidence = _confidence_score(top_docs)
    is_fallback = record.get("is_fallback", False)
    sources    = [
        {
            "page"       : d.metadata.get("page", 0) + 1,
            "snippet"    : d.page_content[:300],
            "source_file": d.metadata.get("source_file", ""),
            "score"      : d.metadata.get("rerank_score"),
        }
        for d in top_docs
    ]

    async def generate():
        try:
            # Send sources (with scores) + confidence first
            yield f"data: {json.dumps({'type': 'sources', 'sources': sources, 'confidence': confidence, 'fallback_embedding': is_fallback})}\n\n"
            # Stream the answer
            async for chunk in chain.astream({"question": req.question, "chat_history": messages}):
                if chunk:
                    yield f"data: {json.dumps({'type': 'token', 'token': chunk})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception:
            logger.exception("Chat streaming failed")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Chat failed. Please try again.'})}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@app.post("/summarize")
def summarize(session_id: OwnedSession):
    record, chain = load_chain(session_id)
    return {"summary": summarize_pdf(chain, record["num_pages"])}


@app.post("/study-notes")
def study_notes(session_id: OwnedSession):
    record, chain = load_chain(session_id)
    return {"notes": generate_study_notes(chain, record["num_pages"])}


@app.post("/suggest-questions")
def suggest_questions(session_id: OwnedSession):
    _, chain = load_chain(session_id)
    return {"questions": generate_suggested_questions(chain)}


@app.post("/evaluate")
def evaluate(req: EvalRequest, session_id: OwnedSession):
    questions = [question.strip() for question in req.questions if question.strip()]
    if not 1 <= len(questions) <= 8:
        raise HTTPException(400, "Enter between 1 and 8 evaluation questions.")
    _, chain = load_chain(session_id)
    try:
        return evaluate_rag(chain, questions)
    except ImportError as exc:
        logger.exception("RAGAS dependencies unavailable")
        raise HTTPException(503, "Evaluation is unavailable on this server.") from exc
    except Exception as exc:
        logger.exception("RAGAS evaluation failed")
        raise HTTPException(502, "Evaluation failed. Check the model connection and try again.") from exc


@app.get("/session")
def get_session_info(session_id: OwnedSession):
    record = session_store.load(session_id)
    if record is None:
        return {"loaded": False, "pdf_names": [], "num_pages": 0, "num_chunks": 0}
    return {
        "loaded": bool(record["collection_name"]),
        "pdf_names": record["pdf_names"],
        "num_pages": record["num_pages"],
        "num_chunks": record["num_chunks"],
    }


@app.delete("/session")
def clear_session(session_id: OwnedSession):
    with _session_lock:
        prefix = f"docmind_upload_{session_id[:24]}_"
        for name in _pending_collections:
            if name.startswith(prefix):
                _pending_collections[name] = False
        record = session_store.load(session_id)
        for collection in chroma_client().list_collections():
            if collection.name.startswith(prefix) and collection.name not in _pending_collections:
                delete_vectorstore(collection.name)
        remove_session(session_id, record)
    return {"success": True}


@app.delete("/admin/sessions/purge", dependencies=[Depends(require_admin)])
def purge_old_sessions():
    return {"deleted": purge_expired_sessions()}


@app.get("/admin/query-logs", dependencies=[Depends(require_admin)])
def get_query_logs(n: int = Query(default=50, ge=1, le=500)):
    records = query_logger.tail(n)
    return {"count": len(records), "records": records}
