// Every call to the FastAPI backend goes through this file.
export const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function handle(response) {
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    // FastAPI puts error messages in "detail"
    throw new Error(data?.detail || `Request failed (${response.status})`);
  }
  return data;
}

export async function listDocuments() {
  return handle(await fetch(`${API_URL}/documents`));
}

export async function uploadDocument(file) {
  const form = new FormData();
  form.append("file", file); // "file" must match the parameter name in FastAPI
  return handle(await fetch(`${API_URL}/documents`, { method: "POST", body: form }));
}

export async function askQuestion(question) {
  return handle(
    await fetch(`${API_URL}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    })
  );
}

// Citation urls from the backend look like "/documents/1/file#page=2"
export function pageLink(url) {
  return `${API_URL}${url}`;
}
