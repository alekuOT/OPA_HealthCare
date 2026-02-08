-- ============================================
-- Migration 003 - Patient Documents
-- ============================================

CREATE TABLE IF NOT EXISTS patient_documents (
    id BIGSERIAL PRIMARY KEY,
    patient_id VARCHAR(50) REFERENCES patients(id) ON DELETE CASCADE,
    medical_record_id INTEGER NOT NULL REFERENCES medical_records(id) ON DELETE CASCADE,
    original_filename VARCHAR(255) NOT NULL,
    stored_filename VARCHAR(255) NOT NULL UNIQUE,
    mime_type VARCHAR(100) NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    storage_path TEXT NOT NULL,
    uploaded_by VARCHAR(50) REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_patient_documents_patient
ON patient_documents(patient_id);

CREATE INDEX IF NOT EXISTS idx_patient_documents_record
ON patient_documents(medical_record_id);

CREATE INDEX IF NOT EXISTS idx_patient_documents_uploaded_by
ON patient_documents(uploaded_by);
