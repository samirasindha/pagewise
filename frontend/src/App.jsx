import { useEffect, useState } from "react";
import { listDocuments } from "./api";
import AskBox from "./components/AskBox";
import DocumentList from "./components/DocumentList";
import UploadForm from "./components/UploadForm";

export default function App() {
  const [documents, setDocuments] = useState([]);
  const [error, setError] = useState("");

  async function refreshDocuments() {
    try {
      setDocuments(await listDocuments());
      setError("");
    } catch {
      setError("Can't connect to the Pagewise server. Make sure uvicorn is running, then refresh.");
    }
  }

  // Load the document list once when the page opens.
  useEffect(() => {
    refreshDocuments();
  }, []);

  return (
    <div className="page">
      <aside className="margin">
        <h1 className="wordmark">Pagewise</h1>
        <h2 className="margin-heading">Your notes</h2>
        <DocumentList documents={documents} />
        <UploadForm onUploaded={refreshDocuments} />
      </aside>

      <main className="body">
        <p className="intro">
          Ask about anything in your notes. Each answer shows the page it came from.
        </p>
        {error && <p className="error">{error}</p>}
        <AskBox disabled={documents.length === 0} />
      </main>
    </div>
  );
}
