import json
import os
import re
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .engine import Query, answer, db, index, passages, search
from .parse import LIMIT

app = FastAPI(title="DocMind", version="1.0")
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)
lock = Lock()


@app.middleware("http")
async def local(request: Request, call_next):
    if request.headers.get("sec-fetch-site") == "cross-site" or (
        request.method == "POST"
        and int(request.headers.get("content-length", "0")) > LIMIT + 65536
    ):
        return JSONResponse({"detail": "Cross-site or oversized request"}, 413)
    return await call_next(request)


@app.get("/api/documents")
def library() -> dict:
    with db() as c:
        return {
            "documents": [
                dict(r)
                for r in c.execute(
                    "SELECT id,name,length(raw) AS size FROM docs ORDER BY rowid DESC"
                )
            ],
            "dense": os.getenv("EMBEDDINGS", "on") == "on",
            "model": os.getenv("OLLAMA_MODEL"),
        }


@app.post("/api/documents", status_code=201)
def upload(file: UploadFile) -> dict:
    """Extract and index one document atomically."""
    name = Path(file.filename or "").name
    if not re.fullmatch(
        r"[^\x00-\x1f/\\]{1,180}\.(pdf|docx|txt|md|markdown)", name, re.IGNORECASE
    ):
        raise HTTPException(415, "Use PDF, DOCX, Markdown or TXT")
    raw = file.file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise HTTPException(413, "10 MiB maximum")
    try:
        with lock:
            return {"id": index(name, raw)}
    except (ImportError, OSError, RuntimeError) as exc:
        raise HTTPException(
            503, "Check parser and embedding model installation"
        ) from exc
    except Exception as exc:
        raise HTTPException(
            422, "Unreadable, encrypted, too large or empty document"
        ) from exc


@app.delete("/api/documents/{key}", status_code=204)
def delete(key: str) -> Response:
    with db() as c:
        if not c.execute("DELETE FROM docs WHERE id=?", (key,)).rowcount:
            raise HTTPException(404, "Document not found")
    return Response(status_code=204)


@app.get("/api/documents/{key}/pages/{page}")
def preview(key: str, page: int) -> Response:
    """Rasterize PDF pages without exposing active PDF content."""
    import pymupdf

    with db() as c:
        r = c.execute(
            "SELECT raw FROM docs WHERE id=? AND lower(name) LIKE '%.pdf'", (key,)
        ).fetchone()
    if r and page > 0:
        with lock, pymupdf.open(stream=r[0], filetype="pdf") as doc:
            if page <= len(doc):
                p = doc[page - 1]
                scale = 1400 / max(p.rect.width, p.rect.height, 1)
                return Response(
                    p.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png"),
                    media_type="image/png",
                )
    raise HTTPException(404, "Page not found")


@app.post("/api/search")
def retrieve(q: Query) -> list[dict]:
    try:
        return search(q)
    except (RuntimeError, ImportError, OSError) as exc:
        raise HTTPException(
            503, "Semantic index unavailable. Check model or use BM25."
        ) from exc


def generate(rows: list[dict], q: Query, summary: bool = False) -> dict:
    try:
        return answer(rows, q, summary)
    except Exception as exc:
        raise HTTPException(503, "Check Ollama service and model") from exc


@app.post("/api/chat")
def chat(q: Query, stream: bool = False):
    """Set stream=true for NDJSON sources followed by text deltas."""
    data = generate(retrieve(q), q)
    if not stream:
        return data

    def events():
        yield json.dumps({"sources": data["sources"]}) + "\n"
        for word in re.findall(r"\S+\s*", data["answer"]):
            yield json.dumps({"delta": word}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.post("/api/documents/{key}/summary")
def summary(key: str) -> dict:
    rows = passages([key])
    if not rows:
        raise HTTPException(404, "Document not found")
    return generate(
        [
            rows[round(i * (len(rows) - 1) / min(11, max(1, len(rows) - 1)))]
            for i in range(min(12, len(rows)))
        ],
        Query(question="Summarize"),
        True,
    )


if Path("web/dist").exists():
    app.mount("/", StaticFiles(directory="web/dist", html=True))
