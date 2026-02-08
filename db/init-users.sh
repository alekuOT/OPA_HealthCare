#!/bin/bash
# ============================================
# PostgreSQL - Creazione utenti con privilegi minimi
# ============================================

set -e

echo "=== Creazione utenti con privilegi separati ==="

# Attendi che PostgreSQL sia pronto
until pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"; do
    echo "Attendo PostgreSQL..."
    sleep 2
done

# Crea utente applicativo (CRUD limitato)
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- Utente applicativo (backend Flask)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${POSTGRES_APP_USER}') THEN
            CREATE USER ${POSTGRES_APP_USER} WITH PASSWORD '${POSTGRES_APP_PASSWORD}';
        END IF;
    END
    \$\$;

    -- Permessi per utente applicativo
    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO ${POSTGRES_APP_USER};
    GRANT USAGE ON SCHEMA public TO ${POSTGRES_APP_USER};
    GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO ${POSTGRES_APP_USER};
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ${POSTGRES_APP_USER};

    -- Permessi futuri
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO ${POSTGRES_APP_USER};
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO ${POSTGRES_APP_USER};

    -- Utente backup (solo lettura)
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${POSTGRES_BACKUP_USER}') THEN
            CREATE USER ${POSTGRES_BACKUP_USER} WITH PASSWORD '${POSTGRES_BACKUP_PASSWORD}';
        END IF;
    END
    \$\$;

    -- Permessi per utente backup
    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO ${POSTGRES_BACKUP_USER};
    GRANT USAGE ON SCHEMA public TO ${POSTGRES_BACKUP_USER};
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO ${POSTGRES_BACKUP_USER};

    -- Permessi futuri
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO ${POSTGRES_BACKUP_USER};

    -- DELETE consentito su tabelle specifiche (audit controllato)
    -- Altre tabelle non permettono DELETE per sicurezza
    REVOKE DELETE ON ALL TABLES IN SCHEMA public FROM ${POSTGRES_APP_USER};
    GRANT DELETE ON medical_records TO ${POSTGRES_APP_USER};
    GRANT DELETE ON audit_log TO ${POSTGRES_APP_USER};
    GRANT DELETE ON patients TO ${POSTGRES_APP_USER};
    GRANT DELETE ON user_assigned_patients TO ${POSTGRES_APP_USER};

EOSQL

echo "=== Utenti creati con successo ==="
echo "  - ${POSTGRES_APP_USER}: SELECT, INSERT, UPDATE (no DELETE)"
echo "  - ${POSTGRES_BACKUP_USER}: SELECT only"
