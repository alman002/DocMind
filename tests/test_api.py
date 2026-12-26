import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.parse import LIMIT


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCMIND_DATA", str(tmp_path))
    monkeypatch.setenv("EMBEDDINGS", "off")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    return TestClient(app)


def add(api, name="trip.txt", raw=b"Intro\fThe survey leaves in June."):
    res = api.post("/api/documents", files={"file": (name, raw)})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_flow(api):
    key = add(api)
    other = add(api, "coast.md", b"The survey leaves in July.")
    q = {"strategy": "bm25", "question": "When does the survey leave?"}
    assert len(api.post("/api/search", json=q).json()) == 2
    q["ids"] = [key]
    data = api.post("/api/chat", json=q).json()
    assert data["sources"][0]["page"] == 2 and "June. [1]" in data["answer"]
    events = [
        json.loads(x) for x in api.post("/api/chat?stream=true", json=q).iter_lines()
    ]
    assert "".join(x["delta"] for x in events[1:]) == data["answer"]
    assert api.delete("/api/documents/" + key).status_code == 204
    assert not api.post("/api/search", json=q).json()
    assert api.get("/api/documents").json()["documents"][0]["id"] == other


def test_docx(api):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "word/document.xml",
            '<p xmlns="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><t>Alpha</t></p>',
        )
    key = add(api, "a.docx", buf.getvalue())
    assert "Alpha" in api.post(f"/api/documents/{key}/summary").json()["answer"]


def test_pdf(api):
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        doc.new_page()
        doc.new_page().insert_text((70, 70), "The survey leaves in June.")
        key = add(api, "trip.pdf", doc.tobytes())
    assert api.get(f"/api/documents/{key}/pages/2").content.startswith(b"\x89PNG")
    assert (
        api.post(
            "/api/search", json={"question": "survey", "strategy": "tfidf"}
        ).json()[0]["page"]
        == 2
    )


def test_abstains(api):
    add(api)
    assert not api.post(
        "/api/chat",
        json={"strategy": "bm25", "question": "Who invented refrigeration?"},
    ).json()["sources"]
    assert api.post("/api/chat", json={"question": "x", "k": 0}).status_code == 422


@pytest.mark.parametrize(
    "name,raw,code",
    [
        ("a.exe", b"x", 415),
        ("a.txt", b" ", 422),
        ("a.docx", b"x", 422),
        ("a.md", b"x" * (LIMIT + 1), 413),
    ],
)
def test_invalid(api, name, raw, code):
    assert api.post("/api/documents", files={"file": (name, raw)}).status_code == code


def test_followup(api):
    add(api, raw=b"Arctic expedition supplies include water.")
    add(api, "trip.md", b"Desert expedition supplies include fuel.")
    q = {"question": "Supplies?", "previous": "Desert expedition", "k": 1}
    assert "fuel" in api.post("/api/chat", json=q).json()["answer"]
