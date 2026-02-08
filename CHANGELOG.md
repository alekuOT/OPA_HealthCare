# Changelog

Tutte le modifiche significative a questo progetto sono documentate in questo file.

Il formato è basato su [Keep a Changelog](https://keepachangelog.com/it/1.0.0/),
e questo progetto aderisce a [Semantic Versioning](https://semver.org/lang/it/).

## [2.4.0] - 2026-02-01

### Aggiunto

#### Audit Worker - Flush Periodico Buffer
- **Nuovo servizio `audit-worker`**: Worker dedicato per flush audit log
- **Persistenza audit**: Buffer Redis → PostgreSQL automatico
- **Configurazione flessibile**:
  - `AUDIT_FLUSH_INTERVAL`: Intervallo flush (default: 30s)
  - `AUDIT_BATCH_SIZE`: Entries per batch (default: 100)
- **Shutdown graceful**: Flush finale prima della terminazione
- **Retry logic**: Attende disponibilità Redis e PostgreSQL all'avvio

#### Dashboard Grafana & Prometheus
- **Prometheus**: Scraping metriche da backend e OPA
  - Retention 15 giorni
  - Scrape interval 15s
  - Accessibile su porta 9090
- **Grafana**: Visualizzazione metriche
  - Dashboard preconfigurata "Healthcare System Overview"
  - Datasource Prometheus auto-provisioned
  - Accessibile su porta 3000
- **Pannelli Dashboard**:
  - Overview: richieste/5m, login falliti, cache hit rate, accessi negati
  - HTTP: richieste per endpoint, latenza p50/p95
  - Auth: tentativi autenticazione, decisioni OPA (allow/deny)
  - CRUD: operazioni per tipo/entità, rate nel tempo
  - Status Codes: distribuzione 2xx/4xx/5xx

#### API Key Management
- **Autenticazione M2M**: API Keys per integrazioni machine-to-machine (LIS, RIS, HIS)
- **Generazione sicura**: Chiavi con prefisso `hc_`, hash SHA-256 (chiave originale mai salvata)
- **Scopes granulari**: `read:patients`, `write:patients`, `read:records`, `write:records`, `read:users`, `admin`
- **IP Whitelist**: Restrizione opzionale per IP sorgente
- **Scadenza configurabile**: Data scadenza opzionale
- **Tracking utilizzo**: Contatore utilizzi, timestamp ultimo uso
- **API REST completa**:
  - `GET /api/admin/api-keys`: Lista chiavi
  - `POST /api/admin/api-keys`: Crea nuova chiave
  - `GET /api/admin/api-keys/<id>`: Dettaglio chiave
  - `PUT /api/admin/api-keys/<id>`: Modifica chiave
  - `POST /api/admin/api-keys/<id>/revoke`: Revoca chiave
  - `DELETE /api/admin/api-keys/<id>`: Elimina chiave
  - `GET /api/admin/api-keys/scopes`: Lista scopes disponibili
- **GUI Web completa**:
  - Lista API Keys con stato (attiva/revocata/scaduta)
  - Form creazione con selezione scopes e IP whitelist
  - Pagina dettaglio con esempio curl
  - Revoca con conferma
- **Decoratori autenticazione**:
  - `@api_key_required(scope)`: Solo API key
  - `@jwt_or_api_key_required(scope)`: JWT o API key

#### Funzioni Database
- `batch_insert_audit_logs()`: Inserimento batch audit entries in PostgreSQL
- Gestione errori per singola entry (continua con le altre)
- Log statistiche inserimenti
- **CRUD API Keys**: `create_api_key()`, `get_api_key()`, `get_api_key_by_hash()`, `get_all_api_keys()`, `update_api_key()`, `revoke_api_key()`, `delete_api_key()`

### Modificato
- `app/database.py`: Funzioni CRUD per API keys, batch insert audit
- `app/auth.py`: Generazione e verifica API keys, decoratori autenticazione
- `app/server.py`: Endpoint REST per gestione API keys
- `app/web_routes.py`: Route GUI per gestione API keys
- `app/templates/components/sidebar.html`: Link navigazione API Keys
- `docker-compose.yml`: Servizi audit-worker, prometheus, grafana
- `.env.example`: Variabili configurazione worker e grafana

### Nuovo
- `db/migrations/002_add_api_keys.sql`: Migrazione tabella API keys
- `app/templates/admin/api_keys.html`: Lista API keys
- `app/templates/admin/api_key_new.html`: Form creazione
- `app/templates/admin/api_key_created.html`: Visualizzazione chiave creata
- `app/templates/admin/api_key_detail.html`: Dettaglio chiave

### Infrastruttura
- Prometheus con persistenza dati (volume)
- Grafana con provisioning automatico (datasources + dashboards)
- Nuovi volumi: `prometheus_data`, `grafana_data`

---

## [2.3.0] - 2026-01-31

### Aggiunto

#### Validazione Input Centralizzata
- **Modulo `validators.py`**: Validazione centralizzata per tutti i tipi di input
- **Pattern regex**: user_id, patient_id, codice_fiscale, nomi
- **Limiti lunghezza**: Configurabili per ogni campo
- **Sanitizzazione**: Strip, truncate, escape HTML
- **Validatori composti**: `validate_user_data()`, `validate_patient_data()`, `validate_medical_record_data()`

#### Gestione Errori Migliorata
- **Error handlers Flask**: 400, 401, 403, 404, 429, 500
- **Template errori personalizzati**: Pagine styled con Tailwind CSS
  - `errors/401.html`: Non Autenticato
  - `errors/404.html`: Pagina Non Trovata
  - `errors/500.html`: Errore del Server
- **Risposte API standardizzate**: Formato JSON uniforme con code, message, details

#### Rate Limiting Nginx
- **Zone configurate**:
  - `login_limit`: 5 richieste/minuto (protezione brute force)
  - `api_limit`: 30 richieste/secondo
  - `general_limit`: 10 richieste/secondo
- **Burst configurabile**: Permette picchi controllati
- **Status 429**: Too Many Requests con messaggio user-friendly

#### Security Headers
- `Content-Security-Policy`: Protezione XSS con whitelist CDN
- `Strict-Transport-Security`: HSTS per connessioni sicure
- `X-Content-Type-Options`: nosniff
- `X-Frame-Options`: DENY (protezione clickjacking)
- `X-XSS-Protection`: Filtro XSS browser
- `Referrer-Policy`: strict-origin-when-cross-origin
- `Permissions-Policy`: Disabilita geolocation, microphone, camera

#### Metriche Prometheus
- **Modulo `metrics.py`**: Metriche applicative
- **Endpoint `/metrics`**: Formato Prometheus standard
- **Contatori**:
  - `healthcare_http_requests_total`: Richieste HTTP per endpoint/metodo/status
  - `healthcare_auth_attempts_total`: Tentativi autenticazione
  - `healthcare_opa_decisions_total`: Decisioni OPA
  - `healthcare_crud_operations_total`: Operazioni CRUD
- **Istogrammi**:
  - `healthcare_http_request_duration_seconds`: Latenza richieste
  - `healthcare_opa_decision_duration_seconds`: Latenza OPA
- **Gauge**:
  - `healthcare_cache_hit_ratio`: Hit rate cache
  - `healthcare_active_sessions`: Sessioni attive

### Modificato
- `app/server.py`: Error handlers, endpoint /metrics, metriche in after_request
- `app/requirements.txt`: Aggiunto prometheus-client==0.19.0
- `nginx/nginx.conf`: Rate limiting zones, security headers, location /metrics

### Sicurezza
- Protezione brute force su login (max 5 tentativi/minuto)
- Headers di sicurezza completi su tutte le risposte
- Validazione input lato server per tutti i form
- Endpoint /metrics accessibile solo da rete interna

---

## [2.2.0] - 2026-01-31

### Aggiunto

#### CRUD Utenti (Solo Admin)
- **Lista Utenti**: Visualizzazione completa con stato attivo/inattivo
- **Creazione Utente**: Form con validazione dinamica per ruolo/reparto/specializzazioni
- **Modifica Utente**: Aggiornamento nome, ruolo, reparto, stato
- **Disattivazione/Riattivazione**: Soft delete (mantiene storico audit)
- **Reset Password**: Form dedicato con conferma

#### Route Aggiunte
- `GET /admin/utenti/<user_id>`: Dettaglio utente
- `GET/POST /admin/utenti/nuovo`: Creazione utente
- `GET/POST /admin/utenti/<user_id>/modifica`: Modifica utente
- `POST /admin/utenti/<user_id>/elimina`: Disattivazione (soft delete)
- `POST /admin/utenti/<user_id>/riattiva`: Riattivazione utente
- `GET/POST /admin/utenti/<user_id>/reset-password`: Reset password

#### Funzioni Database
- `create_user()`: Crea utente con password hash e specializzazioni
- `update_user()`: Aggiorna campi utente
- `delete_user()`: Soft delete (imposta active=false)
- `reactivate_user()`: Riattiva utente disattivato
- `set_user_specializations()`: Gestisce specializzazioni medico
- `get_all_users_including_inactive()`: Lista completa utenti

#### Template
- `admin/user_detail.html`: Dettaglio con info, specializzazioni, pazienti
- `admin/user_new.html`: Form creazione con JS dinamico
- `admin/user_edit.html`: Form modifica con stato account
- `admin/user_reset_password.html`: Reset password con validazione

### Modificato
- `app/templates/admin/users.html`: Aggiunto pulsante "Nuovo Utente", colonne Stato e Azioni
- `app/templates/components/sidebar.html`: Highlight per tutte le pagine utenti

### Sicurezza
- Solo ruolo `admin` può gestire utenti
- Impossibile disattivare il proprio account
- Password minimo 8 caratteri
- Audit log per tutte le operazioni CRUD utenti

---

## [2.1.0] - 2026-01-30

### Aggiunto

#### Interfaccia Web (GUI)
- **Template Jinja2**: Sistema di templating per pagine web dinamiche
- **HTMX**: Interattività senza JavaScript custom (ricerca live, aggiornamenti parziali)
- **Tailwind CSS**: Styling moderno e responsivo via CDN
- **Dashboard Staff**: Vista personalizzata per medici e infermieri
- **Dashboard Admin**: Pannello amministrativo con statistiche e audit log
- **Gestione Pazienti**: Lista, dettaglio, creazione, modifica, eliminazione
- **Gestione Cartelle Cliniche**: CRUD completo per cartelle cliniche
- **Ricerca Live**: Ricerca pazienti con debounce HTMX

#### Autenticazione e Sicurezza
- **JWT Authentication**: Token di accesso (30 min) e refresh (7 giorni)
- **Password Hashing**: bcrypt con salt rounds=12
- **Login Form**: Interfaccia web con username/password
- **Sessioni Flask**: Gestione sessioni sicure lato server
- **Logout**: Endpoint per invalidazione sessione

#### Sicurezza Database
- **Utenti PostgreSQL Separati**:
  - `healthcare_admin`: Amministrazione completa
  - `healthcare_app`: Privilegi minimi per l'applicazione (SELECT, INSERT, UPDATE, DELETE limitato)
  - `healthcare_backup`: Solo lettura per backup
- **Autenticazione SCRAM-SHA-256**: Password obbligatorie per tutte le connessioni
- **Porte Non Esposte**: PostgreSQL e Redis accessibili solo internamente
- **File .env**: Gestione centralizzata delle credenziali

#### CRUD Pazienti (GUI + API)
- `GET/POST /pazienti/nuovo`: Creazione nuovo paziente
- `GET/POST /pazienti/<id>/modifica`: Modifica paziente esistente
- `POST /pazienti/<id>/elimina`: Eliminazione paziente
- `POST /pazienti/<id>/assegna`: Assegnazione medico
- `POST /pazienti/<id>/rimuovi-assegnazione/<user_id>`: Rimozione assegnazione
- Permessi: Solo admin e amministrativo

#### CRUD Cartelle Cliniche (GUI + API)
- `GET /cartelle`: Lista cartelle (filtrate per ruolo)
- `GET/POST /cartelle/nuova`: Nuova cartella clinica
- `GET /cartelle/<id>`: Dettaglio cartella
- `GET/POST /cartelle/<id>/modifica`: Modifica cartella
- `POST /cartelle/<id>/elimina`: Eliminazione cartella
- Campi aggiunti: `record_type`, `confidential`, `created_by`, `updated_by`

#### Template e Componenti
- `base.html`: Layout principale con navbar e sidebar
- `auth/login.html`: Form di login
- `staff/dashboard.html`: Dashboard personale medico
- `staff/patients.html`: Lista pazienti
- `staff/patient_detail.html`: Dettaglio paziente con azioni
- `staff/patient_new.html`: Form nuovo paziente
- `staff/patient_edit.html`: Form modifica paziente
- `cartelle/lista.html`: Lista cartelle cliniche
- `cartelle/nuova.html`: Form nuova cartella
- `cartelle/dettaglio.html`: Dettaglio cartella
- `cartelle/modifica.html`: Form modifica cartella
- `admin/dashboard.html`: Dashboard amministratore
- `admin/users.html`: Lista utenti
- `admin/audit.html`: Visualizzazione audit log
- `errors/403.html`: Pagina accesso negato

### Modificato
- `app/server.py`: Aggiunto Blueprint GUI, endpoint JWT
- `app/web_routes.py`: Route GUI complete
- `app/database.py`: Funzioni CRUD per pazienti e cartelle
- `app/auth.py`: Modulo autenticazione JWT (nuovo)
- `app/requirements.txt`: Aggiunte dipendenze PyJWT, bcrypt, flask-wtf
- `db/init.sql`: Colonna `password_hash` in users, campi aggiuntivi in medical_records
- `db/init-users.sh`: Script creazione utenti PostgreSQL separati (nuovo)
- `db/config/pg_hba.conf`: Configurazione autenticazione PostgreSQL (nuovo)
- `docker-compose.yml`: Rimossi port mapping per PostgreSQL/Redis, variabili .env
- `policies/rbac.rego`: Regole per CRUD pazienti e cartelle

### Sicurezza
- Password utenti hashate con bcrypt (non più in chiaro)
- Connessioni database autenticate (no trust)
- Porte sensibili non esposte all'esterno
- Separazione privilegi database per principio del minimo privilegio
- Audit completo di tutte le operazioni CRUD

---

## [2.0.0] - 2024-01-30

### Aggiunto

#### Infrastruttura Enterprise
- **PostgreSQL 16**: Database relazionale per persistenza dati
  - Schema normalizzato per utenti, pazienti, ruoli, turni
  - Audit log con indici ottimizzati
  - Viste materializzate per query complesse
- **Redis 7**: Cache distribuita
  - Cache decisioni OPA con TTL configurabile
  - Buffer audit per batch insert
  - Statistiche cache (hit rate)
- **MinIO**: Storage S3-compatibile per bundle OPA
  - Bundle polling ogni 10-30 secondi
  - Versionamento bundle con revision hash

#### Alta Disponibilità
- **OPA Cluster**: 2 istanze OPA in configurazione HA
- **Nginx Load Balancer**: Distribuzione carico con failover automatico
  - Health check attivo sui backend
  - Algoritmo least connections

#### Nuovi Servizi
- **Bundle Generator**: Genera bundle OPA da PostgreSQL
  - Esportazione automatica utenti e pazienti
  - Inclusione policy Rego nel bundle
  - Sync ogni 60 secondi (configurabile)
- **External Data Service**: API per dati real-time
  - Verifica turni attivi
  - Stato pazienti
  - Override emergenze

#### Policy Avanzate
- **Verifica Turni**: Medici e infermieri devono essere in turno
- **Override Emergenza**: Bypass turno con header `X-Emergency: true`
- **Paziente Critico**: Accesso automatico se paziente in stato critico

#### Backend Refactor
- Integrazione PostgreSQL (sostituisce JSON files)
- Integrazione Redis per caching
- Health check completo di tutti i componenti
- Request ID per tracciamento
- Statistiche cache endpoint

#### Documentazione
- `docs/ARCHITECTURE.md`: Architettura dettagliata del sistema
- `docs/API.md`: Documentazione completa API REST
- `docs/INSTALLATION.md`: Guida installazione passo-passo
- `docs/TROUBLESHOOTING.md`: Risoluzione problemi comuni
- `CHANGELOG.md`: Cronologia delle versioni

#### DevOps
- `scripts/healthcheck.sh`: Script verifica stato sistema
- `.env.example`: Template variabili d'ambiente
- Docker Compose aggiornato con tutti i nuovi servizi

### Modificato
- `docker-compose.yml`: Configurazione completa stack enterprise
- `app/server.py`: Refactoring per PostgreSQL e Redis
- `app/requirements.txt`: Aggiunte dipendenze psycopg2, redis
- `app/Dockerfile`: Installazione dipendenze PostgreSQL
- `policies/rbac.rego`: Integrazione verifica turni via http.send
- `README.md`: Documentazione aggiornata per versione enterprise

### Rimosso
- Dipendenza da file JSON statici per dati runtime
- Caricamento dati in memoria all'avvio

---

## [1.0.0] - 2024-01-15

### Aggiunto

#### Core
- **OPA Integration**: Policy engine per autorizzazioni
- **Flask Backend**: API REST per sistema sanitario
- **Docker Compose**: Orchestrazione OPA + Backend

#### Policy RBAC
- `policies/rbac.rego`: Controllo accessi basato su ruoli
- `policies/patient_access.rego`: Regole accesso pazienti
- `policies/sensitive_data.rego`: Protezione dati sensibili

#### Ruoli Implementati
- Medico: R/W cartelle pazienti assegnati
- Infermiere: R cartelle pazienti del reparto
- Amministrativo: R/W anagrafica
- Paziente: R propri dati
- Admin: Gestione sistema

#### Dati di Esempio
- `data/users.json`: 6 utenti di test
- `data/patients.json`: 5 pazienti di test
- `data/roles.json`: Definizione ruoli e permessi

#### Test
- `tests/test_rbac.rego`: 19 unit test per policy
- `tests/test_scenarios.sh`: Test end-to-end

#### Documentazione
- `README.md`: Documentazione base
- `GUIDA_IMPLEMENTAZIONE_OPA.md`: Guida dettagliata (1500+ righe)

### Sicurezza
- Default deny su tutte le policy
- Fail-closed in caso di errore OPA
- Protezione dati sensibili per specializzazione

---

## Roadmap

### [2.4.0] - Pianificato
- [ ] Integrazione LDAP/Active Directory
- [ ] API key management
- [ ] Dashboard Grafana
- [ ] Flush periodico audit buffer

### [3.0.0] - Pianificato
- [ ] Kubernetes deployment
- [ ] Horizontal Pod Autoscaling
- [ ] PostgreSQL replica per read scaling
- [ ] Redis Cluster
