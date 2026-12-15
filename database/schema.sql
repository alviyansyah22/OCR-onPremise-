-- ============================================================================
-- OCR On-Premise PostgreSQL Schema
-- Database: OCR_Onpremises_db
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Users (Login internal kantor + granular permissions JSONB)
CREATE TABLE IF NOT EXISTS users (
    id              BIGSERIAL PRIMARY KEY,
    username        VARCHAR(100) NOT NULL UNIQUE,
    full_name       VARCHAR(150) NOT NULL DEFAULT '',
    password_hash   TEXT NOT NULL,
    role            VARCHAR(32) NOT NULL DEFAULT 'operator', -- admin | operator
    permissions     JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at   TIMESTAMPTZ
);

ALTER TABLE users ADD COLUMN IF NOT EXISTS permissions JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 1b. System Settings (Konfigurasi dinamis: max file size, max PDF pages, DPI, dll.)
CREATE TABLE IF NOT EXISTS system_settings (
    key         VARCHAR(80) PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_by  VARCHAR(100) NOT NULL DEFAULT 'system',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. User Sessions (Bearer Token untuk Web UI)
CREATE TABLE IF NOT EXISTS user_sessions (
    id              BIGSERIAL PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      VARCHAR(128) NOT NULL UNIQUE,
    expires_at      TIMESTAMPTZ NOT NULL,
    ip_address      VARCHAR(64),
    user_agent      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. API Keys (Integrasi sistem eksternal: ERP, Laravel, Node.js, n8n, dll.)
CREATE TABLE IF NOT EXISTS api_keys (
    id              BIGSERIAL PRIMARY KEY,
    name            VARCHAR(120) NOT NULL,
    key_prefix      VARCHAR(24) NOT NULL,
    key_hash        VARCHAR(128) NOT NULL UNIQUE,
    created_by      VARCHAR(100) NOT NULL DEFAULT 'admin',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    last_used_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. OCR Batches (Antrean Batch Upload banyak file sekaligus)
CREATE TABLE IF NOT EXISTS ocr_batches (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(200) NOT NULL,
    doc_type        VARCHAR(32) NOT NULL DEFAULT 'general',
    total_files     INTEGER NOT NULL DEFAULT 0,
    completed_files INTEGER NOT NULL DEFAULT 0,
    failed_files    INTEGER NOT NULL DEFAULT 0,
    status          VARCHAR(32) NOT NULL DEFAULT 'processing', -- processing | completed | partial_error | failed
    created_by      VARCHAR(100) NOT NULL DEFAULT 'anonymous',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ
);

-- 5. OCR Documents (Riwayat dokumen & hasil koreksi manual)
CREATE TABLE IF NOT EXISTS ocr_documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id        UUID REFERENCES ocr_batches(id) ON DELETE SET NULL,
    filename        VARCHAR(255) NOT NULL,
    file_ext        VARCHAR(20) NOT NULL DEFAULT '',
    file_size_bytes BIGINT NOT NULL DEFAULT 0,
    doc_type        VARCHAR(32) NOT NULL DEFAULT 'general',
    engine          VARCHAR(120) NOT NULL DEFAULT '',
    total_pages     INTEGER NOT NULL DEFAULT 1,
    processed_pages INTEGER NOT NULL DEFAULT 1,
    avg_confidence  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    elapsed_seconds DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    full_text       TEXT NOT NULL DEFAULT '',
    structured_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_result      JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_edited       BOOLEAN NOT NULL DEFAULT FALSE,
    edited_by       VARCHAR(100),
    edited_at       TIMESTAMPTZ,
    created_by      VARCHAR(100) NOT NULL DEFAULT 'anonymous',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. OCR Pages (Detail per halaman termasuk bounding boxes)
CREATE TABLE IF NOT EXISTS ocr_pages (
    id              BIGSERIAL PRIMARY KEY,
    document_id     UUID NOT NULL REFERENCES ocr_documents(id) ON DELETE CASCADE,
    page_number     INTEGER NOT NULL,
    width           INTEGER NOT NULL DEFAULT 0,
    height          INTEGER NOT NULL DEFAULT 0,
    full_text       TEXT NOT NULL DEFAULT '',
    avg_confidence  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    blocks          JSONB NOT NULL DEFAULT '[]'::jsonb,
    structured_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (document_id, page_number)
);

-- 7. Audit Logs (Logging keamanan & aktivitas on-premise)
CREATE TABLE IF NOT EXISTS audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    actor           VARCHAR(100) NOT NULL DEFAULT 'anonymous',
    auth_method     VARCHAR(32) NOT NULL DEFAULT 'none', -- session | api_key | none
    action          VARCHAR(80) NOT NULL,
    resource_type   VARCHAR(50) NOT NULL DEFAULT '',
    resource_id     VARCHAR(100) NOT NULL DEFAULT '',
    ip_address      VARCHAR(64) NOT NULL DEFAULT '',
    status_code     INTEGER NOT NULL DEFAULT 200,
    details         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Learned Corrections (Human-in-the-Loop Continuous Learning, wajib approval Admin)
CREATE TABLE IF NOT EXISTS learned_corrections (
    id                  BIGSERIAL PRIMARY KEY,
    doc_type            VARCHAR(32) NOT NULL DEFAULT 'all',
    field_name          VARCHAR(80) NOT NULL DEFAULT '*',
    raw_value           TEXT NOT NULL,
    corrected_value     TEXT NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'pending', -- pending | approved | rejected
    hit_count           BIGINT NOT NULL DEFAULT 0,
    last_applied_at     TIMESTAMPTZ,
    source_document_id  UUID REFERENCES ocr_documents(id) ON DELETE SET NULL,
    created_by          VARCHAR(100) NOT NULL DEFAULT 'anonymous',
    approved_by         VARCHAR(100),
    approved_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (doc_type, field_name, raw_value)
);

-- 9. Document Templates (Visual Template Layout / ROI per jenis dokumen atau vendor)
CREATE TABLE IF NOT EXISTS document_templates (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(150) NOT NULL UNIQUE,
    doc_type        VARCHAR(32) NOT NULL DEFAULT 'custom',
    match_keywords  TEXT[] NOT NULL DEFAULT '{}',
    fields_schema   JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      VARCHAR(100) NOT NULL DEFAULT 'admin',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. Document Classes & Metadata Schemas (Dynamic Class Configuration + Per-Class Retention)
CREATE TABLE IF NOT EXISTS document_classes (
    id              BIGSERIAL PRIMARY KEY,
    code            VARCHAR(50) NOT NULL UNIQUE,
    name            VARCHAR(120) NOT NULL,
    icon            VARCHAR(16) NOT NULL DEFAULT '📄',
    description     VARCHAR(240) NOT NULL DEFAULT '',
    auto_keywords   TEXT[] NOT NULL DEFAULT '{}',
    metadata_schema JSONB NOT NULL DEFAULT '[]'::jsonb,
    retention_days  INTEGER,
    min_confidence  DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    is_system       BOOLEAN NOT NULL DEFAULT FALSE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 11. Custom Vocabulary / Dictionary (Kamus lokal untuk word-splitter & koreksi OCR)
CREATE TABLE IF NOT EXISTS custom_vocabulary (
    id              BIGSERIAL PRIMARY KEY,
    word            VARCHAR(120) NOT NULL UNIQUE,
    category        VARCHAR(40) NOT NULL DEFAULT 'general',
    created_by      VARCHAR(100) NOT NULL DEFAULT 'admin',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. Webhooks (Auto-push JSON hasil OCR ke ERP / Laravel / Odoo / n8n)
CREATE TABLE IF NOT EXISTS webhooks (
    id                  BIGSERIAL PRIMARY KEY,
    name                VARCHAR(120) NOT NULL,
    target_url          TEXT NOT NULL,
    secret_header       VARCHAR(160) NOT NULL DEFAULT '',
    events              TEXT[] NOT NULL DEFAULT ARRAY['ocr.completed'],
    doc_types           TEXT[] NOT NULL DEFAULT '{}',
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    last_status_code    INTEGER,
    last_triggered_at   TIMESTAMPTZ,
    last_error          TEXT NOT NULL DEFAULT '',
    created_by          VARCHAR(100) NOT NULL DEFAULT 'admin',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Verification Queue columns on ocr_documents
ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS verification_status VARCHAR(24) NOT NULL DEFAULT 'approved';
ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS validation_issues JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS verified_by VARCHAR(100);
ALTER TABLE ocr_documents ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ;

-- Indexes untuk pencarian cepat di riwayat, learning, verifikasi & audit
CREATE INDEX IF NOT EXISTS idx_ocr_documents_created_at ON ocr_documents (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ocr_documents_doc_type ON ocr_documents (doc_type);
CREATE INDEX IF NOT EXISTS idx_ocr_documents_batch_id ON ocr_documents (batch_id);
CREATE INDEX IF NOT EXISTS idx_ocr_documents_verification ON ocr_documents (verification_status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ocr_documents_filename ON ocr_documents (LOWER(filename));
CREATE INDEX IF NOT EXISTS idx_ocr_documents_fulltext_fts ON ocr_documents USING GIN (to_tsvector('simple', COALESCE(full_text, '') || ' ' || COALESCE(filename, '')));
CREATE INDEX IF NOT EXISTS idx_ocr_pages_document_id ON ocr_pages (document_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON audit_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_actor ON audit_logs (actor);
CREATE INDEX IF NOT EXISTS idx_learned_corrections_status ON learned_corrections (status, doc_type);
CREATE INDEX IF NOT EXISTS idx_document_templates_active ON document_templates (is_active);

-- Cross-Vendor Label-Synonym Learning (Global Field Aliases learned from user corrections)
CREATE TABLE IF NOT EXISTS learned_field_aliases (
    id SERIAL PRIMARY KEY,
    doc_type VARCHAR(64) NOT NULL DEFAULT 'all',
    field_name VARCHAR(120) NOT NULL,
    alias_label VARCHAR(160) NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 1,
    created_by VARCHAR(100) NOT NULL DEFAULT 'system',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (doc_type, field_name, alias_label)
);
CREATE INDEX IF NOT EXISTS idx_learned_field_aliases_lookup ON learned_field_aliases (doc_type, field_name);
