"""
Database module per Healthcare Authorization System
===================================================

Gestisce la connessione a PostgreSQL e fornisce funzioni
per query su utenti, pazienti e audit log.
"""

import os
import json
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2 import pool

logger = logging.getLogger(__name__)

# Configurazione database
DATABASE_CONFIG = {
    'host': os.getenv('POSTGRES_HOST', 'localhost'),
    'port': int(os.getenv('POSTGRES_PORT', 5432)),
    'database': os.getenv('POSTGRES_DB', 'healthcare'),
    'user': os.getenv('POSTGRES_USER', 'healthcare_user'),
    'password': os.getenv('POSTGRES_PASSWORD', 'healthcare_secret')
}

# Connection pool
_connection_pool = None


def init_connection_pool(min_conn: int = 2, max_conn: int = 10):
    """Inizializza il pool di connessioni."""
    global _connection_pool
    try:
        _connection_pool = pool.ThreadedConnectionPool(
            min_conn, max_conn, **DATABASE_CONFIG
        )
        logger.info("Database connection pool inizializzato")
    except Exception as e:
        logger.error(f"Errore inizializzazione pool: {e}")
        raise


def close_connection_pool():
    """Chiude il pool di connessioni."""
    global _connection_pool
    if _connection_pool:
        _connection_pool.closeall()
        logger.info("Database connection pool chiuso")


@contextmanager
def get_db_connection():
    """Context manager per ottenere una connessione dal pool."""
    global _connection_pool
    conn = None
    try:
        if _connection_pool is None:
            init_connection_pool()
        conn = _connection_pool.getconn()
        yield conn
    finally:
        if conn:
            _connection_pool.putconn(conn)


@contextmanager
def get_db_cursor(commit: bool = False):
    """Context manager per ottenere un cursore con RealDictCursor."""
    with get_db_connection() as conn:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cursor
            if commit:
                conn.commit()
        except Exception as e:
            conn.rollback()
            raise
        finally:
            cursor.close()


# ============================================
# FUNZIONI UTENTI
# ============================================

def get_user(user_id: str) -> Optional[Dict[str, Any]]:
    """
    Recupera un utente con specializzazioni e pazienti assegnati.

    Args:
        user_id: ID dell'utente

    Returns:
        Dict con dati utente o None se non trovato
    """
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                u.id,
                u.nome,
                u.role,
                u.reparto,
                u.patient_id,
                COALESCE(
                    array_agg(DISTINCT s.specialization)
                    FILTER (WHERE s.specialization IS NOT NULL),
                    '{}'
                ) as specializzazioni,
                COALESCE(
                    array_agg(DISTINCT p.patient_id)
                    FILTER (WHERE p.patient_id IS NOT NULL),
                    '{}'
                ) as assigned_patients
            FROM users u
            LEFT JOIN user_specializations s ON u.id = s.user_id
            LEFT JOIN user_assigned_patients p ON u.id = p.user_id
            WHERE u.id = %s AND u.active = true
            GROUP BY u.id, u.nome, u.role, u.reparto, u.patient_id
        """, (user_id,))
        result = cur.fetchone()

        if result:
            # Converti da RealDictRow a dict standard
            return dict(result)
        return None


def get_all_users() -> List[Dict[str, Any]]:
    """Recupera tutti gli utenti attivi."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT * FROM v_users_complete
            ORDER BY id
        """)
        return [dict(row) for row in cur.fetchall()]


def get_users_by_role(role: str) -> List[Dict[str, Any]]:
    """Recupera utenti per ruolo."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT * FROM v_users_complete
            WHERE role = %s
            ORDER BY id
        """, (role,))
        return [dict(row) for row in cur.fetchall()]


# ============================================
# FUNZIONI PAZIENTI
# ============================================

def get_patient(patient_id: str) -> Optional[Dict[str, Any]]:
    """Recupera un paziente per ID."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT * FROM v_patients_complete
            WHERE id = %s
        """, (patient_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def get_all_patients() -> List[Dict[str, Any]]:
    """Recupera tutti i pazienti."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT * FROM v_patients_complete
            ORDER BY id
        """)
        return [dict(row) for row in cur.fetchall()]


def get_patients_by_reparto(reparto: str) -> List[Dict[str, Any]]:
    """Recupera pazienti per reparto."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT * FROM v_patients_complete
            WHERE reparto = %s
            ORDER BY id
        """, (reparto,))
        return [dict(row) for row in cur.fetchall()]


def get_patients_by_ids(patient_ids: List[str]) -> List[Dict[str, Any]]:
    """Recupera pazienti per lista di ID."""
    if not patient_ids:
        return []
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT * FROM v_patients_complete
            WHERE id = ANY(%s)
            ORDER BY id
        """, (patient_ids,))
        return [dict(row) for row in cur.fetchall()]


def get_patient_status(patient_id: str) -> Optional[str]:
    """Recupera lo stato di un paziente."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT stato FROM patients WHERE id = %s
        """, (patient_id,))
        result = cur.fetchone()
        return result['stato'] if result else None


def create_patient(
    patient_id: str,
    nome: str,
    cognome: str,
    codice_fiscale: str,
    reparto: str,
    medico_curante: str = None,
    stato: str = 'attivo'
) -> Optional[Dict[str, Any]]:
    """
    Crea un nuovo paziente.

    Args:
        patient_id: ID univoco del paziente (es. P006)
        nome: Nome del paziente
        cognome: Cognome del paziente
        codice_fiscale: Codice fiscale (univoco)
        reparto: Reparto di assegnazione
        medico_curante: ID del medico curante (opzionale)
        stato: Stato paziente (attivo, dimesso, trasferito, critico)

    Returns:
        Il paziente creato o None se errore
    """
    with get_db_cursor(commit=True) as cur:
        try:
            cur.execute("""
                INSERT INTO patients (id, nome, cognome, codice_fiscale, reparto, medico_curante, stato)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, nome, cognome, codice_fiscale, reparto, medico_curante, stato, created_at, updated_at
            """, (patient_id, nome, cognome, codice_fiscale, reparto, medico_curante, stato))
            result = cur.fetchone()
            return dict(result) if result else None
        except Exception as e:
            logger.error(f"Errore creazione paziente: {e}")
            return None


def update_patient(
    patient_id: str,
    nome: str = None,
    cognome: str = None,
    reparto: str = None,
    medico_curante: str = None,
    stato: str = None
) -> Optional[Dict[str, Any]]:
    """
    Aggiorna un paziente esistente.

    Args:
        patient_id: ID del paziente da aggiornare
        nome: Nuovo nome (opzionale)
        cognome: Nuovo cognome (opzionale)
        reparto: Nuovo reparto (opzionale)
        medico_curante: Nuovo medico (opzionale)
        stato: Nuovo stato (opzionale)

    Returns:
        Il paziente aggiornato o None se non trovato
    """
    updates = []
    params = []

    if nome is not None:
        updates.append("nome = %s")
        params.append(nome)
    if cognome is not None:
        updates.append("cognome = %s")
        params.append(cognome)
    if reparto is not None:
        updates.append("reparto = %s")
        params.append(reparto)
    if medico_curante is not None:
        updates.append("medico_curante = %s")
        params.append(medico_curante if medico_curante else None)
    if stato is not None:
        updates.append("stato = %s")
        params.append(stato)

    if not updates:
        return get_patient(patient_id)

    updates.append("updated_at = CURRENT_TIMESTAMP")
    params.append(patient_id)

    query = f"""
        UPDATE patients
        SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, nome, cognome, codice_fiscale, reparto, medico_curante, stato, created_at, updated_at
    """

    with get_db_cursor(commit=True) as cur:
        cur.execute(query, params)
        result = cur.fetchone()
        return dict(result) if result else None


def delete_patient(patient_id: str) -> bool:
    """
    Elimina un paziente.

    ATTENZIONE: Elimina anche le cartelle cliniche associate (CASCADE).

    Args:
        patient_id: ID del paziente da eliminare

    Returns:
        True se eliminato, False se non trovato
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            DELETE FROM patients
            WHERE id = %s
            RETURNING id
        """, (patient_id,))
        result = cur.fetchone()
        return result is not None


def assign_patient_to_user(user_id: str, patient_id: str) -> bool:
    """
    Assegna un paziente a un utente (medico/infermiere).

    Args:
        user_id: ID dell'utente
        patient_id: ID del paziente

    Returns:
        True se assegnato, False se già assegnato o errore
    """
    with get_db_cursor(commit=True) as cur:
        try:
            cur.execute("""
                INSERT INTO user_assigned_patients (user_id, patient_id)
                VALUES (%s, %s)
                ON CONFLICT (user_id, patient_id) DO NOTHING
                RETURNING user_id
            """, (user_id, patient_id))
            result = cur.fetchone()
            return result is not None
        except Exception as e:
            logger.error(f"Errore assegnazione paziente: {e}")
            return False


def unassign_patient_from_user(user_id: str, patient_id: str) -> bool:
    """
    Rimuove l'assegnazione di un paziente da un utente.

    Args:
        user_id: ID dell'utente
        patient_id: ID del paziente

    Returns:
        True se rimosso, False se non esisteva
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            DELETE FROM user_assigned_patients
            WHERE user_id = %s AND patient_id = %s
            RETURNING user_id
        """, (user_id, patient_id))
        result = cur.fetchone()
        return result is not None


def get_patient_assignments(patient_id: str) -> List[Dict[str, Any]]:
    """
    Recupera tutti gli utenti assegnati a un paziente.

    Args:
        patient_id: ID del paziente

    Returns:
        Lista di utenti assegnati
    """
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT u.id, u.nome, u.role, u.reparto, uap.assigned_at
            FROM user_assigned_patients uap
            JOIN users u ON uap.user_id = u.id
            WHERE uap.patient_id = %s
            ORDER BY uap.assigned_at DESC
        """, (patient_id,))
        return [dict(row) for row in cur.fetchall()]


def set_user_assigned_patients(user_id: str, patient_ids: List[str]) -> bool:
    """
    Sostituisce integralmente i pazienti assegnati a un utente.

    Args:
        user_id: ID utente
        patient_ids: Lista IDs paziente da assegnare

    Returns:
        True se operazione completata, False su errore/validazione
    """
    cleaned_ids = [pid.strip() for pid in (patient_ids or []) if pid and pid.strip()]
    unique_ids = list(dict.fromkeys(cleaned_ids))

    with get_db_cursor(commit=True) as cur:
        try:
            # Verifica esistenza pazienti richiesti prima del replace.
            if unique_ids:
                cur.execute("""
                    SELECT id
                    FROM patients
                    WHERE id = ANY(%s)
                """, (unique_ids,))
                existing = {row['id'] for row in cur.fetchall()}
                if len(existing) != len(unique_ids):
                    missing = sorted(set(unique_ids) - existing)
                    logger.error(f"Errore set assegnazioni utente {user_id}: pazienti non trovati {missing}")
                    return False

            # Replace completo assegnazioni utente.
            cur.execute("""
                DELETE FROM user_assigned_patients
                WHERE user_id = %s
            """, (user_id,))

            for patient_id in unique_ids:
                cur.execute("""
                    INSERT INTO user_assigned_patients (user_id, patient_id)
                    VALUES (%s, %s)
                    ON CONFLICT (user_id, patient_id) DO NOTHING
                """, (user_id, patient_id))

            return True
        except Exception as e:
            logger.error(f"Errore set assegnazioni utente: {e}")
            return False


def search_patients(query: str, reparto: str = None, stato: str = None) -> List[Dict[str, Any]]:
    """
    Cerca pazienti per nome, cognome o codice fiscale.

    Args:
        query: Stringa di ricerca
        reparto: Filtra per reparto (opzionale)
        stato: Filtra per stato (opzionale)

    Returns:
        Lista di pazienti trovati
    """
    search_term = f"%{query.lower()}%"
    params = [search_term, search_term, search_term]

    sql = """
        SELECT * FROM v_patients_complete
        WHERE (LOWER(nome) LIKE %s OR LOWER(cognome) LIKE %s OR LOWER(codice_fiscale) LIKE %s)
    """

    if reparto:
        sql += " AND reparto = %s"
        params.append(reparto)

    if stato:
        sql += " AND stato = %s"
        params.append(stato)

    sql += " ORDER BY cognome, nome"

    with get_db_cursor() as cur:
        cur.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]


# ============================================
# FUNZIONI CARTELLE CLINICHE (CRUD)
# ============================================

def get_medical_record(patient_id: str) -> Optional[Dict[str, Any]]:
    """Recupera l'ultima cartella clinica di un paziente."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                id,
                patient_id,
                record_type,
                diagnosi,
                terapia,
                note,
                confidential,
                created_by,
                updated_by,
                created_at,
                updated_at
            FROM medical_records
            WHERE patient_id = %s
            ORDER BY created_at DESC
            LIMIT 1
        """, (patient_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def get_medical_record_by_id(record_id: int) -> Optional[Dict[str, Any]]:
    """Recupera una cartella clinica per ID."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                mr.id,
                mr.patient_id,
                mr.record_type,
                mr.diagnosi,
                mr.terapia,
                mr.note,
                mr.confidential,
                mr.created_by,
                mr.updated_by,
                mr.created_at,
                mr.updated_at,
                p.nome as patient_nome,
                p.reparto as patient_reparto
            FROM medical_records mr
            JOIN patients p ON mr.patient_id = p.id
            WHERE mr.id = %s
        """, (record_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def get_all_medical_records(patient_id: str) -> List[Dict[str, Any]]:
    """Recupera tutte le cartelle cliniche di un paziente."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                id,
                patient_id,
                record_type,
                diagnosi,
                terapia,
                note,
                confidential,
                created_by,
                updated_by,
                created_at,
                updated_at
            FROM medical_records
            WHERE patient_id = %s
            ORDER BY created_at DESC
        """, (patient_id,))
        return [dict(row) for row in cur.fetchall()]


def create_medical_record(
    patient_id: str,
    diagnosi: str,
    terapia: str = None,
    note: str = None,
    record_type: str = 'generale',
    confidential: bool = False,
    created_by: str = None
) -> Optional[Dict[str, Any]]:
    """
    Crea una nuova cartella clinica.

    Args:
        patient_id: ID del paziente
        diagnosi: Diagnosi
        terapia: Terapia prescritta
        note: Note aggiuntive
        record_type: Tipo record (generale, visita, esame, referto)
        confidential: Se contiene dati sensibili
        created_by: ID utente che crea

    Returns:
        La cartella creata o None se errore
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO medical_records
                (patient_id, record_type, diagnosi, terapia, note, confidential, created_by, updated_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, patient_id, record_type, diagnosi, terapia, note,
                      confidential, created_by, updated_by, created_at, updated_at
        """, (patient_id, record_type, diagnosi, terapia, note, confidential, created_by, created_by))
        result = cur.fetchone()
        return dict(result) if result else None


def update_medical_record(
    record_id: int,
    diagnosi: str = None,
    terapia: str = None,
    note: str = None,
    record_type: str = None,
    confidential: bool = None,
    updated_by: str = None
) -> Optional[Dict[str, Any]]:
    """
    Aggiorna una cartella clinica esistente.

    Args:
        record_id: ID della cartella
        diagnosi: Nuova diagnosi (opzionale)
        terapia: Nuova terapia (opzionale)
        note: Nuove note (opzionale)
        record_type: Nuovo tipo (opzionale)
        confidential: Nuovo stato confidential (opzionale)
        updated_by: ID utente che modifica

    Returns:
        La cartella aggiornata o None se non trovata
    """
    # Costruisci query dinamica solo per campi forniti
    updates = []
    params = []

    if diagnosi is not None:
        updates.append("diagnosi = %s")
        params.append(diagnosi)
    if terapia is not None:
        updates.append("terapia = %s")
        params.append(terapia)
    if note is not None:
        updates.append("note = %s")
        params.append(note)
    if record_type is not None:
        updates.append("record_type = %s")
        params.append(record_type)
    if confidential is not None:
        updates.append("confidential = %s")
        params.append(confidential)
    if updated_by is not None:
        updates.append("updated_by = %s")
        params.append(updated_by)

    if not updates:
        return get_medical_record_by_id(record_id)

    updates.append("updated_at = CURRENT_TIMESTAMP")
    params.append(record_id)

    query = f"""
        UPDATE medical_records
        SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, patient_id, record_type, diagnosi, terapia, note,
                  confidential, created_by, updated_by, created_at, updated_at
    """

    with get_db_cursor(commit=True) as cur:
        cur.execute(query, params)
        result = cur.fetchone()
        return dict(result) if result else None


def delete_medical_record(record_id: int) -> bool:
    """
    Elimina una cartella clinica.

    Args:
        record_id: ID della cartella da eliminare

    Returns:
        True se eliminata, False se non trovata
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            DELETE FROM medical_records
            WHERE id = %s
            RETURNING id
        """, (record_id,))
        result = cur.fetchone()
        return result is not None


def get_medical_records_by_reparto(reparto: str) -> List[Dict[str, Any]]:
    """Recupera cartelle cliniche per reparto."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                mr.id,
                mr.patient_id,
                mr.record_type,
                mr.diagnosi,
                mr.terapia,
                mr.confidential,
                mr.created_at,
                mr.updated_at,
                p.nome as patient_nome,
                p.reparto
            FROM medical_records mr
            JOIN patients p ON mr.patient_id = p.id
            WHERE p.reparto = %s
            ORDER BY mr.updated_at DESC
        """, (reparto,))
        return [dict(row) for row in cur.fetchall()]


# ============================================
# FUNZIONI DOCUMENTI PAZIENTE
# ============================================

def create_patient_document(
    patient_id: str,
    medical_record_id: int,
    original_filename: str,
    stored_filename: str,
    mime_type: str,
    file_size_bytes: int,
    storage_path: str,
    uploaded_by: str
) -> Optional[Dict[str, Any]]:
    """Registra metadati di un documento paziente."""
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO patient_documents (
                patient_id,
                medical_record_id,
                original_filename,
                stored_filename,
                mime_type,
                file_size_bytes,
                storage_path,
                uploaded_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, patient_id, medical_record_id, original_filename, stored_filename, mime_type,
                      file_size_bytes, uploaded_by, created_at
        """, (
            patient_id,
            medical_record_id,
            original_filename,
            stored_filename,
            mime_type,
            file_size_bytes,
            storage_path,
            uploaded_by
        ))
        result = cur.fetchone()
        return dict(result) if result else None


def get_documents_by_medical_record(record_id: int) -> List[Dict[str, Any]]:
    """Lista documenti associati a una specifica cartella clinica."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                id, patient_id, medical_record_id, original_filename, stored_filename,
                mime_type, file_size_bytes, uploaded_by, created_at
            FROM patient_documents
            WHERE medical_record_id = %s
            ORDER BY created_at DESC
        """, (record_id,))
        return [dict(row) for row in cur.fetchall()]


def get_patient_document(document_id: int) -> Optional[Dict[str, Any]]:
    """Recupera metadati documento per ID."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                id, patient_id, medical_record_id, original_filename, stored_filename,
                mime_type, file_size_bytes, storage_path, uploaded_by, created_at
            FROM patient_documents
            WHERE id = %s
        """, (document_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def delete_patient_document(document_id: int) -> Optional[Dict[str, Any]]:
    """
    Elimina metadati documento e restituisce il record eliminato
    (utile per rimuovere anche il file dal filesystem).
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            DELETE FROM patient_documents
            WHERE id = %s
            RETURNING id, patient_id, storage_path, original_filename
        """, (document_id,))
        result = cur.fetchone()
        return dict(result) if result else None


# ============================================
# FUNZIONI TURNI
# ============================================

def is_user_on_shift(user_id: str) -> bool:
    """Verifica se l'utente è attualmente in turno."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT EXISTS(
                SELECT 1 FROM shifts
                WHERE user_id = %s
                  AND active = true
                  AND shift_start <= NOW()
                  AND shift_end >= NOW()
            ) as on_shift
        """, (user_id,))
        result = cur.fetchone()
        return result['on_shift'] if result else False


def get_user_current_shift(user_id: str) -> Optional[Dict[str, Any]]:
    """Recupera il turno corrente dell'utente."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, user_id, reparto, shift_start, shift_end
            FROM shifts
            WHERE user_id = %s
              AND active = true
              AND shift_start <= NOW()
              AND shift_end >= NOW()
            ORDER BY shift_start DESC
            LIMIT 1
        """, (user_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def get_user_latest_shift(user_id: str) -> Optional[Dict[str, Any]]:
    """Recupera l'ultimo turno configurato per l'utente."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, user_id, reparto, shift_start, shift_end, active
            FROM shifts
            WHERE user_id = %s
            ORDER BY shift_start DESC
            LIMIT 1
        """, (user_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def set_user_shift_window(
    user_id: str,
    reparto: str,
    start_time_hhmm: str,
    end_time_hhmm: str,
    active: bool = True
) -> Optional[Dict[str, Any]]:
    """
    Imposta una finestra turno per l'utente a partire da oggi.

    Se `end_time_hhmm` <= `start_time_hhmm`, il turno è considerato notturno
    e termina il giorno successivo.
    """
    try:
        start_time = datetime.strptime(start_time_hhmm, "%H:%M").time()
        end_time = datetime.strptime(end_time_hhmm, "%H:%M").time()
    except ValueError:
        logger.error("Formato orario turno non valido, atteso HH:MM")
        return None

    today = datetime.now().date()
    shift_start = datetime.combine(today, start_time)
    shift_end = datetime.combine(today, end_time)
    if shift_end <= shift_start:
        shift_end = shift_end + timedelta(days=1)

    with get_db_cursor(commit=True) as cur:
        # Manteniamo una sola configurazione attiva per utente.
        cur.execute("""
            UPDATE shifts
            SET active = false
            WHERE user_id = %s
              AND active = true
        """, (user_id,))

        cur.execute("""
            INSERT INTO shifts (user_id, reparto, shift_start, shift_end, active)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, user_id, reparto, shift_start, shift_end, active
        """, (user_id, reparto, shift_start, shift_end, active))
        result = cur.fetchone()
        return dict(result) if result else None


# ============================================
# FUNZIONI AUDIT LOG
# ============================================

def log_access_attempt(
    user_id: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    patient_id: Optional[str],
    allowed: bool,
    opa_decision_ms: Optional[int] = None,
    cached: bool = False,
    ip_address: Optional[str] = None,
    request_id: Optional[str] = None,
    metadata: Optional[Dict] = None
) -> int:
    """
    Registra un tentativo di accesso nel log di audit.

    Returns:
        ID del record inserito
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO audit_log (
                user_id, action, resource_type, resource_id,
                patient_id, allowed, opa_decision_ms, cached,
                ip_address, request_id, metadata
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            RETURNING id
        """, (
            user_id, action, resource_type, resource_id,
            patient_id, allowed, opa_decision_ms, cached,
            ip_address, request_id,
            psycopg2.extras.Json(metadata) if metadata else None
        ))
        result = cur.fetchone()
        return result['id']


def get_audit_logs(
    user_id: Optional[str] = None,
    patient_id: Optional[str] = None,
    limit: int = 100
) -> List[Dict[str, Any]]:
    """Recupera log di audit con filtri opzionali."""
    with get_db_cursor() as cur:
        query = "SELECT * FROM audit_log WHERE 1=1"
        params = []

        if user_id:
            query += " AND user_id = %s"
            params.append(user_id)
        if patient_id:
            query += " AND patient_id = %s"
            params.append(patient_id)

        query += " ORDER BY timestamp DESC LIMIT %s"
        params.append(limit)

        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]


def batch_insert_audit_logs(entries: List[Dict[str, Any]]) -> int:
    """
    Inserisce un batch di audit entries nel database.
    Usato dal worker per flush del buffer Redis.

    Args:
        entries: Lista di dict con i campi dell'audit log

    Returns:
        Numero di entries inserite con successo
    """
    if not entries:
        return 0

    inserted = 0
    with get_db_cursor(commit=True) as cur:
        for entry in entries:
            try:
                # Prepara i campi con valori di default
                cur.execute("""
                    INSERT INTO audit_log (
                        timestamp, user_id, action, resource_type, resource_id,
                        patient_id, allowed, opa_decision_ms, cached,
                        ip_address, request_id, metadata
                    ) VALUES (
                        COALESCE(%(timestamp)s::timestamp, CURRENT_TIMESTAMP),
                        %(user_id)s,
                        %(action)s,
                        %(resource_type)s,
                        %(resource_id)s,
                        %(patient_id)s,
                        COALESCE(%(allowed)s, true),
                        %(opa_decision_ms)s,
                        COALESCE(%(cached)s, false),
                        %(ip_address)s,
                        %(request_id)s,
                        %(metadata)s::jsonb
                    )
                """, {
                    'timestamp': entry.get('timestamp'),
                    'user_id': entry.get('user_id'),
                    'action': entry.get('action', 'unknown'),
                    'resource_type': entry.get('resource_type'),
                    'resource_id': entry.get('resource_id'),
                    'patient_id': entry.get('patient_id'),
                    'allowed': entry.get('allowed', True),
                    'opa_decision_ms': entry.get('opa_decision_ms'),
                    'cached': entry.get('cached', False),
                    'ip_address': entry.get('ip_address'),
                    'request_id': entry.get('request_id'),
                    'metadata': json.dumps(entry.get('metadata')) if entry.get('metadata') else None
                })
                inserted += 1
            except Exception as e:
                logger.error(f"Errore inserimento audit entry: {e}")
                # Continua con le altre entries

    if inserted > 0:
        logger.info(f"Inserite {inserted}/{len(entries)} audit entries nel database")

    return inserted


# ============================================
# FUNZIONI API KEYS
# ============================================

# Scopes disponibili per API keys
API_KEY_SCOPES = [
    'read:patients',
    'write:patients',
    'read:records',
    'write:records',
    'read:users',
    'admin'
]


def create_api_key(
    name: str,
    key_hash: str,
    key_prefix: str,
    created_by: str,
    description: Optional[str] = None,
    scopes: Optional[List[str]] = None,
    allowed_ips: Optional[List[str]] = None,
    expires_at: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Crea una nuova API key.

    Args:
        name: Nome descrittivo della chiave
        key_hash: Hash SHA-256 della chiave
        key_prefix: Primi caratteri per identificazione
        created_by: User ID di chi crea la chiave
        description: Descrizione opzionale
        scopes: Lista di permessi
        allowed_ips: Lista IP consentiti
        expires_at: Data scadenza (ISO format)

    Returns:
        Dict con dati della chiave creata
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO api_keys (
                name, key_hash, key_prefix, created_by,
                description, scopes, allowed_ips, expires_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, name, key_prefix, description, scopes,
                      allowed_ips, active, expires_at, created_at
        """, (
            name, key_hash, key_prefix, created_by,
            description, scopes or [], allowed_ips, expires_at
        ))
        row = cur.fetchone()
        return dict(row) if row else None


def get_api_key_by_hash(key_hash: str) -> Optional[Dict[str, Any]]:
    """
    Recupera una API key tramite hash.
    Usato per autenticazione.

    Returns:
        Dict con dati chiave o None se non trovata/non valida
    """
    with get_db_cursor(commit=True) as cur:
        # Aggiorna last_used e use_count
        cur.execute("""
            UPDATE api_keys
            SET last_used_at = CURRENT_TIMESTAMP,
                use_count = use_count + 1
            WHERE key_hash = %s
              AND active = true
              AND (expires_at IS NULL OR expires_at > CURRENT_TIMESTAMP)
            RETURNING id, name, key_prefix, scopes, allowed_ips,
                      created_by, active, expires_at, last_used_at, use_count
        """, (key_hash,))
        row = cur.fetchone()
        return dict(row) if row else None


def get_api_key(key_id: int) -> Optional[Dict[str, Any]]:
    """Recupera una API key per ID."""
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT id, name, key_prefix, description, scopes,
                   allowed_ips, active, expires_at, last_used_at,
                   use_count, created_by, created_at, updated_at
            FROM api_keys
            WHERE id = %s
        """, (key_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def get_all_api_keys(include_inactive: bool = False) -> List[Dict[str, Any]]:
    """Lista tutte le API keys."""
    with get_db_cursor() as cur:
        query = """
            SELECT ak.id, ak.name, ak.key_prefix, ak.description, ak.scopes,
                   ak.allowed_ips, ak.active, ak.expires_at, ak.last_used_at,
                   ak.use_count, ak.created_by, u.nome as created_by_name,
                   ak.created_at, ak.updated_at
            FROM api_keys ak
            LEFT JOIN users u ON ak.created_by = u.id
        """
        if not include_inactive:
            query += " WHERE ak.active = true"
        query += " ORDER BY ak.created_at DESC"

        cur.execute(query)
        return [dict(row) for row in cur.fetchall()]


def update_api_key(
    key_id: int,
    name: Optional[str] = None,
    description: Optional[str] = None,
    scopes: Optional[List[str]] = None,
    allowed_ips: Optional[List[str]] = None,
    active: Optional[bool] = None,
    expires_at: Optional[str] = None
) -> bool:
    """Aggiorna una API key."""
    updates = []
    params = []

    if name is not None:
        updates.append("name = %s")
        params.append(name)
    if description is not None:
        updates.append("description = %s")
        params.append(description)
    if scopes is not None:
        updates.append("scopes = %s")
        params.append(scopes)
    if allowed_ips is not None:
        updates.append("allowed_ips = %s")
        params.append(allowed_ips)
    if active is not None:
        updates.append("active = %s")
        params.append(active)
    if expires_at is not None:
        updates.append("expires_at = %s")
        params.append(expires_at if expires_at else None)

    if not updates:
        return False

    params.append(key_id)

    with get_db_cursor(commit=True) as cur:
        cur.execute(f"""
            UPDATE api_keys
            SET {', '.join(updates)}
            WHERE id = %s
        """, params)
        return cur.rowcount > 0


def revoke_api_key(key_id: int) -> bool:
    """Revoca (disattiva) una API key."""
    return update_api_key(key_id, active=False)


def delete_api_key(key_id: int) -> bool:
    """Elimina definitivamente una API key."""
    with get_db_cursor(commit=True) as cur:
        cur.execute("DELETE FROM api_keys WHERE id = %s", (key_id,))
        return cur.rowcount > 0


# ============================================
# FUNZIONI PER EXPORT BUNDLE OPA
# ============================================

def export_users_for_bundle() -> Dict[str, Any]:
    """Esporta utenti nel formato richiesto da OPA bundle."""
    users = get_all_users()
    return {
        "users": {u['id']: u for u in users}
    }


def export_patients_for_bundle() -> List[Dict[str, Any]]:
    """Esporta pazienti nel formato richiesto da OPA bundle."""
    return get_all_patients()


# ============================================
# FUNZIONI AUTENTICAZIONE
# ============================================

def get_user_for_auth(user_id: str) -> Optional[Dict[str, Any]]:
    """
    Recupera un utente con password hash per autenticazione.

    Args:
        user_id: ID dell'utente

    Returns:
        Dict con dati utente incluso password_hash, o None
    """
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                u.id,
                u.nome,
                u.password_hash,
                u.role,
                u.reparto,
                u.patient_id,
                u.active,
                COALESCE(
                    array_agg(DISTINCT s.specialization)
                    FILTER (WHERE s.specialization IS NOT NULL),
                    '{}'
                ) as specializzazioni,
                COALESCE(
                    array_agg(DISTINCT p.patient_id)
                    FILTER (WHERE p.patient_id IS NOT NULL),
                    '{}'
                ) as assigned_patients
            FROM users u
            LEFT JOIN user_specializations s ON u.id = s.user_id
            LEFT JOIN user_assigned_patients p ON u.id = p.user_id
            WHERE u.id = %s
            GROUP BY u.id, u.nome, u.password_hash, u.role, u.reparto, u.patient_id, u.active
        """, (user_id,))
        result = cur.fetchone()
        return dict(result) if result else None


def update_user_password(user_id: str, password_hash: str) -> bool:
    """
    Aggiorna la password di un utente.

    Args:
        user_id: ID dell'utente
        password_hash: Nuovo hash bcrypt della password

    Returns:
        True se aggiornato, False se utente non trovato
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE users
            SET password_hash = %s, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND active = true
            RETURNING id
        """, (password_hash, user_id))
        result = cur.fetchone()
        return result is not None


# ============================================
# CRUD UTENTI (Admin)
# ============================================

# Costanti per i valori disponibili
AVAILABLE_ROLES = ['medico', 'infermiere', 'amministrativo', 'admin']
AVAILABLE_REPARTI = ['cardiologia', 'neurologia', 'ortopedia', 'psichiatria', 'oncologia', 'accettazione']
AVAILABLE_SPECIALIZATIONS = ['cardiologo', 'neurologo', 'ortopedico', 'psichiatra', 'oncologo', 'infettivologo', 'genetista', 'tossicologo']


def get_available_roles() -> List[str]:
    """Restituisce i ruoli disponibili."""
    return AVAILABLE_ROLES.copy()


def get_available_reparti() -> List[str]:
    """Restituisce i reparti disponibili."""
    return AVAILABLE_REPARTI.copy()


def get_available_specializations() -> List[str]:
    """Restituisce le specializzazioni disponibili."""
    return AVAILABLE_SPECIALIZATIONS.copy()


def create_user(
    user_id: str,
    nome: str,
    password_hash: str,
    role: str,
    reparto: str = None,
    specializations: List[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Crea un nuovo utente.

    Args:
        user_id: ID univoco dell'utente (es. dr_nuovo)
        nome: Nome completo
        password_hash: Hash bcrypt della password
        role: Ruolo (medico, infermiere, amministrativo, admin)
        reparto: Reparto di appartenenza (obbligatorio per medico/infermiere)
        specializations: Lista di specializzazioni (solo per medici)

    Returns:
        Dict con dati utente creato, o None se errore
    """
    with get_db_cursor(commit=True) as cur:
        try:
            # Crea utente
            cur.execute("""
                INSERT INTO users (id, nome, password_hash, role, reparto, active)
                VALUES (%s, %s, %s, %s, %s, true)
                RETURNING id, nome, role, reparto, active, created_at, updated_at
            """, (user_id, nome, password_hash, role, reparto))
            result = cur.fetchone()

            if not result:
                return None

            user = dict(result)

            # Aggiungi specializzazioni se medico
            if specializations and role == 'medico':
                for spec in specializations:
                    cur.execute("""
                        INSERT INTO user_specializations (user_id, specialization)
                        VALUES (%s, %s)
                        ON CONFLICT DO NOTHING
                    """, (user_id, spec))
                user['specializzazioni'] = specializations
            else:
                user['specializzazioni'] = []

            user['assigned_patients'] = []
            return user

        except Exception as e:
            logger.error(f"Errore creazione utente: {e}")
            return None


def update_user(
    user_id: str,
    nome: str = None,
    role: str = None,
    reparto: str = None,
    active: bool = None
) -> Optional[Dict[str, Any]]:
    """
    Aggiorna un utente esistente.

    Args:
        user_id: ID dell'utente da aggiornare
        nome: Nuovo nome (opzionale)
        role: Nuovo ruolo (opzionale)
        reparto: Nuovo reparto (opzionale)
        active: Stato attivo/inattivo (opzionale)

    Returns:
        Dict con dati utente aggiornato, o None se non trovato
    """
    updates = []
    params = []

    if nome is not None:
        updates.append("nome = %s")
        params.append(nome)

    if role is not None:
        updates.append("role = %s")
        params.append(role)

    if reparto is not None:
        updates.append("reparto = %s")
        params.append(reparto)

    if active is not None:
        updates.append("active = %s")
        params.append(active)

    if not updates:
        return get_user(user_id)

    updates.append("updated_at = CURRENT_TIMESTAMP")
    params.append(user_id)

    query = f"""
        UPDATE users
        SET {", ".join(updates)}
        WHERE id = %s
        RETURNING id, nome, role, reparto, active, created_at, updated_at
    """

    with get_db_cursor(commit=True) as cur:
        try:
            cur.execute(query, params)
            result = cur.fetchone()
            if result:
                user = dict(result)
                # Recupera specializzazioni e pazienti assegnati
                full_user = get_user(user_id)
                if full_user:
                    user['specializzazioni'] = full_user.get('specializzazioni', [])
                    user['assigned_patients'] = full_user.get('assigned_patients', [])
                return user
            return None
        except Exception as e:
            logger.error(f"Errore aggiornamento utente: {e}")
            return None


def delete_user(user_id: str) -> bool:
    """
    Disattiva un utente (soft delete).

    L'utente non viene eliminato ma impostato come inactive.
    Questo mantiene l'integrità referenziale e lo storico audit.

    Args:
        user_id: ID dell'utente da disattivare

    Returns:
        True se disattivato, False se non trovato
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE users
            SET active = false, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND active = true
            RETURNING id
        """, (user_id,))
        result = cur.fetchone()
        return result is not None


def reactivate_user(user_id: str) -> bool:
    """
    Riattiva un utente precedentemente disattivato.

    Args:
        user_id: ID dell'utente da riattivare

    Returns:
        True se riattivato, False se non trovato
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE users
            SET active = true, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND active = false
            RETURNING id
        """, (user_id,))
        result = cur.fetchone()
        return result is not None


def add_user_specialization(user_id: str, specialization: str) -> bool:
    """
    Aggiunge una specializzazione a un utente.

    Args:
        user_id: ID dell'utente
        specialization: Specializzazione da aggiungere

    Returns:
        True se aggiunta, False se errore o già esistente
    """
    with get_db_cursor(commit=True) as cur:
        try:
            cur.execute("""
                INSERT INTO user_specializations (user_id, specialization)
                VALUES (%s, %s)
                ON CONFLICT DO NOTHING
                RETURNING user_id
            """, (user_id, specialization))
            return True
        except Exception as e:
            logger.error(f"Errore aggiunta specializzazione: {e}")
            return False


def remove_user_specialization(user_id: str, specialization: str) -> bool:
    """
    Rimuove una specializzazione da un utente.

    Args:
        user_id: ID dell'utente
        specialization: Specializzazione da rimuovere

    Returns:
        True se rimossa, False se non esistente
    """
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            DELETE FROM user_specializations
            WHERE user_id = %s AND specialization = %s
            RETURNING user_id
        """, (user_id, specialization))
        result = cur.fetchone()
        return result is not None


def set_user_specializations(user_id: str, specializations: List[str]) -> bool:
    """
    Imposta le specializzazioni di un utente (sostituisce le esistenti).

    Args:
        user_id: ID dell'utente
        specializations: Lista delle nuove specializzazioni

    Returns:
        True se aggiornate, False se errore
    """
    with get_db_cursor(commit=True) as cur:
        try:
            # Rimuovi tutte le specializzazioni esistenti
            cur.execute("""
                DELETE FROM user_specializations
                WHERE user_id = %s
            """, (user_id,))

            # Aggiungi le nuove
            for spec in specializations:
                cur.execute("""
                    INSERT INTO user_specializations (user_id, specialization)
                    VALUES (%s, %s)
                """, (user_id, spec))

            return True
        except Exception as e:
            logger.error(f"Errore impostazione specializzazioni: {e}")
            return False


def get_all_users_including_inactive() -> List[Dict[str, Any]]:
    """
    Recupera tutti gli utenti, inclusi quelli inattivi.

    Returns:
        Lista di tutti gli utenti con relative informazioni
    """
    with get_db_cursor() as cur:
        cur.execute("""
            SELECT
                u.id,
                u.nome,
                u.role,
                u.reparto,
                u.patient_id,
                u.active,
                u.created_at,
                u.updated_at,
                COALESCE(
                    array_agg(DISTINCT s.specialization)
                    FILTER (WHERE s.specialization IS NOT NULL),
                    '{}'
                ) as specializzazioni,
                COALESCE(
                    array_agg(DISTINCT p.patient_id)
                    FILTER (WHERE p.patient_id IS NOT NULL),
                    '{}'
                ) as assigned_patients
            FROM users u
            LEFT JOIN user_specializations s ON u.id = s.user_id
            LEFT JOIN user_assigned_patients p ON u.id = p.user_id
            GROUP BY u.id, u.nome, u.role, u.reparto, u.patient_id, u.active, u.created_at, u.updated_at
            ORDER BY u.role, u.nome
        """)
        return [dict(row) for row in cur.fetchall()]


# ============================================
# HEALTH CHECK
# ============================================

def health_check() -> Dict[str, Any]:
    """Verifica la connessione al database."""
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT 1")
            return {"status": "healthy", "database": "connected"}
    except Exception as e:
        return {"status": "unhealthy", "database": str(e)}
