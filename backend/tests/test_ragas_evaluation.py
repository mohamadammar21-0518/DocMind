import json

import pytest
from langchain_core.documents import Document
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda


class OfflineJudge(BaseChatModel):
    @property
    def _llm_type(self):
        return "offline-ragas-test"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        prompt = messages[-1].content
        if "complexity of each sentence" in prompt:
            result = {"statements": ["The project uses SQLite."]}
        elif "faithfulness of a series" in prompt:
            result = {"statements": [{
                "statement": "The project uses SQLite.",
                "reason": "The passage specifies SQLite.",
                "verdict": 1,
            }]}
        elif "noncommittal" in prompt:
            result = {"question": "Which database does the project use?", "noncommittal": 0}
        elif "useful in arriving" in prompt:
            result = {"reason": "The passage mentions SQLite.", "verdict": 1}
        else:
            raise AssertionError("Unexpected evaluator prompt")
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=json.dumps(result)))])


def test_ragas_scores_the_passages_used_in_the_answer(monkeypatch, tmp_path):
    monkeypatch.setenv("RAGAS_DO_NOT_TRACK", "true")
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    import rag_core

    fallback = rag_core.LightweightEmbedding()
    monkeypatch.setattr(rag_core, "get_embeddings", lambda: (fallback, True))
    question = "Which database does the project use?"
    passage = "The project uses SQLite."

    def answer(request):
        assert request == {"question": question, "chat_history": [], "context": passage}
        return passage

    result = rag_core.evaluate_rag({
        "llm": OfflineJudge(),
        "retrieve_context": lambda _: [Document(page_content=passage)],
        "answer_from_context": RunnableLambda(answer),
    }, [question])

    assert result["faithfulness"] == pytest.approx(1.0)
    assert result["answer_relevancy"] == pytest.approx(1.0)
    assert result["context_precision"] == pytest.approx(1.0)
    assert result["per_question"] == [{
        "user_input": question,
        "response": passage,
        "faithfulness": 1.0,
        "answer_relevancy": 1.0,
        "context_precision": 1.0,
    }]
