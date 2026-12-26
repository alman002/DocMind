# DocMind

[![Checks](https://github.com/alman002/DocMind/actions/workflows/check.yml/badge.svg)](https://github.com/alman002/DocMind/actions/workflows/check.yml)

**Search a private document library and inspect the evidence behind each answer.**

DocMind keeps files, vectors and conversations on your machine. Ask across PDFs, Word documents, Markdown and plain text. Open a citation to read the passage or see the original PDF page. Every answer consists of source sentences selected by the retrieval engine or a local Ollama model.

[Quick start](#quick-start) · [Architecture](#architecture) · [Evaluation](#evaluation) · [HTTP API](#http-api) · [Verification](#verification)

![DocMind workspace](docs/start.png)

## Quick start

From the project root with Docker Compose v2 on Linux or Docker Desktop on Apple Silicon, run

```sh
docker compose up --build
```

Open [the workspace](http://localhost:8000) or [interactive API docs](http://localhost:8000/docs). Click **Try an example** to run a complete search with one click. Or drop in `evaluation/corpus/arctic.txt` and ask **Where does the Arctic survey depart from?** Click the numbered citation. Check files to narrow the search, or click a filename for a summary.

The first build needs network access. The first indexed file downloads MiniLM into the persistent models volume. The library volume stores raw files, text and embeddings. Run `docker compose down` to stop while retaining both. History lives in browser local storage for this origin.

### Native installation

Use Python 3.12 and Node 22. A native install reuses the default Hugging Face cache and can access a loopback-only Ollama server.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-ai.txt
(cd web && npm ci && npm run build)
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a smaller installation use `requirements.txt` and export `EMBEDDINGS=off` before starting. This enables BM25 and TF-IDF without Torch or model downloads. Use a separate `DOCMIND_DATA` directory for each mode or delete and upload unembedded files again before using dense retrieval.

### Optional local inference

Check `ollama list` and set `OLLAMA_MODEL` to an installed instruction model's exact tag before starting. A small model such as `qwen2.5:1.5b` is suitable for trying sentence selection. No automatic Ollama pulls. The native default is `http://localhost:11434`. Compose uses `http://host.docker.internal:11434`, which requires a host service reachable from the container. Prefer native mode if the host listens only on loopback. Only configure `OLLAMA_URL` for a trusted local service because it receives passage text.

![A question, a cited answer and the original text](docs/library.png)

[See the dark theme](docs/dark.png)

## Architecture

```mermaid
flowchart LR
  UI[React + TypeScript] -->|same origin| API[FastAPI]
  API --> P[PyMuPDF / OOXML / UTF-8]
  P --> C[Page-local chunks]
  C --> E[MiniLM]
  C --> DB[(SQLite)]
  E --> DB
  API --> R[Retriever]
  DB --> R
  R --> F[FAISS cosine + lexical scores]
  F --> G[Evidence filter]
  G --> O[Optional Ollama selection]
  O --> V[Validate sentence IDs]
  G --> V
  V -->|NDJSON + citations| UI
```

1. Upload and indexing form one operation. The parser splits at paragraphs and sentence endings, targets 850 characters and carries a short overlap where possible. PDF page numbers are one-based. Text uses form-feed sections. DOCX is one logical section because pagination depends on the renderer.
2. SQLite commits original bytes and passages together. Normalized float32 vectors persist alongside passages. For each query FAISS builds an exact inner-product index over the selected vectors. This favors simple deletion and reproducibility on small libraries.
3. Hybrid ranking combines 55% cosine similarity and 45% peak-normalized BM25. The previous question influences ranking. The default relevance gate accepts dense similarity of at least 0.39 or lexical coverage of at least half of distinct content terms in hybrid mode.
4. In semantic and hybrid modes, MiniLM ranks individual sentences within retrieved passages. Without Ollama the strongest qualifying sentence is quoted. This avoids returning an entire paragraph just because one line matched. The optional decoder selects IDs from untrusted evidence. The server ignores invented IDs and never renders generated prose or document HTML. Empty selections produce an abstention. Summaries sample up to twelve passages. The API streams text chunks after selection completes.

## Evaluation

```sh
python -m evaluation.run
EMBEDDINGS=on python -m evaluation.run
```

The first command defaults to lexical evaluation. Unset `OLLAMA_MODEL` and `EMBEDDINGS` to reproduce the baseline. The second adds semantic and hybrid runs with AI dependencies installed. Each run indexes four synthetic documents into a temporary database. [Ten reference questions](evaluation/run.py) include paraphrases with little vocabulary overlap.

| Measured strategy | Recall@3 | MRR@3 | Correct citations / emitted | Median query + extractive answer |
|---|---:|---:|---:|---:|
| BM25 | 0.70 | 0.70 | 7/7 | 0.124 ms |
| TF-IDF cosine | 0.70 | 0.70 | 7/7 | 0.128 ms |
| MiniLM + FAISS | 0.90 | 0.90 | 9/9 | 7.326 ms |
| Hybrid | 0.90 | 0.90 | 9/9 | 6.783 ms |

Single local run on macOS arm64 with Python 3.12.16. Recall counts questions with the expected file in the first three results. MRR assigns zero to misses. A citation must match file, section and the expected fact in the cited line. Lexical search missed three questions. Both neural strategies missed the question about polar distress calls. This small single-section benchmark cannot establish general accuracy or PDF page reliability. Timing includes SQLite retrieval and sentence selection, excluding indexing, HTTP and UI. MiniLM ran on CPU with cached weights and no Ollama. The sentence ranking change was developed using these examples, so these figures are development results, not an independent test.

### Try the same question two ways

Upload [coast.md](evaluation/corpus/coast.md). Ask **Which mission studies salt levels?** with BM25, then start a new conversation and choose Hybrid. With the default threshold, BM25 abstained and Hybrid returned “The crew measures ocean salinity every six hours.” Open the citation to see the coastal survey mentioned in the same passage. This is a useful distinction: retrieving the right file does not guarantee a complete answer.

## HTTP API

```sh
base=http://localhost:8000/api
curl -F file=@evaluation/corpus/arctic.txt "$base/documents"
curl "$base/documents"
curl -H 'Content-Type: application/json' -d '{"question":"Arctic survey","strategy":"bm25","k":3}' "$base/search"
curl -N -H 'Content-Type: application/json' -d '{"question":"Where does the Arctic survey depart from?","strategy":"bm25"}' "$base/chat?stream=true"
```

Use the returned document ID for `POST /api/documents/{id}/summary`, `GET /api/documents/{id}/pages/{page}` (PDF to PNG) and `DELETE /api/documents/{id}`. Search and chat accept `ids` (empty searches all), `previous`, `threshold` (0–1), `k` (1–12) and `strategy` (`bm25`, `tfidf`, `semantic`, `hybrid`). Omit the stream flag for one JSON answer.

## Verification

```sh
pip install pytest ruff playwright
ruff check app tests evaluation
python -m pytest -q
(cd web && npm run build)
playwright install chromium
```

For browser verification start the built app with `DOCMIND_DATA=$(mktemp -d) EMBEDDINGS=off uvicorn app.main:app`. In another terminal run `python tests/browser.py`. This uploads the Arctic sample, opens a citation and captures light and dark screenshots under `docs/`. The GitHub Actions workflow uploads them as the **workspace** artifact. A successful version tag build publishes a container to GHCR.

The browser test covers uploading a file, reading a cited answer, switching themes, deleting the file and running the built-in example at a mobile viewport. Run the workflow manually for the additional Docker Compose smoke test in lexical mode.

## Limits and data handling

- Single-user, unauthenticated and unencrypted. Keep the service on loopback. API deletion does not erase browser history or securely wipe disk blocks. Clear browser storage when retiring a library.
- 10 MiB per file, 300 PDF pages, one million extracted characters and 3,000 passages. No OCR, encrypted PDFs, embedded media extraction or layout reconstruction. Keep parsers updated and isolate hostile files. Resource limits cannot prevent every parser failure.
- Extractive answers can quote irrelevant or misleading material. Check the cited passage. Follow-ups use one prior question. Markdown rendering covers bullets, bold and inline code.
- Dependency ranges are not frozen. Container and model availability depend on upstream native wheels and model hosting.

[MIT](LICENSE) covers DocMind code. Third-party packages and model weights have separate licenses. Review PyMuPDF's AGPL or commercial terms before redistribution.
