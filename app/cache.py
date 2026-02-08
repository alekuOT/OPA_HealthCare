"""
Cache module per Healthcare Authorization System
================================================

Gestisce la cache Redis per decisioni OPA e buffer audit.
"""

import os
import json
import logging
import hashlib
from typing import Optional, Dict, Any, List
from datetime import datetime

import redis

logger = logging.getLogger(__name__)

# Configurazione Redis
REDIS_CONFIG = {
    'host': os.getenv('REDIS_HOST', 'localhost'),
    'port': int(os.getenv('REDIS_PORT', 6379)),
    'db': int(os.getenv('REDIS_DB', 0)),
    'password': os.getenv('REDIS_PASSWORD', None),
    'decode_responses': True
}

# TTL default per cache decisioni (in secondi)
CACHE_TTL = int(os.getenv('CACHE_TTL', 300))  # 5 minuti

# Prefissi chiavi Redis
KEY_PREFIX_DECISION = "opa:decision:"
KEY_PREFIX_USER = "user:cache:"
KEY_AUDIT_BUFFER = "audit:buffer"
KEY_STATS = "opa:stats"

# Client Redis globale
_redis_client = None


def get_redis_client() -> redis.Redis:
    """Ottiene il client Redis (singleton)."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(**REDIS_CONFIG)
        logger.info("Redis client inizializzato")
    return _redis_client


def close_redis_client():
    """Chiude la connessione Redis."""
    global _redis_client
    if _redis_client:
        _redis_client.close()
        _redis_client = None
        logger.info("Redis client chiuso")


# ============================================
# CACHE DECISIONI OPA
# ============================================

def _get_decision_cache_key(
    user_id: str,
    action: str,
    resource_type: str,
    patient_id: Optional[str] = None
) -> str:
    """Genera una chiave cache per una decisione OPA."""
    key_data = f"{user_id}:{action}:{resource_type}:{patient_id or 'none'}"
    key_hash = hashlib.md5(key_data.encode()).hexdigest()
    return f"{KEY_PREFIX_DECISION}{key_hash}"


def get_cached_decision(
    user_id: str,
    action: str,
    resource_type: str,
    patient_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Recupera una decisione dalla cache.

    Returns:
        Dict con 'allowed' e 'reason' oppure None se non in cache
    """
    try:
        client = get_redis_client()
        key = _get_decision_cache_key(user_id, action, resource_type, patient_id)
        cached = client.get(key)

        if cached:
            logger.debug(f"Cache HIT: {key}")
            _increment_stat("cache_hits")
            return json.loads(cached)

        logger.debug(f"Cache MISS: {key}")
        _increment_stat("cache_misses")
        return None

    except redis.RedisError as e:
        logger.warning(f"Errore Redis get: {e}")
        return None


def cache_decision(
    user_id: str,
    action: str,
    resource_type: str,
    patient_id: Optional[str],
    decision: Dict[str, Any],
    ttl: Optional[int] = None
) -> bool:
    """
    Salva una decisione in cache.

    Args:
        decision: Dict con 'allowed' e 'reason'
        ttl: TTL in secondi (default: CACHE_TTL)

    Returns:
        True se salvato con successo
    """
    try:
        client = get_redis_client()
        key = _get_decision_cache_key(user_id, action, resource_type, patient_id)
        ttl = ttl or CACHE_TTL

        client.setex(key, ttl, json.dumps(decision))
        logger.debug(f"Cache SET: {key} (TTL: {ttl}s)")
        return True

    except redis.RedisError as e:
        logger.warning(f"Errore Redis set: {e}")
        return False


def invalidate_user_cache(user_id: str) -> int:
    """
    Invalida tutte le decisioni cache per un utente.
    Usare quando cambiano i permessi dell'utente.

    Returns:
        Numero di chiavi eliminate
    """
    try:
        client = get_redis_client()
        # Scan per trovare tutte le chiavi dell'utente
        pattern = f"{KEY_PREFIX_DECISION}*"
        deleted = 0

        # Nota: in produzione con molte chiavi, usare SCAN con batch
        for key in client.scan_iter(pattern, count=100):
            # Verifica se la chiave appartiene all'utente
            # (semplificato: elimina tutte le chiavi che matchano)
            client.delete(key)
            deleted += 1

        logger.info(f"Invalidate cache per user {user_id}: {deleted} chiavi")
        return deleted

    except redis.RedisError as e:
        logger.warning(f"Errore Redis invalidate: {e}")
        return 0


def clear_all_decision_cache() -> int:
    """Elimina tutta la cache delle decisioni."""
    try:
        client = get_redis_client()
        pattern = f"{KEY_PREFIX_DECISION}*"
        deleted = 0

        for key in client.scan_iter(pattern, count=100):
            client.delete(key)
            deleted += 1

        logger.info(f"Cache decisioni svuotata: {deleted} chiavi")
        return deleted

    except redis.RedisError as e:
        logger.warning(f"Errore Redis clear: {e}")
        return 0


# ============================================
# BUFFER AUDIT LOG
# ============================================

def buffer_audit_entry(entry: Dict[str, Any]) -> bool:
    """
    Aggiunge un entry al buffer audit in Redis.
    Il buffer viene svuotato periodicamente su PostgreSQL.

    Args:
        entry: Dict con user_id, action, resource_type, etc.

    Returns:
        True se aggiunto con successo
    """
    try:
        client = get_redis_client()
        # Aggiungi timestamp se non presente
        if 'timestamp' not in entry:
            entry['timestamp'] = datetime.now().isoformat()

        client.rpush(KEY_AUDIT_BUFFER, json.dumps(entry))
        return True

    except redis.RedisError as e:
        logger.warning(f"Errore Redis buffer audit: {e}")
        return False


def flush_audit_buffer(batch_size: int = 100) -> List[Dict[str, Any]]:
    """
    Recupera e rimuove entries dal buffer audit.

    Args:
        batch_size: Numero massimo di entries da recuperare

    Returns:
        Lista di audit entries
    """
    try:
        client = get_redis_client()
        entries = []

        # Usa pipeline per atomicità
        pipe = client.pipeline()
        for _ in range(batch_size):
            pipe.lpop(KEY_AUDIT_BUFFER)
        results = pipe.execute()

        for result in results:
            if result:
                entries.append(json.loads(result))

        if entries:
            logger.info(f"Flush audit buffer: {len(entries)} entries")

        return entries

    except redis.RedisError as e:
        logger.warning(f"Errore Redis flush audit: {e}")
        return []


def get_audit_buffer_size() -> int:
    """Ritorna il numero di entries nel buffer audit."""
    try:
        client = get_redis_client()
        return client.llen(KEY_AUDIT_BUFFER)
    except redis.RedisError as e:
        logger.warning(f"Errore Redis buffer size: {e}")
        return 0


# ============================================
# STATISTICHE
# ============================================

def _increment_stat(stat_name: str, amount: int = 1):
    """Incrementa una statistica."""
    try:
        client = get_redis_client()
        client.hincrby(KEY_STATS, stat_name, amount)
    except redis.RedisError:
        pass  # Non critico


def get_cache_stats() -> Dict[str, Any]:
    """Recupera statistiche della cache."""
    try:
        client = get_redis_client()
        stats = client.hgetall(KEY_STATS)

        hits = int(stats.get('cache_hits', 0))
        misses = int(stats.get('cache_misses', 0))
        total = hits + misses

        return {
            "cache_hits": hits,
            "cache_misses": misses,
            "hit_rate": round(hits / total * 100, 2) if total > 0 else 0,
            "audit_buffer_size": get_audit_buffer_size()
        }

    except redis.RedisError as e:
        return {"error": str(e)}


def reset_cache_stats():
    """Resetta le statistiche della cache."""
    try:
        client = get_redis_client()
        client.delete(KEY_STATS)
        logger.info("Cache stats resettate")
    except redis.RedisError as e:
        logger.warning(f"Errore Redis reset stats: {e}")


# ============================================
# CACHE UTENTI (per ridurre query DB)
# ============================================

def cache_user(user_id: str, user_data: Dict[str, Any], ttl: int = 600) -> bool:
    """Cache dati utente per 10 minuti."""
    try:
        client = get_redis_client()
        key = f"{KEY_PREFIX_USER}{user_id}"
        client.setex(key, ttl, json.dumps(user_data))
        return True
    except redis.RedisError as e:
        logger.warning(f"Errore cache user: {e}")
        return False


def get_cached_user(user_id: str) -> Optional[Dict[str, Any]]:
    """Recupera dati utente dalla cache."""
    try:
        client = get_redis_client()
        key = f"{KEY_PREFIX_USER}{user_id}"
        cached = client.get(key)
        return json.loads(cached) if cached else None
    except redis.RedisError as e:
        logger.warning(f"Errore get cached user: {e}")
        return None


def invalidate_cached_user(user_id: str) -> bool:
    """Invalida cache utente."""
    try:
        client = get_redis_client()
        key = f"{KEY_PREFIX_USER}{user_id}"
        client.delete(key)
        return True
    except redis.RedisError as e:
        logger.warning(f"Errore invalidate user: {e}")
        return False


# ============================================
# HEALTH CHECK
# ============================================

def health_check() -> Dict[str, Any]:
    """Verifica la connessione Redis."""
    try:
        client = get_redis_client()
        client.ping()
        return {
            "status": "healthy",
            "redis": "connected",
            "stats": get_cache_stats()
        }
    except redis.RedisError as e:
        return {"status": "unhealthy", "redis": str(e)}
