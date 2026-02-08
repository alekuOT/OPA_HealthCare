# ============================================
# Policy Turni - Healthcare Authorization System
# ============================================
# Verifica se il personale medico è in turno prima
# di consentire l'accesso ai dati dei pazienti.

package healthcare.shifts

import future.keywords.if
import future.keywords.in

# URL del servizio External Data
external_data_url := "http://external-data:5001"

# Timeout per chiamate HTTP (in secondi)
http_timeout := "3s"

# ============================================
# VERIFICA TURNO ATTIVO
# ============================================

# Default: non in turno
default is_on_shift := false

# Verifica se l'utente è in turno tramite External Data API
is_on_shift if {
    response := http.send({
        "method": "GET",
        "url": sprintf("%s/shifts/%s/active", [external_data_url, input.user.id]),
        "timeout": http_timeout,
        "raise_error": false
    })
    response.status_code == 200
    response.body.on_shift == true
}

# Dati del turno corrente (se in turno)
current_shift := response.body if {
    response := http.send({
        "method": "GET",
        "url": sprintf("%s/shifts/%s/active", [external_data_url, input.user.id]),
        "timeout": http_timeout,
        "raise_error": false
    })
    response.status_code == 200
    response.body.on_shift == true
}

# ============================================
# OVERRIDE EMERGENZA
# ============================================

# Default: nessun override di emergenza
default emergency_override := false

# Verifica override di emergenza
emergency_override if {
    # Se l'input indica esplicitamente un'emergenza
    input.emergency == true
    # E l'utente è personale medico
    input.user.role in ["medico", "infermiere"]
}

# Override per paziente in stato critico
emergency_override if {
    response := http.send({
        "method": "GET",
        "url": sprintf("%s/patients/%s/status", [external_data_url, input.resource.patient_id]),
        "timeout": http_timeout,
        "raise_error": false
    })
    response.status_code == 200
    response.body.status == "critico"
    input.user.role in ["medico", "infermiere"]
}

# ============================================
# REGOLE DI ACCESSO BASATE SU TURNO
# ============================================

# Accesso consentito se in turno
shift_allows_access if {
    is_on_shift
}

# Accesso consentito in caso di emergenza
shift_allows_access if {
    emergency_override
}

# Accesso consentito per ruoli che non richiedono turno
# (amministrativi e admin accedono senza verifica turno)
shift_allows_access if {
    input.user.role in ["amministrativo", "admin"]
}

# ============================================
# MOTIVO DEL RIFIUTO
# ============================================

shift_denial_reason := "Utente non in turno" if {
    not is_on_shift
    not emergency_override
    input.user.role in ["medico", "infermiere"]
}

shift_denial_reason := "" if {
    shift_allows_access
}

# ============================================
# INFORMAZIONI AGGIUNTIVE PER AUDIT
# ============================================

shift_info := {
    "on_shift": is_on_shift,
    "emergency_override": emergency_override,
    "shift_check_required": input.user.role in ["medico", "infermiere"],
    "access_allowed": shift_allows_access
}
