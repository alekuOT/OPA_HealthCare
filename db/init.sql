-- ============================================
-- Healthcare Authorization System - PostgreSQL Schema
-- ============================================

-- Abilita estensioni utili
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================
-- TABELLE PRINCIPALI
-- ============================================

-- Tabella ruoli
CREATE TABLE roles (
    name VARCHAR(50) PRIMARY KEY,
    description VARCHAR(200)
);

-- Tabella utenti
CREATE TABLE users (
    id VARCHAR(50) PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    password_hash VARCHAR(255),  -- bcrypt hash della password
    role VARCHAR(50) NOT NULL REFERENCES roles(name),
    reparto VARCHAR(50),
    patient_id VARCHAR(50),  -- riservato (non usato per utenze staff)
    active BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_users_role ON users(role);
CREATE INDEX idx_users_reparto ON users(reparto);
CREATE INDEX idx_users_active ON users(active);

-- Tabella specializzazioni utente
CREATE TABLE user_specializations (
    user_id VARCHAR(50) REFERENCES users(id) ON DELETE CASCADE,
    specialization VARCHAR(50) NOT NULL,
    PRIMARY KEY (user_id, specialization)
);

CREATE INDEX idx_specializations_spec ON user_specializations(specialization);

-- Tabella pazienti
CREATE TABLE patients (
    id VARCHAR(50) PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    cognome VARCHAR(100) NOT NULL,
    codice_fiscale VARCHAR(16) UNIQUE NOT NULL,
    reparto VARCHAR(50) NOT NULL,
    medico_curante VARCHAR(50) REFERENCES users(id),
    stato VARCHAR(20) DEFAULT 'attivo',  -- attivo, dimesso, trasferito, critico
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_patients_reparto ON patients(reparto);
CREATE INDEX idx_patients_medico ON patients(medico_curante);
CREATE INDEX idx_patients_stato ON patients(stato);

-- Tabella assegnazione pazienti agli utenti
CREATE TABLE user_assigned_patients (
    user_id VARCHAR(50) REFERENCES users(id) ON DELETE CASCADE,
    patient_id VARCHAR(50) REFERENCES patients(id) ON DELETE CASCADE,
    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, patient_id)
);

CREATE INDEX idx_assigned_patients_patient ON user_assigned_patients(patient_id);

-- Tabella permessi ruoli
CREATE TABLE role_permissions (
    role_name VARCHAR(50) REFERENCES roles(name) ON DELETE CASCADE,
    permission VARCHAR(50) NOT NULL,  -- read, write, delete, list
    resource_type VARCHAR(50) NOT NULL,
    PRIMARY KEY (role_name, permission, resource_type)
);

-- Tabella turni
CREATE TABLE shifts (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(50) REFERENCES users(id) ON DELETE CASCADE,
    reparto VARCHAR(50) NOT NULL,
    shift_start TIMESTAMP NOT NULL,
    shift_end TIMESTAMP NOT NULL,
    active BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_shifts_user ON shifts(user_id);
CREATE INDEX idx_shifts_time ON shifts(shift_start, shift_end);
CREATE INDEX idx_shifts_active ON shifts(active);

-- Tabella cartelle cliniche
CREATE TABLE medical_records (
    id SERIAL PRIMARY KEY,
    patient_id VARCHAR(50) REFERENCES patients(id) ON DELETE CASCADE,
    record_type VARCHAR(50) DEFAULT 'generale',  -- generale, visita, esame, referto
    diagnosi TEXT,
    terapia TEXT,
    note TEXT,
    confidential BOOLEAN DEFAULT false,  -- dati sensibili (psichiatria, HIV, etc.)
    created_by VARCHAR(50) REFERENCES users(id),
    updated_by VARCHAR(50) REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_medical_records_patient ON medical_records(patient_id);

-- Tabella documenti allegati paziente (JPG/PNG/PDF/DOC/DOCX)
CREATE TABLE patient_documents (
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

CREATE INDEX idx_patient_documents_patient ON patient_documents(patient_id);
CREATE INDEX idx_patient_documents_record ON patient_documents(medical_record_id);
CREATE INDEX idx_patient_documents_uploaded_by ON patient_documents(uploaded_by);

-- Tabella audit log
CREATE TABLE audit_log (
    id BIGSERIAL PRIMARY KEY,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    user_id VARCHAR(50),
    action VARCHAR(50) NOT NULL,
    resource_type VARCHAR(50),
    resource_id VARCHAR(50),
    patient_id VARCHAR(50),
    allowed BOOLEAN NOT NULL,
    opa_decision_ms INTEGER,  -- latenza decisione OPA in ms
    cached BOOLEAN DEFAULT false,
    ip_address INET,
    request_id UUID,
    metadata JSONB
);

CREATE INDEX idx_audit_timestamp ON audit_log(timestamp);
CREATE INDEX idx_audit_user ON audit_log(user_id);
CREATE INDEX idx_audit_patient ON audit_log(patient_id);
CREATE INDEX idx_audit_action ON audit_log(action);
CREATE INDEX idx_audit_allowed ON audit_log(allowed);

-- Tabella API Keys per autenticazione M2M
CREATE TABLE api_keys (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,              -- Nome descrittivo (es. "LIS Integration")
    key_hash VARCHAR(255) NOT NULL UNIQUE,   -- Hash SHA-256 della chiave
    key_prefix VARCHAR(10) NOT NULL,         -- Prefisso per identificazione (es. "hc_live_abc")
    description TEXT,                        -- Descrizione uso
    created_by VARCHAR(50) REFERENCES users(id),
    scopes TEXT[] DEFAULT '{}',              -- Array di scope permessi
    allowed_ips INET[],                      -- IP whitelist (NULL = tutti)
    active BOOLEAN DEFAULT true,
    expires_at TIMESTAMP,                    -- NULL = non scade
    last_used_at TIMESTAMP,
    use_count INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_api_keys_hash ON api_keys(key_hash);
CREATE INDEX idx_api_keys_prefix ON api_keys(key_prefix);
CREATE INDEX idx_api_keys_active ON api_keys(active);

-- ============================================
-- FUNZIONE PER AGGIORNARE updated_at
-- ============================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Trigger per users
CREATE TRIGGER update_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger per patients
CREATE TRIGGER update_patients_updated_at
    BEFORE UPDATE ON patients
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger per medical_records
CREATE TRIGGER update_medical_records_updated_at
    BEFORE UPDATE ON medical_records
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Trigger per api_keys
CREATE TRIGGER update_api_keys_updated_at
    BEFORE UPDATE ON api_keys
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================
-- MIGRAZIONE DATI DA JSON
-- ============================================

-- Inserimento ruoli
INSERT INTO roles (name, description) VALUES
    ('medico', 'Medico ospedaliero'),
    ('infermiere', 'Infermiere di reparto'),
    ('amministrativo', 'Personale amministrativo'),
    ('admin', 'Amministratore di sistema');

-- Inserimento permessi ruoli
INSERT INTO role_permissions (role_name, permission, resource_type) VALUES
    -- Medico
    ('medico', 'read', 'cartella_clinica'),
    ('medico', 'write', 'cartella_clinica'),
    ('medico', 'read', 'referto'),
    ('medico', 'write', 'referto'),
    ('medico', 'read', 'anagrafica'),
    ('medico', 'write', 'anagrafica'),
    ('medico', 'list', 'pazienti'),
    -- Infermiere
    ('infermiere', 'read', 'cartella_clinica'),
    ('infermiere', 'read', 'referto'),
    ('infermiere', 'read', 'anagrafica'),
    ('infermiere', 'list', 'pazienti'),
    -- Amministrativo
    ('amministrativo', 'read', 'anagrafica'),
    ('amministrativo', 'write', 'anagrafica'),
    ('amministrativo', 'list', 'anagrafica'),
    ('amministrativo', 'list', 'pazienti'),
    -- Admin
    ('admin', 'read', 'utenti'),
    ('admin', 'write', 'utenti'),
    ('admin', 'delete', 'utenti'),
    ('admin', 'list', 'utenti'),
    ('admin', 'read', 'configurazione'),
    ('admin', 'write', 'configurazione'),
    ('admin', 'read', 'audit_log'),
    ('admin', 'list', 'audit_log'),
    ('admin', 'read', 'anagrafica');

-- Inserimento utenti (password default: password123)
-- Hash bcrypt generato con rounds=12
INSERT INTO users (id, nome, password_hash, role, reparto, patient_id) VALUES
    ('dr_rossi', 'Mario Rossi', '$2b$12$OOKAXf18jdvni9YKN3kv0.mJR4Psk03piMIF7.t9sVi6kLlsx68.a', 'medico', 'cardiologia', NULL),
    ('dr_bianchi', 'Laura Bianchi', '$2b$12$OOKAXf18jdvni9YKN3kv0.mJR4Psk03piMIF7.t9sVi6kLlsx68.a', 'medico', 'psichiatria', NULL),
    ('inf_verdi', 'Giuseppe Verdi', '$2b$12$OOKAXf18jdvni9YKN3kv0.mJR4Psk03piMIF7.t9sVi6kLlsx68.a', 'infermiere', 'cardiologia', NULL),
    ('amm_neri', 'Anna Neri', '$2b$12$OOKAXf18jdvni9YKN3kv0.mJR4Psk03piMIF7.t9sVi6kLlsx68.a', 'amministrativo', 'accettazione', NULL),
    ('admin_sistema', 'Sistema Admin', '$2b$12$OOKAXf18jdvni9YKN3kv0.mJR4Psk03piMIF7.t9sVi6kLlsx68.a', 'admin', NULL, NULL);

-- Inserimento specializzazioni
INSERT INTO user_specializations (user_id, specialization) VALUES
    ('dr_rossi', 'cardiologo'),
    ('dr_bianchi', 'psichiatra');

-- Inserimento pazienti
INSERT INTO patients (id, nome, cognome, codice_fiscale, reparto, medico_curante) VALUES
    ('P001', 'Franco', 'Gialli', 'GLLFNC80A01H501Z', 'cardiologia', 'dr_rossi'),
    ('P002', 'Maria', 'Blu', 'BLUMRA75B41H501X', 'cardiologia', 'dr_rossi'),
    ('P003', 'Luca', 'Arancio', 'RNCLCU90C01H501Y', 'cardiologia', 'dr_rossi'),
    ('P004', 'Sara', 'Viola', 'VLISRA85D41H501W', 'psichiatria', 'dr_bianchi'),
    ('P005', 'Marco', 'Verde', 'VRDMRC82E01H501V', 'psichiatria', 'dr_bianchi');

-- Inserimento assegnazione pazienti
INSERT INTO user_assigned_patients (user_id, patient_id) VALUES
    ('dr_rossi', 'P001'),
    ('dr_rossi', 'P002'),
    ('dr_rossi', 'P003'),
    ('dr_bianchi', 'P004'),
    ('dr_bianchi', 'P005');

-- Inserimento cartelle cliniche
INSERT INTO medical_records (patient_id, record_type, diagnosi, terapia, note, confidential, created_by) VALUES
    ('P001', 'visita', 'Ipertensione arteriosa', 'Ramipril 5mg/die', 'Paziente in follow-up cardiologico', false, 'dr_rossi'),
    ('P002', 'visita', 'Fibrillazione atriale', 'Anticoagulante orale', 'Controllo INR settimanale', false, 'dr_rossi'),
    ('P003', 'esame', 'Scompenso cardiaco cronico', 'Diuretici + ACE-inibitori', 'Monitoraggio peso giornaliero', false, 'dr_rossi'),
    ('P004', 'visita', 'Disturbo d''ansia generalizzato', 'Psicoterapia + SSRI', 'Dati sensibili - accesso limitato', true, 'dr_bianchi'),
    ('P005', 'referto', 'Depressione maggiore', 'Antidepressivi + supporto psicologico', 'Dati sensibili - accesso limitato', true, 'dr_bianchi');

-- Inserimento turni di esempio (oggi)
INSERT INTO shifts (user_id, reparto, shift_start, shift_end, active) VALUES
    ('dr_rossi', 'cardiologia', CURRENT_DATE + TIME '08:00', CURRENT_DATE + TIME '20:00', true),
    ('dr_bianchi', 'psichiatria', CURRENT_DATE + TIME '08:00', CURRENT_DATE + TIME '16:00', true),
    ('inf_verdi', 'cardiologia', CURRENT_DATE + TIME '20:00', CURRENT_DATE + INTERVAL '1 day' + TIME '08:00', true);

-- ============================================
-- VISTE UTILI
-- ============================================

-- Vista utenti con specializzazioni e pazienti assegnati
CREATE VIEW v_users_complete AS
SELECT
    u.id,
    u.nome,
    u.role,
    u.reparto,
    u.patient_id,
    u.active,
    COALESCE(array_agg(DISTINCT s.specialization) FILTER (WHERE s.specialization IS NOT NULL), '{}') as specializzazioni,
    COALESCE(array_agg(DISTINCT p.patient_id) FILTER (WHERE p.patient_id IS NOT NULL), '{}') as assigned_patients
FROM users u
LEFT JOIN user_specializations s ON u.id = s.user_id
LEFT JOIN user_assigned_patients p ON u.id = p.user_id
WHERE u.active = true
GROUP BY u.id, u.nome, u.role, u.reparto, u.patient_id, u.active;

-- Vista pazienti con medico curante
CREATE VIEW v_patients_complete AS
SELECT
    p.id,
    p.nome,
    p.cognome,
    p.codice_fiscale,
    p.reparto,
    p.medico_curante,
    p.stato,
    u.nome as medico_nome
FROM patients p
LEFT JOIN users u ON p.medico_curante = u.id;

-- ============================================
-- GRANT PERMISSIONS (per utente applicativo)
-- ============================================

-- Queste istruzioni vengono eseguite se esiste l'utente healthcare_app
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'healthcare_app') THEN
        GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO healthcare_app;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO healthcare_app;
    END IF;
END
$$;
