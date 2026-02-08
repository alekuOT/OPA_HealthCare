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
