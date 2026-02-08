"""
Healthcare API Server con integrazione OPA - Enterprise Edition
===============================================================

Server Flask che espone API REST per un sistema sanitario,
utilizzando:
- OPA per le decisioni di autorizzazione
- PostgreSQL per dati persistenti
- Redis per cache decisioni e audit buffer
"""

import os
import uuid
import time
import logging
import atexit
from datetime import datetime
from functools import wraps

import requests
from flask import Flask, request, jsonify, g, render_template, send_file
from flask_cors import CORS
from datetime import timedelta
from werkzeug.utils import secure_filename

# Import moduli locali
from metrics import (
    http_requests_total, http_request_duration_seconds,
    record_auth_attempt, record_opa_decision, record_crud_operation,
    get_metrics
)
from database import (
    init_connection_pool, close_connection_pool,
    get_user, get_user_for_auth, get_patient, get_patients_by_reparto,
    get_patients_by_ids, get_all_patients,
    create_patient, update_patient, delete_patient,
    assign_patient_to_user, unassign_patient_from_user,
    get_patient_assignments, search_patients,
    get_medical_record, get_medical_record_by_id, get_all_medical_records,
    create_medical_record, update_medical_record, delete_medical_record,
    get_medical_records_by_reparto,
    create_patient_document, get_documents_by_medical_record, get_patient_document,
    delete_patient_document,
    health_check as db_health_check
)
from auth import (
    hash_password, verify_password,
    create_tokens, decode_token,
    jwt_required, jwt_refresh_required, role_required,
    get_current_user_id,
    get_token_from_header, get_api_key_from_header,
    verify_api_key, check_api_key_ip, check_api_key_scope
)
from cache import (
    get_redis_client, close_redis_client,
    get_cached_decision, cache_decision,
    buffer_audit_entry, get_cache_stats,
    get_cached_user, cache_user,
    health_check as cache_health_check
)

# ============================================
# CONFIGURAZIONE
# ============================================

OPA_URL = os.getenv("OPA_URL", "http://localhost:8181")
CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() == "true"
CACHE_TTL = int(os.getenv("CACHE_TTL", 300))  # 5 minuti
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "/app/uploads")
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10"))

ALLOWED_DOCUMENT_EXTENSIONS = {"jpg", "jpeg", "png", "pdf", "doc", "docx"}
ALLOWED_DOCUMENT_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
}

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Flask app
app = Flask(__name__)
CORS(app)

# Configurazione sessioni per GUI
app.config['SECRET_KEY'] = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key-change-in-prod')
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)

# Import e registra Blueprint GUI
from web_routes import web_bp
app.register_blueprint(web_bp)


# ============================================
# LIFECYCLE HOOKS
# ============================================

@app.before_request
def before_request():
    """Setup per ogni richiesta."""
    g.request_id = str(uuid.uuid4())
    g.start_time = time.time()


@app.after_request
def after_request(response):
    """Cleanup e logging per ogni richiesta."""
    # Aggiungi request ID alla risposta
    response.headers['X-Request-ID'] = g.get('request_id', 'unknown')

    # Log tempo di risposta e metriche
    if hasattr(g, 'start_time'):
        duration = time.time() - g.start_time
        duration_ms = int(duration * 1000)
        logger.debug(f"Request {g.request_id} completed in {duration_ms}ms")

        # Registra metriche Prometheus
        endpoint = request.endpoint or 'unknown'
        if endpoint.startswith('web.'):
            endpoint = endpoint[4:]

        http_requests_total.labels(
            method=request.method,
            endpoint=endpoint,
            status=response.status_code
        ).inc()

        http_request_duration_seconds.labels(
            method=request.method,
            endpoint=endpoint
        ).observe(duration)

    return response


def init_app():
    """Inizializza connessioni a startup."""
    logger.info("Inizializzazione connessioni...")
    try:
        init_connection_pool()
        get_redis_client()
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        logger.info("Connessioni inizializzate con successo")
    except Exception as e:
        logger.error(f"Errore inizializzazione: {e}")
        raise


def cleanup():
    """Cleanup a shutdown."""
    logger.info("Chiusura connessioni...")
    close_connection_pool()
    close_redis_client()


# Registra cleanup
atexit.register(cleanup)


# ============================================
# ERROR HANDLERS
# ============================================

@app.errorhandler(400)
def bad_request_error(error):
    """Gestisce errori 400 Bad Request."""
    if request.path.startswith('/api/'):
        return jsonify({
            "error": True,
            "code": 400,
            "message": str(error.description) if hasattr(error, 'description') else "Richiesta non valida"
        }), 400
    return render_template('errors/404.html'), 400


@app.errorhandler(401)
def unauthorized_error(error):
    """Gestisce errori 401 Unauthorized."""
    if request.path.startswith('/api/'):
        return jsonify({
            "error": True,
            "code": 401,
            "message": "Autenticazione richiesta"
        }), 401
    return render_template('errors/401.html'), 401


@app.errorhandler(403)
def forbidden_error(error):
    """Gestisce errori 403 Forbidden."""
    if request.path.startswith('/api/'):
        return jsonify({
            "error": True,
            "code": 403,
            "message": "Accesso negato"
        }), 403
    return render_template('errors/403.html'), 403


@app.errorhandler(404)
def not_found_error(error):
    """Gestisce errori 404 Not Found."""
    if request.path.startswith('/api/'):
        return jsonify({
            "error": True,
            "code": 404,
            "message": "Risorsa non trovata"
        }), 404
    return render_template('errors/404.html'), 404


@app.errorhandler(429)
def rate_limit_error(error):
    """Gestisce errori 429 Too Many Requests."""
    if request.path.startswith('/api/'):
        return jsonify({
            "error": True,
            "code": 429,
            "message": "Troppe richieste. Riprova più tardi."
        }), 429
    # Per le pagine web, mostra messaggio flash
    from flask import flash, redirect, url_for
    flash("Troppe richieste. Attendi qualche secondo e riprova.", "warning")
    return redirect(request.referrer or url_for('web.login'))


@app.errorhandler(500)
def internal_error(error):
    """Gestisce errori 500 Internal Server Error."""
    logger.error(f"Internal Server Error: {error}")
    if request.path.startswith('/api/'):
        return jsonify({
            "error": True,
            "code": 500,
            "message": "Errore interno del server"
        }), 500
    return render_template('errors/500.html'), 500


# ============================================
# METRICHE PROMETHEUS
# ============================================

@app.route('/metrics')
def prometheus_metrics():
    """Endpoint per metriche Prometheus."""
    content, content_type = get_metrics()
    return content, 200, {'Content-Type': content_type}


# ============================================
# INTEGRAZIONE OPA CON CACHE
# ============================================

def check_authorization(user_id: str, action: str, resource_type: str,
                        resource_id: str = None, patient_id: str = None,
                        emergency: bool = False) -> dict:
    """
    Verifica l'autorizzazione con OPA, usando cache Redis.

    Args:
        user_id: ID dell'utente
        action: Azione richiesta (read, write, delete, list)
        resource_type: Tipo di risorsa
        resource_id: ID specifico della risorsa
        patient_id: ID del paziente associato
        emergency: Flag emergenza

    Returns:
        dict con 'allowed' (bool), 'reason' (str), 'cached' (bool)
    """
    start_time = time.time()
    cached = False

    # Ottieni dati utente (con cache)
    user = get_cached_user(user_id)
    if not user:
        user = get_user(user_id)
        if user:
            cache_user(user_id, user)

    if not user:
        return {"allowed": False, "reason": "Utente non trovato", "cached": False}

    # Prova cache decisioni (se abilitata e non emergenza)
    if CACHE_ENABLED and not emergency:
        cached_result = get_cached_decision(user_id, action, resource_type, patient_id)
        if cached_result:
            cached_result['cached'] = True
            _log_access(user_id, action, resource_type, patient_id,
                       cached_result['allowed'], 0, True)
            return cached_result

    # Costruisci input per OPA
    opa_input = {
        "input": {
            "user": user,
            "action": action,
            "resource": {
                "type": resource_type,
                "id": resource_id,
                "patient_id": patient_id
            },
            "emergency": emergency,
            "timestamp": datetime.now().isoformat()
        }
    }

    try:
        # Chiama OPA
        response = requests.post(
            f"{OPA_URL}/v1/data/healthcare/rbac/allow",
            json=opa_input,
            timeout=5
        )
        response.raise_for_status()
        result = response.json()

        allowed = result.get("result", False)
        decision_ms = int((time.time() - start_time) * 1000)

        auth_result = {
            "allowed": allowed,
            "reason": "Accesso consentito" if allowed else "Accesso negato dalla policy",
            "cached": False
        }

        # Salva in cache (se non emergenza)
        if CACHE_ENABLED and not emergency:
            cache_decision(user_id, action, resource_type, patient_id,
                          auth_result, CACHE_TTL)

        # Log audit
        _log_access(user_id, action, resource_type, patient_id,
                   allowed, decision_ms, False)

        return auth_result

    except requests.exceptions.RequestException as e:
        logger.error(f"Errore comunicazione con OPA: {e}")
        # Fail-closed: in caso di errore, nega l'accesso
        _log_access(user_id, action, resource_type, patient_id,
                   False, 0, False, error=str(e))
        return {
            "allowed": False,
            "reason": "Errore nel sistema di autorizzazione",
            "cached": False
        }


def check_sensitive_data(user_id: str, resource_type: str, patient_id: str) -> dict:
    """Verifica accesso a dati sensibili."""
    user = get_cached_user(user_id) or get_user(user_id)
    if not user:
        return {"allowed": False, "reason": "Utente non trovato"}

    opa_input = {
        "input": {
            "user": user,
            "resource": {
                "type": resource_type,
                "patient_id": patient_id
            }
        }
    }

    try:
        response = requests.post(
            f"{OPA_URL}/v1/data/healthcare/sensitive_data/allow_sensitive",
            json=opa_input,
            timeout=5
        )
        response.raise_for_status()
        result = response.json()

        return {
            "allowed": result.get("result", False),
            "reason": "Accesso dati sensibili verificato"
        }
    except requests.exceptions.RequestException as e:
        logger.error(f"Errore verifica dati sensibili: {e}")
        return {"allowed": False, "reason": "Errore verifica dati sensibili"}


def _log_access(user_id: str, action: str, resource_type: str,
                patient_id: str, allowed: bool, decision_ms: int,
                cached: bool, error: str = None):
    """Log tentativo di accesso (usa buffer Redis)."""
    entry = {
        "user_id": user_id,
        "action": action,
        "resource_type": resource_type,
        "patient_id": patient_id,
        "allowed": allowed,
        "opa_decision_ms": decision_ms,
        "cached": cached,
        "ip_address": request.remote_addr if request else None,
        "request_id": g.get('request_id') if g else None,
        "error": error
    }

    # Buffer in Redis (flush periodico su PostgreSQL)
    buffer_audit_entry(entry)

    # Log anche su stdout
    logger.info(f"AUDIT: user={user_id} action={action} resource={resource_type} "
               f"patient={patient_id} allowed={allowed} cached={cached} "
               f"decision_ms={decision_ms}")


# ============================================
# DECORATORE AUTORIZZAZIONE
# ============================================

def require_auth(action: str, resource_type: str, api_key_scope: str = None):
    """
    Decoratore per proteggere endpoint con autenticazione + autorizzazione OPA.

    Richiede autenticazione valida (JWT o API Key) prima di verificare
    l'autorizzazione con OPA.

    Args:
        action: Azione da autorizzare (list, read, write, delete)
        resource_type: Tipo di risorsa (pazienti, cartella_clinica, etc.)
        api_key_scope: Scope richiesto per API Key (default: read:<resource_type>)
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user_id = None
            g.auth_type = None

            # 1. Prova autenticazione JWT
            token = get_token_from_header()
            if token:
                payload, error = decode_token(token)
                if not error and payload.get('type') == 'access':
                    user_id = payload['sub']
                    g.current_user = {
                        'user_id': user_id,
                        'role': payload['role']
                    }
                    g.jwt_payload = payload
                    g.auth_type = 'jwt'

            # 2. Se no JWT, prova API Key
            if not user_id:
                api_key = get_api_key_from_header()
                if api_key:
                    api_key_data = verify_api_key(api_key)
                    if api_key_data:
                        # Verifica IP whitelist
                        client_ip = request.remote_addr
                        if not check_api_key_ip(api_key_data, client_ip):
                            return jsonify({
                                'error': 'IP non autorizzato',
                                'message': f'IP {client_ip} non nella whitelist'
                            }), 403

                        # Determina scope richiesto
                        scope = api_key_scope
                        if not scope:
                            # Mappa action a scope
                            action_to_scope = {
                                'list': 'read',
                                'read': 'read',
                                'write': 'write',
                                'create': 'write',
                                'update': 'write',
                                'delete': 'write'
                            }
                            scope_action = action_to_scope.get(action, 'read')
                            # Mappa resource_type a scope resource
                            resource_map = {
                                'pazienti': 'patients',
                                'anagrafica': 'patients',
                                'cartella_clinica': 'records',
                                'dati_sensibili': 'records'
                            }
                            scope_resource = resource_map.get(resource_type, 'patients')
                            scope = f'{scope_action}:{scope_resource}'

                        # Verifica scope
                        if not check_api_key_scope(api_key_data, scope):
                            return jsonify({
                                'error': 'Permesso negato',
                                'message': f'Scope richiesto: {scope}'
                            }), 403

                        # API Key valida - usa created_by come user_id per OPA
                        # Se created_by è null, usa un service account
                        user_id = api_key_data.get('created_by') or 'service_account'
                        g.api_key = api_key_data
                        g.auth_type = 'api_key'
                        g.current_user = {
                            'user_id': user_id,
                            'role': 'api_service'
                        }

            # 3. Se nessuna autenticazione valida, errore
            if not user_id:
                return jsonify({
                    "error": "Autenticazione richiesta",
                    "message": "Fornire JWT token (Authorization: Bearer) o API key (X-API-Key)"
                }), 401

            # 4. Imposta X-User-ID per compatibilità con endpoint che lo leggono
            # (ma non può essere manipolato dall'esterno)
            g.authenticated_user_id = user_id

            # 5. Ottieni patient_id se presente
            patient_id = kwargs.get("patient_id") or request.args.get("patient_id")

            # 6. Flag emergenza (opzionale)
            emergency = request.headers.get("X-Emergency", "").lower() == "true"

            # 7. Verifica autorizzazione OPA
            auth_result = check_authorization(
                user_id=user_id,
                action=action,
                resource_type=resource_type,
                patient_id=patient_id,
                emergency=emergency
            )

            if not auth_result["allowed"]:
                return jsonify({
                    "error": "Accesso negato",
                    "reason": auth_result["reason"]
                }), 403

            # Aggiungi info auth al context
            g.auth_cached = auth_result.get("cached", False)

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def _validate_and_prepare_document(file_obj):
    """Valida file caricato e prepara nome/path di storage."""
    if not file_obj or not file_obj.filename:
        return None, "File mancante"

    filename = secure_filename(file_obj.filename)
    if not filename:
        return None, "Nome file non valido"

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        return None, "Formato non supportato. Consentiti: jpg, jpeg, png, pdf, doc, docx"

    content_type = (file_obj.content_type or "").lower()
    if content_type not in ALLOWED_DOCUMENT_MIME_TYPES:
        return None, "MIME type non supportato"

    file_obj.seek(0, os.SEEK_END)
    file_size = file_obj.tell()
    file_obj.seek(0)

    max_size_bytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size <= 0:
        return None, "File vuoto"
    if file_size > max_size_bytes:
        return None, f"File troppo grande. Massimo {MAX_UPLOAD_SIZE_MB}MB"

    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    storage_path = os.path.join(UPLOAD_DIR, stored_filename)

    return {
        "original_filename": filename,
        "stored_filename": stored_filename,
        "storage_path": storage_path,
        "mime_type": content_type,
        "file_size_bytes": file_size
    }, None


# ============================================
# ENDPOINTS AUTENTICAZIONE JWT
# ============================================

@app.route("/api/auth/login", methods=["POST"])
def api_login():
    """
    Login con username e password.

    Body JSON:
        - user_id: ID utente
        - password: Password

    Returns:
        - access_token: Token JWT per API
        - refresh_token: Token per rinnovare access_token
        - user: Dati utente (senza password)
    """
    data = request.get_json()

    if not data:
        return jsonify({"error": "Body JSON richiesto"}), 400

    user_id = data.get("user_id")
    password = data.get("password")

    if not user_id or not password:
        return jsonify({"error": "user_id e password richiesti"}), 400

    # Recupera utente con password hash
    user = get_user_for_auth(user_id)

    if not user:
        # Usa tempo costante per evitare timing attacks
        verify_password(password, "$2b$12$dummy.hash.for.timing.attack.prevention")
        return jsonify({"error": "Credenziali non valide"}), 401

    if not user.get("active"):
        return jsonify({"error": "Utente disattivato"}), 401

    if not user.get("password_hash"):
        return jsonify({"error": "Password non configurata per questo utente"}), 401

    # Verifica password
    if not verify_password(password, user["password_hash"]):
        # Log tentativo fallito
        buffer_audit_entry({
            "user_id": user_id,
            "action": "login_failed",
            "resource_type": "auth",
            "allowed": False,
            "ip_address": request.remote_addr
        })
        return jsonify({"error": "Credenziali non valide"}), 401

    # Crea token JWT
    tokens = create_tokens(
        user_id=user["id"],
        role=user["role"],
        extra_claims={
            "reparto": user.get("reparto"),
            "nome": user.get("nome")
        }
    )

    # Log login riuscito
    buffer_audit_entry({
        "user_id": user_id,
        "action": "login",
        "resource_type": "auth",
        "allowed": True,
        "ip_address": request.remote_addr
    })

    # Rimuovi password_hash dalla risposta
    user_response = {k: v for k, v in user.items() if k != "password_hash"}

    return jsonify({
        **tokens,
        "user": user_response
    })


@app.route("/api/auth/refresh", methods=["POST"])
@jwt_refresh_required
def api_refresh():
    """
    Rinnova access token usando refresh token.

    Header:
        Authorization: Bearer <refresh_token>

    Returns:
        - access_token: Nuovo token JWT
    """
    user_id = g.refresh_payload["sub"]

    # Verifica che l'utente esista ancora e sia attivo
    user = get_user(user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 401

    # Crea nuovo access token
    tokens = create_tokens(
        user_id=user["id"],
        role=user["role"],
        extra_claims={
            "reparto": user.get("reparto"),
            "nome": user.get("nome")
        }
    )

    return jsonify(tokens)


@app.route("/api/auth/me", methods=["GET"])
@jwt_required
def api_me():
    """
    Ritorna i dati dell'utente autenticato.

    Header:
        Authorization: Bearer <access_token>
    """
    user_id = get_current_user_id()
    user = get_user(user_id)

    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    return jsonify({"user": user})


@app.route("/api/auth/logout", methods=["POST"])
@jwt_required
def api_logout():
    """
    Logout (lato client deve eliminare i token).

    In un sistema più complesso, qui si aggiungerebbe
    il token a una blacklist in Redis.
    """
    user_id = get_current_user_id()

    buffer_audit_entry({
        "user_id": user_id,
        "action": "logout",
        "resource_type": "auth",
        "allowed": True,
        "ip_address": request.remote_addr
    })

    return jsonify({"message": "Logout effettuato"})


# ============================================
# ENDPOINTS API
# ============================================

@app.route("/health", methods=["GET"])
def health():
    """Health check completo."""
    db_status = db_health_check()
    cache_status = cache_health_check()

    # Verifica OPA
    try:
        opa_response = requests.get(f"{OPA_URL}/health", timeout=2)
        opa_status = {"status": "healthy"} if opa_response.ok else {"status": "unhealthy"}
    except Exception as e:
        opa_status = {"status": "unhealthy", "error": str(e)}

    overall_status = "healthy"
    if db_status.get("status") != "healthy":
        overall_status = "degraded"
    if opa_status.get("status") != "healthy":
        overall_status = "unhealthy"

    return jsonify({
        "status": overall_status,
        "timestamp": datetime.now().isoformat(),
        "components": {
            "database": db_status,
            "cache": cache_status,
            "opa": opa_status
        }
    })


@app.route("/api/pazienti", methods=["GET"])
@require_auth(action="list", resource_type="pazienti")
def lista_pazienti():
    """Elenca i pazienti accessibili all'utente."""
    user_id = g.authenticated_user_id
    user = get_cached_user(user_id) or get_user(user_id)

    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # Filtra pazienti in base al ruolo
    if user["role"] == "medico":
        pazienti = get_patients_by_ids(user.get("assigned_patients", []))
    elif user["role"] == "infermiere":
        pazienti = get_patients_by_reparto(user.get("reparto"))
    elif user["role"] in ["amministrativo", "admin"]:
        pazienti = get_all_patients()
    else:
        pazienti = []

    # Rimuovi dati sensibili per ruoli non autorizzati
    if user["role"] == "amministrativo":
        pazienti = [
            {"id": p["id"], "nome": p["nome"], "cognome": p["cognome"]}
            for p in pazienti
        ]

    return jsonify({
        "pazienti": pazienti,
        "count": len(pazienti),
        "cached": g.get('auth_cached', False)
    })


@app.route("/api/pazienti/<patient_id>", methods=["GET"])
@require_auth(action="read", resource_type="anagrafica")
def dettaglio_paziente(patient_id):
    """Ottiene i dettagli anagrafici di un paziente."""
    paziente = get_patient(patient_id)

    if not paziente:
        return jsonify({"error": "Paziente non trovato"}), 404

    return jsonify(paziente)


@app.route("/api/pazienti/<patient_id>/cartella", methods=["GET"])
@require_auth(action="read", resource_type="cartella_clinica")
def cartella_clinica(patient_id):
    """Ottiene la cartella clinica di un paziente."""
    cartella = get_medical_record(patient_id)

    if not cartella:
        return jsonify({"error": "Cartella clinica non trovata"}), 404

    # Converti datetime a stringhe per JSON
    if cartella.get('created_at'):
        cartella['created_at'] = cartella['created_at'].isoformat()
    if cartella.get('updated_at'):
        cartella['updated_at'] = cartella['updated_at'].isoformat()

    return jsonify(cartella)


@app.route("/api/pazienti/<patient_id>/dati-sensibili/<tipo>", methods=["GET"])
@require_auth(action="read", resource_type="anagrafica")
def dati_sensibili(patient_id, tipo):
    """Accede a dati sensibili (psichiatria, HIV, etc.)."""
    user_id = g.authenticated_user_id

    # Verifica autorizzazione per dati sensibili
    auth_result = check_sensitive_data(user_id, tipo, patient_id)

    if not auth_result["allowed"]:
        return jsonify({
            "error": "Accesso negato a dati sensibili",
            "reason": auth_result["reason"],
            "required": f"Specializzazione richiesta per dati di tipo '{tipo}'"
        }), 403

    return jsonify({
        "patient_id": patient_id,
        "tipo": tipo,
        "dati": f"Dati sensibili di tipo {tipo} per paziente {patient_id}",
        "warning": "DATI SENSIBILI - Accesso registrato per audit"
    })


@app.route("/api/auth/verify", methods=["POST"])
def verify_authorization():
    """Endpoint per verificare autorizzazioni senza eseguire azioni."""
    data = request.get_json()

    required_fields = ["user_id", "action", "resource_type"]
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Campi richiesti: user_id, action, resource_type"}), 400

    result = check_authorization(
        user_id=data["user_id"],
        action=data["action"],
        resource_type=data["resource_type"],
        patient_id=data.get("patient_id"),
        emergency=data.get("emergency", False)
    )

    return jsonify(result)


@app.route("/api/stats/cache", methods=["GET"])
@jwt_required
@role_required('admin')
def cache_stats():
    """Statistiche della cache (solo admin)."""
    return jsonify(get_cache_stats())


# ============================================
# CRUD CARTELLE CLINICHE
# ============================================

@app.route("/api/cartelle", methods=["GET"])
@require_auth(action="list", resource_type="cartella_clinica")
def lista_cartelle():
    """
    Elenca le cartelle cliniche accessibili all'utente.

    Query params:
        - patient_id: Filtra per paziente specifico
        - reparto: Filtra per reparto
    """
    user_id = g.authenticated_user_id
    user = get_user(user_id)

    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    patient_id = request.args.get("patient_id")
    reparto = request.args.get("reparto")

    if patient_id:
        # Cartelle di un paziente specifico
        cartelle = get_all_medical_records(patient_id)
    elif reparto:
        # Cartelle per reparto
        cartelle = get_medical_records_by_reparto(reparto)
    elif user["role"] == "medico":
        # Medico: cartelle dei propri pazienti
        cartelle = []
        for pid in user.get("assigned_patients", []):
            cartelle.extend(get_all_medical_records(pid))
    elif user["role"] == "infermiere":
        # Infermiere: cartelle del proprio reparto
        cartelle = get_medical_records_by_reparto(user.get("reparto", ""))
    elif user["role"] == "admin":
        # Admin: tutte (filtrate per reparto se specificato)
        cartelle = get_medical_records_by_reparto(reparto) if reparto else []
    else:
        cartelle = []

    return jsonify({
        "cartelle": cartelle,
        "count": len(cartelle)
    })


@app.route("/api/cartelle/<int:record_id>", methods=["GET"])
@require_auth(action="read", resource_type="cartella_clinica")
def get_cartella(record_id):
    """Recupera una cartella clinica specifica."""
    user_id = g.authenticated_user_id

    cartella = get_medical_record_by_id(record_id)

    if not cartella:
        return jsonify({"error": "Cartella non trovata"}), 404

    # Verifica accesso al paziente
    patient_auth = check_authorization(
        user_id=user_id,
        action="read",
        resource_type="cartella_clinica",
        patient_id=cartella["patient_id"]
    )

    if not patient_auth["allowed"]:
        return jsonify({
            "error": "Accesso negato a questa cartella",
            "reason": patient_auth["reason"]
        }), 403

    return jsonify(cartella)


@app.route("/api/cartelle", methods=["POST"])
@require_auth(action="write", resource_type="cartella_clinica")
def crea_cartella():
    """
    Crea una nuova cartella clinica.

    Body JSON:
        - patient_id: ID paziente (obbligatorio)
        - diagnosi: Diagnosi (obbligatorio)
        - terapia: Terapia prescritta
        - note: Note aggiuntive
        - record_type: Tipo (generale, visita, esame, referto)
        - confidential: Se dati sensibili
    """
    user_id = g.authenticated_user_id

    data = request.get_json()

    if not data:
        return jsonify({"error": "Body JSON richiesto"}), 400

    # Validazione campi obbligatori
    if not data.get("patient_id"):
        return jsonify({"error": "patient_id obbligatorio"}), 400
    if not data.get("diagnosi"):
        return jsonify({"error": "diagnosi obbligatoria"}), 400

    # Verifica che il paziente esista
    patient = get_patient(data["patient_id"])
    if not patient:
        return jsonify({"error": "Paziente non trovato"}), 404

    # Verifica autorizzazione per questo paziente
    patient_auth = check_authorization(
        user_id=user_id,
        action="write",
        resource_type="cartella_clinica",
        patient_id=data["patient_id"]
    )

    if not patient_auth["allowed"]:
        return jsonify({
            "error": "Non autorizzato a creare cartelle per questo paziente",
            "reason": patient_auth["reason"]
        }), 403

    # Crea la cartella
    cartella = create_medical_record(
        patient_id=data["patient_id"],
        diagnosi=data["diagnosi"],
        terapia=data.get("terapia"),
        note=data.get("note"),
        record_type=data.get("record_type", "generale"),
        confidential=data.get("confidential", False),
        created_by=user_id
    )

    if not cartella:
        return jsonify({"error": "Errore nella creazione della cartella"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "create",
        "resource_type": "cartella_clinica",
        "resource_id": str(cartella["id"]),
        "patient_id": data["patient_id"],
        "allowed": True
    })

    return jsonify(cartella), 201


@app.route("/api/cartelle/<int:record_id>", methods=["PUT", "PATCH"])
@require_auth(action="write", resource_type="cartella_clinica")
def aggiorna_cartella(record_id):
    """
    Aggiorna una cartella clinica esistente.

    Body JSON (tutti opzionali):
        - diagnosi: Nuova diagnosi
        - terapia: Nuova terapia
        - note: Nuove note
        - record_type: Nuovo tipo
        - confidential: Nuovo stato
    """
    user_id = g.authenticated_user_id

    data = request.get_json()

    if not data:
        return jsonify({"error": "Body JSON richiesto"}), 400

    # Verifica che la cartella esista
    cartella_esistente = get_medical_record_by_id(record_id)
    if not cartella_esistente:
        return jsonify({"error": "Cartella non trovata"}), 404

    # Verifica autorizzazione per questo paziente
    patient_auth = check_authorization(
        user_id=user_id,
        action="write",
        resource_type="cartella_clinica",
        patient_id=cartella_esistente["patient_id"]
    )

    if not patient_auth["allowed"]:
        return jsonify({
            "error": "Non autorizzato a modificare questa cartella",
            "reason": patient_auth["reason"]
        }), 403

    # Aggiorna la cartella
    cartella = update_medical_record(
        record_id=record_id,
        diagnosi=data.get("diagnosi"),
        terapia=data.get("terapia"),
        note=data.get("note"),
        record_type=data.get("record_type"),
        confidential=data.get("confidential"),
        updated_by=user_id
    )

    if not cartella:
        return jsonify({"error": "Errore nell'aggiornamento"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "update",
        "resource_type": "cartella_clinica",
        "resource_id": str(record_id),
        "patient_id": cartella_esistente["patient_id"],
        "allowed": True
    })

    return jsonify(cartella)


@app.route("/api/cartelle/<int:record_id>", methods=["DELETE"])
@require_auth(action="delete", resource_type="cartella_clinica")
def elimina_cartella(record_id):
    """
    Elimina una cartella clinica.

    ATTENZIONE: Solo admin e medici possono eliminare cartelle.
    L'eliminazione è permanente e viene registrata nell'audit log.
    """
    user_id = g.authenticated_user_id

    user = get_user(user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # Solo admin e medici possono eliminare
    if user["role"] not in ["admin", "medico"]:
        return jsonify({
            "error": "Non autorizzato a eliminare cartelle",
            "reason": "Solo admin e medici possono eliminare cartelle cliniche"
        }), 403

    # Verifica che la cartella esista
    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        return jsonify({"error": "Cartella non trovata"}), 404

    # Verifica autorizzazione per questo paziente (solo per medici)
    if user["role"] == "medico":
        patient_auth = check_authorization(
            user_id=user_id,
            action="delete",
            resource_type="cartella_clinica",
            patient_id=cartella["patient_id"]
        )

        if not patient_auth["allowed"]:
            return jsonify({
                "error": "Non autorizzato a eliminare questa cartella",
                "reason": patient_auth["reason"]
            }), 403

    # Elimina la cartella
    deleted = delete_medical_record(record_id)

    if not deleted:
        return jsonify({"error": "Errore nell'eliminazione"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "delete",
        "resource_type": "cartella_clinica",
        "resource_id": str(record_id),
        "patient_id": cartella["patient_id"],
        "allowed": True
    })

    return jsonify({
        "message": "Cartella eliminata",
        "id": record_id
    })


# ============================================
# DOCUMENTI CARTELLA CLINICA (UPLOAD SEMPLIFICATO)
# ============================================

@app.route("/api/cartelle/<int:record_id>/documenti", methods=["POST"])
@require_auth(action="write", resource_type="cartella_clinica")
def upload_documento_cartella(record_id):
    """Carica un documento associandolo a una cartella clinica specifica."""
    user_id = g.authenticated_user_id

    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        return jsonify({"error": "Cartella non trovata"}), 404
    patient_id = cartella["patient_id"]

    file_obj = request.files.get("file")
    file_meta, error = _validate_and_prepare_document(file_obj)
    if error:
        return jsonify({"error": error}), 400

    try:
        file_obj.save(file_meta["storage_path"])
    except Exception as e:
        logger.error(f"Errore salvataggio file: {e}")
        return jsonify({"error": "Impossibile salvare il file"}), 500

    document = create_patient_document(
        patient_id=patient_id,
        medical_record_id=record_id,
        original_filename=file_meta["original_filename"],
        stored_filename=file_meta["stored_filename"],
        mime_type=file_meta["mime_type"],
        file_size_bytes=file_meta["file_size_bytes"],
        storage_path=file_meta["storage_path"],
        uploaded_by=user_id
    )

    if not document:
        # Rollback file se il salvataggio metadata fallisce
        try:
            os.remove(file_meta["storage_path"])
        except OSError:
            pass
        return jsonify({"error": "Errore registrazione metadati documento"}), 500

    buffer_audit_entry({
        "user_id": user_id,
        "action": "upload_document",
        "resource_type": "cartella_clinica",
        "resource_id": str(document["id"]),
        "patient_id": patient_id,
        "allowed": True,
        "metadata": {
            "filename": document["original_filename"],
            "size": document["file_size_bytes"],
            "mime_type": document["mime_type"]
        }
    })

    return jsonify(document), 201


@app.route("/api/cartelle/<int:record_id>/documenti", methods=["GET"])
@require_auth(action="read", resource_type="cartella_clinica")
def lista_documenti_cartella(record_id):
    """Elenca i documenti associati a una cartella clinica."""
    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        return jsonify({"error": "Cartella non trovata"}), 404

    docs = get_documents_by_medical_record(record_id)
    return jsonify({"documenti": docs, "count": len(docs)})


@app.route("/api/cartelle/<int:record_id>/documenti/<int:document_id>/download", methods=["GET"])
@require_auth(action="read", resource_type="cartella_clinica")
def download_documento_cartella(record_id, document_id):
    """Download documento associato a una cartella clinica."""
    user_id = g.authenticated_user_id
    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        return jsonify({"error": "Cartella non trovata"}), 404
    patient_id = cartella["patient_id"]

    doc = get_patient_document(document_id)
    if not doc or doc["patient_id"] != patient_id or doc.get("medical_record_id") != record_id:
        return jsonify({"error": "Documento non trovato"}), 404

    if not os.path.exists(doc["storage_path"]):
        return jsonify({"error": "File non disponibile su storage"}), 410

    buffer_audit_entry({
        "user_id": user_id,
        "action": "download_document",
        "resource_type": "cartella_clinica",
        "resource_id": str(document_id),
        "patient_id": patient_id,
        "allowed": True,
        "metadata": {"filename": doc["original_filename"]}
    })

    return send_file(
        doc["storage_path"],
        mimetype=doc["mime_type"],
        as_attachment=True,
        download_name=doc["original_filename"]
    )


@app.route("/api/cartelle/<int:record_id>/documenti/<int:document_id>", methods=["DELETE"])
@require_auth(action="delete", resource_type="cartella_clinica")
def elimina_documento_cartella(record_id, document_id):
    """Elimina un documento associato a una cartella clinica."""
    user_id = g.authenticated_user_id
    user = get_user(user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # Allineato alle cartelle: delete consentito solo a admin/medico
    if user["role"] not in ["admin", "medico"]:
        return jsonify({
            "error": "Non autorizzato a eliminare documenti",
            "reason": "Solo admin e medici possono eliminare documenti clinici"
        }), 403

    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        return jsonify({"error": "Cartella non trovata"}), 404
    patient_id = cartella["patient_id"]

    doc = get_patient_document(document_id)
    if not doc or doc["patient_id"] != patient_id or doc.get("medical_record_id") != record_id:
        return jsonify({"error": "Documento non trovato"}), 404

    deleted = delete_patient_document(document_id)
    if not deleted:
        return jsonify({"error": "Errore eliminazione metadati documento"}), 500

    try:
        if os.path.exists(doc["storage_path"]):
            os.remove(doc["storage_path"])
    except OSError as e:
        logger.warning(f"Documento {document_id} eliminato da DB ma non da storage: {e}")

    buffer_audit_entry({
        "user_id": user_id,
        "action": "delete_document",
        "resource_type": "cartella_clinica",
        "resource_id": str(document_id),
        "patient_id": patient_id,
        "allowed": True,
        "metadata": {"filename": doc["original_filename"]}
    })

    return jsonify({"message": "Documento eliminato", "id": document_id})


# ============================================
# CRUD PAZIENTI
# ============================================

@app.route("/api/pazienti/<patient_id>", methods=["GET"])
@require_auth(action="read", resource_type="anagrafica")
def get_paziente(patient_id):
    """Recupera un paziente specifico."""
    user_id = g.authenticated_user_id

    paziente = get_patient(patient_id)
    if not paziente:
        return jsonify({"error": "Paziente non trovato"}), 404

    # Verifica autorizzazione
    auth_result = check_authorization(
        user_id=user_id,
        action="read",
        resource_type="anagrafica",
        patient_id=patient_id
    )

    if not auth_result["allowed"]:
        return jsonify({
            "error": "Accesso negato",
            "reason": auth_result["reason"]
        }), 403

    return jsonify(paziente)


@app.route("/api/pazienti", methods=["POST"])
@require_auth(action="create", resource_type="pazienti")
def crea_paziente():
    """
    Crea un nuovo paziente.

    Body JSON:
        - id: ID paziente (es. P006) - obbligatorio
        - nome: Nome - obbligatorio
        - cognome: Cognome - obbligatorio
        - codice_fiscale: CF - obbligatorio
        - reparto: Reparto - obbligatorio
        - medico_curante: ID medico (opzionale)
        - stato: Stato (default: attivo)
    """
    user_id = g.authenticated_user_id

    user = get_user(user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # Solo admin e amministrativi possono creare pazienti
    if user["role"] not in ["admin", "amministrativo"]:
        return jsonify({
            "error": "Non autorizzato",
            "reason": "Solo admin e amministrativi possono creare pazienti"
        }), 403

    data = request.get_json()
    if not data:
        return jsonify({"error": "Body JSON richiesto"}), 400

    # Validazione campi obbligatori
    required = ["id", "nome", "cognome", "codice_fiscale", "reparto"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Campi obbligatori mancanti: {', '.join(missing)}"}), 400

    # Verifica che il paziente non esista già
    if get_patient(data["id"]):
        return jsonify({"error": "Paziente con questo ID già esistente"}), 409

    # Crea il paziente
    paziente = create_patient(
        patient_id=data["id"],
        nome=data["nome"],
        cognome=data["cognome"],
        codice_fiscale=data["codice_fiscale"],
        reparto=data["reparto"],
        medico_curante=data.get("medico_curante"),
        stato=data.get("stato", "attivo")
    )

    if not paziente:
        return jsonify({"error": "Errore nella creazione del paziente"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "create",
        "resource_type": "paziente",
        "resource_id": data["id"],
        "allowed": True
    })

    return jsonify(paziente), 201


@app.route("/api/pazienti/<patient_id>", methods=["PUT", "PATCH"])
@require_auth(action="write", resource_type="pazienti")
def aggiorna_paziente(patient_id):
    """
    Aggiorna un paziente esistente.

    Body JSON (tutti opzionali):
        - nome: Nuovo nome
        - cognome: Nuovo cognome
        - reparto: Nuovo reparto
        - medico_curante: Nuovo medico (null per rimuovere)
        - stato: Nuovo stato
    """
    user_id = g.authenticated_user_id

    user = get_user(user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # Solo admin e amministrativi possono modificare pazienti
    if user["role"] not in ["admin", "amministrativo"]:
        return jsonify({
            "error": "Non autorizzato",
            "reason": "Solo admin e amministrativi possono modificare pazienti"
        }), 403

    # Verifica che il paziente esista
    paziente_esistente = get_patient(patient_id)
    if not paziente_esistente:
        return jsonify({"error": "Paziente non trovato"}), 404

    data = request.get_json()
    if not data:
        return jsonify({"error": "Body JSON richiesto"}), 400

    # Aggiorna il paziente
    paziente = update_patient(
        patient_id=patient_id,
        nome=data.get("nome"),
        cognome=data.get("cognome"),
        reparto=data.get("reparto"),
        medico_curante=data.get("medico_curante"),
        stato=data.get("stato")
    )

    if not paziente:
        return jsonify({"error": "Errore nell'aggiornamento"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "update",
        "resource_type": "paziente",
        "resource_id": patient_id,
        "allowed": True
    })

    return jsonify(paziente)


@app.route("/api/pazienti/<patient_id>", methods=["DELETE"])
@require_auth(action="delete", resource_type="pazienti")
def elimina_paziente(patient_id):
    """
    Elimina un paziente.

    ATTENZIONE: Solo admin può eliminare pazienti.
    Elimina anche le cartelle cliniche associate.
    """
    user_id = g.authenticated_user_id

    user = get_user(user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # Solo admin può eliminare pazienti
    if user["role"] != "admin":
        return jsonify({
            "error": "Non autorizzato",
            "reason": "Solo admin può eliminare pazienti"
        }), 403

    # Verifica che il paziente esista
    paziente = get_patient(patient_id)
    if not paziente:
        return jsonify({"error": "Paziente non trovato"}), 404

    # Elimina il paziente
    deleted = delete_patient(patient_id)

    if not deleted:
        return jsonify({"error": "Errore nell'eliminazione"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "delete",
        "resource_type": "paziente",
        "resource_id": patient_id,
        "allowed": True
    })

    return jsonify({
        "message": "Paziente eliminato",
        "id": patient_id
    })


@app.route("/api/pazienti/<patient_id>/assegnazioni", methods=["GET"])
@require_auth(action="read", resource_type="pazienti")
def get_assegnazioni_paziente(patient_id):
    """Recupera gli utenti assegnati a un paziente."""
    user_id = g.authenticated_user_id

    paziente = get_patient(patient_id)
    if not paziente:
        return jsonify({"error": "Paziente non trovato"}), 404

    assegnazioni = get_patient_assignments(patient_id)
    return jsonify({
        "patient_id": patient_id,
        "assegnazioni": assegnazioni
    })


@app.route("/api/pazienti/<patient_id>/assegna", methods=["POST"])
@require_auth(action="write", resource_type="pazienti")
def assegna_paziente(patient_id):
    """
    Assegna un paziente a un utente.

    Body JSON:
        - user_id: ID dell'utente da assegnare
    """
    user_id = g.authenticated_user_id

    user = get_user(user_id)
    if not user or user["role"] not in ["admin", "amministrativo"]:
        return jsonify({
            "error": "Non autorizzato",
            "reason": "Solo admin e amministrativi possono assegnare pazienti"
        }), 403

    paziente = get_patient(patient_id)
    if not paziente:
        return jsonify({"error": "Paziente non trovato"}), 404

    data = request.get_json()
    if not data or not data.get("user_id"):
        return jsonify({"error": "user_id richiesto"}), 400

    target_user = get_user(data["user_id"])
    if not target_user:
        return jsonify({"error": "Utente da assegnare non trovato"}), 404

    success = assign_patient_to_user(data["user_id"], patient_id)

    buffer_audit_entry({
        "user_id": user_id,
        "action": "assign",
        "resource_type": "paziente",
        "resource_id": patient_id,
        "allowed": True
    })

    return jsonify({
        "message": "Paziente assegnato" if success else "Paziente già assegnato",
        "patient_id": patient_id,
        "assigned_to": data["user_id"]
    })


@app.route("/api/pazienti/<patient_id>/rimuovi-assegnazione", methods=["POST"])
@require_auth(action="write", resource_type="pazienti")
def rimuovi_assegnazione_paziente(patient_id):
    """
    Rimuove l'assegnazione di un paziente da un utente.

    Body JSON:
        - user_id: ID dell'utente da rimuovere
    """
    user_id = g.authenticated_user_id

    user = get_user(user_id)
    if not user or user["role"] not in ["admin", "amministrativo"]:
        return jsonify({
            "error": "Non autorizzato",
            "reason": "Solo admin e amministrativi possono rimuovere assegnazioni"
        }), 403

    data = request.get_json()
    if not data or not data.get("user_id"):
        return jsonify({"error": "user_id richiesto"}), 400

    success = unassign_patient_from_user(data["user_id"], patient_id)

    buffer_audit_entry({
        "user_id": user_id,
        "action": "unassign",
        "resource_type": "paziente",
        "resource_id": patient_id,
        "allowed": True
    })

    return jsonify({
        "message": "Assegnazione rimossa" if success else "Assegnazione non trovata",
        "patient_id": patient_id,
        "removed_from": data["user_id"]
    })


@app.route("/api/pazienti/cerca", methods=["GET"])
@require_auth(action="list", resource_type="pazienti")
def cerca_pazienti():
    """
    Cerca pazienti.

    Query params:
        - q: Stringa di ricerca (nome, cognome, CF)
        - reparto: Filtra per reparto
        - stato: Filtra per stato
    """
    user_id = g.authenticated_user_id

    query = request.args.get("q", "")
    reparto = request.args.get("reparto")
    stato = request.args.get("stato")

    if len(query) < 2:
        return jsonify({"error": "Query troppo corta (min 2 caratteri)"}), 400

    risultati = search_patients(query, reparto, stato)

    return jsonify({
        "query": query,
        "risultati": risultati,
        "count": len(risultati)
    })


# ============================================
# API KEYS MANAGEMENT (Admin only)
# ============================================

@app.route("/api/admin/api-keys", methods=["GET"])
@jwt_required
@role_required('admin')
def list_api_keys():
    """Lista tutte le API keys."""
    from database import get_all_api_keys

    include_inactive = request.args.get('include_inactive', 'false').lower() == 'true'
    keys = get_all_api_keys(include_inactive=include_inactive)

    # Non esporre hash
    for key in keys:
        key.pop('key_hash', None)

    return jsonify({
        "api_keys": keys,
        "count": len(keys)
    })


@app.route("/api/admin/api-keys", methods=["POST"])
@jwt_required
@role_required('admin')
def create_api_key_endpoint():
    """
    Crea una nuova API key.

    Body:
        - name: Nome descrittivo (obbligatorio)
        - description: Descrizione (opzionale)
        - scopes: Lista di permessi (opzionale)
        - allowed_ips: Lista IP whitelist (opzionale)
        - expires_at: Data scadenza ISO (opzionale)
    """
    from database import create_api_key, API_KEY_SCOPES
    from auth import generate_api_key

    user_id = get_current_user_id()
    data = request.get_json()

    if not data or not data.get("name"):
        return jsonify({"error": "Campo 'name' obbligatorio"}), 400

    # Valida scopes
    scopes = data.get("scopes", [])
    invalid_scopes = [s for s in scopes if s not in API_KEY_SCOPES]
    if invalid_scopes:
        return jsonify({
            "error": "Scopes non validi",
            "invalid": invalid_scopes,
            "valid_scopes": API_KEY_SCOPES
        }), 400

    # Genera la chiave
    full_key, key_hash, key_prefix = generate_api_key()

    # Salva nel database
    api_key_data = create_api_key(
        name=data["name"],
        key_hash=key_hash,
        key_prefix=key_prefix,
        created_by=user_id,
        description=data.get("description"),
        scopes=scopes,
        allowed_ips=data.get("allowed_ips"),
        expires_at=data.get("expires_at")
    )

    if not api_key_data:
        return jsonify({"error": "Errore nella creazione della chiave"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "create",
        "resource_type": "api_key",
        "resource_id": str(api_key_data["id"]),
        "allowed": True
    })

    return jsonify({
        "message": "API Key creata con successo",
        "api_key": full_key,  # Mostrata solo questa volta!
        "warning": "Salva questa chiave! Non sarà più visibile.",
        "data": api_key_data
    }), 201


@app.route("/api/admin/api-keys/<int:key_id>", methods=["GET"])
@jwt_required
@role_required('admin')
def get_api_key_endpoint(key_id):
    """Dettaglio di una API key."""
    from database import get_api_key

    api_key = get_api_key(key_id)

    if not api_key:
        return jsonify({"error": "API Key non trovata"}), 404

    return jsonify(api_key)


@app.route("/api/admin/api-keys/<int:key_id>", methods=["PUT"])
@jwt_required
@role_required('admin')
def update_api_key_endpoint(key_id):
    """
    Aggiorna una API key.

    Body (tutti opzionali):
        - name: Nuovo nome
        - description: Nuova descrizione
        - scopes: Nuovi permessi
        - allowed_ips: Nuova whitelist IP
        - active: true/false
        - expires_at: Nuova scadenza
    """
    from database import update_api_key, get_api_key, API_KEY_SCOPES

    user_id = get_current_user_id()
    data = request.get_json()

    if not data:
        return jsonify({"error": "Body richiesto"}), 400

    # Verifica che la chiave esista
    existing = get_api_key(key_id)
    if not existing:
        return jsonify({"error": "API Key non trovata"}), 404

    # Valida scopes se forniti
    if "scopes" in data:
        invalid_scopes = [s for s in data["scopes"] if s not in API_KEY_SCOPES]
        if invalid_scopes:
            return jsonify({
                "error": "Scopes non validi",
                "invalid": invalid_scopes,
                "valid_scopes": API_KEY_SCOPES
            }), 400

    success = update_api_key(
        key_id=key_id,
        name=data.get("name"),
        description=data.get("description"),
        scopes=data.get("scopes"),
        allowed_ips=data.get("allowed_ips"),
        active=data.get("active"),
        expires_at=data.get("expires_at")
    )

    if not success:
        return jsonify({"error": "Errore nell'aggiornamento"}), 500

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "update",
        "resource_type": "api_key",
        "resource_id": str(key_id),
        "allowed": True
    })

    return jsonify({
        "message": "API Key aggiornata",
        "api_key": get_api_key(key_id)
    })


@app.route("/api/admin/api-keys/<int:key_id>/revoke", methods=["POST"])
@jwt_required
@role_required('admin')
def revoke_api_key_endpoint(key_id):
    """Revoca (disattiva) una API key."""
    from database import revoke_api_key, get_api_key

    user_id = get_current_user_id()

    existing = get_api_key(key_id)
    if not existing:
        return jsonify({"error": "API Key non trovata"}), 404

    success = revoke_api_key(key_id)

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "revoke",
        "resource_type": "api_key",
        "resource_id": str(key_id),
        "allowed": True
    })

    return jsonify({
        "message": "API Key revocata" if success else "Errore nella revoca",
        "key_id": key_id
    })


@app.route("/api/admin/api-keys/<int:key_id>", methods=["DELETE"])
@jwt_required
@role_required('admin')
def delete_api_key_endpoint(key_id):
    """Elimina definitivamente una API key."""
    from database import delete_api_key, get_api_key

    user_id = get_current_user_id()

    existing = get_api_key(key_id)
    if not existing:
        return jsonify({"error": "API Key non trovata"}), 404

    success = delete_api_key(key_id)

    # Log audit
    buffer_audit_entry({
        "user_id": user_id,
        "action": "delete",
        "resource_type": "api_key",
        "resource_id": str(key_id),
        "allowed": True
    })

    return jsonify({
        "message": "API Key eliminata" if success else "Errore nell'eliminazione"
    })


@app.route("/api/admin/api-keys/scopes", methods=["GET"])
@jwt_required
@role_required('admin')
def list_api_key_scopes():
    """Lista gli scopes disponibili per le API keys."""
    from database import API_KEY_SCOPES

    return jsonify({
        "scopes": API_KEY_SCOPES,
        "descriptions": {
            "read:patients": "Lettura dati pazienti",
            "write:patients": "Creazione/modifica pazienti",
            "read:records": "Lettura cartelle cliniche",
            "write:records": "Creazione/modifica cartelle cliniche",
            "read:users": "Lettura dati utenti",
            "admin": "Accesso completo a tutte le risorse"
        }
    })


# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    logger.info("=" * 50)
    logger.info("Healthcare API Server - Enterprise Edition")
    logger.info("=" * 50)
    logger.info(f"OPA URL: {OPA_URL}")
    logger.info(f"Cache enabled: {CACHE_ENABLED}")
    logger.info(f"Cache TTL: {CACHE_TTL}s")
    logger.info("=" * 50)

    # Inizializza connessioni
    init_app()

    # Avvia server
    app.run(host="0.0.0.0", port=5000, debug=False)
