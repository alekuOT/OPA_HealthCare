"""
Modulo Autenticazione JWT per Healthcare System
================================================

Gestisce:
- Login con username/password
- Generazione token JWT (access + refresh)
- Verifica e refresh token
- Password hashing con bcrypt
- Autenticazione via API Key (M2M)
"""

import os
import jwt
import bcrypt
import secrets
import hashlib
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Optional, Tuple, Dict, Any

from flask import request, jsonify, g, current_app

# Configurazione JWT
JWT_SECRET = os.getenv('JWT_SECRET', 'healthcare-jwt-secret-change-in-prod')
JWT_ALGORITHM = 'HS256'
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv('ACCESS_TOKEN_EXPIRE_MINUTES', 30))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv('REFRESH_TOKEN_EXPIRE_DAYS', 7))


# ============================================
# PASSWORD HASHING
# ============================================

def hash_password(password: str) -> str:
    """Hash una password con bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')


def verify_password(password: str, hashed: str) -> bool:
    """Verifica una password contro il suo hash."""
    try:
        return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))
    except Exception:
        return False


# ============================================
# TOKEN JWT
# ============================================

def create_access_token(user_id: str, role: str, extra_claims: dict = None) -> str:
    """
    Crea un access token JWT.

    Args:
        user_id: ID dell'utente
        role: Ruolo dell'utente
        extra_claims: Claims aggiuntivi opzionali

    Returns:
        Token JWT encoded
    """
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    payload = {
        'sub': user_id,
        'role': role,
        'type': 'access',
        'iat': now,
        'exp': expire
    }

    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    """
    Crea un refresh token JWT.

    Args:
        user_id: ID dell'utente

    Returns:
        Refresh token JWT encoded
    """
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    payload = {
        'sub': user_id,
        'type': 'refresh',
        'iat': now,
        'exp': expire
    }

    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_tokens(user_id: str, role: str, extra_claims: dict = None) -> Dict[str, str]:
    """
    Crea sia access che refresh token.

    Returns:
        Dict con 'access_token' e 'refresh_token'
    """
    return {
        'access_token': create_access_token(user_id, role, extra_claims),
        'refresh_token': create_refresh_token(user_id),
        'token_type': 'Bearer',
        'expires_in': ACCESS_TOKEN_EXPIRE_MINUTES * 60
    }


def decode_token(token: str) -> Tuple[Optional[Dict], Optional[str]]:
    """
    Decodifica e valida un token JWT.

    Args:
        token: Token JWT da decodificare

    Returns:
        Tuple (payload, error_message)
    """
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload, None
    except jwt.ExpiredSignatureError:
        return None, 'Token scaduto'
    except jwt.InvalidTokenError as e:
        return None, f'Token non valido: {str(e)}'


def get_token_from_header() -> Optional[str]:
    """
    Estrae il token JWT dall'header Authorization.

    Formato atteso: "Bearer <token>"
    """
    auth_header = request.headers.get('Authorization', '')

    if not auth_header:
        return None

    parts = auth_header.split()

    if len(parts) != 2 or parts[0].lower() != 'bearer':
        return None

    return parts[1]


# ============================================
# DECORATORI PROTEZIONE ENDPOINT
# ============================================

def jwt_required(f):
    """
    Decoratore per proteggere endpoint con JWT.

    Imposta g.current_user con i dati dell'utente dal token.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = get_token_from_header()

        if not token:
            return jsonify({
                'error': 'Token mancante',
                'message': 'Authorization header richiesto'
            }), 401

        payload, error = decode_token(token)

        if error:
            return jsonify({
                'error': 'Autenticazione fallita',
                'message': error
            }), 401

        if payload.get('type') != 'access':
            return jsonify({
                'error': 'Token non valido',
                'message': 'Usa un access token, non un refresh token'
            }), 401

        # Imposta l'utente corrente nel context
        g.current_user = {
            'user_id': payload['sub'],
            'role': payload['role']
        }
        g.jwt_payload = payload

        return f(*args, **kwargs)

    return decorated_function


def jwt_refresh_required(f):
    """
    Decoratore per endpoint di refresh token.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = get_token_from_header()

        if not token:
            return jsonify({
                'error': 'Token mancante',
                'message': 'Authorization header richiesto'
            }), 401

        payload, error = decode_token(token)

        if error:
            return jsonify({
                'error': 'Autenticazione fallita',
                'message': error
            }), 401

        if payload.get('type') != 'refresh':
            return jsonify({
                'error': 'Token non valido',
                'message': 'Usa un refresh token'
            }), 401

        g.refresh_payload = payload

        return f(*args, **kwargs)

    return decorated_function


def role_required(*allowed_roles):
    """
    Decoratore per richiedere specifici ruoli.

    Deve essere usato DOPO @jwt_required.

    Esempio:
        @jwt_required
        @role_required('admin', 'medico')
        def my_endpoint():
            ...
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not hasattr(g, 'current_user'):
                return jsonify({
                    'error': 'Non autenticato',
                    'message': 'Usa @jwt_required prima di @role_required'
                }), 401

            user_role = g.current_user.get('role')

            if user_role not in allowed_roles:
                return jsonify({
                    'error': 'Accesso negato',
                    'message': f'Ruolo richiesto: {", ".join(allowed_roles)}'
                }), 403

            return f(*args, **kwargs)

        return decorated_function

    return decorator


# ============================================
# UTILITY
# ============================================

def get_current_user_id() -> Optional[str]:
    """Ritorna l'ID dell'utente corrente dal context."""
    if hasattr(g, 'current_user'):
        return g.current_user.get('user_id')
    return None


def get_current_user_role() -> Optional[str]:
    """Ritorna il ruolo dell'utente corrente dal context."""
    if hasattr(g, 'current_user'):
        return g.current_user.get('role')
    return None


# ============================================
# API KEY AUTHENTICATION
# ============================================

API_KEY_PREFIX = 'hc_'  # Prefisso per tutte le chiavi


def generate_api_key() -> Tuple[str, str, str]:
    """
    Genera una nuova API key.

    Returns:
        Tuple (full_key, key_hash, key_prefix)
        - full_key: Chiave completa da mostrare all'utente (una sola volta)
        - key_hash: Hash SHA-256 da salvare nel database
        - key_prefix: Primi 10 caratteri per identificazione nei log
    """
    # Genera 32 bytes random = 64 caratteri hex
    random_part = secrets.token_hex(32)
    full_key = f"{API_KEY_PREFIX}{random_part}"

    # Hash della chiave per storage sicuro
    key_hash = hashlib.sha256(full_key.encode()).hexdigest()

    # Prefisso per identificazione (primi 10 char incluso prefisso)
    key_prefix = full_key[:10]

    return full_key, key_hash, key_prefix


def hash_api_key(api_key: str) -> str:
    """Hash di una API key per confronto con database."""
    return hashlib.sha256(api_key.encode()).hexdigest()


def get_api_key_from_header() -> Optional[str]:
    """
    Estrae l'API key dall'header X-API-Key.

    Returns:
        API key o None se non presente
    """
    return request.headers.get('X-API-Key')


def verify_api_key(api_key: str) -> Optional[Dict[str, Any]]:
    """
    Verifica una API key e ritorna i suoi dati.

    Args:
        api_key: La chiave API da verificare

    Returns:
        Dict con dati della chiave o None se non valida
    """
    from database import get_api_key_by_hash

    if not api_key or not api_key.startswith(API_KEY_PREFIX):
        return None

    key_hash = hash_api_key(api_key)
    return get_api_key_by_hash(key_hash)


def check_api_key_scope(api_key_data: Dict, required_scope: str) -> bool:
    """
    Verifica se una API key ha lo scope richiesto.

    Args:
        api_key_data: Dati della chiave dal database
        required_scope: Scope richiesto (es. 'read:patients')

    Returns:
        True se autorizzato
    """
    scopes = api_key_data.get('scopes', [])

    # 'admin' ha accesso a tutto
    if 'admin' in scopes:
        return True

    return required_scope in scopes


def check_api_key_ip(api_key_data: Dict, client_ip: str) -> bool:
    """
    Verifica se l'IP del client è nella whitelist della chiave.

    Args:
        api_key_data: Dati della chiave
        client_ip: IP del client

    Returns:
        True se IP consentito
    """
    allowed_ips = api_key_data.get('allowed_ips')

    # Se allowed_ips è None o vuoto, tutti gli IP sono consentiti
    if not allowed_ips:
        return True

    return client_ip in [str(ip) for ip in allowed_ips]


def api_key_required(required_scope: Optional[str] = None):
    """
    Decoratore per proteggere endpoint con API Key.

    Args:
        required_scope: Scope richiesto (opzionale)

    Esempio:
        @api_key_required('read:patients')
        def get_patients():
            ...
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            api_key = get_api_key_from_header()

            if not api_key:
                return jsonify({
                    'error': 'API Key mancante',
                    'message': 'Header X-API-Key richiesto'
                }), 401

            api_key_data = verify_api_key(api_key)

            if not api_key_data:
                return jsonify({
                    'error': 'API Key non valida',
                    'message': 'Chiave non trovata, scaduta o revocata'
                }), 401

            # Verifica IP whitelist
            client_ip = request.remote_addr
            if not check_api_key_ip(api_key_data, client_ip):
                return jsonify({
                    'error': 'IP non autorizzato',
                    'message': f'IP {client_ip} non nella whitelist'
                }), 403

            # Verifica scope
            if required_scope and not check_api_key_scope(api_key_data, required_scope):
                return jsonify({
                    'error': 'Permesso negato',
                    'message': f'Scope richiesto: {required_scope}'
                }), 403

            # Imposta dati nel context
            g.api_key = api_key_data
            g.auth_type = 'api_key'

            return f(*args, **kwargs)

        return decorated_function
    return decorator


def jwt_or_api_key_required(required_scope: Optional[str] = None):
    """
    Decoratore che accetta sia JWT che API Key.
    Utile per endpoint che devono supportare entrambi i metodi.

    Args:
        required_scope: Scope richiesto per API key

    Esempio:
        @jwt_or_api_key_required('read:patients')
        def get_patients():
            if g.auth_type == 'jwt':
                # Autenticato via JWT
            else:
                # Autenticato via API key
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Prova prima JWT
            token = get_token_from_header()
            if token:
                payload, error = decode_token(token)
                if not error and payload.get('type') == 'access':
                    g.current_user = {
                        'user_id': payload['sub'],
                        'role': payload['role']
                    }
                    g.jwt_payload = payload
                    g.auth_type = 'jwt'
                    return f(*args, **kwargs)

            # Prova API Key
            api_key = get_api_key_from_header()
            if api_key:
                api_key_data = verify_api_key(api_key)
                if api_key_data:
                    # Verifica IP
                    client_ip = request.remote_addr
                    if not check_api_key_ip(api_key_data, client_ip):
                        return jsonify({
                            'error': 'IP non autorizzato',
                            'message': f'IP {client_ip} non nella whitelist'
                        }), 403

                    # Verifica scope
                    if required_scope and not check_api_key_scope(api_key_data, required_scope):
                        return jsonify({
                            'error': 'Permesso negato',
                            'message': f'Scope richiesto: {required_scope}'
                        }), 403

                    g.api_key = api_key_data
                    g.auth_type = 'api_key'
                    # Imposta un current_user fittizio per compatibilità
                    g.current_user = {
                        'user_id': f"apikey:{api_key_data['id']}",
                        'role': 'api_service'
                    }
                    return f(*args, **kwargs)

            # Nessuna autenticazione valida
            return jsonify({
                'error': 'Autenticazione richiesta',
                'message': 'Fornire JWT token (Authorization: Bearer) o API key (X-API-Key)'
            }), 401

        return decorated_function
    return decorator
