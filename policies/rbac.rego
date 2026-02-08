# ============================================
# Policy RBAC - Healthcare Authorization System
# ============================================
# Controllo accessi basato su ruoli con integrazione
# verifica turni tramite External Data.

package healthcare.rbac

import future.keywords.if
import future.keywords.in

# Import policy turni
import data.healthcare.shifts

# ============================================
# DEFAULT DENY
# ============================================

default allow := false

# ============================================
# URL EXTERNAL DATA (per query real-time)
# ============================================

external_data_url := "http://external-data:5001"
http_timeout := "3s"

# ============================================
# HELPER: Verifica turno attivo
# ============================================

# Verifica se l'utente medico/infermiere è in turno
user_on_shift if {
    response := http.send({
        "method": "GET",
        "url": sprintf("%s/shifts/%s/active", [external_data_url, input.user.id]),
        "timeout": http_timeout,
        "raise_error": false
    })
    response.status_code == 200
    response.body.on_shift == true
}

# Override: ruoli che non richiedono verifica turno
user_on_shift if {
    input.user.role in ["amministrativo", "admin"]
}

# Override: flag emergenza nell'input
user_on_shift if {
    input.emergency == true
    input.user.role in ["medico", "infermiere"]
}

# Override: paziente in stato critico
user_on_shift if {
    input.user.role in ["medico", "infermiere"]
    patient_is_critical
}

# Helper: verifica se paziente è critico
patient_is_critical if {
    input.resource.patient_id
    response := http.send({
        "method": "GET",
        "url": sprintf("%s/patients/%s/status", [external_data_url, input.resource.patient_id]),
        "timeout": http_timeout,
        "raise_error": false
    })
    response.status_code == 200
    response.body.status == "critico"
}

# ============================================
# REGOLE MEDICO
# ============================================

# Medico: leggere/scrivere cartelle cliniche, referti, anagrafica
# dei pazienti assegnati (richiede turno attivo)
allow if {
    input.user.role == "medico"
    input.action in ["read", "write"]
    input.resource.type in ["cartella_clinica", "referto", "anagrafica"]
    patient_assigned_to_user
    user_on_shift
}

# Medico: elencare i propri pazienti
allow if {
    input.user.role == "medico"
    input.action == "list"
    input.resource.type == "pazienti"
}

# Medico: elencare cartelle cliniche
allow if {
    input.user.role == "medico"
    input.action == "list"
    input.resource.type == "cartella_clinica"
    user_on_shift
}

# Medico: eliminare cartelle cliniche dei propri pazienti
allow if {
    input.user.role == "medico"
    input.action == "delete"
    input.resource.type == "cartella_clinica"
    patient_assigned_to_user
    user_on_shift
}

# ============================================
# REGOLE INFERMIERE
# ============================================

# Infermiere: leggere (no write) cartelle, referti, anagrafica
# dei pazienti del proprio reparto (richiede turno attivo)
allow if {
    input.user.role == "infermiere"
    input.action == "read"
    input.resource.type in ["cartella_clinica", "referto", "anagrafica"]
    patient_in_reparto
    user_on_shift
}

# Infermiere: elencare i pazienti del reparto
allow if {
    input.user.role == "infermiere"
    input.action == "list"
    input.resource.type == "pazienti"
}

# Infermiere: elencare cartelle cliniche del reparto
allow if {
    input.user.role == "infermiere"
    input.action == "list"
    input.resource.type == "cartella_clinica"
    user_on_shift
}

# ============================================
# REGOLE AMMINISTRATIVO
# ============================================

# Amministrativo: gestione anagrafica (no turno richiesto)
allow if {
    input.user.role == "amministrativo"
    input.action in ["read", "write", "list"]
    input.resource.type == "anagrafica"
}

# Amministrativo: elencare i pazienti
allow if {
    input.user.role == "amministrativo"
    input.action == "list"
    input.resource.type == "pazienti"
}

# Amministrativo: creare/modificare/eliminare pazienti
allow if {
    input.user.role == "amministrativo"
    input.action in ["create", "write", "delete"]
    input.resource.type == "pazienti"
}

# ============================================
# REGOLE ADMIN
# ============================================

# Admin: gestione utenti, configurazione, audit (no dati clinici)
allow if {
    input.user.role == "admin"
    input.action in ["read", "write", "delete", "list"]
    input.resource.type in ["utenti", "configurazione", "audit_log"]
}

# Admin: vedere anagrafica per gestione
allow if {
    input.user.role == "admin"
    input.action == "read"
    input.resource.type == "anagrafica"
}

# Admin: gestione completa pazienti
allow if {
    input.user.role == "admin"
    input.action in ["read", "write", "create", "delete", "list"]
    input.resource.type == "pazienti"
}

# Admin: gestione completa cartelle cliniche (audit purpose)
allow if {
    input.user.role == "admin"
    input.action in ["read", "write", "delete", "list"]
    input.resource.type == "cartella_clinica"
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
# INFORMAZIONI PER AUDIT
# ============================================

# Genera motivo del rifiuto
reason := msg if {
    not allow
    not user_on_shift
    input.user.role in ["medico", "infermiere"]
    msg := "Accesso negato: utente non in turno"
}

reason := "Accesso negato: paziente non assegnato" if {
    not allow
    input.user.role == "medico"
    not patient_assigned_to_user
    user_on_shift
}

reason := "Accesso negato: paziente non nel reparto" if {
    not allow
    input.user.role == "infermiere"
    not patient_in_reparto
    user_on_shift
}

reason := "Accesso negato: ruolo non autorizzato per questa risorsa" if {
    not allow
    not input.user.role in ["medico", "infermiere"]
}

reason := "Accesso consentito" if {
    allow
}

# Informazioni aggiuntive per audit
audit_info := {
    "user_id": input.user.id,
    "role": input.user.role,
    "action": input.action,
    "resource_type": input.resource.type,
    "patient_id": input.resource.patient_id,
    "on_shift": user_on_shift,
    "emergency": object.get(input, "emergency", false),
    "allowed": allow,
    "reason": reason
}
