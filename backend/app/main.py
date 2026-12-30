from contextlib import asynccontextmanager
from pathlib import Path

import pymupdf
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.answering import NOT_FOUND_MESSAGE, generate_answer
from app.chunking import chunk_pages
from app.db import get_conn, init_db
from app.embeddings import embed_texts, to_pgvector

MAX_BYTES = 20 * 1024 * 1024  # 20 MB
UPLOAD_DIR = Path(__file__).parent.parent / "uploads"

# Temporary: everyone is "dev-user" until we add sign-in (roadmap step 4).
DEV_USER_ID = "dev-user"

# Passages scoring below this are treated as unrelated. Tested: on-topic ~0.67, off-topic ~0.45.
MIN_SIMILARITY = 0.55


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # runs once at startup
    yield


app = FastAPI(title="Pagewise API", lifespan=lifespan)

# Browsers block a page on one address (the React app, port 5173) from calling an
# API on another address (port 8000) unless the API says it's allowed. This says so.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


async def read_pdf_upload(file: UploadFile):
    """Validate the upload and return (raw bytes, list of pages)."""
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Please upload a PDF file.")

    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File too large (20 MB max).")

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read that file as a PDF.")

    pages = []
    with doc:
        for i, page in enumerate(doc):
            text = page.get_text("text").strip()
            pages.append({"page": i + 1, "text": text, "char_count": len(text)})

    if all(p["char_count"] == 0 for p in pages):
        raise HTTPException(
            status_code=422,
            detail="This PDF has no selectable text. It may be scanned. Try a PDF where you can highlight the text.",
        )

    return data, pages


@app.post("/extract")
async def extract_pdf(file: UploadFile = File(...)):
    """Testing tool: returns the text without saving anything."""
    _, pages = await read_pdf_upload(file)
    return {"filename": file.filename, "page_count": len(pages), "pages": pages}


@app.post("/documents")
async def upload_document(file: UploadFile = File(...)):
    """Save a PDF: the file goes to disk, its info and page text go to the database."""
    data, pages = await read_pdf_upload(file)
    user_id = DEV_USER_ID
    title = Path(file.filename).stem  # "Bio Notes.pdf" -> "Bio Notes"

    # Cut pages into chunks and embed them BEFORE touching the database,
    # so if the OpenAI call fails, nothing half-finished gets saved.
    chunks = chunk_pages(pages)
    try:
        vectors = embed_texts([c["text"] for c in chunks])
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Embedding failed: {e}")

    with get_conn() as conn:  # everything in this block is one transaction
        doc = conn.execute(
            """
            INSERT INTO documents (user_id, title, filename, storage_path, page_count)
            VALUES (%s, %s, %s, '', %s)
            RETURNING id
            """,
            (user_id, title, file.filename, len(pages)),
        ).fetchone()
        doc_id = doc["id"]

        # Save the original PDF so we can link to pages later.
        user_dir = UPLOAD_DIR / user_id
        user_dir.mkdir(parents=True, exist_ok=True)
        storage_path = user_dir / f"{doc_id}.pdf"
        storage_path.write_bytes(data)

        conn.execute(
            "UPDATE documents SET storage_path = %s WHERE id = %s",
            (str(storage_path), doc_id),
        )

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO pages (document_id, page_number, text) VALUES (%s, %s, %s)",
                [(doc_id, p["page"], p["text"]) for p in pages],
            )
            cur.executemany(
                """
                INSERT INTO chunks (document_id, user_id, page_number, text, embedding)
                VALUES (%s, %s, %s, %s, %s::vector)
                """,
                [
                    (doc_id, user_id, c["page"], c["text"], to_pgvector(v))
                    for c, v in zip(chunks, vectors)
                ],
            )

    return {
        "id": doc_id,
        "title": title,
        "page_count": len(pages),
        "chunk_count": len(chunks),
        "status": "saved",
    }


@app.get("/documents")
def list_documents():
    """List the current user's documents (never anyone else's)."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, title, filename, page_count, created_at
            FROM documents
            WHERE user_id = %s
            ORDER BY created_at DESC
            """,
            (DEV_USER_ID,),
        ).fetchall()
    return rows


class SearchRequest(BaseModel):
    query: str
    limit: int = 5


def retrieve(user_id, query, limit):
    """Find the passages most similar in meaning to the query, in THIS user's documents only."""
    query_vector = to_pgvector(embed_texts([query], task_type="RETRIEVAL_QUERY")[0])

    with get_conn() as conn:
        return conn.execute(
            """
            SELECT d.id AS document_id,
                   d.title,
                   c.page_number,
                   c.text,
                   1 - (c.embedding <=> %(qv)s::vector) AS similarity
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE c.user_id = %(user_id)s
            ORDER BY c.embedding <=> %(qv)s::vector
            LIMIT %(limit)s
            """,
            {"qv": query_vector, "user_id": user_id, "limit": limit},
        ).fetchall()


@app.post("/search")
def search(req: SearchRequest):
    """Debugging tool: shows the raw passages and scores for a query."""
    return retrieve(DEV_USER_ID, req.query, req.limit)


class AskRequest(BaseModel):
    question: str


@app.post("/ask")
def ask(req: AskRequest):
    """Answer a question from the student's own materials, with page citations."""
    # 1. Find relevant passages, then drop the ones that are clearly unrelated.
    passages = retrieve(DEV_USER_ID, req.question, limit=6)
    passages = [p for p in passages if p["similarity"] >= MIN_SIMILARITY]
    if not passages:
        return {"found": False, "answer": NOT_FOUND_MESSAGE, "citations": []}

    # 2. Ask Gemini to answer using only those passages.
    try:
        result = generate_answer(req.question, passages)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Answer generation failed: {e}")

    # 3. Turn passage numbers like [2] into real citations with page links.
    citations = []
    for n in sorted(set(result.cited_passages)):
        if 1 <= n <= len(passages):  # ignore any number the model made up
            p = passages[n - 1]
            citations.append(
                {
                    "number": n,
                    "document_id": p["document_id"],
                    "title": p["title"],
                    "page": p["page_number"],
                    "url": f"/documents/{p['document_id']}/file#page={p['page_number']}",
                }
            )

    # An answer with no valid citation isn't trustworthy, so treat it as not found.
    if not result.found or not citations:
        return {"found": False, "answer": NOT_FOUND_MESSAGE, "citations": []}

    return {"found": True, "answer": result.answer, "citations": citations}


@app.get("/documents/{document_id}/file")
def get_document_file(document_id: int):
    """Serve the original PDF, but only to the student who uploaded it."""
    with get_conn() as conn:
        doc = conn.execute(
            "SELECT filename, storage_path FROM documents WHERE id = %s AND user_id = %s",
            (document_id, DEV_USER_ID),
        ).fetchone()
    if doc is None:
        # Same message whether it doesn't exist or belongs to someone else,
        # so nobody can probe for other students' documents.
        raise HTTPException(status_code=404, detail="Document not found.")
    return FileResponse(
        doc["storage_path"],
        media_type="application/pdf",
        filename=doc["filename"],
        content_disposition_type="inline",  # open in the browser instead of downloading
    )