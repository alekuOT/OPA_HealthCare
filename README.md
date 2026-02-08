# OPA Healthcare Authorization System

[![Docker](https://img.shields.io/badge/Docker-Ready-blue?logo=docker)](https://www.docker.com/)
[![OPA](https://img.shields.io/badge/OPA-Policy%20Engine-green)](https://www.openpolicyagent.org/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Sistema **enterprise** di controllo accessi per applicazioni sanitarie basato su [Open Policy Agent (OPA)](https://www.openpolicyagent.org/), con alta disponibilità, caching e audit trail.

## Caratteristiche

- **Interfaccia Web Moderna**: GUI con Jinja2, HTMX e Tailwind CSS
- **Autenticazione JWT + API Key**: Login sicuro con JWT e API Key per integrazioni M2M
- **RBAC Multi-livello**: Gestione accessi basata su ruoli (medico, infermiere, amministrativo, admin)
- **CRUD Completo**: Gestione pazienti, cartelle cliniche e utenti via GUI e API
- **Verifica Turni Real-time**: Accesso consentito solo a personale in turno
- **Alta Disponibilità**: 2 istanze OPA con load balancer nginx
- **Rate Limiting**: Protezione brute force e DDoS via nginx
- **Security Headers**: CSP, HSTS, X-Frame-Options e altri
- **Monitoraggio Completo**: Prometheus + Grafana con dashboard preconfigurata
- **Metriche Prometheus**: Endpoint `/metrics` per monitoring
- **Validazione Input**: Modulo centralizzato con pattern e limiti
- **Audit Persistente**: Worker dedicato per flush audit Redis → PostgreSQL
- **Sicurezza Database**: Utenti PostgreSQL separati con privilegi minimi
- **Caching Intelligente**: Redis per decisioni con TTL configurabile
- **Audit Trail Completo**: Logging su PostgreSQL di ogni accesso
- **Bundle Dinamici**: Policy e dati sincronizzati automaticamente via MinIO
- **Protezione Dati Sensibili**: Accesso a dati psichiatrici/HIV solo per specialisti

## Architettura

```
                     ┌─────────────────┐
                     │   nginx (LB)    │
                     │  :80 / :8181    │
                     └────────┬────────┘
                              │
         ┌────────────────────┼────────────────────┐
         │                    │                    │
         ▼                    ▼                    ▼
   ┌──────────┐        ┌──────────┐        ┌──────────┐
   │ Backend  │        │  OPA-1   │        │  OPA-2   │
   │  Flask   │        │ (bundle) │        │ (bundle) │
   │  :5000   │        └────┬─────┘        └────┬─────┘
   └────┬─────┘             └─────────┬─────────┘
        │                             │
        │                    ┌────────▼────────┐
        │                    │     MinIO       │
        │                    │  Bundle Store   │
        │                    │  :9000/:9001    │
        │                    └─────────────────┘
        │
   ┌────┴─────┐    ┌─────────┐    ┌───────────────┐
   │PostgreSQL│    │  Redis  │    │ External Data │
   │  :5432   │    │  :6379  │    │    :5001      │
   └──────────┘    └─────────┘    └───────────────┘
```

## Quick Start

```bash
# 1. Clona il repository
git clone https://github.com/YOUR_USERNAME/opa-healthcare.git
cd opa-healthcare

# 2. Configura le variabili d'ambiente
cp .env.example .env
# Modifica .env con password sicure per produzione

# 3. Avvia lo stack
docker compose up -d --build
# Se la porta 5000 è occupata: BACKEND_PORT=5002 docker compose up -d --build

# 4. Attendi che tutti i servizi siano healthy (~30s)
docker compose ps

# 5. Apri l'interfaccia web
# http://localhost:5000/login
# (oppure http://localhost:5002/login se hai impostato BACKEND_PORT=5002)

# 6. Accedi con le credenziali demo
# Username: dr_rossi | Password: password123
```

### Credenziali Demo

| Username | Password | Ruolo | Reparto |
|----------|----------|-------|---------|
| `dr_rossi` | password123 | Medico | Cardiologia |
| `dr_bianchi` | password123 | Medico | Psichiatria |
| `inf_verdi` | password123 | Infermiere | Cardiologia |
| `admin_sistema` | password123 | Admin | - |
| `amm_gialli` | password123 | Amministrativo | - |

## Stack Tecnologico

| Componente | Tecnologia | Scopo |
|------------|------------|-------|
| **Frontend** | Jinja2 + HTMX + Tailwind | Interfaccia web moderna |
| **Autenticazione** | JWT + API Key + bcrypt | Login sicuro + integrazioni M2M |
| Policy Engine | OPA (x2) | Decisioni di autorizzazione |
| Load Balancer | Nginx | HA e distribuzione carico |
| Database | PostgreSQL 16 | Dati persistenti (3 utenti separati) |
| Cache | Redis 7 | Cache decisioni + audit buffer |
| Bundle Storage | MinIO | Storage S3-compatibile |
| Backend | Flask/Python | API REST + Web Routes |
| **Monitoraggio** | Prometheus + Grafana | Metriche e dashboard |
| Audit Worker | Python | Flush audit Redis → PostgreSQL |

## Servizi e Porte

| Servizio | Porta | Descrizione |
|----------|-------|-------------|
| **Web GUI** | 5000 | Interfaccia web (login, dashboard, CRUD) |
| Backend API | 5000 | API REST + Web Routes |
| **Grafana** | 3000 | Dashboard monitoraggio |
| Prometheus | 9090 | Metriche e alerting |
| OPA (via nginx) | 8181 | Policy engine (load balanced) |
| MinIO Console | 9001 | Web UI MinIO |
| PostgreSQL | interna | Database (non esposta) |
| Redis | interna | Cache (non esposta) |

> **Nota Sicurezza**: PostgreSQL e Redis non sono esposti all'esterno. Accessibili solo dalla rete Docker interna.

## Ruoli e Permessi

| Ruolo | Pazienti | Cartella Clinica | Dati Sensibili | Richiede Turno |
|-------|----------|------------------|----------------|----------------|
| Medico | R (assegnati) | R/W/D (assegnati) | Solo specialisti | Sì |
| Infermiere | R (reparto) | R (reparto) | No | Sì |
| Amministrativo | CRUD | No | No | No |
| Admin | CRUD | CRUD | R | No |

**Legenda**: R=Read, W=Write, D=Delete, CRUD=Create/Read/Update/Delete

## Esempi di Utilizzo

### Interfaccia Web (GUI)

1. **Login**: Apri `http://localhost:5000/login` e accedi con le credenziali
2. **Dashboard**: Visualizza i pazienti assegnati e le statistiche
3. **Gestione Pazienti**: Crea, modifica, elimina pazienti (admin/amministrativo)
4. **Cartelle Cliniche**: Crea e gestisci cartelle cliniche
5. **Documenti Paziente**: Upload/download da dettaglio paziente (con autorizzazione OPA)

### API con JWT

```bash
# 1. Login per ottenere token
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "dr_rossi", "password": "password123"}'
# Response: {"access_token": "eyJ...", "refresh_token": "eyJ..."}

# 2. Usa il token per le richieste API
curl -H "Authorization: Bearer <access_token>" \
  http://localhost:5000/api/pazienti

# 3. Refresh del token
curl -X POST http://localhost:5000/api/auth/refresh \
  -H "Authorization: Bearer <refresh_token>"
```

### API Key per Integrazioni M2M

Per sistemi esterni (LIS, RIS, HIS) che necessitano accesso automatico:

```bash
# 1. Crea API Key (richiede admin)
curl -X POST http://localhost:5000/api/admin/api-keys \
  -H "Authorization: Bearer <admin_token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"LIS Integration","scopes":["read:patients","write:records"]}'
# Response: {"api_key": "hc_abc123...", "warning": "Salva questa chiave!"}

# 2. Usa l'API Key per le richieste
curl -H "X-API-Key: hc_abc123..." \
  http://localhost:5000/api/pazienti

# 3. Gestione via GUI: http://localhost:5000/admin/api-keys
```

**Scopes disponibili:** `read:patients`, `write:patients`, `read:records`, `write:records`, `admin`

### Accesso di emergenza (bypass verifica turno)
```bash
curl -H "Authorization: Bearer <token>" -H "X-Emergency: true" \
  http://localhost:5000/api/pazienti/P001/cartella
# Response: 200 OK (anche se non in turno)
```

### Upload documenti cartella clinica (semplificato)

Formati supportati: `jpg`, `jpeg`, `png`, `pdf`, `doc`, `docx` (default max `10MB`).

I documenti sono associati a una **cartella clinica specifica** (`record_id`).

Per installazioni già avviate con volume PostgreSQL esistente, aggiorna schema tabella:

```bash
docker compose exec postgres sh -lc \
  'PGPASSWORD="$POSTGRES_PASSWORD" psql -h localhost -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
   CREATE TABLE IF NOT EXISTS patient_documents (
     id BIGSERIAL PRIMARY KEY,
     patient_id VARCHAR(50) REFERENCES patients(id) ON DELETE CASCADE,
     medical_record_id INTEGER REFERENCES medical_records(id) ON DELETE CASCADE,
     original_filename VARCHAR(255) NOT NULL,
     stored_filename VARCHAR(255) NOT NULL UNIQUE,
     mime_type VARCHAR(100) NOT NULL,
     file_size_bytes BIGINT NOT NULL,
     storage_path TEXT NOT NULL,
     uploaded_by VARCHAR(50) REFERENCES users(id),
     created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
   );
   ALTER TABLE patient_documents ADD COLUMN IF NOT EXISTS medical_record_id INTEGER;
   CREATE INDEX IF NOT EXISTS idx_patient_documents_record ON patient_documents(medical_record_id);
   CREATE INDEX IF NOT EXISTS idx_patient_documents_patient ON patient_documents(patient_id);
   CREATE INDEX IF NOT EXISTS idx_patient_documents_uploaded_by ON patient_documents(uploaded_by);
  "'
```

```bash
# 1. Upload documento
curl -X POST "http://localhost:5000/api/cartelle/1/documenti" \
  -H "Authorization: Bearer <access_token>" \
  -F "file=@/path/referto.pdf"

# 2. Lista documenti della cartella
curl -H "Authorization: Bearer <access_token>" \
  "http://localhost:5000/api/cartelle/1/documenti"

# 3. Download documento
curl -L -H "Authorization: Bearer <access_token>" \
  "http://localhost:5000/api/cartelle/1/documenti/1/download" \
  -o referto.pdf
```

## Monitoraggio con Grafana

Accedi alla dashboard di monitoraggio:

- **URL**: http://localhost:3000
- **Credenziali default**: admin / admin (cambiarle al primo accesso)

**Dashboard "Healthcare System Overview"** include:
- Richieste HTTP per endpoint e status code
- Latenza p50/p95
- Tentativi di autenticazione (successi/fallimenti)
- Decisioni OPA (allow/deny)
- Operazioni CRUD per entità
- Cache hit rate

**Prometheus**: http://localhost:9090 per query dirette sulle metriche.

## Documentazione

| Documento | Descrizione |
|-----------|-------------|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architettura dettagliata |
| [docs/API.md](docs/API.md) | Documentazione API REST |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Guida installazione |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Risoluzione problemi |
| [CHANGELOG.md](CHANGELOG.md) | Cronologia versioni |

## Comandi Utili

```bash
# Avvia lo stack
docker compose up -d

# Ferma lo stack
docker compose down

# Visualizza log
docker compose logs -f backend

# Health check completo
./scripts/healthcheck.sh

# Statistiche cache (richiede JWT admin)
TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"user_id":"admin_sistema","password":"password123"}' | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" http://localhost:5000/api/stats/cache

# Ricarica policy (trigger bundle regeneration)
docker restart healthcare-bundle-generator

# Test failover OPA
docker stop healthcare-opa-1
curl -H "Authorization: Bearer $TOKEN" http://localhost:5000/api/pazienti
docker start healthcare-opa-1

# Regressione sicurezza GUI (IDOR/BOLA)
bash tests/test_web_authorization.sh
```

## Struttura del Progetto

```
.
├── app/                      # Backend Flask
│   ├── server.py            # Server principale + API
│   ├── web_routes.py        # Route GUI (Blueprint)
│   ├── auth.py              # Autenticazione JWT + API Key
│   ├── database.py          # CRUD PostgreSQL
│   ├── cache.py             # Gestione Redis
│   ├── metrics.py           # Metriche Prometheus
│   ├── validators.py        # Validazione input
│   ├── audit_worker.py      # Worker flush audit Redis → PostgreSQL
│   ├── templates/           # Template Jinja2
│   │   ├── base.html        # Layout principale
│   │   ├── auth/            # Login
│   │   ├── staff/           # Dashboard, pazienti
│   │   ├── admin/           # Pannello admin, API Keys
│   │   ├── cartelle/        # Cartelle cliniche
│   │   └── components/      # Navbar, sidebar
│   ├── Dockerfile
│   └── requirements.txt
├── grafana/                  # Configurazione Grafana
│   ├── provisioning/        # Datasources e dashboard
│   └── dashboards/          # Dashboard JSON
├── prometheus/               # Configurazione Prometheus
│   └── prometheus.yml       # Scrape config
├── bundle-generator/         # Generatore bundle OPA
├── external-data/            # API dati real-time
├── db/                       # Database
│   ├── init.sql             # Schema + dati iniziali
│   ├── init-users.sh        # Creazione utenti separati
│   └── config/
│       └── pg_hba.conf      # Autenticazione PostgreSQL
├── nginx/                    # Load balancer
├── opa/                      # Configurazione OPA
├── policies/                 # Policy Rego
│   ├── rbac.rego            # RBAC + CRUD permissions
│   ├── shifts.rego
│   ├── patient_access.rego
│   └── sensitive_data.rego
├── scripts/                  # Script utility
├── tests/                    # Test
├── docs/                     # Documentazione
├── docker-compose.yml
├── .env                      # Variabili ambiente (NON COMMITTARE)
├── .env.example              # Template variabili
└── README.md
```

## Requisiti di Sistema

- Docker 20.x+
- Docker Compose 2.x+
- 4GB RAM minimo (8GB raccomandati)
- 10GB spazio disco

## Sicurezza

- **Autenticazione JWT + API Key**: Token firmati con scadenza, API Key con hash SHA-256
- **Nessun Bypass Header**: Tutti gli endpoint richiedono autenticazione valida (JWT o API Key)
- **API Key Sicure**: Hash SHA-256, scopes granulari, IP whitelist, scadenza configurabile
- **Utenti DB Separati**: Principio del minimo privilegio per accesso database
- **Porte Non Esposte**: PostgreSQL e Redis accessibili solo internamente
- **Default Deny**: Tutto è negato a meno che esplicitamente permesso
- **Fail-Closed**: Se OPA non risponde, l'accesso è negato
- **Verifica Turni**: Personale medico deve essere in turno attivo
- **Audit Completo**: Ogni tentativo di accesso è registrato
- **Cache Sicura**: Le decisioni di emergenza non vengono cachate
- **SCRAM-SHA-256**: Autenticazione forte per connessioni PostgreSQL
- **Password Hashate**: bcrypt con salt per tutte le password utente

## Licenza

MIT License - vedi [LICENSE](LICENSE)

## Contribuire

1. Fork del repository
2. Crea un branch (`git checkout -b feature/nuova-funzionalita`)
3. Commit delle modifiche (`git commit -am 'Aggiunge nuova funzionalità'`)
4. Push al branch (`git push origin feature/nuova-funzionalita`)
5. Apri una Pull Request
