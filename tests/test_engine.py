from unittest.mock import Mock

from app.engine import Query, answer


def test_decoder_cannot_supply_prose(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test")
    response = Mock()
    response.json.return_value = {"response": '{"ids":["fabrication",99,-1,true,0,0]}'}
    monkeypatch.setattr("app.engine.httpx.post", Mock(return_value=response))
    row = {"body": "The pass expires in April."}
    assert answer([row], Query(question="pass", strategy="bm25")) == {
        "answer": "- The pass expires in April. [1]",
        "sources": [row],
    }


def test_semantic_answer_ranks_individual_sentences(monkeypatch):
    class Vectors:
        def __getitem__(self, key):
            return self

        def __matmul__(self, other):
            return [0.1, 0.8]

    encoder = Mock()
    encoder.encode.return_value = Vectors()
    monkeypatch.setattr("app.engine.encoder", lambda: encoder)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    row = {"body": "The sky is blue. The car is red."}
    query = Query(question="Vehicle color?", strategy="semantic")
    assert answer([row], query)["answer"] == "- The car is red. [1]"
    assert not answer([row], query.model_copy(update={"threshold": 0.9}))["sources"]
