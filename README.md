# Pagewise

**Ask questions about your own course notes. Every answer cites the page it came from.**

Students upload their notes, study guides or course PDFs, then ask questions in plain English. Pagewise answers only from what they uploaded, links each claim to the exact page, and says so when their materials don't cover the question.

<!-- demo GIF goes here once recorded: ![Pagewise demo](docs/demo.gif) -->

<!-- TODO: add the live link once deployed -->

## Results

I evaluated Pagewise on 34 hand-labeled questions about two test PDFs (a biology study guide and a Texas government study guide), run once with no tuning on the test set.

| What was measured | Result | 95% confidence interval |
|---|---|---|
| Cited the correct page (24 answerable questions) | **24 / 24** | 86% to 100% |
| Correctly said "not found" (10 unanswerable questions) | **10 / 10** | 72% to 100% |
| Answers citing the wrong document | 0 | |

The unanswerable questions included 4 clearly off-topic ones ("Who won the 1998 World Cup?") and 6 **traps**: on-topic questions the AI model knows the answer to, but that the notes don't cover ("What is the capital of Texas?", "What are the phases of mitosis?"). A good study tool has to refuse those too, because an answer that isn't in the student's materials can't be checked against them.

### Two layers, and why both matter

Pagewise has two separate ways of saying "not found," and the evaluation shows they catch different problems:

| | Average top similarity | Stopped by |
|---|---|---|
| Answerable questions | 0.688 | (answered) |
| Off-topic questions | 0.489 | the **0.55 similarity cutoff**, all 4 |
| Trap questions | 0.618 | the **grounded answer prompt**, all 6 |

Off-topic questions score low, so the cutoff rejects them before the model is ever called. Trap questions sound like the notes and score *above* the cutoff, so the cutoff alone would let them through. They are caught by the second layer: the model is told to answer only from the numbered passages it is given, and an answer with no valid citation is discarded. Neither layer would be enough on its own.

### Caveats

- 34 questions is a small test set. With every answer correct, the honest claim is the lower end of the confidence interval: at least 86% correct-page citation and at least 72% correct refusals.
- The two test PDFs are short and cleanly formatted. Real student notes (long, messy, scanned or handwritten) will be harder.
- Answers were generated with `gemini-3.5-flash`, as requested from the Gemini API.

The questions, the grading script and the full per-question results are in [`backend/eval/`](backend/eval/).

## How it works

```mermaid
flowchart LR
    A[React app] -->|PDF upload| B[FastAPI]
    B -->|text by page| C[PyMuPDF]
    B -->|chunks| D[Gemini embeddings]
    D --> E[(PostgreSQL + pgvector)]
    A -->|question| B
    B -->|"search, this student only"| E
    B -->|numbered passages| F[Gemini answer model]
    F -->|"answer + passage numbers"| B
    B -->|"answer + page links"| A
```

**Uploading a PDF**

1. PyMuPDF extracts the text page by page. Files that aren't PDFs, and PDFs with no selectable text, are rejected with a clear message.
2. Each page is split into passages of about 200 words, overlapping by 40 words so ideas aren't cut in half. **A passage never crosses a page boundary**, so every passage belongs to exactly one page. That is what makes the citations exact.
3. Each passage is embedded with `gemini-embedding-001` (1,536 dimensions) and stored in PostgreSQL with pgvector, tagged with the student's ID.

**Asking a question**

1. The question is embedded and compared against the student's passages using cosine similarity. The `WHERE user_id = ...` filter is part of the search query itself, so one student's search never touches another student's notes.
2. Passages scoring below **0.55** are dropped. If nothing is left, Pagewise answers "not found" without calling the model.
3. The remaining passages are numbered and sent to Gemini with instructions to answer only from them and cite passage numbers. Structured output forces a fixed reply shape: `found`, `answer`, `cited_passages`.
4. Cited numbers are mapped back to document titles and pages. Any number that doesn't match a real passage is ignored, and an answer with no valid citation is treated as "not found."
5. In the app, each citation appears as a yellow **p. N** flag. Clicking it opens the PDF at that page.

## Privacy and security

> **Status:** the sign-in described below is built and tested, and is being merged into this repo. Until then, the code here runs as a single local user, but every database query is already filtered by user ID, so the privacy rules below are built in.

- Sign-in uses Supabase Auth. The backend verifies every request's token against Supabase's public keys (signature, expiry, audience and issuer), and uses the verified user ID for every database query.
- Students can only list, search and open their own documents. Asking for someone else's PDF returns the same "not found" as a document that doesn't exist, so IDs can't be probed.
- Tested: separate accounts can't see each other's documents in the list, in search results or when opening files; expired and forged tokens are rejected.

## Tech stack

- **Frontend:** React, Vite, Supabase Auth (being merged)
- **Backend:** Python, FastAPI, PyMuPDF, psycopg
- **Database:** PostgreSQL with pgvector, run in Docker
- **AI:** Gemini (`gemini-embedding-001` for search, `gemini-3.5-flash` for answers)

## Run it locally

You need Docker, Python 3.12 or newer, Node.js, a Gemini API key and a Supabase project.

**1. Database**

```bash
docker run -d --name pagewise-db \
  -e POSTGRES_USER=pagewise \
  -e POSTGRES_PASSWORD=pagewise \
  -e POSTGRES_DB=pagewise \
  -p 5433:5432 \
  -v pagewise_data:/var/lib/postgresql/data \
  pgvector/pgvector:pg17
```

**2. Backend**

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Create `backend/.env`:

```
GEMINI_API_KEY=your-key
DATABASE_URL=postgresql://pagewise:pagewise@localhost:5433/pagewise
SUPABASE_URL=https://your-project.supabase.co
```

Then start it. The tables are created automatically on first run.

```bash
.venv/bin/python -m uvicorn app.main:app --reload
```

**3. Frontend**

```bash
cd frontend
npm install
```

Create `frontend/.env`:

```
VITE_SUPABASE_URL=https://your-project.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=your-publishable-key
VITE_API_URL=http://127.0.0.1:8000
```

```bash
npm run dev
```

Open http://localhost:5173.

**4. Run the evaluation**

```bash
cd backend
.venv/bin/python -m eval.run_eval
```

It uploads the test PDFs for a separate test account, asks every question in `eval/questions.csv` through the same code the app uses, and writes per-question results and a summary to `eval/results/`. Each answer is saved as it finishes, so if the run is interrupted (for example by the Gemini free tier's daily limit), running the command again picks up where it stopped.

## Limitations and next steps

- Only PDFs with selectable text are supported; scanned pages would need OCR.
- Large PDFs are embedded while the student waits. Processing them in the background would make big uploads feel instant.
- The evaluation set is small and uses clean test documents. A larger set built from real, messier student notes is the most useful next step.
- Uploads are limited to 20 MB.
