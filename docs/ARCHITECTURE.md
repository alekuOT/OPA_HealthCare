# Architettura del Sistema

## Panoramica

Il sistema OPA Healthcare Authorization è progettato come una soluzione enterprise per il controllo accessi in ambito sanitario. L'architettura segue i principi di alta disponibilità, scalabilità e sicurezza.

## Diagramma dell'Architettura

```
                                    ┌─────────────────────────────────────┐
                                    │            CLIENT                    │
                                    │    (Browser / Mobile / API Client)   │
                                    └─────────────────┬───────────────────┘
                                                      │
                                                      │ HTTP/HTTPS
                                                      ▼
                              ┌────────────────────────────────────────────┐
                              │              NGINX LOAD BALANCER           │
                              │                                            │
                              │   ┌─────────────┐    ┌─────────────────┐   │
                              │   │  Port 80    │    │    Port 8181    │   │
                              │   │  Backend LB │    │     OPA LB      │   │
                              │   └──────┬──────┘    └────────┬────────┘   │
                              └──────────┼────────────────────┼────────────┘
                                         │                    │
                    ┌────────────────────┼────────────────────┼─────────────────────┐
                    │                    │                    │                     │
                    ▼                    │                    ▼                     ▼
          ┌─────────────────┐            │         ┌─────────────────┐   ┌─────────────────┐
          │    BACKEND      │            │         │     OPA-1       │   │     OPA-2       │
          │     Flask       │            │         │  Policy Engine  │   │  Policy Engine  │
          │    :5000        │            │         │                 │   │     (HA)        │
          └────────┬────────┘            │         └────────┬────────┘   └────────┬────────┘
                   │                     │                  │                     │
                   │                     │                  └──────────┬──────────┘
                   │                     │                             │
    ┌──────────────┼──────────────┐      │                    ┌────────▼────────┐
    │              │              │      │                    │     MinIO       │
    ▼              ▼              ▼      │                    │  Bundle Store   │
┌────────┐  ┌──────────┐  ┌──────────┐   │                    │    S3-API       │
│PostgreSQL│  │  Redis   │  │ External │   │                    └─────────────────┘
│  :5432  │  │  :6379   │  │   Data   │   │                             ▲
│         │  │          │  │  :5001   │   │                             │
│ - users │  │ - cache  │  │          │   │                    ┌────────┴────────┐
│ - patients│ │ - audit │  │ - shifts │   │                    │ Bundle Generator│
│ - audit │  │   buffer │  │ - status │   │                    │   (Python)      │
└─────▲──┘  └────┬─────┘  └────┬─────┘   │                    └────────┬────────┘
      │          │             │         │                             │
      │    ┌─────┴─────┐       └─────────┴─────────────────────────────┘
      │    │  AUDIT    │                           │
      └────│  WORKER   │                     PostgreSQL
           │  (flush)  │                  (dati per bundle)
           └───────────┘
```

## Componenti

### 1. Nginx Load Balancer

**Funzione**: Distribuzione del carico e alta disponibilità

- **Porta 80**: Proxy per il backend Flask
- **Porta 8181**: Load balancing tra OPA-1 e OPA-2
- **Algoritmo**: Least connections con failover automatico
- **Health checks**: Verifica periodica dello stato dei backend

```nginx
upstream opa_cluster {
    least_conn;
    server opa-1:8181 weight=1 max_fails=3 fail_timeout=30s;
    server opa-2:8181 weight=1 max_fails=3 fail_timeout=30s;
}
```

### 2. Backend Flask

**Funzione**: API REST e interfaccia web per il sistema sanitario

**Responsabilità**:
- **Web GUI**: Interfaccia utente con Jinja2, HTMX, Tailwind CSS
- **Autenticazione JWT**: Login con username/password, token di accesso/refresh
- **Sessioni Flask**: Gestione sessioni per interfaccia web
- Interroga OPA per decisioni di autorizzazione
- Gestisce la cache delle decisioni
- Registra audit trail
- **CRUD Pazienti e Cartelle**: Operazioni complete via GUI e API

**Moduli principali**:
- `server.py`: API REST endpoints
- `web_routes.py`: Blueprint GUI (login, dashboard, CRUD)
- `auth.py`: JWT token generation/validation, bcrypt hashing
- `database.py`: Query PostgreSQL per tutte le entità
- `cache.py`: Gestione Redis per cache e audit buffer

**Flusso di una richiesta**:
```
1. Client → Backend: GET /api/pazienti/P001/cartella
2. Backend: Estrae user_id dall'header
3. Backend → Redis: Cerca decisione in cache
4. Se cache miss:
   Backend → OPA: POST /v1/data/healthcare/rbac/allow
5. Backend → Redis: Salva decisione in cache
6. Backend → Redis: Buffer entry audit
7. Backend → Client: Response (200 o 403)
```

### 3. OPA (Open Policy Agent)

**Funzione**: Policy engine per decisioni di autorizzazione

**Configurazione**:
- 2 istanze per alta disponibilità
- Bundle polling da MinIO ogni 10-30 secondi
- Decision logging su console

**Input della decisione**:
```json
{
  "input": {
    "user": {
      "id": "dr_rossi",
      "role": "medico",
      "reparto": "cardiologia",
      "assigned_patients": ["P001", "P002"]
    },
    "action": "read",
    "resource": {
      "type": "cartella_clinica",
      "patient_id": "P001"
    },
    "emergency": false
  }
}
```

### 4. PostgreSQL

**Funzione**: Database relazionale per dati persistenti

**Utenti Database** (principio del minimo privilegio):

| Utente | Privilegi | Uso |
|--------|-----------|-----|
| `healthcare_admin` | Tutti | Amministrazione, migrazioni |
| `healthcare_app` | SELECT, INSERT, UPDATE, DELETE (limitato) | Applicazione Flask |
| `healthcare_backup` | SELECT | Backup, reporting |

**Schema principale**:

```sql
-- Utenti del sistema (con password hash)
users (id, nome, role, reparto, patient_id, password_hash, active)

-- Specializzazioni mediche
user_specializations (user_id, specialization)

-- Assegnazione pazienti
user_assigned_patients (user_id, patient_id)

-- Pazienti
patients (id, nome, cognome, codice_fiscale, reparto, medico_curante, stato)

-- Cartelle cliniche (con metadata)
medical_records (id, patient_id, diagnosi, terapia, note,
                 record_type, confidential, created_by, updated_by)

-- Turni
shifts (id, user_id, reparto, shift_start, shift_end, active)

-- Audit log
audit_log (id, timestamp, user_id, action, resource_type, patient_id, allowed)
```

**Sicurezza**:
- Autenticazione SCRAM-SHA-256 (no trust)
- Porta non esposta all'esterno (solo rete Docker interna)
- DELETE consentito solo su tabelle specifiche per l'utente app

### 5. Redis

**Funzione**: Cache distribuita e buffer audit

**Struttura chiavi**:
```
opa:decision:<hash>     # Cache decisioni (TTL 5 min)
user:cache:<user_id>    # Cache dati utente (TTL 10 min)
audit:buffer            # Lista audit entries (flush periodico)
opa:stats               # Statistiche cache
```

**Benefici**:
- Riduzione latenza decisioni (~80% cache hit)
- Buffer audit per batch insert su PostgreSQL
- Invalidazione selettiva per utente

### 6. MinIO

**Funzione**: Storage S3-compatibile per bundle OPA

**Struttura**:
```
opa-bundles/
└── healthcare/
    └── bundle.tar.gz
        ├── .manifest          # Revision e metadata
        ├── data.json          # Dati utenti/pazienti
        ├── rbac.rego          # Policy RBAC
        ├── shifts.rego        # Policy turni
        ├── patient_access.rego
        └── sensitive_data.rego
```

### 7. Bundle Generator

**Funzione**: Genera bundle OPA da PostgreSQL

**Processo**:
1. Connessione a PostgreSQL
2. Export utenti con specializzazioni e pazienti assegnati
3. Export lista pazienti
4. Creazione archivio tar.gz con manifest
5. Upload su MinIO
6. Loop ogni 60 secondi

### 8. External Data Service

**Funzione**: Dati real-time per OPA

**Endpoints**:
- `GET /shifts/<user_id>/active` - Verifica turno attivo
- `GET /patients/<patient_id>/status` - Stato paziente
- `POST /emergency/check` - Verifica accesso emergenza

**Perché separato dal bundle**:
- I turni cambiano frequentemente
- Lo stato paziente può variare in tempo reale
- Decisioni critiche non devono dipendere da dati stantii

### 9. Audit Worker

**Funzione**: Persistenza audit log da Redis a PostgreSQL

**Processo**:
1. Attende disponibilità Redis e PostgreSQL
2. Ogni `AUDIT_FLUSH_INTERVAL` secondi (default: 30):
   - Legge batch di entries dal buffer Redis
   - Inserisce in batch nella tabella `audit_log`
   - Rimuove entries processate da Redis
3. Flush finale allo shutdown

**Configurazione**:
```bash
AUDIT_FLUSH_INTERVAL=30   # Intervallo flush (secondi)
AUDIT_BATCH_SIZE=100      # Max entries per batch
```

**Perché un worker separato**:
- Non blocca il backend durante le scritture DB
- Batch insert più efficiente di insert singoli
- Resiliente a picchi di traffico (buffer in Redis)
- Shutdown graceful garantisce nessuna perdita di dati

## Flussi di Dati

### Flusso Autenticazione JWT

```
┌────────┐  1. Login     ┌─────────┐  2. Verify    ┌──────────┐
│ Client │ ────────────▶ │ Backend │ ────────────▶ │PostgreSQL│
└────────┘ user/pass     └─────────┘  password     └──────────┘
     ▲                        │                          │
     │                   3. Hash Check                   │
     │                   (bcrypt)                        │
     │                        │                          │
     │  4. JWT Tokens         │                          │
     └────────────────────────┘
         access + refresh
```

**Dettagli**:
1. Client invia username e password
2. Backend recupera utente con password_hash da PostgreSQL
3. Verifica password con bcrypt
4. Genera access_token (30 min) e refresh_token (7 giorni)

### Flusso Autenticazione API Key (M2M)

```
┌────────┐  1. Request      ┌─────────┐  2. Verify    ┌──────────┐
│External│ ────────────────▶│ Backend │ ────────────▶ │PostgreSQL│
│ System │ X-API-Key header └─────────┘  hash lookup  └──────────┘
└────────┘                       │                          │
     ▲                      3. Validate                     │
     │                      - Hash SHA-256                  │
     │                      - Scope check                   │
     │                      - IP whitelist                  │
     │                      - Expiration                    │
     │  4. Response              │                          │
     └───────────────────────────┘
```

**Caratteristiche API Key**:
- **Prefisso `hc_`**: Identificazione rapida nei log
- **Hash SHA-256**: Chiave originale mai salvata
- **Scopes**: `read:patients`, `write:patients`, `read:records`, `write:records`, `admin`
- **IP Whitelist**: Restrizione opzionale per IP sorgente
- **Scadenza**: Data scadenza configurabile
- **Tracking**: Contatore utilizzi e timestamp ultimo uso

**Gestione**: GUI admin su `/admin/api-keys` o API REST `/api/admin/api-keys`

### Flusso Interfaccia Web (GUI)

```
┌─────────┐  1. GET /login   ┌─────────┐  2. Render    ┌──────────┐
│ Browser │ ───────────────▶ │ Backend │ ────────────▶ │  Jinja2  │
└─────────┘                  └─────────┘               │ Template │
     │                            │                    └──────────┘
     │  3. HTML + Tailwind CSS    │                          │
     │◀───────────────────────────┘◀─────────────────────────┘
     │
     │  4. POST /login (form)
     │──────────────────────────▶ Session Cookie
     │
     │  5. GET /dashboard
     │──────────────────────────▶ HTMX partials
```

**Tecnologie GUI**:
- **Jinja2**: Template engine per HTML dinamico
- **Tailwind CSS**: Styling via CDN
- **HTMX**: Interattività senza JavaScript custom (ricerca, paginazione)

### Flusso Autorizzazione Standard

```
┌────────┐  1. Request   ┌─────────┐  2. Auth Check  ┌───────┐
│ Client │ ────────────▶ │ Backend │ ─────────────▶  │  OPA  │
└────────┘               └─────────┘                 └───────┘
                              │                          │
                         3. Cache │                 4. Policy │
                              │                     Evaluation│
                              ▼                          │
                        ┌─────────┐              5. External │
                        │  Redis  │                   Data   │
                        └─────────┘                      │
                              │                          ▼
                              │                   ┌───────────┐
                         6. Audit                 │  External │
                           Buffer                 │   Data    │
                              │                   └───────────┘
                              ▼                          │
                        ┌──────────┐                     │
                        │PostgreSQL│◀────────────────────┘
                        └──────────┘
```

### Flusso Bundle Update

```
┌──────────┐  1. Export   ┌─────────────┐  2. Upload   ┌───────┐
│PostgreSQL│ ───────────▶ │   Bundle    │ ───────────▶ │ MinIO │
└──────────┘              │  Generator  │              └───────┘
                          └─────────────┘                   │
                                                      3. Poll│
                                                           │
                          ┌───────┐◀────────────────────────┘
                          │  OPA  │  4. Load Bundle
                          └───────┘
```

## Scalabilità

### Scalabilità Orizzontale

| Componente | Strategia |
|------------|-----------|
| OPA | Aggiungere istanze (opa-3, opa-4...) |
| Backend | Stateless, scalabile con replica |
| PostgreSQL | Read replica per query |
| Redis | Redis Cluster per sharding |

### Limiti e Raccomandazioni

| Scala | Configurazione |
|-------|----------------|
| < 1000 utenti | Stack attuale |
| 1000-10000 | +1 OPA, Redis Cluster |
| > 10000 | PostgreSQL replica, sharding dati |

## Sicurezza

### Principi

1. **Default Deny**: Ogni policy inizia con `default allow := false`
2. **Fail-Closed**: Errore di comunicazione = accesso negato
3. **Least Privilege**: Ogni ruolo ha solo i permessi necessari
4. **Defense in Depth**: Multipli livelli di controllo
5. **Secrets Management**: Credenziali in file .env (non committato)

### Punti di Controllo

```
1. Nginx: Rate limiting, security headers
2. Backend: Autenticazione JWT, validazione input
3. Password: Hash bcrypt con salt rounds=12
4. OPA: Autorizzazione policy-based
5. External Data: Verifica real-time (turni)
6. Database: Utenti separati, porte non esposte
```

### Rate Limiting (Nginx)

| Endpoint | Limite | Burst | Scopo |
|----------|--------|-------|-------|
| `/api/auth/login` | 5r/m | 3 | Protezione brute force |
| `/api/*` | 30r/s | 50 | API generale |
| `/*` | 10r/s | 20 | Pagine web |

### Security Headers

| Header | Valore | Protezione |
|--------|--------|------------|
| `Content-Security-Policy` | whitelist CDN | XSS, injection |
| `Strict-Transport-Security` | max-age=31536000 | Downgrade HTTPS |
| `X-Frame-Options` | DENY | Clickjacking |
| `X-Content-Type-Options` | nosniff | MIME sniffing |
| `Referrer-Policy` | strict-origin | Privacy |
| `Permissions-Policy` | geolocation=() | Feature restriction |

### Sicurezza Database

| Misura | Implementazione |
|--------|-----------------|
| Autenticazione | SCRAM-SHA-256 (no trust) |
| Utenti separati | admin, app, backup con privilegi diversi |
| Porte non esposte | PostgreSQL e Redis solo su rete Docker |
| DELETE limitato | Solo su tabelle specifiche per utente app |

### Sicurezza Autenticazione

| Misura | Implementazione |
|--------|-----------------|
| Password hashing | bcrypt con salt rounds=12 |
| Token JWT | Firmati con HS256, scadenza configurabile |
| Refresh token | Rotazione per sessioni lunghe |
| Sessioni Flask | Cookie HttpOnly, Secure in produzione |

### Audit Trail

Ogni accesso viene registrato con:
- Timestamp
- User ID
- Azione tentata
- Risorsa target
- Patient ID (se applicabile)
- Risultato (allowed/denied)
- Latenza decisione OPA
- Flag cache hit/miss

#### Flusso Audit Log

```
┌─────────┐    1. Richiesta    ┌─────────┐    2. Buffer    ┌───────┐
│ Client  │ ─────────────────▶ │ Backend │ ─────────────▶  │ Redis │
└─────────┘                    └─────────┘                 └───────┘
                                                               │
                                                          3. Flush
                                                          periodico
                                                               │
                               ┌──────────────┐                │
                               │ Audit Worker │ ◀──────────────┘
                               └──────┬───────┘
                                      │
                                 4. Batch
                                   Insert
                                      │
                                      ▼
                               ┌──────────┐
                               │PostgreSQL│
                               │audit_log │
                               └──────────┘
```

#### Audit Worker

Worker dedicato che esegue il flush periodico degli audit log:

| Parametro | Default | Descrizione |
|-----------|---------|-------------|
| `AUDIT_FLUSH_INTERVAL` | 30s | Intervallo tra flush |
| `AUDIT_BATCH_SIZE` | 100 | Entries massime per batch |

**Caratteristiche**:
- Shutdown graceful con flush finale
- Retry automatico su errori
- Attende disponibilità servizi all'avvio
- Log statistiche periodiche

## Resilienza

### Failover OPA

```
Client ──▶ Nginx ──┬──▶ OPA-1 (DOWN)
                   │
                   └──▶ OPA-2 (UP) ──▶ Response
```

Nginx rileva automaticamente OPA-1 down e redirige a OPA-2.

### Degraded Mode

Se Redis non disponibile:
- Decisioni calcolate sempre da OPA (no cache)
- Audit scritto direttamente su PostgreSQL
- Performance degradate ma sistema funzionante

## Monitoraggio

### Stack di Monitoraggio

```
┌─────────┐     /metrics     ┌────────────┐     query      ┌─────────┐
│ Backend │ ◀───────────────  │ Prometheus │ ◀────────────▶ │ Grafana │
│  :5000  │    scrape 15s    │   :9090    │                │  :3000  │
└─────────┘                  └────────────┘                └─────────┘
     │                             │
     │         ┌───────────────────┘
     ▼         ▼
┌─────────┐  ┌─────────┐
│  OPA-1  │  │  OPA-2  │
│  :8181  │  │  :8181  │
└─────────┘  └─────────┘
```

### Prometheus

**Configurazione**:
- Scrape interval: 15s
- Retention: 15 giorni
- Targets: backend:5000, opa-1:8181, opa-2:8181

**Accesso**: http://localhost:9090

### Grafana

**Dashboard preconfigurata**: "Healthcare System Overview"

| Sezione | Pannelli |
|---------|----------|
| Overview | Richieste/5m, Login falliti, Cache hit rate, Accessi negati |
| HTTP | Richieste per endpoint, Latenza p50/p95 |
| Auth | Tentativi autenticazione, Decisioni OPA |
| CRUD | Operazioni per tipo/entità, Rate nel tempo |
| Status | Distribuzione HTTP status codes |

**Accesso**: http://localhost:3000
- User: `admin` (configurabile via `GRAFANA_ADMIN_USER`)
- Password: da `.env` (`GRAFANA_ADMIN_PASSWORD`)

### Endpoint Prometheus

L'endpoint `/metrics` espone metriche in formato Prometheus.

### Metriche Disponibili

| Metrica | Tipo | Descrizione |
|---------|------|-------------|
| `healthcare_http_requests_total` | Counter | Richieste HTTP per endpoint/metodo/status |
| `healthcare_http_request_duration_seconds` | Histogram | Latenza richieste |
| `healthcare_auth_attempts_total` | Counter | Tentativi autenticazione (success/failure) |
| `healthcare_opa_decisions_total` | Counter | Decisioni OPA (allowed/denied) |
| `healthcare_opa_decision_duration_seconds` | Histogram | Latenza decisioni OPA |
| `healthcare_cache_operations_total` | Counter | Operazioni cache (hit/miss) |
| `healthcare_crud_operations_total` | Counter | Operazioni CRUD per entità |
| `healthcare_cache_hit_ratio` | Gauge | Hit rate cache (0-1) |

### Alerting Consigliato

| Condizione | Severità | Azione |
|------------|----------|--------|
| OPA non raggiungibile > 30s | Critical | Verifica container OPA |
| Cache hit rate < 50% | Warning | Verifica TTL cache |
| Latenza decisioni > 100ms p99 | Warning | Scala OPA o ottimizza policy |
| HTTP 5xx > 1% | Critical | Verifica logs backend |
| Login failures > 10/min | Warning | Possibile attacco brute force |
