import { useRef, useState } from "react";
import { uploadDocument } from "../api";

// One button: pick a PDF and it uploads right away.
export default function UploadForm({ onUploaded }) {
  const inputRef = useRef(null);
  const [uploadingName, setUploadingName] = useState("");
  const [error, setError] = useState("");

  async function handleFile(e) {
    const file = e.target.files[0];
    e.target.value = ""; // lets you pick the same file again later
    if (!file) return;

    setUploadingName(file.name);
    setError("");
    try {
      await uploadDocument(file);
      onUploaded(); // tell App to refresh the list
    } catch (err) {
      setError(err.message);
    } finally {
      setUploadingName("");
    }
  }

  return (
    <div className="upload">
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        onChange={handleFile}
        hidden
      />
      <button
        type="button"
        className="add-button"
        onClick={() => inputRef.current.click()}
        disabled={Boolean(uploadingName)}
      >
        {uploadingName ? "Adding..." : "Add a PDF"}
      </button>
      {uploadingName && (
        <p className="note">Reading {uploadingName}. Long PDFs can take a minute.</p>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
