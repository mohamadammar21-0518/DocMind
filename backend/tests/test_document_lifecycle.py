from pathlib import Path

from fastapi.testclient import TestClient

import auth


def test_uploaded_document_restores_and_clears(tmp_path, sample_pdf_path, monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("QUERY_LOG_PATH", str(tmp_path / "queries.jsonl"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'sessions.db'}")
    monkeypatch.setenv("USE_LOCAL_MODELS", "false")
    monkeypatch.setenv("GROQ_API_KEY", "local-test-only")

    import main

    def build_chain(store, chunks, key, model):
        return {"store": store, "chunks": chunks, "model": model}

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

        monkeypatch.setitem(main.app.dependency_overrides, auth.session_owner, lambda: "b" * 64)
        assert client.get("/session").json()["loaded"] is False
        assert client.post("/chat", json={"question": "Sample RAG pipeline", "session_id": "a" * 64}).status_code == 400

        monkeypatch.setitem(main.app.dependency_overrides, auth.session_owner, lambda: "a" * 64)
        assert client.delete("/session").json() == {"success": True}
        assert client.get("/session").json()["loaded"] is False
        assert main.chroma_client().list_collections() == []
