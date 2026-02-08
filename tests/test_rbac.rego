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

test_medico_can_write_assigned_patient if {
    rbac.allow with input as {
        "user": {
            "id": "dr_rossi",
            "role": "medico",
            "assigned_patients": ["P001", "P002"]
        },
        "action": "write",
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

test_medico_can_list_patients if {
    rbac.allow with input as {
        "user": {
            "id": "dr_rossi",
            "role": "medico",
            "assigned_patients": ["P001", "P002"]
        },
        "action": "list",
        "resource": {
            "type": "pazienti"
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

test_infermiere_cannot_read_different_reparto if {
    not rbac.allow with input as {
        "user": {
            "id": "inf_verdi",
            "role": "infermiere",
            "reparto": "cardiologia"
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P004"
        }
    }
    with data.patients as [{"id": "P004", "reparto": "psichiatria"}]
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

test_amministrativo_can_write_anagrafica if {
    rbac.allow with input as {
        "user": {
            "id": "amm_neri",
            "role": "amministrativo"
        },
        "action": "write",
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
# TEST: ADMIN
# ============================================

test_admin_can_manage_users if {
    rbac.allow with input as {
        "user": {
            "id": "admin_sistema",
            "role": "admin"
        },
        "action": "write",
        "resource": {
            "type": "utenti"
        }
    }
}

test_admin_can_read_anagrafica if {
    rbac.allow with input as {
        "user": {
            "id": "admin_sistema",
            "role": "admin"
        },
        "action": "read",
        "resource": {
            "type": "anagrafica",
            "patient_id": "P001"
        }
    }
}

test_admin_cannot_read_cartella if {
    not rbac.allow with input as {
        "user": {
            "id": "admin_sistema",
            "role": "admin"
        },
        "action": "read",
        "resource": {
            "type": "cartella_clinica",
            "patient_id": "P001"
        }
    }
}
