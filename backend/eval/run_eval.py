"""Pagewise evaluation: how often does it cite the right page, and how often
does it correctly say "not found"?

Run from the backend folder (venv on, Docker database running):
    python -m eval.run_eval

It uploads the two test PDFs for a separate "eval-user" (only the first time),
asks every question in eval/questions.csv through the same code the app uses,
and writes per-question results plus a summary to eval/results/.

Rule borrowed from Shade Triage: the questions are the test set. Don't tweak the
prompt or the 0.55 cutoff and re-run to push the numbers up. If you do change
something, say so in the results and write fresh questions for the new test.
"""

import asyncio
import csv
import inspect
import io
import json
import math
import time
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app import main
from app.answering import ANSWER_MODEL
from app.db import get_conn, init_db

EVAL_USER = "eval-user"  # separate from real accounts, so students never see these
HERE = Path(__file__).parent
PDF_DIR = HERE / "pdfs"
QUESTIONS = HERE / "questions.csv"
RESULTS_DIR = HERE / "results"
PROGRESS = RESULTS_DIR / "progress.jsonl"  # one line per finished question, so a stopped run can resume
PAUSE_SECONDS = 6  # stay under the Gemini free tier's per-minute limits

# Works with both versions of main.py: before sign-in (everyone is DEV_USER_ID)
# and after sign-in (each endpoint takes a user_id).
HAS_SIGN_IN = "user_id" in inspect.signature(main.upload_document).parameters
if not HAS_SIGN_IN:
    main.DEV_USER_ID = EVAL_USER  # point the placeholder user at the eval account
USER_ARGS = {"user_id": EVAL_USER} if HAS_SIGN_IN else {}


def wilson(successes, n, z=1.96):
    """95% confidence interval for a rate. With ~30 questions the numbers are
    rough, and the interval shows how rough."""
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - margin), min(1.0, center + margin))


def fmt_rate(successes, n):
    low, high = wilson(successes, n)
    pct = 100 * successes / n if n else 0
    return f"{successes}/{n} = {pct:.0f}% (95% CI {100 * low:.0f} to {100 * high:.0f}%)"


async def upload_test_pdfs():
    """Upload each PDF for the eval user, skipping any already uploaded."""
    with get_conn() as conn:
        existing = {
            row["title"]
            for row in conn.execute(
                "SELECT title FROM documents WHERE user_id = %s", (EVAL_USER,)
            ).fetchall()
        }
    for pdf in sorted(PDF_DIR.glob("*.pdf")):
        if pdf.stem in existing:
            print(f"Already uploaded: {pdf.stem}")
            continue
        print(f"Uploading {pdf.name} ...")
        upload = UploadFile(file=io.BytesIO(pdf.read_bytes()), filename=pdf.name)
        result = await main.upload_document(file=upload, **USER_ARGS)
        print(f"  saved: {result['page_count']} pages, {result['chunk_count']} chunks")


def ask_with_retry(question, tries=3):
    """Call the same ask() the app uses. Wait and retry if Gemini rate-limits us."""
    for attempt in range(tries):
        try:
            return main.ask(main.AskRequest(question=question), **USER_ARGS)
        except HTTPException as e:
            daily_limit = "per day" in str(e.detail).lower()
            if daily_limit or attempt == tries - 1:
                raise
            print(f"  ({e.detail[:60]}... waiting 30s)")
            time.sleep(30)


def score_one(row):
    """Ask one question and grade the answer against the expected document and pages."""
    question = row["question"]

    # Top similarity score: tells us WHO said "not found" (the 0.55 cutoff or the model).
    top = main.retrieve(EVAL_USER, question, limit=1)
    top_similarity = top[0]["similarity"] if top else 0.0

    result = ask_with_retry(question)
    cited = [(c["title"], c["page"]) for c in result["citations"]]

    graded = {
        "id": row["id"],
        "type": row["type"],
        "style": row["style"],
        "question": question,
        "found": result["found"],
        "top_similarity": round(top_similarity, 3),
        "cited": "; ".join(f"{t} p.{p}" for t, p in cited),
        "answer": result["answer"],
    }

    if row["type"] == "answerable":
        expected_pages = {int(p) for p in row["expected_pages"].split(";")}
        expected = {(row["expected_document"], p) for p in expected_pages}
        on_target = [c for c in cited if c in expected]
        graded["expected"] = f"{row['expected_document']} p.{row['expected_pages']}"
        graded["correct_page"] = bool(result["found"] and on_target)
        graded["citations_on_target"] = len(on_target)
        graded["citations_total"] = len(cited)
        graded["wrong_document"] = any(t != row["expected_document"] for t, _ in cited)
        graded["passed"] = graded["correct_page"]
    else:
        graded["expected"] = "not found"
        graded["rejected_by"] = (
            "" if result["found"]
            else "cutoff" if top_similarity < main.MIN_SIMILARITY
            else "model"
        )
        graded["passed"] = not result["found"]

    return graded


def summarize(results):
    answerable = [r for r in results if r["type"] == "answerable"]
    unanswerable = [r for r in results if r["type"] == "unanswerable"]
    off_topic = [r for r in unanswerable if r["style"] == "off-topic"]
    traps = [r for r in unanswerable if r["style"] == "trap"]

    answered = sum(r["found"] for r in answerable)
    correct = sum(r["correct_page"] for r in answerable)
    on_target = sum(r["citations_on_target"] for r in answerable)
    total_cites = sum(r["citations_total"] for r in answerable)
    wrong_doc = sum(r["wrong_document"] for r in answerable)
    rejected = sum(not r["found"] for r in unanswerable)
    by_cutoff = sum(r["rejected_by"] == "cutoff" for r in unanswerable)
    by_model = sum(r["rejected_by"] == "model" for r in unanswerable)

    def avg(values):
        return sum(values) / len(values) if values else 0

    lines = [
        f"# Pagewise evaluation ({datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"Model: {ANSWER_MODEL} | Cutoff: {main.MIN_SIMILARITY} | Questions: {len(results)}",
        "",
        "## Questions the notes answer",
        f"- **Cited the correct page:** {fmt_rate(correct, len(answerable))}",
        f"- Answered at all (not 'not found'): {fmt_rate(answered, len(answerable))}",
        f"- Citations pointing at an expected page: {on_target}/{total_cites}",
        f"- Answers citing the wrong document: {wrong_doc}",
        "",
        "## Questions the notes don't answer",
        f"- **Correctly said 'not found':** {fmt_rate(rejected, len(unanswerable))}",
        f"  - Off-topic: {sum(not r['found'] for r in off_topic)}/{len(off_topic)}",
        f"  - Traps (on-topic, not in the notes): {sum(not r['found'] for r in traps)}/{len(traps)}",
        f"- Stopped by the {main.MIN_SIMILARITY} cutoff: {by_cutoff} | stopped by the model: {by_model}",
        "",
        "## Similarity scores",
        f"- Average top score, answerable: {avg([r['top_similarity'] for r in answerable]):.3f}",
        f"- Average top score, off-topic: {avg([r['top_similarity'] for r in off_topic]):.3f}",
        f"- Average top score, traps: {avg([r['top_similarity'] for r in traps]):.3f}",
        "",
        "## Misses",
    ]
    misses = [r for r in results if not r["passed"]]
    if not misses:
        lines.append("- None")
    for r in misses:
        lines.append(f"- {r['id']}: \"{r['question']}\" expected {r['expected']}, got: "
                     f"{r['cited'] or 'not found'}")
    return "\n".join(lines) + "\n"


def load_progress():
    """Answers already finished by an earlier run that got interrupted."""
    if not PROGRESS.exists():
        return {}
    done = {}
    for line in PROGRESS.read_text().splitlines():
        if line.strip():
            graded = json.loads(line)
            done[graded["id"]] = graded
    return done


def main_entry():
    init_db()
    asyncio.run(upload_test_pdfs())

    with open(QUESTIONS, newline="") as f:
        rows = list(csv.DictReader(f))

    RESULTS_DIR.mkdir(exist_ok=True)
    done = load_progress()
    if done:
        print(f"Resuming: {len(done)} of {len(rows)} questions already finished.")

    results = []
    for i, row in enumerate(rows, start=1):
        if row["id"] in done:
            results.append(done[row["id"]])
            continue
        try:
            graded = score_one(row)
        except Exception as e:
            print(f"\nStopped at {row['id']}: {str(e)[:200]}")
            print(f"{len(results)} of {len(rows)} answers are saved. Run the same command again "
                  "to continue from here (for a daily limit, wait until it resets).")
            raise SystemExit(1)
        results.append(graded)
        with open(PROGRESS, "a") as f:
            f.write(json.dumps(graded) + "\n")
        mark = "PASS" if graded["passed"] else "MISS"
        print(f"[{i:2}/{len(rows)}] {mark}  {row['id']}  {row['question']}")
        if i < len(rows):
            time.sleep(PAUSE_SECONDS)

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    fields = ["id", "type", "style", "question", "expected", "found", "passed",
              "cited", "top_similarity", "correct_page", "citations_on_target",
              "citations_total", "wrong_document", "rejected_by", "answer"]
    with open(RESULTS_DIR / f"results-{stamp}.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)

    summary = summarize(results)
    (RESULTS_DIR / f"summary-{stamp}.md").write_text(summary)
    PROGRESS.rename(RESULTS_DIR / f"progress-{stamp}.jsonl")  # keep the raw log, start fresh next time
    print("\n" + summary)
    print(f"Saved to eval/results/ (results-{stamp}.csv and summary-{stamp}.md)")


if __name__ == "__main__":
    main_entry()
