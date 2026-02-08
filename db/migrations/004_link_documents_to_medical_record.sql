-- ============================================
-- Migration 004 - Link documents to medical_record
-- ============================================

ALTER TABLE patient_documents
ADD COLUMN IF NOT EXISTS medical_record_id INTEGER;

-- Backfill: associa al record più recente dello stesso paziente
UPDATE patient_documents pd
SET medical_record_id = (
    SELECT mr.id
    FROM medical_records mr
    WHERE mr.patient_id = pd.patient_id
    ORDER BY mr.created_at DESC, mr.id DESC
    LIMIT 1
)
WHERE pd.medical_record_id IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'patient_documents_medical_record_id_fkey'
    ) THEN
        ALTER TABLE patient_documents
        ADD CONSTRAINT patient_documents_medical_record_id_fkey
        FOREIGN KEY (medical_record_id) REFERENCES medical_records(id) ON DELETE CASCADE;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_patient_documents_record
ON patient_documents(medical_record_id);

-- Imposta NOT NULL solo se tutti i documenti sono stati associati
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM patient_documents WHERE medical_record_id IS NULL) THEN
        RAISE NOTICE 'medical_record_id remains nullable: unresolved rows found';
    ELSE
        ALTER TABLE patient_documents
        ALTER COLUMN medical_record_id SET NOT NULL;
    END IF;
END $$;
