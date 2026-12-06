import json
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda

import auth


def test_uploaded_document_restores_and_clears(tmp_path, sample_pdf_path, monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("QUERY_LOG_PATH", str(tmp_path / "queries.jsonl"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'sessions.db'}")
    monkeypatch.setenv("USE_LOCAL_MODELS", "false")
    monkeypatch.setenv("GROQ_API_KEY", "local-test-only")

    import main

    retrievals = []

    def build_chain(store, chunks, key, model):
        def retrieve_context(question):
            retrievals.append(question)
            return store.similarity_search(question)

        return {
            "store": store,
            "chunks": chunks,
            "model": model,
            "retrieve_context": retrieve_context,
            "answer_from_context": RunnableLambda(lambda request: request["context"]),
        }

    def ask_local(chain, question, history):
        hits = chain["store"].similarity_search(question)
        return {"text": hits[0].page_content, "model": chain["model"]}

    monkeypatch.setattr(main, "build_qa_chain", build_chain)
    monkeypatch.setattr(main, "ask", ask_local)
    monkeypatch.setitem(main.app.dependency_overrides, auth.session_owner, lambda: "a" * 64)

    with TestClient(main.app) as client:
        pdf = Path(sample_pdf_path).read_bytes()
        upload = client.post(
            "/upload", files={"files": ("sample.pdf", pdf, "application/pdf")},
            data={"model_label": "GPT-OSS 120B (Best Quality)"},
        )
        assert upload.status_code == 200, upload.text
        assert len(main.chroma_client().list_collections()) == 1

        # Lose the process-local state while retaining the persisted SQLite and Chroma data.
        main._qa_chains.clear()
        assert client.get("/session").json()["loaded"] is True
        reply = client.post("/chat", json={"question": "Sample RAG pipeline"})
        assert reply.status_code == 200, reply.text
        assert "Sample PDF" in reply.json()["text"]
        assert reply.json()["model"] == "openai/gpt-oss-120b"

        stream = client.post("/chat/stream", json={"question": "Sample RAG pipeline"})
        assert stream.status_code == 200, stream.text
        events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
        assert retrievals == ["Sample RAG pipeline"]
        assert events[0]["sources"][0]["snippet"] == events[1]["token"].strip()
        assert events[-1] == {"type": "done"}

        monkeypatch.setitem(main.app.dependency_overrides, auth.session_owner, lambda: "b" * 64)
        assert client.get("/session").json()["loaded"] is False
        assert client.post("/chat", json={"question": "Sample RAG pipeline", "session_id": "a" * 64}).status_code == 400

        monkeypatch.setitem(main.app.dependency_overrides, auth.session_owner, lambda: "a" * 64)
        assert client.delete("/session").json() == {"success": True}
        assert client.get("/session").json()["loaded"] is False
        assert main.chroma_client().list_collections() == []
