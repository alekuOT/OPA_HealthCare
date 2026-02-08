# Guida all'Installazione

## Requisiti di Sistema

### Hardware Minimo
- CPU: 2 core
- RAM: 4 GB
- Disco: 10 GB

### Hardware Raccomandato
- CPU: 4 core
- RAM: 8 GB
- Disco: 20 GB SSD

### Software Richiesto
- Docker 20.10+
- Docker Compose 2.0+
- Git
- Bash (per script)
- curl (per test)

## Installazione

### 1. Clona il Repository

```bash
git clone https://github.com/YOUR_USERNAME/opa-healthcare.git
cd opa-healthcare
```

### 2. Configura le Variabili d'Ambiente

```bash
# Copia il file di esempio
cp .env.example .env

# Modifica se necessario
nano .env
```

**Variabili disponibili**:

| Variabile | Default | Descrizione |
|-----------|---------|-------------|
| **PostgreSQL** | | |
| `POSTGRES_DB` | `healthcare` | Nome database |
| `POSTGRES_USER` | `healthcare_admin` | Utente admin PostgreSQL |
| `POSTGRES_PASSWORD` | - | **Obbligatorio** - Password admin |
| `POSTGRES_APP_USER` | `healthcare_app` | Utente applicativo |
| `POSTGRES_APP_PASSWORD` | - | **Obbligatorio** - Password app |
| `POSTGRES_BACKUP_USER` | `healthcare_backup` | Utente backup (solo lettura) |
| `POSTGRES_BACKUP_PASSWORD` | - | **Obbligatorio** - Password backup |
| **Redis** | | |
| `REDIS_PASSWORD` | - | **Obbligatorio** - Password Redis |
| **MinIO** | | |
| `MINIO_ROOT_USER` | `minio_admin` | Username MinIO |
| `MINIO_ROOT_PASSWORD` | - | **Obbligatorio** - Password MinIO |
| **Flask/JWT** | | |
| `FLASK_SECRET_KEY` | - | **Obbligatorio** - Chiave segreta sessioni |
| `JWT_SECRET` | - | **Obbligatorio** - Chiave segreta JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Scadenza access token |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Scadenza refresh token |
| **Cache** | | |
| `CACHE_ENABLED` | `true` | Abilita cache Redis |
| `CACHE_TTL` | `300` | TTL cache decisioni (secondi) |
| `BUNDLE_INTERVAL` | `60` | Intervallo sync bundle (secondi) |

> **Sicurezza**: Tutte le password sono obbligatorie. Non usare i valori di esempio in produzione!

### 3. Avvia lo Stack

```bash
# Build e avvio
docker compose up -d --build

# Visualizza lo stato
docker compose ps
```

### 4. Attendi l'Inizializzazione

Lo stack richiede circa 30-60 secondi per essere completamente operativo:

```bash
# Controlla i log
docker compose logs -f

# Oppure attendi e verifica
sleep 30
./scripts/healthcheck.sh
```

### 5. Verifica l'Installazione

```bash
# Health check
curl http://localhost:5000/health

# Apri l'interfaccia web
open http://localhost:5000/login  # macOS
xdg-open http://localhost:5000/login  # Linux
start http://localhost:5000/login  # Windows
```

### 6. Accedi al Sistema

1. Apri `http://localhost:5000/login` nel browser
2. Usa le credenziali demo:
   - **Username**: `dr_rossi`
   - **Password**: `password123`
3. Esplora la dashboard e le funzionalità

## Configurazione Avanzata

### Personalizzare i Turni

I turni sono inizializzati con orari di esempio. Per modificarli:

```bash
# Connetti a PostgreSQL
docker exec -it healthcare-postgres psql -U healthcare_user -d healthcare

# Aggiorna i turni
UPDATE shifts
SET shift_start = NOW() - INTERVAL '1 hour',
    shift_end = NOW() + INTERVAL '8 hours'
WHERE active = true;

# Esci
\q
```

### Aggiungere Utenti

#### Metodo 1: Interfaccia Web (Consigliato)

1. Accedi come `admin_sistema`
2. Vai a **Amministrazione → Utenti**
3. Clicca **Nuovo Utente**
4. Compila il form (ID, nome, password, ruolo, reparto, specializzazioni)
5. Clicca **Crea Utente**

#### Metodo 2: SQL Diretto

Gli utenti devono avere una password hashata con bcrypt. Usa Python per generarla:

```bash
# Genera hash password
docker exec -it healthcare-backend python -c "
from auth import hash_password
print(hash_password('nuova_password'))
"
```

```sql
-- Connetti a PostgreSQL (usando la password da .env)
docker exec -it healthcare-postgres psql -U healthcare_admin -d healthcare

-- Aggiungi un nuovo medico con password hashata
INSERT INTO users (id, nome, role, reparto, password_hash, active)
VALUES ('dr_nuovo', 'Nome Cognome', 'medico', 'cardiologia',
        '$2b$12$...hash_generato...', true);

-- Aggiungi specializzazione
INSERT INTO user_specializations (user_id, specialization)
VALUES ('dr_nuovo', 'cardiologo');

-- Assegna pazienti
INSERT INTO user_assigned_patients (user_id, patient_id)
VALUES ('dr_nuovo', 'P001');
```

Il bundle OPA verrà aggiornato automaticamente entro 60 secondi.

> **Nota**: La password di default per gli utenti demo è `password123`.

### Aggiungere Pazienti

```sql
INSERT INTO patients (id, nome, cognome, codice_fiscale, reparto, medico_curante)
VALUES ('P006', 'Nuovo', 'Paziente', 'CODICE_FISCALE', 'cardiologia', 'dr_rossi');
```

### Modificare le Policy

1. Modifica i file in `policies/`
2. Riavvia il bundle generator:
   ```bash
   docker restart healthcare-bundle-generator
   ```
3. Attendi 10-30 secondi per il reload

### Configurare HTTPS (Produzione)

Per produzione, configura HTTPS su nginx:

```nginx
# nginx/nginx.conf
server {
    listen 443 ssl;
    ssl_certificate /etc/nginx/certs/cert.pem;
    ssl_certificate_key /etc/nginx/certs/key.pem;

    # ... resto della configurazione
}
```

Monta i certificati nel container:
```yaml
# docker-compose.yml
nginx:
  volumes:
    - ./certs:/etc/nginx/certs:ro
```

## Installazione Senza Docker

### 1. PostgreSQL

```bash
# Ubuntu/Debian
sudo apt install postgresql-16

# Crea database
sudo -u postgres createdb healthcare
sudo -u postgres createuser healthcare_user

# Importa schema
psql -U healthcare_user -d healthcare -f db/init.sql
```

### 2. Redis

```bash
# Ubuntu/Debian
sudo apt install redis-server
sudo systemctl start redis
```

### 3. MinIO

```bash
# Download e avvio
wget https://dl.min.io/server/minio/release/linux-amd64/minio
chmod +x minio
./minio server /data --console-address ":9001"
```

### 4. OPA

```bash
# Download
curl -L -o opa https://openpolicyagent.org/downloads/latest/opa_linux_amd64
chmod +x opa

# Avvio
./opa run --server --config-file=opa/opa-config.yaml
```

### 5. Backend Python

```bash
cd app
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python server.py
```

### 6. External Data Service

```bash
cd external-data
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python server.py
```

### 7. Bundle Generator

```bash
cd bundle-generator
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python generate_bundle.py
```

## Aggiornamento

### Aggiornare le Immagini Docker

```bash
# Pull nuove immagini
docker compose pull

# Riavvia con nuove immagini
docker compose up -d --build
```

### Aggiornare il Codice

```bash
# Pull modifiche
git pull

# Rebuild
docker compose up -d --build
```

### Backup Prima dell'Aggiornamento

```bash
# Backup PostgreSQL
docker exec healthcare-postgres pg_dump -U healthcare_user healthcare > backup.sql

# Backup volumi
docker run --rm -v healthcare-postgres-data:/data -v $(pwd):/backup \
  alpine tar czf /backup/postgres_backup.tar.gz /data
```

## Disinstallazione

```bash
# Ferma e rimuovi container
docker compose down

# Rimuovi anche i volumi (ATTENZIONE: elimina i dati!)
docker compose down -v

# Rimuovi immagini
docker rmi $(docker images 'progetto_opa*' -q)
```

## Verifica Post-Installazione

### Checklist

- [ ] `docker compose ps` mostra tutti i container "healthy"
- [ ] `curl http://localhost:5000/health` restituisce status "healthy"
- [ ] Pagina login accessibile su http://localhost:5000/login
- [ ] Login con `dr_rossi` / `password123` funziona
- [ ] Dashboard mostra pazienti assegnati
- [ ] MinIO Console accessibile su http://localhost:9001
- [ ] Bundle presente in MinIO (bucket: opa-bundles)
- [ ] PostgreSQL e Redis NON accessibili dall'esterno (porte non esposte)
- [ ] Security headers presenti nelle risposte HTTP
- [ ] Endpoint `/metrics` restituisce metriche Prometheus
- [ ] Rate limiting attivo (429 dopo troppi tentativi di login)

### Test Completo

```bash
./scripts/healthcheck.sh
```

Output atteso:
```
============================================
  Healthcare Stack - Health Check
============================================

--- Infrastructure Services ---
PostgreSQL:         OK
Redis:              OK
MinIO:              OK

--- Application Services ---
OPA-1:              OK
OPA-2:              OK
External Data:      OK
Backend:            OK
Nginx (OPA LB):     OK
Nginx (Backend LB): OK

--- Bundle & Policy Check ---
OPA Bundle:         OK (Policy loaded)

============================================
All services healthy!
```

### Verifica Security Headers

```bash
# Verifica headers di sicurezza
curl -I http://localhost:5000/ 2>/dev/null | grep -E "(Content-Security|Strict-Transport|X-Frame|X-Content-Type|Referrer-Policy)"
```

Output atteso:
```
Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://unpkg.com; style-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com; img-src 'self' data:; font-src 'self'
Strict-Transport-Security: max-age=31536000; includeSubDomains
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
```

### Verifica Rate Limiting

```bash
# Test protezione brute force login (5 tentativi/minuto)
for i in {1..7}; do
  echo "Tentativo $i:"
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:5000/api/auth/login \
    -H "Content-Type: application/json" \
    -d '{"username":"test","password":"wrong"}'
  sleep 1
done
```

Output atteso: I primi 5 tentativi restituiscono `401`, dal 6° in poi `429` (Too Many Requests).

### Verifica Metriche Prometheus

```bash
# Endpoint metriche
curl -s http://localhost:5000/metrics | head -30
```

Output atteso (esempio):
```
# HELP healthcare_http_requests_total Total HTTP requests
# TYPE healthcare_http_requests_total counter
healthcare_http_requests_total{endpoint="/",method="GET",status="200"} 5.0
healthcare_http_requests_total{endpoint="/login",method="GET",status="200"} 3.0
# HELP healthcare_auth_attempts_total Authentication attempts
# TYPE healthcare_auth_attempts_total counter
healthcare_auth_attempts_total{result="success"} 2.0
healthcare_auth_attempts_total{result="failure"} 1.0
# HELP healthcare_opa_decisions_total OPA authorization decisions
# TYPE healthcare_opa_decisions_total counter
healthcare_opa_decisions_total{result="allow"} 10.0
healthcare_opa_decisions_total{result="deny"} 2.0
```

### Verifica Validazione Input

```bash
# Test validazione - ID paziente invalido
curl -X POST http://localhost:5000/api/pazienti \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"id": "INVALIDO", "nome": "Test", "cognome": "User"}'
```

Output atteso:
```json
{
  "error": true,
  "code": 400,
  "message": "Dati non validi",
  "details": ["id: Formato non valido (deve essere P seguito da 3 cifre, es. P001)"]
}
```
