-- ============================================
-- Migration: Add API Keys table
-- Version: 2.4.0
-- Date: 2026-02-01
-- ============================================

-- Tabella API Keys per autenticazione M2M
CREATE TABLE IF NOT EXISTS api_keys (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,              -- Nome descrittivo (es. "LIS Integration")
    key_hash VARCHAR(255) NOT NULL UNIQUE,   -- Hash SHA-256 della chiave
    key_prefix VARCHAR(10) NOT NULL,         -- Prefisso per identificazione (es. "hc_live_abc")
    description TEXT,                        -- Descrizione uso
    created_by VARCHAR(50) REFERENCES users(id),

    -- Permessi
    scopes TEXT[] DEFAULT '{}',              -- Array di scope (es. {'read:patients', 'write:records'})
    allowed_ips INET[],                      -- IP whitelist (NULL = tutti)

    -- Stato
    active BOOLEAN DEFAULT true,
    expires_at TIMESTAMP,                    -- NULL = non scade
    last_used_at TIMESTAMP,
    use_count INTEGER DEFAULT 0,

    -- Metadata
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_api_keys_hash ON api_keys(key_hash);
CREATE INDEX idx_api_keys_prefix ON api_keys(key_prefix);
CREATE INDEX idx_api_keys_active ON api_keys(active);

-- Trigger per updated_at
CREATE TRIGGER update_api_keys_updated_at
    BEFORE UPDATE ON api_keys
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Grant permissions
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'healthcare_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON api_keys TO healthcare_app;
        GRANT USAGE, SELECT ON SEQUENCE api_keys_id_seq TO healthcare_app;
    END IF;
END
$$;

-- Commento tabella
COMMENT ON TABLE api_keys IS 'API Keys per autenticazione machine-to-machine (M2M)';
COMMENT ON COLUMN api_keys.key_hash IS 'SHA-256 hash della chiave API (la chiave originale non viene salvata)';
COMMENT ON COLUMN api_keys.key_prefix IS 'Primi 10 caratteri della chiave per identificazione nei log';
COMMENT ON COLUMN api_keys.scopes IS 'Permessi: read:patients, write:patients, read:records, write:records, admin';
