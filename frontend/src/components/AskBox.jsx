import { useState } from "react";
import { askQuestion, pageLink } from "../api";

// A small highlighter flag like "p. 2" that opens the PDF at that page.
function PageFlag({ citation }) {
  return (
    <a
      className="page-flag"
      href={pageLink(citation.url)}
      target="_blank"
      rel="noreferrer"
      title={`Open ${citation.title} at page ${citation.page}`}
    >
      p. {citation.page}
    </a>
  );
}

// Gemini writes markers like [1]. We swap each one for a page flag.
function AnswerText({ answer, citations }) {
  const byNumber = Object.fromEntries(citations.map((c) => [c.number, c]));
  const parts = answer.split(/(\[\d+\])/g); // keeps the [n] pieces in the array

  return (
    <p className="answer-text">
      {parts.map((part, i) => {
        const match = part.match(/^\[(\d+)\]$/);
        const citation = match && byNumber[Number(match[1])];
        if (match && !citation) return null; // drop markers we can't link
        if (!citation) return <span key={i}>{part}</span>;
        return <PageFlag key={i} citation={citation} />;
      })}
    </p>
  );
}

export default function AskBox({ disabled }) {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError("");
    setResult(null);
    try {
      setResult(await askQuestion(question));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="ask">
      <form className="ask-form" onSubmit={handleSubmit}>
        <label htmlFor="question" className="ask-label">
          What do you want to know?
        </label>
        <div className="ask-line">
          <input
            id="question"
            type="text"
            placeholder={disabled ? "Add a PDF first" : "Where do cells get their energy?"}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={disabled}
            autoComplete="off"
          />
          <button type="submit" disabled={disabled || loading || !question.trim()}>
            Ask
          </button>
        </div>
      </form>

      {loading && <p className="note">Looking through your notes...</p>}
      {error && <p className="error">{error}</p>}

      {result && result.found && (
        <div className="answer">
          <AnswerText answer={result.answer} citations={result.citations} />
          <ul className="sources">
            {result.citations.map((c) => (
              <li key={c.number}>
                <PageFlag citation={c} />
                <span>{c.title}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {result && !result.found && (
        <div className="answer empty">
          <p>{result.answer}</p>
          <p className="note">Try different words, or add the notes that cover this topic.</p>
        </div>
      )}
    </section>
  );
}
