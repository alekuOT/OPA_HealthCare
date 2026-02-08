package healthcare.patient_access

import future.keywords.if
import future.keywords.in

# Verifica accesso specifico del paziente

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

