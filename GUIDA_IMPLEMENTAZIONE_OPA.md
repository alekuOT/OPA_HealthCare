# Guida Completa: Implementazione OPA in Contesto Sanitario

## Indice

1. [Introduzione](#1-introduzione)
2. [Prerequisiti](#2-prerequisiti)
3. [Struttura del Progetto](#3-struttura-del-progetto)
4. [Passo 1: Installazione di OPA](#4-passo-1-installazione-di-opa)
5. [Passo 2: Definizione del Modello di Autorizzazione](#5-passo-2-definizione-del-modello-di-autorizzazione)
6. [Passo 3: Creazione delle Policy Rego](#6-passo-3-creazione-delle-policy-rego)
7. [Passo 4: Configurazione dei Dati](#7-passo-4-configurazione-dei-dati)
8. [Passo 5: Avvio di OPA con Docker](#8-passo-5-avvio-di-opa-con-docker)
9. [Passo 6: Creazione dell'API di Backend](#9-passo-6-creazione-dellapi-di-backend)
10. [Passo 7: Test delle Policy](#10-passo-7-test-delle-policy)
11. [Passo 8: Test End-to-End](#11-passo-8-test-end-to-end)
12. [Appendice: Comandi Utili](#12-appendice-comandi-utili)

---

## 1. Introduzione

### Cos'è OPA (Open Policy Agent)?

OPA è un motore di policy open-source che permette di centralizzare le decisioni di autorizzazione. Invece di codificare le regole di accesso direttamente nell'applicazione, le policy vengono scritte in un linguaggio dichiarativo chiamato **Rego** e valutate da OPA.

### Perché OPA in Ambito Sanitario?

In ambito sanitario, l'accesso ai dati deve rispettare:
- **GDPR**: protezione dei dati personali
- **Normativa sanitaria italiana**: accesso alle cartelle cliniche
- **Principio del minimo privilegio**: ogni utente accede solo a ciò che gli serve
- **Audit trail**: tracciabilità di ogni accesso

### Architettura del Progetto

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Client    │────▶│  Backend    │────▶│    OPA      │
│  (Browser)  │     │  (Python)   │     │  (Policy)   │
└─────────────┘     └─────────────┘     └─────────────┘
                           │                   │
                           ▼                   ▼
                    ┌─────────────┐     ┌─────────────┐
                    │  Database   │     │   Policy    │
                    │  (Pazienti) │     │   + Data    │
                    └─────────────┘     └─────────────┘
```

---

## 2. Prerequisiti

### Software Richiesto

| Software | Versione Minima | Scopo |
|----------|-----------------|-------|
| Docker | 20.x | Eseguire OPA in container |
| Docker Compose | 2.x | Orchestrare i servizi |
| Python | 3.9+ | Backend API |
| curl | qualsiasi | Test manuali |

### Verifica Installazione

Esegui questi comandi per verificare che tutto sia installato:

```bash
# Verifica Docker
docker --version

# Verifica Docker Compose
docker compose version

# Verifica Python
python3 --version

# Verifica curl
curl --version
```

### Installazione Docker (se mancante)

**Ubuntu/Debian:**
```bash
sudo apt update
sudo apt install docker.io docker-compose-plugin
sudo usermod -aG docker $USER
# Riavvia la sessione per applicare le modifiche
```

**Windows (WSL2):**
Installa Docker Desktop da https://www.docker.com/products/docker-desktop/

---

## 3. Struttura del Progetto

Crea la seguente struttura di cartelle:

```
progetto_OPA/
├── policies/
│   ├── rbac.rego
│   ├── patient_access.rego
│   └── sensitive_data.rego
├── data/
│   ├── roles.json
│   ├── users.json
│   └── patients.json
├── app/
│   ├── server.py
│   ├── requirements.txt
│   └── Dockerfile
├── tests/
│   ├── test_rbac.rego
│   └── test_scenarios.sh
├── docker-compose.yml
└── README.md
```

### Comandi per Creare la Struttura

```bash
mkdir -p progetto_OPA/{policies,data,app,tests}
cd progetto_OPA
touch policies/{rbac.rego,patient_access.rego,sensitive_data.rego}
touch data/{roles.json,users.json,patients.json}
touch app/{server.py,requirements.txt,Dockerfile}
touch tests/{test_rbac.rego,test_scenarios.sh}
touch docker-compose.yml
```

---

## 4. Passo 1: Installazione di OPA

### Opzione A: Utilizzo con Docker (Consigliato)

Non è necessario installare OPA localmente. Lo eseguiremo tramite Docker nel `docker-compose.yml`.

### Opzione B: Installazione Locale (Opzionale, per sviluppo)

```bash
# Linux
curl -L -o opa https://openpolicyagent.org/downloads/latest/opa_linux_amd64
chmod +x opa
sudo mv opa /usr/local/bin/

# Verifica
opa version
```

### Opzione C: Windows (senza WSL)

Scarica il binario da: https://www.openpolicyagent.org/docs/latest/#running-opa

---

## 5. Passo 2: Definizione del Modello di Autorizzazione

### Ruoli nel Sistema Sanitario

| Ruolo | Codice | Descrizione |
|-------|--------|-------------|
| Medico | `medico` | Accesso completo ai pazienti assegnati |
| Infermiere | `infermiere` | Accesso dati clinici (esclusi dati sensibili) |
| Amministrativo | `amministrativo` | Solo dati anagrafici |
| Paziente | `paziente` | Solo i propri dati |
| Amministratore | `admin` | Gestione sistema (no dati clinici) |

### Risorse Protette

| Risorsa | Tipo | Dati Sensibili |
|---------|------|----------------|
| Anagrafica paziente | `anagrafica` | No |
| Cartella clinica | `cartella_clinica` | No |
| Referti | `referto` | No |
| Dati psichiatrici | `psichiatria` | Sì |
| Dati HIV | `hiv` | Sì |
| Dati dipendenze | `dipendenze` | Sì |

### Azioni Permesse

- `read`: Lettura
- `write`: Scrittura/Modifica
- `delete`: Cancellazione
- `list`: Elenco

### Matrice dei Permessi

| Ruolo | anagrafica | cartella_clinica | referto | dati_sensibili |
|-------|------------|------------------|---------|----------------|
| medico | R/W | R/W | R/W | R/W (se specialista) |
| infermiere | R | R | R | - |
| amministrativo | R/W | - | - | - |
| paziente | R (proprio) | R (proprio) | R (proprio) | R (proprio) |
| admin | R | - | - | - |

---

## 6. Passo 3: Creazione delle Policy Rego

### File: `policies/rbac.rego`

Crea il file `policies/rbac.rego` con il seguente contenuto:

```rego
package healthcare.rbac

import future.keywords.if
import future.keywords.in

# Policy principale - default deny
default allow := false

# ============================================
# REGOLE PER RUOLO: MEDICO
# ============================================

# Medico può leggere/scrivere cartelle cliniche dei propri pazienti
allow if {
    input.user.role == "medico"
    input.action in ["read", "write"]
    input.resource.type in ["cartella_clinica", "referto", "anagrafica"]
    patient_assigned_to_user
}

# Medico può elencare i propri pazienti
allow if {
    input.user.role == "medico"
    input.action == "list"
    input.resource.type == "pazienti"
}

# ============================================
# REGOLE PER RUOLO: INFERMIERE
# ============================================

# Infermiere può solo leggere (no dati sensibili - gestito in sensitive_data.rego)
allow if {
    input.user.role == "infermiere"
    input.action == "read"
    input.resource.type in ["cartella_clinica", "referto", "anagrafica"]
    patient_in_reparto
}

# ============================================
# REGOLE PER RUOLO: AMMINISTRATIVO
# ============================================

# Amministrativo può gestire solo anagrafica
allow if {
    input.user.role == "amministrativo"
    input.action in ["read", "write", "list"]
    input.resource.type == "anagrafica"
}

# ============================================
# REGOLE PER RUOLO: PAZIENTE
# ============================================

# Paziente può leggere solo i propri dati
allow if {
    input.user.role == "paziente"
    input.action == "read"
    input.resource.patient_id == input.user.patient_id
}

# ============================================
# REGOLE PER RUOLO: ADMIN
# ============================================

# Admin può gestire utenti e sistema, ma non dati clinici
allow if {
    input.user.role == "admin"
    input.action in ["read", "write", "delete", "list"]
    input.resource.type in ["utenti", "configurazione", "audit_log"]
}

# Admin può vedere anagrafica per gestione
allow if {
    input.user.role == "admin"
    input.action == "read"
    input.resource.type == "anagrafica"
}

# ============================================
# FUNZIONI HELPER
# ============================================

# Verifica se il paziente è assegnato all'utente
patient_assigned_to_user if {
    input.resource.patient_id in input.user.assigned_patients
}

# Verifica se il paziente è nel reparto dell'infermiere
patient_in_reparto if {
    some patient in data.patients
    patient.id == input.resource.patient_id
    patient.reparto == input.user.reparto
}

# ============================================
# INFORMAZIONI AGGIUNTIVE PER AUDIT
# ============================================

# Genera motivo del rifiuto
reason := "Accesso negato: ruolo non autorizzato per questa risorsa" if {
    not allow
}

reason := "Accesso consentito" if {
    allow
}
```

### File: `policies/patient_access.rego`

Crea il file `policies/patient_access.rego`:

```rego
package healthcare.patient_access

import future.keywords.if
import future.keywords.in

# Verifica accesso specifico per paziente
default can_access_patient := false

# Medico con paziente assegnato
can_access_patient if {
    input.user.role == "medico"
    input.patient_id in input.user.assigned_patients
}

# Infermiere nello stesso reparto
can_access_patient if {
    input.user.role == "infermiere"
    patient := data.patients[_]
    patient.id == input.patient_id
    patient.reparto == input.user.reparto
}

# Paziente stesso
can_access_patient if {
    input.user.role == "paziente"
    input.user.patient_id == input.patient_id
}

# Genera lista pazienti accessibili per l'utente
accessible_patients[patient_id] if {
    input.user.role == "medico"
    patient_id := input.user.assigned_patients[_]
}

accessible_patients[patient_id] if {
    input.user.role == "infermiere"
    some patient in data.patients
    patient.reparto == input.user.reparto
    patient_id := patient.id
}

accessible_patients[patient_id] if {
    input.user.role == "paziente"
    patient_id := input.user.patient_id
}
```

### File: `policies/sensitive_data.rego`

Crea il file `policies/sensitive_data.rego`:

```rego
package healthcare.sensitive_data

import future.keywords.if
import future.keywords.in

# Tipi di dati considerati sensibili
sensitive_types := ["psichiatria", "hiv", "dipendenze", "genetica"]

# Default: blocca accesso a dati sensibili
default allow_sensitive := false

# Solo medici specialisti possono accedere ai dati sensibili
allow_sensitive if {
    input.user.role == "medico"
    input.resource.type in sensitive_types
    specialista_autorizzato
    patient_assigned
}

# Paziente può vedere i propri dati sensibili
allow_sensitive if {
    input.user.role == "paziente"
    input.resource.type in sensitive_types
    input.resource.patient_id == input.user.patient_id
}

# Verifica se il medico è specialista per quel tipo di dato
specialista_autorizzato if {
    input.resource.type == "psichiatria"
    "psichiatra" in input.user.specializzazioni
}

specialista_autorizzato if {
    input.resource.type == "hiv"
    "infettivologo" in input.user.specializzazioni
}

specialista_autorizzato if {
    input.resource.type == "dipendenze"
    "tossicologo" in input.user.specializzazioni
}

specialista_autorizzato if {
    input.resource.type == "genetica"
    "genetista" in input.user.specializzazioni
}

# Verifica assegnazione paziente
patient_assigned if {
    input.resource.patient_id in input.user.assigned_patients
}

# Verifica se una risorsa contiene dati sensibili
is_sensitive if {
    input.resource.type in sensitive_types
}

# Messaggio di errore specifico
denial_reason := sprintf("Accesso negato: richiesta specializzazione '%v' per dati di tipo '%v'", [required_spec, input.resource.type]) if {
    not allow_sensitive
    is_sensitive
    required_spec := get_required_specialization(input.resource.type)
}

get_required_specialization(type) := "psichiatra" if { type == "psichiatria" }
get_required_specialization(type) := "infettivologo" if { type == "hiv" }
get_required_specialization(type) := "tossicologo" if { type == "dipendenze" }
get_required_specialization(type) := "genetista" if { type == "genetica" }
```

---

## 7. Passo 4: Configurazione dei Dati

### File: `data/roles.json`

```json
{
    "roles": {
        "medico": {
            "description": "Medico ospedaliero",
            "base_permissions": ["read", "write"],
            "resource_types": ["cartella_clinica", "referto", "anagrafica"]
        },
        "infermiere": {
            "description": "Infermiere di reparto",
            "base_permissions": ["read"],
            "resource_types": ["cartella_clinica", "referto", "anagrafica"]
        },
        "amministrativo": {
            "description": "Personale amministrativo",
            "base_permissions": ["read", "write", "list"],
            "resource_types": ["anagrafica"]
        },
        "paziente": {
            "description": "Paziente registrato",
            "base_permissions": ["read"],
            "resource_types": ["cartella_clinica", "referto", "anagrafica"]
        },
        "admin": {
            "description": "Amministratore di sistema",
            "base_permissions": ["read", "write", "delete", "list"],
            "resource_types": ["utenti", "configurazione", "audit_log", "anagrafica"]
        }
    }
}
```

### File: `data/users.json`

```json
{
    "users": {
        "dr_rossi": {
            "id": "dr_rossi",
            "nome": "Mario Rossi",
            "role": "medico",
            "specializzazioni": ["cardiologo"],
            "assigned_patients": ["P001", "P002", "P003"],
            "reparto": "cardiologia"
        },
        "dr_bianchi": {
            "id": "dr_bianchi",
            "nome": "Laura Bianchi",
            "role": "medico",
            "specializzazioni": ["psichiatra"],
            "assigned_patients": ["P004", "P005"],
            "reparto": "psichiatria"
        },
        "inf_verdi": {
            "id": "inf_verdi",
            "nome": "Giuseppe Verdi",
            "role": "infermiere",
            "specializzazioni": [],
            "assigned_patients": [],
            "reparto": "cardiologia"
        },
        "amm_neri": {
            "id": "amm_neri",
            "nome": "Anna Neri",
            "role": "amministrativo",
            "specializzazioni": [],
            "assigned_patients": [],
            "reparto": "accettazione"
        },
        "paziente_001": {
            "id": "paziente_001",
            "nome": "Franco Gialli",
            "role": "paziente",
            "patient_id": "P001",
            "specializzazioni": [],
            "assigned_patients": []
        },
        "admin_sistema": {
            "id": "admin_sistema",
            "nome": "Sistema Admin",
            "role": "admin",
            "specializzazioni": [],
            "assigned_patients": []
        }
    }
}
```

### File: `data/patients.json`

```json
{
    "patients": [
        {
            "id": "P001",
            "nome": "Franco Gialli",
            "cognome": "Gialli",
            "codice_fiscale": "GLLFNC80A01H501Z",
            "reparto": "cardiologia",
            "medico_curante": "dr_rossi"
        },
        {
            "id": "P002",
            "nome": "Maria Blu",
            "cognome": "Blu",
            "codice_fiscale": "BLUMRA75B41H501X",
            "reparto": "cardiologia",
            "medico_curante": "dr_rossi"
        },
        {
            "id": "P003",
            "nome": "Luca Arancio",
            "cognome": "Arancio",
            "codice_fiscale": "RNCLCU90C01H501Y",
            "reparto": "cardiologia",
            "medico_curante": "dr_rossi"
        },
        {
            "id": "P004",
            "nome": "Sara Viola",
            "cognome": "Viola",
            "codice_fiscale": "VLISRA85D41H501W",
            "reparto": "psichiatria",
            "medico_curante": "dr_bianchi"
        },
        {
            "id": "P005",
            "nome": "Marco Verde",
            "cognome": "Verde",
            "codice_fiscale": "VRDMRC82E01H501V",
            "reparto": "psichiatria",
            "medico_curante": "dr_bianchi"
        }
    ]
}
```

---

## 8. Passo 5: Avvio di OPA con Docker

### File: `docker-compose.yml`

```yaml
version: '3.8'

services:
  opa:
    image: openpolicyagent/opa:latest
    container_name: opa-healthcare
    ports:
      - "8181:8181"
    volumes:
      - ./policies:/policies
      - ./data:/data
    command:
      - "run"
      - "--server"
      - "--addr=0.0.0.0:8181"
      - "--log-level=info"
      - "--log-format=json"
      - "/policies"
      - "/data"
    healthcheck:
      test: ["CMD", "wget", "-q", "--spider", "http://localhost:8181/health"]
      interval: 10s
      timeout: 5s
      retries: 3
    restart: unless-stopped

  backend:
    build: ./app
    container_name: healthcare-backend
    ports:
      - "5000:5000"
    environment:
      - OPA_URL=http://opa:8181
      - FLASK_ENV=development
    depends_on:
      opa:
        condition: service_healthy
    volumes:
      - ./data:/app/data
    restart: unless-stopped

networks:
  default:
    name: healthcare-network
```

### Comandi per Avviare i Servizi

```bash
# Avvia tutti i servizi
docker compose up -d

# Verifica che i container siano attivi
docker compose ps

# Visualizza i log
docker compose logs -f

# Ferma i servizi
docker compose down
```

### Verifica che OPA sia Attivo

```bash
# Verifica health
curl http://localhost:8181/health

# Risposta attesa:
# {}

# Verifica che le policy siano caricate
curl http://localhost:8181/v1/policies

# Verifica che i dati siano caricati
curl http://localhost:8181/v1/data
```

---

## 9. Passo 6: Creazione dell'API di Backend

### File: `app/requirements.txt`

```
flask==3.0.0
requests==2.31.0
python-dotenv==1.0.0
flask-cors==4.0.0
```

### File: `app/Dockerfile`

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000

CMD ["python", "server.py"]
```

### File: `app/server.py`

```python
"""
Healthcare API Server con integrazione OPA
==========================================

Questo server espone API REST per un sistema sanitario,
utilizzando OPA per le decisioni di autorizzazione.
"""

import os
import json
import logging
from datetime import datetime
from functools import wraps

import requests
from flask import Flask, request, jsonify
from flask_cors import CORS

# Configurazione
OPA_URL = os.getenv("OPA_URL", "http://localhost:8181")
DATA_DIR = os.getenv("DATA_DIR", "/app/data")

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

# ============================================
# CARICAMENTO DATI
# ============================================

def load_json_file(filename):
    """Carica un file JSON dalla directory data."""
    filepath = os.path.join(DATA_DIR, filename)
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning(f"File non trovato: {filepath}")
        return {}

# Carica dati all'avvio
USERS = load_json_file("users.json").get("users", {})
PATIENTS = load_json_file("patients.json").get("patients", [])

# Dati di esempio per cartelle cliniche (in produzione: database)
CARTELLE_CLINICHE = {
    "P001": {
        "patient_id": "P001",
        "diagnosi": "Ipertensione arteriosa",
        "terapia": "Ramipril 5mg/die",
        "note": "Paziente in follow-up cardiologico"
    },
    "P002": {
        "patient_id": "P002",
        "diagnosi": "Fibrillazione atriale",
        "terapia": "Anticoagulante orale",
        "note": "Controllo INR settimanale"
    },
    "P004": {
        "patient_id": "P004",
        "diagnosi": "Disturbo d'ansia generalizzato",
        "terapia": "Psicoterapia + SSRI",
        "note": "Dati sensibili - accesso limitato"
    }
}

# ============================================
# INTEGRAZIONE OPA
# ============================================

def check_authorization(user_id: str, action: str, resource_type: str,
                       resource_id: str = None, patient_id: str = None) -> dict:
    """
    Verifica l'autorizzazione con OPA.

    Args:
        user_id: ID dell'utente che richiede l'accesso
        action: Azione richiesta (read, write, delete, list)
        resource_type: Tipo di risorsa (cartella_clinica, referto, etc.)
        resource_id: ID specifico della risorsa (opzionale)
        patient_id: ID del paziente associato (opzionale)

    Returns:
        dict con 'allowed' (bool) e 'reason' (str)
    """
    user = USERS.get(user_id)
    if not user:
        return {"allowed": False, "reason": "Utente non trovato"}

    # Costruisci l'input per OPA
    opa_input = {
        "input": {
            "user": user,
            "action": action,
            "resource": {
                "type": resource_type,
                "id": resource_id,
                "patient_id": patient_id
            },
            "timestamp": datetime.now().isoformat()
        }
    }

    try:
        # Chiama OPA per la decisione
        response = requests.post(
            f"{OPA_URL}/v1/data/healthcare/rbac/allow",
            json=opa_input,
            timeout=5
        )
        response.raise_for_status()
        result = response.json()

        allowed = result.get("result", False)

        # Log per audit
        log_access_attempt(user_id, action, resource_type, patient_id, allowed)

        return {
            "allowed": allowed,
            "reason": "Accesso consentito" if allowed else "Accesso negato dalla policy"
        }

    except requests.exceptions.RequestException as e:
        logger.error(f"Errore comunicazione con OPA: {e}")
        # Fail-closed: in caso di errore, nega l'accesso
        return {"allowed": False, "reason": "Errore nel sistema di autorizzazione"}

def check_sensitive_data(user_id: str, resource_type: str, patient_id: str) -> dict:
    """Verifica accesso a dati sensibili."""
    user = USERS.get(user_id)
    if not user:
        return {"allowed": False, "reason": "Utente non trovato"}

    opa_input = {
        "input": {
            "user": user,
            "resource": {
                "type": resource_type,
                "patient_id": patient_id
            }
        }
    }

    try:
        response = requests.post(
            f"{OPA_URL}/v1/data/healthcare/sensitive_data/allow_sensitive",
            json=opa_input,
            timeout=5
        )
        response.raise_for_status()
        result = response.json()

        return {
            "allowed": result.get("result", False),
            "reason": "Accesso dati sensibili verificato"
        }
    except requests.exceptions.RequestException as e:
        logger.error(f"Errore verifica dati sensibili: {e}")
        return {"allowed": False, "reason": "Errore verifica dati sensibili"}

def log_access_attempt(user_id: str, action: str, resource_type: str,
                       patient_id: str, allowed: bool):
    """Log per audit trail (in produzione: salvare su database/file)."""
    log_entry = {
        "timestamp": datetime.now().isoformat(),
        "user_id": user_id,
        "action": action,
        "resource_type": resource_type,
        "patient_id": patient_id,
        "allowed": allowed
    }
    logger.info(f"AUDIT: {json.dumps(log_entry)}")

# ============================================
# DECORATORE PER AUTORIZZAZIONE
# ============================================

def require_auth(action: str, resource_type: str):
    """Decoratore per proteggere gli endpoint con autorizzazione OPA."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Ottieni user_id dall'header (in produzione: JWT/session)
            user_id = request.headers.get("X-User-ID")
            if not user_id:
                return jsonify({"error": "Header X-User-ID richiesto"}), 401

            # Ottieni patient_id se presente
            patient_id = kwargs.get("patient_id") or request.args.get("patient_id")

            # Verifica autorizzazione
            auth_result = check_authorization(
                user_id=user_id,
                action=action,
                resource_type=resource_type,
                patient_id=patient_id
            )

            if not auth_result["allowed"]:
                return jsonify({
                    "error": "Accesso negato",
                    "reason": auth_result["reason"]
                }), 403

            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ============================================
# ENDPOINTS API
# ============================================

@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({"status": "healthy", "timestamp": datetime.now().isoformat()})

@app.route("/api/pazienti", methods=["GET"])
@require_auth(action="list", resource_type="pazienti")
def lista_pazienti():
    """
    Elenca i pazienti accessibili all'utente.

    Header richiesti:
        X-User-ID: ID dell'utente
    """
    user_id = request.headers.get("X-User-ID")
    user = USERS.get(user_id)

    # Filtra pazienti in base al ruolo
    if user["role"] == "medico":
        pazienti_accessibili = [
            p for p in PATIENTS
            if p["id"] in user.get("assigned_patients", [])
        ]
    elif user["role"] == "infermiere":
        pazienti_accessibili = [
            p for p in PATIENTS
            if p["reparto"] == user.get("reparto")
        ]
    elif user["role"] == "paziente":
        pazienti_accessibili = [
            p for p in PATIENTS
            if p["id"] == user.get("patient_id")
        ]
    elif user["role"] == "amministrativo":
        # Amministrativi vedono tutti (solo anagrafica)
        pazienti_accessibili = PATIENTS
    else:
        pazienti_accessibili = []

    # Rimuovi dati sensibili per ruoli non autorizzati
    if user["role"] == "amministrativo":
        pazienti_accessibili = [
            {"id": p["id"], "nome": p["nome"], "cognome": p["cognome"]}
            for p in pazienti_accessibili
        ]

    return jsonify({
        "pazienti": pazienti_accessibili,
        "count": len(pazienti_accessibili)
    })

@app.route("/api/pazienti/<patient_id>", methods=["GET"])
@require_auth(action="read", resource_type="anagrafica")
def dettaglio_paziente(patient_id):
    """
    Ottiene i dettagli anagrafici di un paziente.

    Header richiesti:
        X-User-ID: ID dell'utente
    """
    paziente = next((p for p in PATIENTS if p["id"] == patient_id), None)

    if not paziente:
        return jsonify({"error": "Paziente non trovato"}), 404

    return jsonify(paziente)

@app.route("/api/pazienti/<patient_id>/cartella", methods=["GET"])
@require_auth(action="read", resource_type="cartella_clinica")
def cartella_clinica(patient_id):
    """
    Ottiene la cartella clinica di un paziente.

    Header richiesti:
        X-User-ID: ID dell'utente
    """
    cartella = CARTELLE_CLINICHE.get(patient_id)

    if not cartella:
        return jsonify({"error": "Cartella clinica non trovata"}), 404

    return jsonify(cartella)

@app.route("/api/pazienti/<patient_id>/dati-sensibili/<tipo>", methods=["GET"])
def dati_sensibili(patient_id, tipo):
    """
    Accede a dati sensibili (psichiatria, HIV, etc.).
    Richiede verifica aggiuntiva.

    Header richiesti:
        X-User-ID: ID dell'utente
    """
    user_id = request.headers.get("X-User-ID")
    if not user_id:
        return jsonify({"error": "Header X-User-ID richiesto"}), 401

    # Verifica autorizzazione per dati sensibili
    auth_result = check_sensitive_data(user_id, tipo, patient_id)

    if not auth_result["allowed"]:
        return jsonify({
            "error": "Accesso negato a dati sensibili",
            "reason": auth_result["reason"],
            "required": f"Specializzazione richiesta per dati di tipo '{tipo}'"
        }), 403

    # In produzione: recupera dati reali dal database
    return jsonify({
        "patient_id": patient_id,
        "tipo": tipo,
        "dati": f"Dati sensibili di tipo {tipo} per paziente {patient_id}",
        "warning": "DATI SENSIBILI - Accesso registrato per audit"
    })

@app.route("/api/auth/verify", methods=["POST"])
def verify_authorization():
    """
    Endpoint per verificare autorizzazioni senza eseguire azioni.
    Utile per UI che devono mostrare/nascondere elementi.
    """
    data = request.get_json()

    required_fields = ["user_id", "action", "resource_type"]
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Campi richiesti: user_id, action, resource_type"}), 400

    result = check_authorization(
        user_id=data["user_id"],
        action=data["action"],
        resource_type=data["resource_type"],
        patient_id=data.get("patient_id")
    )

    return jsonify(result)

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    logger.info("Avvio Healthcare API Server")
    logger.info(f"OPA URL: {OPA_URL}")
    app.run(host="0.0.0.0", port=5000, debug=True)
```

---

## 10. Passo 7: Test delle Policy

### File: `tests/test_rbac.rego`

```rego
package healthcare.rbac_test

import future.keywords.if
import data.healthcare.rbac

# ============================================
# TEST: MEDICO
# ============================================

test_medico_can_read_assigned_patient if {
    rbac.allow with input as {
        "user": {
            "id": "dr_rossi",
            "role": "medico",
            "assigned_patients": ["P001", "P002"]
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P001"
        }
    }
}

test_medico_cannot_read_unassigned_patient if {
    not rbac.allow with input as {
        "user": {
            "id": "dr_rossi",
            "role": "medico",
            "assigned_patients": ["P001", "P002"]
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P099"
        }
    }
}

# ============================================
# TEST: INFERMIERE
# ============================================

test_infermiere_can_read_same_reparto if {
    rbac.allow with input as {
        "user": {
            "id": "inf_verdi",
            "role": "infermiere",
            "reparto": "cardiologia"
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P001"
        }
    }
    with data.patients as [{"id": "P001", "reparto": "cardiologia"}]
}

test_infermiere_cannot_write if {
    not rbac.allow with input as {
        "user": {
            "id": "inf_verdi",
            "role": "infermiere",
            "reparto": "cardiologia"
        },
        "action": "write",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P001"
        }
    }
    with data.patients as [{"id": "P001", "reparto": "cardiologia"}]
}

# ============================================
# TEST: AMMINISTRATIVO
# ============================================

test_amministrativo_can_read_anagrafica if {
    rbac.allow with input as {
        "user": {
            "id": "amm_neri",
            "role": "amministrativo"
        },
        "action": "read",
        "resource": {
            "type": "anagrafica",
            "patient_id": "P001"
        }
    }
}

test_amministrativo_cannot_read_cartella if {
    not rbac.allow with input as {
        "user": {
            "id": "amm_neri",
            "role": "amministrativo"
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P001"
        }
    }
}

# ============================================
# TEST: PAZIENTE
# ============================================

test_paziente_can_read_own_data if {
    rbac.allow with input as {
        "user": {
            "id": "paziente_001",
            "role": "paziente",
            "patient_id": "P001"
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P001"
        }
    }
}

test_paziente_cannot_read_other_data if {
    not rbac.allow with input as {
        "user": {
            "id": "paziente_001",
            "role": "paziente",
            "patient_id": "P001"
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P002"
        }
    }
}
```

### Eseguire i Test

```bash
# Test con OPA locale
opa test policies/ tests/ -v

# Test con OPA in Docker
docker compose exec opa opa test /policies /tests -v
```

### File: `tests/test_scenarios.sh`

```bash
#!/bin/bash

# ============================================
# Script di Test End-to-End per Healthcare API
# ============================================

BASE_URL="http://localhost:5000"
OPA_URL="http://localhost:8181"

# Colori per output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Funzione per testare e mostrare risultato
test_endpoint() {
    local description=$1
    local user_id=$2
    local endpoint=$3
    local expected_status=$4

    echo -e "\n${YELLOW}Test: ${description}${NC}"
    echo "  User: $user_id"
    echo "  Endpoint: $endpoint"

    response=$(curl -s -w "\n%{http_code}" -H "X-User-ID: $user_id" "$BASE_URL$endpoint")
    status_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | sed '$d')

    if [ "$status_code" == "$expected_status" ]; then
        echo -e "  ${GREEN}✓ PASS${NC} (Status: $status_code)"
    else
        echo -e "  ${RED}✗ FAIL${NC} (Expected: $expected_status, Got: $status_code)"
        echo "  Response: $body"
    fi
}

echo "============================================"
echo "Test Healthcare API con OPA"
echo "============================================"

# Verifica che i servizi siano attivi
echo -e "\n${YELLOW}Verifica servizi...${NC}"
curl -s "$OPA_URL/health" > /dev/null && echo -e "${GREEN}OPA: OK${NC}" || echo -e "${RED}OPA: ERRORE${NC}"
curl -s "$BASE_URL/health" > /dev/null && echo -e "${GREEN}Backend: OK${NC}" || echo -e "${RED}Backend: ERRORE${NC}"

# ============================================
# TEST SCENARIO: MEDICO
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: MEDICO (dr_rossi) ===${NC}"

test_endpoint \
    "Medico può elencare i propri pazienti" \
    "dr_rossi" \
    "/api/pazienti" \
    "200"

test_endpoint \
    "Medico può vedere cartella paziente assegnato (P001)" \
    "dr_rossi" \
    "/api/pazienti/P001/cartella" \
    "200"

test_endpoint \
    "Medico NON può vedere cartella paziente non assegnato (P004)" \
    "dr_rossi" \
    "/api/pazienti/P004/cartella" \
    "403"

# ============================================
# TEST SCENARIO: INFERMIERE
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: INFERMIERE (inf_verdi) ===${NC}"

test_endpoint \
    "Infermiere può elencare pazienti del reparto" \
    "inf_verdi" \
    "/api/pazienti" \
    "200"

test_endpoint \
    "Infermiere può vedere cartella paziente stesso reparto" \
    "inf_verdi" \
    "/api/pazienti/P001/cartella" \
    "200"

# ============================================
# TEST SCENARIO: AMMINISTRATIVO
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: AMMINISTRATIVO (amm_neri) ===${NC}"

test_endpoint \
    "Amministrativo può vedere anagrafica" \
    "amm_neri" \
    "/api/pazienti/P001" \
    "200"

test_endpoint \
    "Amministrativo NON può vedere cartella clinica" \
    "amm_neri" \
    "/api/pazienti/P001/cartella" \
    "403"

# ============================================
# TEST SCENARIO: PAZIENTE
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: PAZIENTE (paziente_001) ===${NC}"

test_endpoint \
    "Paziente può vedere i propri dati" \
    "paziente_001" \
    "/api/pazienti/P001/cartella" \
    "200"

test_endpoint \
    "Paziente NON può vedere dati di altri" \
    "paziente_001" \
    "/api/pazienti/P002/cartella" \
    "403"

# ============================================
# TEST SCENARIO: DATI SENSIBILI
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: DATI SENSIBILI ===${NC}"

test_endpoint \
    "Psichiatra può accedere a dati psichiatrici" \
    "dr_bianchi" \
    "/api/pazienti/P004/dati-sensibili/psichiatria" \
    "200"

test_endpoint \
    "Cardiologo NON può accedere a dati psichiatrici" \
    "dr_rossi" \
    "/api/pazienti/P001/dati-sensibili/psichiatria" \
    "403"

# ============================================
# RIEPILOGO
# ============================================

echo -e "\n${YELLOW}============================================${NC}"
echo "Test completati!"
echo "============================================"
```

Rendi eseguibile lo script:
```bash
chmod +x tests/test_scenarios.sh
```

---

## 11. Passo 8: Test End-to-End

### Avvio del Sistema

```bash
# 1. Avvia i servizi
cd progetto_OPA
docker compose up -d

# 2. Attendi che i servizi siano pronti (circa 10 secondi)
sleep 10

# 3. Verifica lo stato
docker compose ps
```

### Test Manuali con curl

```bash
# Test 1: Medico accede a paziente assegnato (DEVE FUNZIONARE)
curl -H "X-User-ID: dr_rossi" http://localhost:5000/api/pazienti/P001/cartella

# Test 2: Medico accede a paziente NON assegnato (DEVE FALLIRE con 403)
curl -H "X-User-ID: dr_rossi" http://localhost:5000/api/pazienti/P004/cartella

# Test 3: Paziente accede ai propri dati (DEVE FUNZIONARE)
curl -H "X-User-ID: paziente_001" http://localhost:5000/api/pazienti/P001/cartella

# Test 4: Paziente accede a dati altrui (DEVE FALLIRE con 403)
curl -H "X-User-ID: paziente_001" http://localhost:5000/api/pazienti/P002/cartella

# Test 5: Amministrativo accede ad anagrafica (DEVE FUNZIONARE)
curl -H "X-User-ID: amm_neri" http://localhost:5000/api/pazienti/P001

# Test 6: Amministrativo accede a cartella clinica (DEVE FALLIRE con 403)
curl -H "X-User-ID: amm_neri" http://localhost:5000/api/pazienti/P001/cartella

# Test 7: Psichiatra accede a dati psichiatrici (DEVE FUNZIONARE)
curl -H "X-User-ID: dr_bianchi" http://localhost:5000/api/pazienti/P004/dati-sensibili/psichiatria

# Test 8: Cardiologo accede a dati psichiatrici (DEVE FALLIRE con 403)
curl -H "X-User-ID: dr_rossi" http://localhost:5000/api/pazienti/P001/dati-sensibili/psichiatria
```

### Test Diretto su OPA

```bash
# Query diretta a OPA per debug
curl -X POST http://localhost:8181/v1/data/healthcare/rbac/allow \
  -H "Content-Type: application/json" \
  -d '{
    "input": {
      "user": {
        "id": "dr_rossi",
        "role": "medico",
        "assigned_patients": ["P001", "P002", "P003"]
      },
      "action": "read",
      "resource": {
        "type": "cartella_clinica",
        "patient_id": "P001"
      }
    }
  }'

# Risposta attesa: {"result":true}
```

### Esegui Script di Test Automatizzati

```bash
./tests/test_scenarios.sh
```

---

## 12. Appendice: Comandi Utili

### Gestione Docker

```bash
# Avvia servizi
docker compose up -d

# Ferma servizi
docker compose down

# Riavvia servizi
docker compose restart

# Visualizza log in tempo reale
docker compose logs -f

# Log solo OPA
docker compose logs -f opa

# Log solo backend
docker compose logs -f backend

# Entra nel container OPA
docker compose exec opa sh

# Ricarica policy senza riavviare
docker compose restart opa
```

### Debug OPA

```bash
# Verifica policy caricate
curl http://localhost:8181/v1/policies | jq

# Verifica dati caricati
curl http://localhost:8181/v1/data | jq

# Query con explain per debug
curl -X POST http://localhost:8181/v1/data/healthcare/rbac/allow?explain=full \
  -H "Content-Type: application/json" \
  -d '{"input": {...}}' | jq
```

### Sviluppo Policy

```bash
# Test singola policy
opa eval -d policies/ -i test_input.json "data.healthcare.rbac.allow"

# REPL interattivo
opa run policies/ data/

# Formato policy
opa fmt -w policies/

# Check syntax
opa check policies/
```

### Troubleshooting

| Problema | Soluzione |
|----------|-----------|
| OPA non risponde | `docker compose restart opa` |
| Policy non caricate | Verifica sintassi con `opa check policies/` |
| 403 inaspettato | Usa `?explain=full` per debug |
| Container non parte | `docker compose logs` per vedere errori |

---

## Risorse Aggiuntive

- **Documentazione OPA**: https://www.openpolicyagent.org/docs/latest/
- **Tutorial Rego**: https://www.openpolicyagent.org/docs/latest/policy-language/
- **Playground OPA**: https://play.openpolicyagent.org/
- **OPA Best Practices**: https://www.openpolicyagent.org/docs/latest/policy-testing/

---

## Note Finali

Questo progetto implementa un sistema di autorizzazione base. Per un ambiente di produzione, considera:

1. **Autenticazione**: Integrare JWT o OAuth2 invece di header semplici
2. **Database**: Sostituire i file JSON con un database reale
3. **Caching**: Implementare cache delle decisioni OPA per performance
4. **Monitoring**: Aggiungere metriche Prometheus per OPA
5. **Alta Disponibilità**: Configurare OPA in modalità bundle con storage esterno
6. **Audit Completo**: Salvare log di audit su sistema dedicato (ELK, Splunk)

---

*Documento generato per il progetto OPA Healthcare*
