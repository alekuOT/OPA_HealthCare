-- ============================================
-- MIGRAZIONE 005: Rimozione utenze ruolo "paziente"
-- ============================================
-- Obiettivo:
-- - utenti = solo personale organico della struttura
-- - pazienti = categoria separata nella tabella patients

BEGIN;

-- 1) Rimuovi eventuali utenze con ruolo paziente
DELETE FROM users
WHERE role = 'paziente';

-- 2) Pulisci riferimento patient_id da tutte le utenze staff
UPDATE users
SET patient_id = NULL
WHERE patient_id IS NOT NULL;

-- 3) Rimuovi permessi ruolo paziente (se presenti)
DELETE FROM role_permissions
WHERE role_name = 'paziente';

-- 4) Rimuovi ruolo paziente dal catalogo ruoli (se presente)
DELETE FROM roles
WHERE name = 'paziente';

COMMIT;

