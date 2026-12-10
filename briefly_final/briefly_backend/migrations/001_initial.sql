CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS users (
    id                          UUID PRIMARY KEY,
    email                       TEXT NOT NULL UNIQUE,
    password_hash               TEXT,
    name                        TEXT NOT NULL DEFAULT 'Student',
    course                      TEXT NOT NULL DEFAULT '',
    settings                    JSONB NOT NULL DEFAULT '{"two_step":false,"lock":true,"remind":true,"plan":true,"ann":true,"review":true,"dark":false}'::jsonb,
    require_password            BOOLEAN NOT NULL DEFAULT FALSE,
    quota_mb                    REAL NOT NULL DEFAULT 50.0,
    failed_attempts             INT NOT NULL DEFAULT 0,
    locked_until                TIMESTAMPTZ,
    totp_secret                 TEXT,
    totp_enabled                BOOLEAN NOT NULL DEFAULT FALSE,
    last_lazy_maintenance_at    DATE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash    TEXT PRIMARY KEY,
    user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at    TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS assignments (
    id           TEXT PRIMARY KEY,
    user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    step         INT NOT NULL DEFAULT 0,
    brief_name   TEXT,
    rubric_name  TEXT,
    rubric_mode  TEXT NOT NULL DEFAULT 'sep' CHECK (rubric_mode IN ('sep', 'inc')),
    final_name   TEXT,
    summary      JSONB,
    criteria     JSONB,
    plan         JSONB,
    review       JSONB,
    due          TEXT NOT NULL DEFAULT '',
    hours        TEXT NOT NULL DEFAULT '',
    size         TEXT NOT NULL DEFAULT 'Medium' CHECK (size IN ('Small', 'Medium', 'Big')),
    bars         JSONB,
    checks       JSONB NOT NULL DEFAULT '[false, false, false]'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_assignments_user_updated ON assignments(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS documents (
    id              UUID PRIMARY KEY,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assignment_id   TEXT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('brief', 'rubric', 'notes', 'final')),
    filename        TEXT NOT NULL,
    mime_type       TEXT NOT NULL,
    size_bytes      BIGINT NOT NULL,
    sha256          TEXT NOT NULL,
    extracted_text  TEXT NOT NULL,
    page_count      INT NOT NULL DEFAULT 1,
    blob_compressed BYTEA,
    version         INT NOT NULL DEFAULT 1,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (assignment_id, kind, sha256)
);
CREATE INDEX IF NOT EXISTS idx_documents_user_assign ON documents(user_id, assignment_id, kind, created_at DESC);

CREATE TABLE IF NOT EXISTS document_chunks (
    id              BIGSERIAL PRIMARY KEY,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assignment_id   TEXT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord             INT NOT NULL,
    page            INT NOT NULL DEFAULT 1,
    section         TEXT NOT NULL DEFAULT '',
    doc_kind        TEXT NOT NULL CHECK (doc_kind IN ('brief', 'rubric', 'notes', 'final')),
    text            TEXT NOT NULL,
    tsv             TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', coalesce(section, '') || ' ' || text)) STORED,
    embedding       vector(768) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_user_assign_kind ON document_chunks(user_id, assignment_id, doc_kind);
CREATE INDEX IF NOT EXISTS idx_chunks_tsv_gin ON document_chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS ai_cache (
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cache_key   TEXT NOT NULL,
    feature     TEXT NOT NULL,
    payload     JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, cache_key)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id               UUID PRIMARY KEY,
    assignment_id    TEXT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role             TEXT NOT NULL CHECK (role IN ('me', 'bot', 'no')),
    text             TEXT NOT NULL,
    source           TEXT,
    audio_compressed BYTEA,
    audio_bytes_len  INT NOT NULL DEFAULT 0,
    tsv              TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at       TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_assign_created ON chat_messages(assignment_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_chat_user_expires ON chat_messages(user_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_chat_tsv_gin ON chat_messages USING GIN (tsv);

CREATE TABLE IF NOT EXISTS notifications (
    id          UUID PRIMARY KEY,
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dedupe_key  TEXT NOT NULL,
    kind        TEXT NOT NULL,
    ic          TEXT NOT NULL,
    title       TEXT NOT NULL,
    sub         TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at     TIMESTAMPTZ,
    UNIQUE (user_id, dedupe_key)
);
CREATE INDEX IF NOT EXISTS idx_notifications_user_created ON notifications(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ai_events (
    id          BIGSERIAL PRIMARY KEY,
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    feature     TEXT NOT NULL,
    model       TEXT NOT NULL,
    tokens_in   INT NOT NULL DEFAULT 0,
    tokens_out  INT NOT NULL DEFAULT 0,
    latency_ms  INT NOT NULL DEFAULT 0,
    status      TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ai_events_user_day ON ai_events(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS announcements (
    id          UUID PRIMARY KEY,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
