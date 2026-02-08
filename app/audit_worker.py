#!/usr/bin/env python3
"""
Audit Worker per Healthcare Authorization System
=================================================

Worker che esegue il flush periodico degli audit log
da Redis a PostgreSQL.

Configurazione via variabili d'ambiente:
- AUDIT_FLUSH_INTERVAL: Intervallo flush in secondi (default: 30)
- AUDIT_BATCH_SIZE: Numero max entries per batch (default: 100)
"""

import os
import sys
import time
import signal
import logging
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('audit_worker')

# Configurazione
FLUSH_INTERVAL = int(os.getenv('AUDIT_FLUSH_INTERVAL', 30))
BATCH_SIZE = int(os.getenv('AUDIT_BATCH_SIZE', 100))

# Flag per shutdown graceful
_shutdown = False


def signal_handler(signum, frame):
    """Gestisce segnali di shutdown."""
    global _shutdown
    logger.info(f"Ricevuto segnale {signum}, avvio shutdown...")
    _shutdown = True


def wait_for_services():
    """Attende che Redis e PostgreSQL siano disponibili."""
    from cache import get_redis_client
    from database import init_connection_pool

    max_retries = 30
    retry_interval = 2

    # Attendi Redis
    logger.info("Attendo connessione Redis...")
    for i in range(max_retries):
        try:
            client = get_redis_client()
            client.ping()
            logger.info("Redis connesso")
            break
        except Exception as e:
            logger.warning(f"Redis non disponibile (tentativo {i+1}/{max_retries}): {e}")
            time.sleep(retry_interval)
    else:
        logger.error("Impossibile connettersi a Redis")
        return False

    # Attendi PostgreSQL
    logger.info("Attendo connessione PostgreSQL...")
    for i in range(max_retries):
        try:
            init_connection_pool()
            logger.info("PostgreSQL connesso")
            break
        except Exception as e:
            logger.warning(f"PostgreSQL non disponibile (tentativo {i+1}/{max_retries}): {e}")
            time.sleep(retry_interval)
    else:
        logger.error("Impossibile connettersi a PostgreSQL")
        return False

    return True


def flush_audit_buffer():
    """
    Esegue il flush del buffer audit da Redis a PostgreSQL.

    Returns:
        Tupla (entries_read, entries_inserted)
    """
    from cache import flush_audit_buffer as redis_flush, get_audit_buffer_size
    from database import batch_insert_audit_logs

    # Leggi dimensione buffer
    buffer_size = get_audit_buffer_size()

    if buffer_size == 0:
        return 0, 0

    logger.info(f"Buffer audit contiene {buffer_size} entries")

    # Recupera entries da Redis (le rimuove atomicamente)
    entries = redis_flush(batch_size=BATCH_SIZE)

    if not entries:
        return 0, 0

    # Inserisci in PostgreSQL
    inserted = batch_insert_audit_logs(entries)

    return len(entries), inserted


def run_worker():
    """Loop principale del worker."""
    logger.info("=" * 50)
    logger.info("Audit Worker avviato")
    logger.info(f"Intervallo flush: {FLUSH_INTERVAL}s")
    logger.info(f"Batch size: {BATCH_SIZE}")
    logger.info("=" * 50)

    total_flushed = 0
    total_inserted = 0
    cycles = 0

    while not _shutdown:
        try:
            # Esegui flush
            flushed, inserted = flush_audit_buffer()

            if flushed > 0:
                total_flushed += flushed
                total_inserted += inserted
                logger.info(
                    f"Flush completato: {inserted}/{flushed} entries "
                    f"(totale: {total_inserted}/{total_flushed})"
                )

            cycles += 1

            # Log statistiche periodiche (ogni 10 cicli)
            if cycles % 10 == 0:
                logger.info(
                    f"Statistiche worker: {cycles} cicli, "
                    f"{total_flushed} letti, {total_inserted} inseriti"
                )

        except Exception as e:
            logger.error(f"Errore durante flush: {e}")

        # Attendi prossimo ciclo (interrompibile per shutdown)
        for _ in range(FLUSH_INTERVAL):
            if _shutdown:
                break
            time.sleep(1)

    # Flush finale prima di terminare
    logger.info("Eseguo flush finale prima dello shutdown...")
    try:
        flushed, inserted = flush_audit_buffer()
        if flushed > 0:
            logger.info(f"Flush finale: {inserted}/{flushed} entries")
    except Exception as e:
        logger.error(f"Errore flush finale: {e}")

    logger.info("Audit Worker terminato")


def main():
    """Entry point."""
    # Registra signal handlers
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    # Attendi che i servizi siano disponibili
    if not wait_for_services():
        logger.error("Servizi non disponibili, uscita")
        sys.exit(1)

    # Avvia worker loop
    run_worker()


if __name__ == '__main__':
    main()
