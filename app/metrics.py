"""
Modulo metriche Prometheus per l'applicazione Healthcare.

Fornisce contatori, istogrammi e gauge per il monitoraggio
delle performance e dello stato dell'applicazione.
"""

import time
from functools import wraps
from flask import request, g
from prometheus_client import Counter, Histogram, Gauge, Info, generate_latest, CONTENT_TYPE_LATEST


# ============================================
# METRICHE APPLICAZIONE
# ============================================

# Info applicazione
app_info = Info('healthcare_app', 'Healthcare application information')
app_info.info({
    'version': '2.3.0',
    'environment': 'production'
})

# Contatori HTTP
http_requests_total = Counter(
    'healthcare_http_requests_total',
    'Total HTTP requests',
    ['method', 'endpoint', 'status']
)

http_request_exceptions_total = Counter(
    'healthcare_http_exceptions_total',
    'Total HTTP request exceptions',
    ['method', 'endpoint', 'exception_type']
)

# Contatori Autenticazione
auth_attempts_total = Counter(
    'healthcare_auth_attempts_total',
    'Authentication attempts',
    ['result']  # success, failure, blocked
)

auth_logout_total = Counter(
    'healthcare_auth_logout_total',
    'Logout events'
)

# Contatori OPA
opa_decisions_total = Counter(
    'healthcare_opa_decisions_total',
    'OPA authorization decisions',
    ['result', 'action', 'resource_type']  # allowed, denied
)

opa_errors_total = Counter(
    'healthcare_opa_errors_total',
    'OPA communication errors'
)

# Contatori Cache
cache_operations_total = Counter(
    'healthcare_cache_operations_total',
    'Cache operations',
    ['operation', 'result']  # get/set, hit/miss/error
)

# Contatori CRUD
crud_operations_total = Counter(
    'healthcare_crud_operations_total',
    'CRUD operations',
    ['entity', 'operation', 'result']  # paziente/utente/cartella, create/update/delete, success/error
)


# ============================================
# ISTOGRAMMI (LATENZA)
# ============================================

http_request_duration_seconds = Histogram(
    'healthcare_http_request_duration_seconds',
    'HTTP request duration in seconds',
    ['method', 'endpoint'],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
)

opa_decision_duration_seconds = Histogram(
    'healthcare_opa_decision_duration_seconds',
    'OPA decision latency in seconds',
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5]
)

database_query_duration_seconds = Histogram(
    'healthcare_database_query_duration_seconds',
    'Database query duration in seconds',
    ['query_type'],  # select, insert, update, delete
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0]
)


# ============================================
# GAUGE (STATO CORRENTE)
# ============================================

active_sessions = Gauge(
    'healthcare_active_sessions',
    'Number of active user sessions'
)

cache_size = Gauge(
    'healthcare_cache_size',
    'Number of items in cache'
)

cache_hit_ratio = Gauge(
    'healthcare_cache_hit_ratio',
    'Cache hit ratio (0-1)'
)

database_connections = Gauge(
    'healthcare_database_connections',
    'Number of database connections',
    ['state']  # active, idle
)

opa_bundle_age_seconds = Gauge(
    'healthcare_opa_bundle_age_seconds',
    'Age of OPA bundle in seconds'
)


# ============================================
# DECORATORI E HELPER
# ============================================

def track_request_metrics():
    """
    Middleware per tracciare metriche delle richieste HTTP.
    Da chiamare in before_request e after_request.
    """
    def before():
        g.start_time = time.time()

    def after(response):
        if hasattr(g, 'start_time'):
            duration = time.time() - g.start_time

            # Normalizza endpoint per evitare cardinalità alta
            endpoint = request.endpoint or 'unknown'
            if endpoint.startswith('web.'):
                endpoint = endpoint[4:]  # Rimuovi prefisso blueprint

            # Registra metriche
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

    return before, after


def track_time(histogram, labels=None):
    """
    Decoratore per misurare il tempo di esecuzione di una funzione.

    Args:
        histogram: Istogramma Prometheus
        labels: Dict con label aggiuntive
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            start_time = time.time()
            try:
                result = func(*args, **kwargs)
                return result
            finally:
                duration = time.time() - start_time
                if labels:
                    histogram.labels(**labels).observe(duration)
                else:
                    histogram.observe(duration)
        return wrapper
    return decorator


def record_auth_attempt(result: str):
    """
    Registra un tentativo di autenticazione.

    Args:
        result: 'success', 'failure', 'blocked'
    """
    auth_attempts_total.labels(result=result).inc()


def record_opa_decision(allowed: bool, action: str, resource_type: str, duration: float = None):
    """
    Registra una decisione OPA.

    Args:
        allowed: True se permesso, False se negato
        action: Azione richiesta (read, write, delete)
        resource_type: Tipo risorsa (paziente, cartella, etc.)
        duration: Tempo di decisione in secondi
    """
    result = 'allowed' if allowed else 'denied'
    opa_decisions_total.labels(
        result=result,
        action=action,
        resource_type=resource_type
    ).inc()

    if duration is not None:
        opa_decision_duration_seconds.observe(duration)


def record_cache_operation(operation: str, result: str):
    """
    Registra un'operazione cache.

    Args:
        operation: 'get' o 'set'
        result: 'hit', 'miss', 'error'
    """
    cache_operations_total.labels(
        operation=operation,
        result=result
    ).inc()


def record_crud_operation(entity: str, operation: str, success: bool):
    """
    Registra un'operazione CRUD.

    Args:
        entity: 'paziente', 'utente', 'cartella'
        operation: 'create', 'update', 'delete'
        success: True se successo
    """
    result = 'success' if success else 'error'
    crud_operations_total.labels(
        entity=entity,
        operation=operation,
        result=result
    ).inc()


def update_cache_metrics(size: int, hit_ratio: float):
    """
    Aggiorna le metriche della cache.

    Args:
        size: Numero di elementi in cache
        hit_ratio: Rapporto hit/totale (0-1)
    """
    cache_size.set(size)
    cache_hit_ratio.set(hit_ratio)


def get_metrics():
    """
    Restituisce le metriche in formato Prometheus.

    Returns:
        Tuple (content, content_type)
    """
    return generate_latest(), CONTENT_TYPE_LATEST
