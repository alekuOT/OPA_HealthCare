"""
Modulo di validazione centralizzato per l'applicazione Healthcare.

Fornisce funzioni di validazione per tutti i tipi di input,
pattern regex, limiti di lunghezza e sanitizzazione.
"""

import re
from typing import Dict, List, Optional, Tuple, Any
from html import escape


# ============================================
# COSTANTI E PATTERN
# ============================================

# Limiti di lunghezza
MAX_LENGTHS = {
    'user_id': 50,
    'nome': 100,
    'cognome': 100,
    'password': 128,
    'patient_id': 10,
    'codice_fiscale': 16,
    'reparto': 50,
    'specialization': 50,
    'diagnosi': 2000,
    'terapia': 2000,
    'note': 5000,
    'record_type': 50,
}

# Pattern regex
PATTERNS = {
    'user_id': re.compile(r'^[a-z][a-z0-9_]{2,49}$'),
    'patient_id': re.compile(r'^P[0-9]{3,6}$'),
    'codice_fiscale': re.compile(r'^[A-Z0-9]{16}$'),
    'nome': re.compile(r'^[\w\s\'\-àèéìòù]+$', re.UNICODE),
    'reparto': re.compile(r'^[a-z_]+$'),
    'role': re.compile(r'^(medico|infermiere|amministrativo|admin)$'),
}

# Ruoli validi
VALID_ROLES = ['medico', 'infermiere', 'amministrativo', 'admin']

# Reparti validi
VALID_REPARTI = ['cardiologia', 'neurologia', 'ortopedia', 'psichiatria',
                 'oncologia', 'accettazione', 'pronto_soccorso', 'pediatria']

# Specializzazioni valide
VALID_SPECIALIZATIONS = ['cardiologo', 'neurologo', 'ortopedico', 'psichiatra',
                         'oncologo', 'infettivologo', 'genetista', 'tossicologo',
                         'pediatra', 'chirurgo']

# Tipi di record cartella clinica
VALID_RECORD_TYPES = ['visita', 'esame', 'ricovero', 'dimissione', 'referto', 'intervento']


# ============================================
# FUNZIONI DI SANITIZZAZIONE
# ============================================

def sanitize_string(value: Optional[str], max_length: int = 255,
                    strip: bool = True, escape_html: bool = False) -> str:
    """
    Sanitizza una stringa: strip, truncate, opzionalmente escape HTML.

    Args:
        value: Stringa da sanitizzare
        max_length: Lunghezza massima
        strip: Se True, rimuove spazi iniziali/finali
        escape_html: Se True, escape caratteri HTML

    Returns:
        Stringa sanitizzata o stringa vuota se None
    """
    if value is None:
        return ''

    result = str(value)

    if strip:
        result = result.strip()

    if len(result) > max_length:
        result = result[:max_length]

    if escape_html:
        result = escape(result)

    return result


def sanitize_form_data(data: Dict[str, Any], field_limits: Dict[str, int] = None) -> Dict[str, str]:
    """
    Sanitizza un dizionario di dati form.

    Args:
        data: Dizionario con dati form
        field_limits: Dizionario con limiti per campo (usa MAX_LENGTHS se None)

    Returns:
        Dizionario con valori sanitizzati
    """
    if field_limits is None:
        field_limits = MAX_LENGTHS

    result = {}
    for key, value in data.items():
        max_len = field_limits.get(key, 255)
        result[key] = sanitize_string(value, max_length=max_len)

    return result


# ============================================
# VALIDATORI SPECIFICI
# ============================================

def validate_user_id(value: str) -> Tuple[bool, Optional[str]]:
    """
    Valida un ID utente.

    Pattern: inizia con lettera minuscola, seguito da lettere, numeri, underscore.
    Lunghezza: 3-50 caratteri.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        return False, "ID utente obbligatorio"

    value = value.strip().lower()

    if len(value) < 3:
        return False, "ID utente deve avere almeno 3 caratteri"

    if len(value) > MAX_LENGTHS['user_id']:
        return False, f"ID utente non può superare {MAX_LENGTHS['user_id']} caratteri"

    if not PATTERNS['user_id'].match(value):
        return False, "ID utente può contenere solo lettere minuscole, numeri e underscore, deve iniziare con lettera"

    return True, None


def validate_password(value: str, require_number: bool = True,
                      require_uppercase: bool = False) -> Tuple[bool, Optional[str]]:
    """
    Valida una password.

    Requisiti:
    - Minimo 8 caratteri
    - Almeno un numero (opzionale)
    - Almeno una maiuscola (opzionale)

    Returns:
        (True, None) se valida, (False, messaggio_errore) se invalida
    """
    if not value:
        return False, "Password obbligatoria"

    if len(value) < 8:
        return False, "La password deve avere almeno 8 caratteri"

    if len(value) > MAX_LENGTHS['password']:
        return False, f"La password non può superare {MAX_LENGTHS['password']} caratteri"

    if require_number and not re.search(r'\d', value):
        return False, "La password deve contenere almeno un numero"

    if require_uppercase and not re.search(r'[A-Z]', value):
        return False, "La password deve contenere almeno una lettera maiuscola"

    return True, None


def validate_patient_id(value: str) -> Tuple[bool, Optional[str]]:
    """
    Valida un ID paziente.

    Pattern: P seguito da 3-6 cifre (es. P001, P123456)

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        return False, "ID paziente obbligatorio"

    value = value.strip().upper()

    if not PATTERNS['patient_id'].match(value):
        return False, "ID paziente deve essere nel formato P seguito da 3-6 cifre (es. P001)"

    return True, None


def validate_codice_fiscale(value: str) -> Tuple[bool, Optional[str]]:
    """
    Valida un codice fiscale italiano.

    Pattern: 16 caratteri alfanumerici maiuscoli.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        return False, "Codice fiscale obbligatorio"

    value = value.strip().upper()

    if len(value) != 16:
        return False, "Il codice fiscale deve essere di 16 caratteri"

    if not PATTERNS['codice_fiscale'].match(value):
        return False, "Il codice fiscale può contenere solo lettere maiuscole e numeri"

    return True, None


def validate_nome(value: str, field_name: str = "Nome") -> Tuple[bool, Optional[str]]:
    """
    Valida un nome o cognome.

    Pattern: lettere, spazi, apostrofi, trattini, accenti.
    Lunghezza: 1-100 caratteri.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        return False, f"{field_name} obbligatorio"

    value = value.strip()

    if len(value) < 1:
        return False, f"{field_name} obbligatorio"

    if len(value) > MAX_LENGTHS['nome']:
        return False, f"{field_name} non può superare {MAX_LENGTHS['nome']} caratteri"

    # Permetti lettere (incluse accentate), spazi, apostrofi, trattini
    if not re.match(r'^[\w\s\'\-]+$', value, re.UNICODE):
        return False, f"{field_name} contiene caratteri non validi"

    return True, None


def validate_role(value: str) -> Tuple[bool, Optional[str]]:
    """
    Valida un ruolo utente.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        return False, "Ruolo obbligatorio"

    value = value.strip().lower()

    if value not in VALID_ROLES:
        return False, f"Ruolo non valido. Valori ammessi: {', '.join(VALID_ROLES)}"

    return True, None


def validate_reparto(value: str, required: bool = False) -> Tuple[bool, Optional[str]]:
    """
    Valida un reparto.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        if required:
            return False, "Reparto obbligatorio"
        return True, None

    value = value.strip().lower()

    if value not in VALID_REPARTI:
        return False, f"Reparto non valido. Valori ammessi: {', '.join(VALID_REPARTI)}"

    return True, None


def validate_specializations(values: List[str]) -> Tuple[bool, Optional[str]]:
    """
    Valida una lista di specializzazioni.

    Returns:
        (True, None) se valide, (False, messaggio_errore) se invalide
    """
    if not values:
        return True, None  # Specializzazioni sono opzionali

    for spec in values:
        spec = spec.strip().lower()
        if spec not in VALID_SPECIALIZATIONS:
            return False, f"Specializzazione '{spec}' non valida. Valori ammessi: {', '.join(VALID_SPECIALIZATIONS)}"

    return True, None


def validate_record_type(value: str) -> Tuple[bool, Optional[str]]:
    """
    Valida un tipo di record cartella clinica.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value:
        return False, "Tipo record obbligatorio"

    value = value.strip().lower()

    if value not in VALID_RECORD_TYPES:
        return False, f"Tipo record non valido. Valori ammessi: {', '.join(VALID_RECORD_TYPES)}"

    return True, None


def validate_text_field(value: str, field_name: str, max_length: int,
                        required: bool = True) -> Tuple[bool, Optional[str]]:
    """
    Valida un campo di testo generico.

    Returns:
        (True, None) se valido, (False, messaggio_errore) se invalido
    """
    if not value or not value.strip():
        if required:
            return False, f"{field_name} obbligatorio"
        return True, None

    value = value.strip()

    if len(value) > max_length:
        return False, f"{field_name} non può superare {max_length} caratteri"

    return True, None


# ============================================
# VALIDATORI COMPOSTI
# ============================================

def validate_required_fields(data: Dict[str, Any],
                             required_fields: List[str]) -> Tuple[bool, List[str]]:
    """
    Verifica che tutti i campi richiesti siano presenti e non vuoti.

    Args:
        data: Dizionario con i dati
        required_fields: Lista dei campi obbligatori

    Returns:
        (True, []) se tutti presenti, (False, lista_campi_mancanti) altrimenti
    """
    missing = []

    for field in required_fields:
        value = data.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)

    if missing:
        return False, missing

    return True, []


def validate_user_data(data: Dict[str, Any], is_creation: bool = True) -> Tuple[bool, List[str]]:
    """
    Valida i dati completi di un utente.

    Args:
        data: Dizionario con dati utente
        is_creation: True se creazione, False se modifica

    Returns:
        (True, []) se valido, (False, lista_errori) altrimenti
    """
    errors = []

    # ID obbligatorio solo in creazione
    if is_creation:
        valid, error = validate_user_id(data.get('id', ''))
        if not valid:
            errors.append(error)

    # Nome sempre obbligatorio
    valid, error = validate_nome(data.get('nome', ''), "Nome")
    if not valid:
        errors.append(error)

    # Password obbligatoria in creazione
    if is_creation:
        valid, error = validate_password(data.get('password', ''))
        if not valid:
            errors.append(error)

    # Ruolo sempre obbligatorio
    valid, error = validate_role(data.get('role', ''))
    if not valid:
        errors.append(error)
    else:
        role = data.get('role', '').strip().lower()
        # Reparto obbligatorio per medico/infermiere
        if role in ['medico', 'infermiere']:
            valid, error = validate_reparto(data.get('reparto', ''), required=True)
            if not valid:
                errors.append(error)

        # Specializzazioni solo per medici
        if role == 'medico':
            specs = data.get('specializations', [])
            if specs:
                valid, error = validate_specializations(specs)
                if not valid:
                    errors.append(error)

    return len(errors) == 0, errors


def validate_patient_data(data: Dict[str, Any], is_creation: bool = True) -> Tuple[bool, List[str]]:
    """
    Valida i dati completi di un paziente.

    Args:
        data: Dizionario con dati paziente
        is_creation: True se creazione, False se modifica

    Returns:
        (True, []) se valido, (False, lista_errori) altrimenti
    """
    errors = []

    # ID obbligatorio solo in creazione
    if is_creation:
        valid, error = validate_patient_id(data.get('id', ''))
        if not valid:
            errors.append(error)

    # Nome e cognome obbligatori
    valid, error = validate_nome(data.get('nome', ''), "Nome")
    if not valid:
        errors.append(error)

    valid, error = validate_nome(data.get('cognome', ''), "Cognome")
    if not valid:
        errors.append(error)

    # Codice fiscale obbligatorio in creazione
    if is_creation:
        valid, error = validate_codice_fiscale(data.get('codice_fiscale', ''))
        if not valid:
            errors.append(error)

    # Reparto obbligatorio
    valid, error = validate_reparto(data.get('reparto', ''), required=True)
    if not valid:
        errors.append(error)

    return len(errors) == 0, errors


def validate_medical_record_data(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Valida i dati di una cartella clinica.

    Returns:
        (True, []) se valido, (False, lista_errori) altrimenti
    """
    errors = []

    # Patient ID obbligatorio
    valid, error = validate_patient_id(data.get('patient_id', ''))
    if not valid:
        errors.append(error)

    # Diagnosi obbligatoria
    valid, error = validate_text_field(
        data.get('diagnosi', ''),
        "Diagnosi",
        MAX_LENGTHS['diagnosi'],
        required=True
    )
    if not valid:
        errors.append(error)

    # Terapia opzionale ma con limite
    valid, error = validate_text_field(
        data.get('terapia', ''),
        "Terapia",
        MAX_LENGTHS['terapia'],
        required=False
    )
    if not valid:
        errors.append(error)

    # Note opzionali ma con limite
    valid, error = validate_text_field(
        data.get('note', ''),
        "Note",
        MAX_LENGTHS['note'],
        required=False
    )
    if not valid:
        errors.append(error)

    # Tipo record se presente
    if data.get('record_type'):
        valid, error = validate_record_type(data.get('record_type', ''))
        if not valid:
            errors.append(error)

    return len(errors) == 0, errors
