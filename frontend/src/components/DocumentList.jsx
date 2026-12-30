import { pageLink } from "../api";

export default function DocumentList({ documents }) {
  if (documents.length === 0) {
    return (
      <p className="note">
        Add a PDF to get started. Notes and study guides work best when you can highlight the text.
      </p>
    );
  }

  return (
    <ul className="doc-list">
      {documents.map((doc) => (
        <li key={doc.id}>
          <a href={pageLink(`/documents/${doc.id}/file`)} target="_blank" rel="noreferrer">
            {doc.title}
          </a>
          <span className="pages">{doc.page_count} pages</span>
        </li>
      ))}
    </ul>
  );
}
