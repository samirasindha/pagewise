-- One row per uploaded PDF. user_id keeps each student's uploads separate.
CREATE TABLE IF NOT EXISTS documents (
    id           BIGSERIAL PRIMARY KEY,
    user_id      TEXT NOT NULL,
    title        TEXT NOT NULL,
    filename     TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    page_count   INT  NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_user_id_idx ON documents (user_id);

-- One row per page. Deleting a document deletes its pages too (ON DELETE CASCADE).
CREATE TABLE IF NOT EXISTS pages (
    id          BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page_number INT  NOT NULL,
    text        TEXT NOT NULL,
    UNIQUE (document_id, page_number)
);

-- Turn on pgvector (safe to run more than once).
CREATE EXTENSION IF NOT EXISTS vector;

-- Small passages cut from each page, plus their embeddings.
-- user_id is copied here on purpose: every search filters on it directly.
CREATE TABLE IF NOT EXISTS chunks (
    id          BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    user_id     TEXT   NOT NULL,
    page_number INT    NOT NULL,
    text        TEXT   NOT NULL,
    embedding   vector(1536) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_user_id_idx ON chunks (user_id);