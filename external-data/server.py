"""
External Data Service per OPA Healthcare Authorization
======================================================

Fornisce dati real-time che cambiano frequentemente:
- Turni del personale
- Stato pazienti (critico, stabile, etc.)
- Override di emergenza

Questi dati NON sono nel bundle OPA perché cambiano troppo
frequentemente. OPA li interroga via http.send.
"""

import os
import logging
from datetime import datetime
from functools import wraps

import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, jsonify, request

# Configurazione logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configurazione database
DATABASE_CONFIG = {
    'host': os.getenv('POSTGRES_HOST', 'postgres'),
    'port': int(os.getenv('POSTGRES_PORT', 5432)),
    'database': os.getenv('POSTGRES_DB', 'healthcare'),
    'user': os.getenv('POSTGRES_USER', 'healthcare_user'),
    'password': os.getenv('POSTGRES_PASSWORD', 'healthcare_secret')
}

app = Flask(__name__)


def get_db_connection():
    """Crea una connessione PostgreSQL."""
    return psycopg2.connect(**DATABASE_CONFIG)


def handle_db_errors(f):
    """Decorator per gestire errori database."""
    @wraps(f)
    def decorated(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except psycopg2.Error as e:
            logger.error(f"Database error: {e}")
            return jsonify({"error": "Database error", "details": str(e)}), 500
    return decorated


# ============================================
# HEALTH CHECK
# ============================================

@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.close()
        conn.close()
        return jsonify({
            "status": "healthy",
            "service": "external-data",
            "database": "connected",
            "timestamp": datetime.now().isoformat()
        })
    except Exception as e:
        return jsonify({
            "status": "unhealthy",
            "error": str(e)
        }), 500


# ============================================
# ENDPOINT TURNI
# ============================================

@app.route('/shifts/<user_id>/active', methods=['GET'])
@handle_db_errors
def get_active_shift(user_id):
    """
    Verifica se l'utente è attualmente in turno.

    Chiamato da OPA via http.send per decisioni real-time.

    Returns:
        {
            "user_id": "dr_rossi",
            "on_shift": true,
            "reparto": "cardiologia",
            "shift_start": "2024-01-15T08:00:00",
            "shift_end": "2024-01-15T16:00:00"
        }
    """
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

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

    shift = cur.fetchone()
    cur.close()
    conn.close()

    if shift:
        return jsonify({
            "user_id": user_id,
            "on_shift": True,
            "shift_id": shift['id'],
            "reparto": shift['reparto'],
            "shift_start": shift['shift_start'].isoformat(),
            "shift_end": shift['shift_end'].isoformat()
        })

    return jsonify({
        "user_id": user_id,
        "on_shift": False
    })


@app.route('/shifts/<user_id>/all', methods=['GET'])
@handle_db_errors
def get_user_shifts(user_id):
    """Recupera tutti i turni di un utente."""
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

    cur.execute("""
        SELECT id, user_id, reparto, shift_start, shift_end, active
        FROM shifts
        WHERE user_id = %s
        ORDER BY shift_start DESC
        LIMIT 50
    """, (user_id,))

    shifts = cur.fetchall()
    cur.close()
    conn.close()

    return jsonify({
        "user_id": user_id,
        "shifts": [
            {
                "id": s['id'],
                "reparto": s['reparto'],
                "shift_start": s['shift_start'].isoformat(),
                "shift_end": s['shift_end'].isoformat(),
                "active": s['active']
            }
            for s in shifts
        ],
        "count": len(shifts)
    })


@app.route('/shifts/reparto/<reparto>/active', methods=['GET'])
@handle_db_errors
def get_active_shifts_by_reparto(reparto):
    """Recupera tutti gli utenti attualmente in turno in un reparto."""
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

    cur.execute("""
        SELECT s.user_id, u.nome, u.role, s.shift_start, s.shift_end
        FROM shifts s
        JOIN users u ON s.user_id = u.id
        WHERE s.reparto = %s
          AND s.active = true
          AND s.shift_start <= NOW()
          AND s.shift_end >= NOW()
        ORDER BY u.role, u.nome
    """, (reparto,))

    staff = cur.fetchall()
    cur.close()
    conn.close()

    return jsonify({
        "reparto": reparto,
        "staff_on_duty": [
            {
                "user_id": s['user_id'],
                "nome": s['nome'],
                "role": s['role'],
                "shift_start": s['shift_start'].isoformat(),
                "shift_end": s['shift_end'].isoformat()
            }
            for s in staff
        ],
        "count": len(staff)
    })


# ============================================
# ENDPOINT STATO PAZIENTI
# ============================================

@app.route('/patients/<patient_id>/status', methods=['GET'])
@handle_db_errors
def get_patient_status(patient_id):
    """
    Recupera lo stato corrente di un paziente.

    Stati possibili: attivo, dimesso, trasferito, critico

    Returns:
        {
            "patient_id": "P001",
            "status": "attivo",
            "reparto": "cardiologia"
        }
    """
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

    cur.execute("""
        SELECT id, stato, reparto, medico_curante
        FROM patients
        WHERE id = %s
    """, (patient_id,))

    patient = cur.fetchone()
    cur.close()
    conn.close()

    if patient:
        return jsonify({
            "patient_id": patient_id,
            "status": patient['stato'],
            "reparto": patient['reparto'],
            "medico_curante": patient['medico_curante']
        })

    return jsonify({
        "error": "Patient not found",
        "patient_id": patient_id
    }), 404


@app.route('/patients/critical', methods=['GET'])
@handle_db_errors
def get_critical_patients():
    """Recupera tutti i pazienti in stato critico."""
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

    cur.execute("""
        SELECT p.id, p.nome, p.cognome, p.reparto, p.medico_curante, u.nome as medico_nome
        FROM patients p
        LEFT JOIN users u ON p.medico_curante = u.id
        WHERE p.stato = 'critico'
        ORDER BY p.reparto, p.cognome
    """)

    patients = cur.fetchall()
    cur.close()
    conn.close()

    return jsonify({
        "critical_patients": [
            {
                "patient_id": p['id'],
                "nome": p['nome'],
                "cognome": p['cognome'],
                "reparto": p['reparto'],
                "medico_curante": p['medico_curante'],
                "medico_nome": p['medico_nome']
            }
            for p in patients
        ],
        "count": len(patients)
    })


# ============================================
# ENDPOINT EMERGENZE
# ============================================

@app.route('/emergency/check', methods=['POST'])
@handle_db_errors
def check_emergency_access():
    """
    Verifica se è attivo un override di emergenza.

    Usato da OPA per consentire accesso in situazioni critiche
    anche a personale non normalmente autorizzato.

    Request body:
        {
            "user_id": "dr_rossi",
            "patient_id": "P001",
            "reason": "emergenza_cardiaca"
        }
    """
    data = request.get_json() or {}

    user_id = data.get('user_id')
    patient_id = data.get('patient_id')
    reason = data.get('reason', '')

    if not user_id or not patient_id:
        return jsonify({
            "error": "user_id and patient_id required"
        }), 400

    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

    # Verifica se il paziente è in stato critico
    cur.execute("""
        SELECT stato FROM patients WHERE id = %s
    """, (patient_id,))

    patient = cur.fetchone()

    # Verifica se l'utente è personale medico
    cur.execute("""
        SELECT role FROM users WHERE id = %s AND active = true
    """, (user_id,))

    user = cur.fetchone()

    cur.close()
    conn.close()

    if not patient:
        return jsonify({
            "emergency_access": False,
            "reason": "Patient not found"
        }), 404

    if not user:
        return jsonify({
            "emergency_access": False,
            "reason": "User not found or inactive"
        }), 404

    # Consenti accesso di emergenza se:
    # 1. Il paziente è in stato critico
    # 2. L'utente è personale medico (medico o infermiere)
    is_critical = patient['stato'] == 'critico'
    is_medical_staff = user['role'] in ['medico', 'infermiere']

    emergency_access = is_critical and is_medical_staff

    logger.info(f"Emergency check: user={user_id}, patient={patient_id}, "
               f"critical={is_critical}, medical_staff={is_medical_staff}, "
               f"access={emergency_access}")

    return jsonify({
        "emergency_access": emergency_access,
        "user_id": user_id,
        "patient_id": patient_id,
        "patient_status": patient['stato'],
        "user_role": user['role'],
        "reason": "Emergency access granted" if emergency_access else "No emergency condition"
    })


# ============================================
# ENDPOINT DEBUG/ADMIN
# ============================================

@app.route('/debug/now', methods=['GET'])
def get_current_time():
    """Ritorna l'ora corrente del server (per debug)."""
    return jsonify({
        "server_time": datetime.now().isoformat(),
        "utc_time": datetime.utcnow().isoformat()
    })


# ============================================
# MAIN
# ============================================

if __name__ == '__main__':
    logger.info("=" * 50)
    logger.info("External Data Service - Healthcare Authorization")
    logger.info("=" * 50)
    logger.info(f"Database: {DATABASE_CONFIG['host']}:{DATABASE_CONFIG['port']}")
    logger.info("=" * 50)

    app.run(host='0.0.0.0', port=5001, debug=False)
