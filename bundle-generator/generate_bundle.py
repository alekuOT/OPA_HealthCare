"""
Bundle Generator per OPA Healthcare Authorization System
========================================================

Genera bundle OPA da PostgreSQL e li carica su MinIO.
Il bundle contiene:
- Policy Rego (.rego files)
- Dati utenti e pazienti (JSON)
- Manifest con revision

Esegue in loop con intervallo configurabile.
"""

import os
import sys
import json
import tarfile
import hashlib
import logging
import time
from io import BytesIO
from datetime import datetime

import psycopg2
from psycopg2.extras import RealDictCursor
from minio import Minio
from minio.error import S3Error

# Configurazione logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configurazione
POSTGRES_CONFIG = {
    'host': os.getenv('POSTGRES_HOST', 'postgres'),
    'port': int(os.getenv('POSTGRES_PORT', 5432)),
    'database': os.getenv('POSTGRES_DB', 'healthcare'),
    'user': os.getenv('POSTGRES_USER', 'healthcare_user'),
    'password': os.getenv('POSTGRES_PASSWORD', 'healthcare_secret')
}

MINIO_CONFIG = {
    'endpoint': os.getenv('MINIO_ENDPOINT', 'minio:9000'),
    'access_key': os.getenv('MINIO_ACCESS_KEY', 'minioadmin'),
    'secret_key': os.getenv('MINIO_SECRET_KEY', 'minioadmin123'),
    'secure': os.getenv('MINIO_SECURE', 'false').lower() == 'true'
}

BUNDLE_BUCKET = os.getenv('BUNDLE_BUCKET', 'opa-bundles')
BUNDLE_PATH = os.getenv('BUNDLE_PATH', 'healthcare/bundle.tar.gz')
BUNDLE_INTERVAL = int(os.getenv('BUNDLE_INTERVAL', 60))  # secondi
POLICIES_DIR = os.getenv('POLICIES_DIR', '/policies')


def get_db_connection():
    """Crea una connessione PostgreSQL."""
    return psycopg2.connect(**POSTGRES_CONFIG)


def get_minio_client():
    """Crea un client MinIO."""
    return Minio(
        MINIO_CONFIG['endpoint'],
        access_key=MINIO_CONFIG['access_key'],
        secret_key=MINIO_CONFIG['secret_key'],
        secure=MINIO_CONFIG['secure']
    )


def wait_for_services(max_retries: int = 30, delay: int = 2):
    """Attende che PostgreSQL e MinIO siano disponibili."""
    logger.info("Attesa servizi (PostgreSQL, MinIO)...")

    # Attendi PostgreSQL
    for i in range(max_retries):
        try:
            conn = get_db_connection()
            conn.close()
            logger.info("PostgreSQL disponibile")
            break
        except Exception as e:
            logger.warning(f"PostgreSQL non disponibile (tentativo {i+1}/{max_retries}): {e}")
            time.sleep(delay)
    else:
        logger.error("PostgreSQL non raggiungibile dopo timeout")
        sys.exit(1)

    # Attendi MinIO
    for i in range(max_retries):
        try:
            client = get_minio_client()
            client.list_buckets()
            logger.info("MinIO disponibile")
            break
        except Exception as e:
            logger.warning(f"MinIO non disponibile (tentativo {i+1}/{max_retries}): {e}")
            time.sleep(delay)
    else:
        logger.error("MinIO non raggiungibile dopo timeout")
        sys.exit(1)


def export_users() -> dict:
    """Esporta utenti da PostgreSQL nel formato OPA."""
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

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
        WHERE u.active = true
        GROUP BY u.id, u.nome, u.role, u.reparto, u.patient_id
    """)

    users = {}
    for row in cur.fetchall():
        users[row['id']] = {
            "id": row['id'],
            "nome": row['nome'],
            "role": row['role'],
            "reparto": row['reparto'],
            "patient_id": row['patient_id'],
            "specializzazioni": list(row['specializzazioni']),
            "assigned_patients": list(row['assigned_patients'])
        }

    cur.close()
    conn.close()

    logger.info(f"Esportati {len(users)} utenti")
    return {"users": users}


def export_patients() -> list:
    """Esporta pazienti da PostgreSQL."""
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)

    cur.execute("""
        SELECT id, nome, cognome, codice_fiscale, reparto, medico_curante, stato
        FROM patients
    """)

    patients = [dict(row) for row in cur.fetchall()]

    cur.close()
    conn.close()

    logger.info(f"Esportati {len(patients)} pazienti")
    return patients


def get_policy_files() -> list:
    """Trova tutti i file .rego nella directory policies."""
    policy_files = []

    if not os.path.exists(POLICIES_DIR):
        logger.warning(f"Directory policies non trovata: {POLICIES_DIR}")
        return policy_files

    for filename in os.listdir(POLICIES_DIR):
        if filename.endswith('.rego'):
            filepath = os.path.join(POLICIES_DIR, filename)
            policy_files.append((filename, filepath))
            logger.debug(f"Policy trovata: {filename}")

    logger.info(f"Trovate {len(policy_files)} policy")
    return policy_files


def create_bundle() -> tuple:
    """
    Crea il bundle OPA.

    Returns:
        Tuple (BytesIO buffer, revision string)
    """
    # Esporta dati
    users_data = export_users()
    patients_data = export_patients()

    # Calcola revision (hash dei dati)
    data_string = json.dumps({
        "users": users_data,
        "patients": patients_data,
        "timestamp": datetime.now().isoformat()
    }, sort_keys=True)
    revision = hashlib.sha256(data_string.encode()).hexdigest()[:12]

    # Manifest OPA
    manifest = {
        "revision": revision,
        "roots": ["healthcare", "users", "patients"]
    }

    # Crea bundle tar.gz in memoria
    bundle_buffer = BytesIO()

    with tarfile.open(fileobj=bundle_buffer, mode='w:gz') as tar:
        # Aggiungi manifest
        _add_json_to_tar(tar, ".manifest", manifest)

        # Aggiungi dati
        _add_json_to_tar(tar, "data.json", {
            "users": users_data["users"],
            "patients": patients_data
        })

        # Aggiungi policy
        for filename, filepath in get_policy_files():
            tar.add(filepath, arcname=filename)
            logger.debug(f"Aggiunta policy: {filename}")

    bundle_buffer.seek(0)
    bundle_size = bundle_buffer.getbuffer().nbytes

    logger.info(f"Bundle creato: revision={revision}, size={bundle_size} bytes")
    return bundle_buffer, revision


def _add_json_to_tar(tar: tarfile.TarFile, name: str, data: dict):
    """Aggiunge un file JSON al tar archive."""
    content = json.dumps(data, indent=2, ensure_ascii=False).encode('utf-8')
    info = tarfile.TarInfo(name=name)
    info.size = len(content)
    info.mtime = time.time()
    tar.addfile(info, BytesIO(content))


def ensure_bucket_exists(client: Minio):
    """Crea il bucket se non esiste."""
    try:
        if not client.bucket_exists(BUNDLE_BUCKET):
            client.make_bucket(BUNDLE_BUCKET)
            logger.info(f"Bucket creato: {BUNDLE_BUCKET}")
        else:
            logger.debug(f"Bucket esistente: {BUNDLE_BUCKET}")
    except S3Error as e:
        logger.error(f"Errore creazione bucket: {e}")
        raise


def upload_bundle(bundle_buffer: BytesIO, revision: str) -> bool:
    """Carica il bundle su MinIO."""
    try:
        client = get_minio_client()
        ensure_bucket_exists(client)

        bundle_size = bundle_buffer.getbuffer().nbytes
        bundle_buffer.seek(0)

        client.put_object(
            BUNDLE_BUCKET,
            BUNDLE_PATH,
            bundle_buffer,
            length=bundle_size,
            content_type='application/gzip',
            metadata={
                'revision': revision,
                'generated_at': datetime.now().isoformat()
            }
        )

        logger.info(f"Bundle caricato: {BUNDLE_BUCKET}/{BUNDLE_PATH} (revision: {revision})")
        return True

    except S3Error as e:
        logger.error(f"Errore upload bundle: {e}")
        return False


def generate_and_upload():
    """Genera e carica un nuovo bundle."""
    try:
        bundle_buffer, revision = create_bundle()
        success = upload_bundle(bundle_buffer, revision)

        if success:
            logger.info(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
                       f"Bundle aggiornato: {revision}")
        else:
            logger.error("Upload bundle fallito")

        return success

    except Exception as e:
        logger.error(f"Errore generazione bundle: {e}")
        return False


def main():
    """Entry point principale."""
    logger.info("=" * 50)
    logger.info("OPA Bundle Generator - Healthcare Authorization")
    logger.info("=" * 50)
    logger.info(f"PostgreSQL: {POSTGRES_CONFIG['host']}:{POSTGRES_CONFIG['port']}")
    logger.info(f"MinIO: {MINIO_CONFIG['endpoint']}")
    logger.info(f"Bundle: {BUNDLE_BUCKET}/{BUNDLE_PATH}")
    logger.info(f"Intervallo: {BUNDLE_INTERVAL}s")
    logger.info(f"Policies: {POLICIES_DIR}")
    logger.info("=" * 50)

    # Attendi che i servizi siano disponibili
    wait_for_services()

    # Genera bundle iniziale
    logger.info("Generazione bundle iniziale...")
    generate_and_upload()

    # Loop principale
    logger.info(f"Avvio loop (intervallo: {BUNDLE_INTERVAL}s)")
    while True:
        time.sleep(BUNDLE_INTERVAL)
        generate_and_upload()


if __name__ == '__main__':
    main()
