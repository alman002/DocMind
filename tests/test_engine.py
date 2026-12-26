from unittest.mock import Mock

from app.engine import Query, answer


def test_decoder_cannot_supply_prose(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test")
    response = Mock()
    response.json.return_value = {"response": '{"ids":["fabrication",99,-1,true,0,0]}'}
    monkeypatch.setattr("app.engine.httpx.post", Mock(return_value=response))
    row = {"body": "The pass expires in April."}
    assert answer([row], Query(question="pass")) == {
        "answer": "- The pass expires in April. [1]",
        "sources": [row],
    }
