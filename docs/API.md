# Documentazione API

## Panoramica

L'API Healthcare Authorization fornisce endpoint REST per la gestione di pazienti e cartelle cliniche con controllo accessi basato su OPA.

**Base URL**: `http://localhost:5000`

## Autenticazione

L'API supporta due modalità di autenticazione:

### 1. JWT Token (Raccomandato)

```bash
# Login per ottenere token
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "dr_rossi", "password": "password123"}'

# Usa il token nelle richieste
curl -H "Authorization: Bearer <access_token>" \
  http://localhost:5000/api/pazienti
```

### 2. Sessione Web (per GUI)

L'interfaccia web usa sessioni Flask. Il login via form crea una sessione cookie.

### 3. API Key (per integrazioni M2M)

Per integrazioni machine-to-machine (LIS, RIS, HIS):

```bash
# Usa l'header X-API-Key
curl -H "X-API-Key: hc_abc123..." \
  http://localhost:5000/api/pazienti
```

Le API key:
- Hanno prefisso `hc_` per identificazione
- Supportano scopes granulari (`read:patients`, `write:records`, ecc.)
- Possono essere limitate per IP sorgente
- Possono avere scadenza configurabile
- Non scadono come i JWT token (a meno di scadenza esplicita)

### Header

| Header | Tipo | Descrizione |
|--------|------|-------------|
| `Authorization` | string | `Bearer <token>` - Token JWT |
| `X-API-Key` | string | API Key per autenticazione M2M |
| `X-Emergency` | boolean | Bypass verifica turno per emergenze |
| `X-Request-ID` | string | ID per tracciamento (auto-generato se assente) |

## Response Headers

Ogni risposta include:

| Header | Descrizione |
|--------|-------------|
| `X-Request-ID` | ID univoco della richiesta |
| `Content-Type` | `application/json` |
| `Content-Security-Policy` | Policy CSP per protezione XSS |
| `Strict-Transport-Security` | HSTS per connessioni sicure |
| `X-Frame-Options` | DENY - protezione clickjacking |
| `X-Content-Type-Options` | nosniff |
| `Referrer-Policy` | strict-origin-when-cross-origin |

## Codici di Stato

| Codice | Significato |
|--------|-------------|
| 200 | Successo |
| 201 | Created - risorsa creata con successo |
| 400 | Bad Request - parametri mancanti o invalidi |
| 401 | Unauthorized - autenticazione mancante o non valida |
| 403 | Forbidden - autorizzazione negata |
| 404 | Not Found - risorsa non trovata |
| 429 | Too Many Requests - rate limit superato |
| 500 | Internal Server Error |

## Formato Errori Standardizzato

Tutte le risposte di errore API seguono questo formato:

```json
{
  "error": true,
  "code": 400,
  "message": "Descrizione dell'errore",
  "details": ["campo1: errore specifico", "campo2: errore specifico"]
}
```

| Campo | Tipo | Descrizione |
|-------|------|-------------|
| `error` | boolean | Sempre `true` per errori |
| `code` | integer | Codice HTTP |
| `message` | string | Messaggio di errore leggibile |
| `details` | array | Dettagli specifici (opzionale, per errori di validazione) |

**Esempio - Errore di validazione (400)**:
```json
{
  "error": true,
  "code": 400,
  "message": "Dati non validi",
  "details": [
    "id: Formato non valido (deve essere P seguito da 3 cifre)",
    "codice_fiscale: Deve essere di 16 caratteri"
  ]
}
```

**Esempio - Rate limit superato (429)**:
```json
{
  "error": true,
  "code": 429,
  "message": "Troppe richieste. Riprova tra qualche minuto."
}
```

---

## Endpoints

### Autenticazione JWT

#### `POST /api/auth/login`

Effettua il login e ottiene i token JWT.

**Autenticazione**: Non richiesta

**Request Body**:
```json
{
  "username": "dr_rossi",
  "password": "password123"
}
```

**Response** (200):
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 1800,
  "user": {
    "id": "dr_rossi",
    "nome": "Mario Rossi",
    "role": "medico",
    "reparto": "cardiologia"
  }
}
```

**Response** (401):
```json
{
  "error": "Credenziali non valide"
}
```

---

#### `POST /api/auth/refresh`

Rinnova l'access token usando il refresh token.

**Autenticazione**: Bearer refresh_token

**Response** (200):
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 1800
}
```

---

#### `GET /api/auth/me`

Ottiene le informazioni dell'utente corrente.

**Autenticazione**: Bearer access_token

**Response** (200):
```json
{
  "id": "dr_rossi",
  "nome": "Mario Rossi",
  "role": "medico",
  "reparto": "cardiologia",
  "assigned_patients": ["P001", "P002", "P003"]
}
```

---

#### `POST /api/auth/logout`

Invalida la sessione corrente (per sessioni web).

**Response** (200):
```json
{
  "message": "Logout effettuato"
}
```

---

### Health Check

#### `GET /health`

Verifica lo stato di tutti i componenti del sistema.

**Autenticazione**: Non richiesta

**Response**:
```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T10:30:00.000000",
  "components": {
    "database": {
      "status": "healthy",
      "database": "connected"
    },
    "cache": {
      "status": "healthy",
      "redis": "connected",
      "stats": {
        "cache_hits": 150,
        "cache_misses": 50,
        "hit_rate": 75.0,
        "audit_buffer_size": 10
      }
    },
    "opa": {
      "status": "healthy"
    }
  }
}
```

**Status possibili**:
- `healthy`: Tutti i componenti funzionanti
- `degraded`: Alcuni componenti non ottimali (es. cache down)
- `unhealthy`: Componenti critici non funzionanti

---

#### `GET /metrics`

Endpoint Prometheus per il monitoraggio. Restituisce metriche in formato testo Prometheus.

**Autenticazione**: Non richiesta

**Response** (200):
```
# HELP healthcare_http_requests_total Total HTTP requests
# TYPE healthcare_http_requests_total counter
healthcare_http_requests_total{endpoint="/",method="GET",status="200"} 15.0
healthcare_http_requests_total{endpoint="/api/pazienti",method="GET",status="200"} 8.0

# HELP healthcare_auth_attempts_total Authentication attempts
# TYPE healthcare_auth_attempts_total counter
healthcare_auth_attempts_total{result="success"} 5.0
healthcare_auth_attempts_total{result="failure"} 2.0

# HELP healthcare_opa_decisions_total OPA authorization decisions
# TYPE healthcare_opa_decisions_total counter
healthcare_opa_decisions_total{result="allow"} 25.0
healthcare_opa_decisions_total{result="deny"} 3.0

# HELP healthcare_crud_operations_total CRUD operations
# TYPE healthcare_crud_operations_total counter
healthcare_crud_operations_total{entity="patient",operation="create"} 2.0
healthcare_crud_operations_total{entity="medical_record",operation="read"} 10.0

# HELP healthcare_http_request_duration_seconds HTTP request duration
# TYPE healthcare_http_request_duration_seconds histogram
healthcare_http_request_duration_seconds_bucket{endpoint="/api/pazienti",le="0.1"} 7.0
healthcare_http_request_duration_seconds_bucket{endpoint="/api/pazienti",le="0.5"} 8.0

# HELP healthcare_cache_hit_ratio Cache hit ratio
# TYPE healthcare_cache_hit_ratio gauge
healthcare_cache_hit_ratio 0.75
```

**Metriche Disponibili**:

| Metrica | Tipo | Descrizione |
|---------|------|-------------|
| `healthcare_http_requests_total` | Counter | Richieste HTTP per endpoint/metodo/status |
| `healthcare_auth_attempts_total` | Counter | Tentativi autenticazione (success/failure) |
| `healthcare_opa_decisions_total` | Counter | Decisioni OPA (allow/deny) |
| `healthcare_crud_operations_total` | Counter | Operazioni CRUD per entità/operazione |
| `healthcare_http_request_duration_seconds` | Histogram | Latenza richieste HTTP |
| `healthcare_opa_decision_duration_seconds` | Histogram | Latenza decisioni OPA |
| `healthcare_cache_hit_ratio` | Gauge | Rapporto hit/miss cache |
| `healthcare_active_sessions` | Gauge | Sessioni utente attive |

**Integrazione Prometheus**:

```yaml
# prometheus.yml
scrape_configs:
  - job_name: 'healthcare'
    static_configs:
      - targets: ['backend:5000']
    metrics_path: '/metrics'
    scrape_interval: 15s
```

---

### Pazienti

#### `GET /api/pazienti`

Elenca i pazienti accessibili all'utente corrente.

**Autorizzazione**: Richiede permesso `list` su `pazienti`

**Response**:
```json
{
  "pazienti": [
    {
      "id": "P001",
      "nome": "Franco",
      "cognome": "Gialli",
      "codice_fiscale": "GLLFNC80A01H501Z",
      "reparto": "cardiologia",
      "medico_curante": "dr_rossi",
      "medico_nome": "Mario Rossi",
      "stato": "attivo"
    }
  ],
  "count": 1,
  "cached": false
}
```

**Filtraggio per ruolo**:
| Ruolo | Pazienti visibili |
|-------|-------------------|
| Medico | Solo pazienti assegnati |
| Infermiere | Pazienti del proprio reparto |
| Paziente | Solo se stesso |
| Amministrativo | Tutti (solo dati anagrafici) |

---

#### `GET /api/pazienti/{patient_id}`

Ottiene i dettagli anagrafici di un paziente.

**Autorizzazione**: Richiede permesso `read` su `anagrafica`

**Parametri URL**:
| Parametro | Tipo | Descrizione |
|-----------|------|-------------|
| patient_id | string | ID del paziente (es. "P001") |

**Response** (200):
```json
{
  "id": "P001",
  "nome": "Franco",
  "cognome": "Gialli",
  "codice_fiscale": "GLLFNC80A01H501Z",
  "reparto": "cardiologia",
  "medico_curante": "dr_rossi",
  "medico_nome": "Mario Rossi",
  "stato": "attivo"
}
```

**Response** (403):
```json
{
  "error": "Accesso negato",
  "reason": "Accesso negato dalla policy"
}
```

**Response** (404):
```json
{
  "error": "Paziente non trovato"
}
```

---

#### `POST /api/pazienti`

Crea un nuovo paziente.

**Autorizzazione**: Ruoli `admin` o `amministrativo`

**Request Body**:
```json
{
  "id": "P006",
  "nome": "Nuovo",
  "cognome": "Paziente",
  "codice_fiscale": "NVOPZT80A01H501X",
  "reparto": "cardiologia",
  "medico_curante": "dr_rossi",
  "stato": "attivo"
}
```

**Response** (201):
```json
{
  "message": "Paziente creato",
  "paziente": {
    "id": "P006",
    "nome": "Nuovo",
    "cognome": "Paziente",
    ...
  }
}
```

---

#### `PUT /api/pazienti/{patient_id}`

Modifica un paziente esistente.

**Autorizzazione**: Ruoli `admin` o `amministrativo`

**Request Body** (campi opzionali):
```json
{
  "nome": "Nome Modificato",
  "cognome": "Cognome Modificato",
  "reparto": "neurologia",
  "stato": "ricoverato"
}
```

**Response** (200):
```json
{
  "message": "Paziente aggiornato",
  "paziente": { ... }
}
```

---

#### `DELETE /api/pazienti/{patient_id}`

Elimina un paziente e le relative cartelle cliniche.

**Autorizzazione**: Ruoli `admin` o `amministrativo`

**Response** (200):
```json
{
  "message": "Paziente eliminato"
}
```

---

#### `POST /api/pazienti/{patient_id}/assegna`

Assegna un medico al paziente.

**Autorizzazione**: Ruoli `admin` o `amministrativo`

**Request Body**:
```json
{
  "user_id": "dr_rossi"
}
```

**Response** (200):
```json
{
  "message": "Medico assegnato al paziente"
}
```

---

#### `POST /api/pazienti/{patient_id}/rimuovi-assegnazione`

Rimuove l'assegnazione di un medico dal paziente.

**Request Body**:
```json
{
  "user_id": "dr_rossi"
}
```

---

#### `GET /api/pazienti/{patient_id}/cartella`

Ottiene la cartella clinica di un paziente.

**Autorizzazione**:
- Richiede permesso `read` su `cartella_clinica`
- Medici/Infermieri devono essere in turno

**Parametri URL**:
| Parametro | Tipo | Descrizione |
|-----------|------|-------------|
| patient_id | string | ID del paziente |

**Response** (200):
```json
{
  "patient_id": "P001",
  "diagnosi": "Ipertensione arteriosa",
  "terapia": "Ramipril 5mg/die",
  "note": "Paziente in follow-up cardiologico",
  "created_at": "2024-01-10T08:00:00.000000",
  "updated_at": "2024-01-15T10:30:00.000000"
}
```

**Response** (403) - Non in turno:
```json
{
  "error": "Accesso negato",
  "reason": "Accesso negato dalla policy"
}
```

---

#### `GET /api/pazienti/{patient_id}/dati-sensibili/{tipo}`

Accede a dati sensibili (psichiatria, HIV, dipendenze, genetica).

**Autorizzazione**:
- Richiede specializzazione medica corrispondente
- O essere il paziente stesso

**Parametri URL**:
| Parametro | Tipo | Descrizione |
|-----------|------|-------------|
| patient_id | string | ID del paziente |
| tipo | string | Tipo di dato: `psichiatria`, `hiv`, `dipendenze`, `genetica` |

**Response** (200):
```json
{
  "patient_id": "P004",
  "tipo": "psichiatria",
  "dati": "Dati sensibili di tipo psichiatria per paziente P004",
  "warning": "DATI SENSIBILI - Accesso registrato per audit"
}
```

**Response** (403):
```json
{
  "error": "Accesso negato a dati sensibili",
  "reason": "Accesso dati sensibili verificato",
  "required": "Specializzazione richiesta per dati di tipo 'psichiatria'"
}
```

**Mapping specializzazioni**:
| Tipo dato | Specializzazione richiesta |
|-----------|---------------------------|
| psichiatria | psichiatra |
| hiv | infettivologo |
| dipendenze | tossicologo |
| genetica | genetista |

---

### Cartelle Cliniche

#### `GET /api/cartelle`

Lista tutte le cartelle cliniche accessibili all'utente.

**Autorizzazione**: Filtrate per ruolo (medico: pazienti assegnati, infermiere: reparto)

**Query Parameters**:
| Parametro | Tipo | Descrizione |
|-----------|------|-------------|
| patient_id | string | Filtra per paziente |

**Response** (200):
```json
{
  "cartelle": [
    {
      "id": 1,
      "patient_id": "P001",
      "patient_nome": "Franco Gialli",
      "diagnosi": "Ipertensione arteriosa",
      "terapia": "Ramipril 5mg/die",
      "record_type": "visita",
      "confidential": false,
      "created_by": "dr_rossi",
      "created_at": "2024-01-10T08:00:00"
    }
  ],
  "count": 1
}
```

---

#### `GET /api/cartelle/{record_id}`

Ottiene una cartella clinica specifica.

**Response** (200):
```json
{
  "id": 1,
  "patient_id": "P001",
  "diagnosi": "Ipertensione arteriosa",
  "terapia": "Ramipril 5mg/die",
  "note": "Paziente in follow-up",
  "record_type": "visita",
  "confidential": false,
  "created_by": "dr_rossi",
  "updated_by": null,
  "created_at": "2024-01-10T08:00:00",
  "updated_at": null
}
```

---

#### `POST /api/cartelle`

Crea una nuova cartella clinica.

**Autorizzazione**: Ruoli `medico` o `admin`

**Request Body**:
```json
{
  "patient_id": "P001",
  "diagnosi": "Nuova diagnosi",
  "terapia": "Terapia prescritta",
  "note": "Note aggiuntive",
  "record_type": "visita",
  "confidential": false
}
```

**Tipi di record**: `visita`, `esame`, `ricovero`, `dimissione`, `referto`

**Response** (201):
```json
{
  "message": "Cartella creata",
  "cartella": { ... }
}
```

---

#### `PUT /api/cartelle/{record_id}`

Modifica una cartella clinica esistente.

**Autorizzazione**: Ruoli `medico` (se creatore) o `admin`

**Request Body** (campi opzionali):
```json
{
  "diagnosi": "Diagnosi aggiornata",
  "terapia": "Nuova terapia",
  "note": "Note aggiornate"
}
```

---

#### `DELETE /api/cartelle/{record_id}`

Elimina una cartella clinica.

**Autorizzazione**: Ruoli `medico` (se creatore e paziente assegnato) o `admin`

**Response** (200):
```json
{
  "message": "Cartella eliminata"
}
```

---

### Autorizzazione

#### `POST /api/auth/verify`

Verifica un'autorizzazione senza eseguire l'azione. Utile per UI che devono mostrare/nascondere elementi.

**Autenticazione**: Non richiede header X-User-ID (passato nel body)

**Request Body**:
```json
{
  "user_id": "dr_rossi",
  "action": "read",
  "resource_type": "cartella_clinica",
  "patient_id": "P001",
  "emergency": false
}
```

**Parametri**:
| Campo | Tipo | Obbligatorio | Descrizione |
|-------|------|--------------|-------------|
| user_id | string | Sì | ID utente |
| action | string | Sì | `read`, `write`, `delete`, `list` |
| resource_type | string | Sì | Tipo risorsa (vedi sotto) |
| patient_id | string | No | ID paziente (se applicabile) |
| emergency | boolean | No | Flag emergenza (default: false) |

**Tipi di risorsa**:
- `anagrafica`
- `cartella_clinica`
- `referto`
- `pazienti`
- `utenti`
- `configurazione`
- `audit_log`

**Response**:
```json
{
  "allowed": true,
  "reason": "Accesso consentito",
  "cached": false
}
```

---

### Statistiche

#### `GET /api/stats/cache`

Ottiene statistiche della cache Redis.

**Autorizzazione**: Solo utenti con ruolo `admin`

**Response**:
```json
{
  "cache_hits": 150,
  "cache_misses": 50,
  "hit_rate": 75.0,
  "audit_buffer_size": 10
}
```

---

## External Data API

Endpoint interni usati da OPA per dati real-time.

**Base URL**: `http://localhost:5001`

### `GET /health`

Health check del servizio.

### `GET /shifts/{user_id}/active`

Verifica se un utente è in turno.

**Response** (in turno):
```json
{
  "user_id": "dr_rossi",
  "on_shift": true,
  "shift_id": 1,
  "reparto": "cardiologia",
  "shift_start": "2024-01-15T08:00:00",
  "shift_end": "2024-01-15T16:00:00"
}
```

**Response** (non in turno):
```json
{
  "user_id": "dr_rossi",
  "on_shift": false
}
```

### `GET /patients/{patient_id}/status`

Stato corrente del paziente.

**Response**:
```json
{
  "patient_id": "P001",
  "status": "attivo",
  "reparto": "cardiologia",
  "medico_curante": "dr_rossi"
}
```

**Stati possibili**: `attivo`, `dimesso`, `trasferito`, `critico`

### `POST /emergency/check`

Verifica accesso di emergenza.

**Request**:
```json
{
  "user_id": "dr_rossi",
  "patient_id": "P001",
  "reason": "emergenza_cardiaca"
}
```

**Response**:
```json
{
  "emergency_access": true,
  "user_id": "dr_rossi",
  "patient_id": "P001",
  "patient_status": "critico",
  "user_role": "medico",
  "reason": "Emergency access granted"
}
```

---

## Esempi

### cURL

```bash
# Login e salva token
TOKEN=$(curl -s -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"dr_rossi","password":"password123"}' | jq -r '.access_token')

# Lista pazienti
curl -H "Authorization: Bearer $TOKEN" http://localhost:5000/api/pazienti

# Cartella clinica
curl -H "Authorization: Bearer $TOKEN" http://localhost:5000/api/pazienti/P001/cartella

# Crea cartella clinica
curl -X POST http://localhost:5000/api/cartelle \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"patient_id":"P001","diagnosi":"Test","terapia":"Test","record_type":"visita"}'

# Accesso emergenza (bypass turno)
curl -H "Authorization: Bearer $TOKEN" -H "X-Emergency: true" \
  http://localhost:5000/api/pazienti/P001/cartella
```

### Python

```python
import requests

BASE_URL = "http://localhost:5000"

# 1. Login
response = requests.post(
    f"{BASE_URL}/api/auth/login",
    json={"username": "dr_rossi", "password": "password123"}
)
tokens = response.json()
access_token = tokens["access_token"]

# 2. Headers con token
headers = {"Authorization": f"Bearer {access_token}"}

# 3. Lista pazienti
response = requests.get(f"{BASE_URL}/api/pazienti", headers=headers)
print(response.json())

# 4. Crea cartella clinica
response = requests.post(
    f"{BASE_URL}/api/cartelle",
    headers=headers,
    json={
        "patient_id": "P001",
        "diagnosi": "Ipertensione controllata",
        "terapia": "Ramipril 5mg/die",
        "record_type": "visita"
    }
)
print(response.json())
```

### JavaScript

```javascript
const BASE_URL = 'http://localhost:5000';

// 1. Login
const loginResponse = await fetch(`${BASE_URL}/api/auth/login`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    username: 'dr_rossi',
    password: 'password123'
  })
});
const { access_token } = await loginResponse.json();

// 2. Lista pazienti con token
const patientsResponse = await fetch(`${BASE_URL}/api/pazienti`, {
  headers: { 'Authorization': `Bearer ${access_token}` }
});
const patients = await patientsResponse.json();
console.log(patients);

// 3. Crea cartella clinica
const createResponse = await fetch(`${BASE_URL}/api/cartelle`, {
  method: 'POST',
  headers: {
    'Authorization': `Bearer ${access_token}`,
    'Content-Type': 'application/json'
  },
  body: JSON.stringify({
    patient_id: 'P001',
    diagnosi: 'Ipertensione controllata',
    terapia: 'Ramipril 5mg/die',
    record_type: 'visita'
  })
});
console.log(await createResponse.json());
```

---

## Rate Limiting

Il rate limiting è implementato a livello nginx per proteggere l'applicazione da abusi e attacchi brute force.

### Zone Configurate

| Zone | Rate | Applicazione | Scopo |
|------|------|--------------|-------|
| `login_limit` | 5 req/min | `/api/auth/login` | Protezione brute force |
| `api_limit` | 30 req/sec | `/api/*` | API generale |
| `general_limit` | 10 req/sec | `/*` | Pagine web |

### Comportamento

Quando il limite viene superato, l'API risponde con:

**HTTP 429 Too Many Requests**
```json
{
  "error": true,
  "code": 429,
  "message": "Troppe richieste. Riprova tra qualche minuto."
}
```

### Headers di Risposta

| Header | Descrizione |
|--------|-------------|
| `Retry-After` | Secondi da attendere prima del prossimo tentativo |

### Burst

Ogni zona permette un burst limitato per gestire picchi di traffico legittimi:

| Zona | Burst |
|------|-------|
| `login_limit` | 3 richieste |
| `api_limit` | 50 richieste |
| `general_limit` | 20 richieste |

### Test Rate Limiting

```bash
# Test protezione brute force login
for i in {1..7}; do
  echo "Tentativo $i: $(curl -s -o /dev/null -w '%{http_code}' \
    -X POST http://localhost:5000/api/auth/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"test","password":"wrong"}')"
done
# Output: 401 401 401 401 401 429 429
```

---

## API Key Management (Admin)

Endpoint per gestione API Keys. Richiede ruolo `admin`.

### Lista API Keys

```bash
GET /api/admin/api-keys
Authorization: Bearer <admin_token>

# Query params:
# - include_inactive=true: Include chiavi revocate
```

**Response 200:**
```json
{
  "api_keys": [
    {
      "id": 1,
      "name": "LIS Integration",
      "key_prefix": "hc_abc123",
      "description": "Integrazione sistema laboratorio",
      "scopes": ["read:patients", "write:records"],
      "allowed_ips": ["192.168.1.100"],
      "active": true,
      "expires_at": null,
      "last_used_at": "2026-02-01T10:30:00Z",
      "use_count": 150,
      "created_by": "admin_sistema",
      "created_at": "2026-01-15T09:00:00Z"
    }
  ],
  "count": 1
}
```

### Crea API Key

```bash
POST /api/admin/api-keys
Authorization: Bearer <admin_token>
Content-Type: application/json

{
  "name": "LIS Integration",
  "description": "Integrazione sistema laboratorio",
  "scopes": ["read:patients", "write:records"],
  "allowed_ips": ["192.168.1.100"],
  "expires_at": "2026-12-31T23:59:59Z"
}
```

**Response 201:**
```json
{
  "api_key": "hc_abc123def456...",
  "data": {
    "id": 1,
    "name": "LIS Integration",
    "key_prefix": "hc_abc123"
  },
  "message": "API Key creata con successo",
  "warning": "Salva questa chiave! Non sarà più visibile."
}
```

### Dettaglio API Key

```bash
GET /api/admin/api-keys/<id>
Authorization: Bearer <admin_token>
```

### Revoca API Key

```bash
POST /api/admin/api-keys/<id>/revoke
Authorization: Bearer <admin_token>
```

**Response 200:**
```json
{
  "key_id": 1,
  "message": "API Key revocata"
}
```

### Elimina API Key

```bash
DELETE /api/admin/api-keys/<id>
Authorization: Bearer <admin_token>
```

### Lista Scopes Disponibili

```bash
GET /api/admin/api-keys/scopes
Authorization: Bearer <admin_token>
```

**Response 200:**
```json
{
  "scopes": ["read:patients", "write:patients", "read:records", "write:records", "read:users", "admin"],
  "descriptions": {
    "read:patients": "Lettura dati pazienti",
    "write:patients": "Creazione/modifica pazienti",
    "read:records": "Lettura cartelle cliniche",
    "write:records": "Creazione/modifica cartelle cliniche",
    "read:users": "Lettura dati utenti",
    "admin": "Accesso completo a tutte le risorse"
  }
}
```

---

## Versioning

L'API attuale è v1 (implicito). Per future versioni:

```
/api/v1/pazienti
/api/v2/pazienti
```
