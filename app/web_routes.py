"""
Healthcare GUI - Web Routes con Flask Blueprint
================================================

Interfaccia web per il sistema Healthcare con:
- Jinja2 templates
- HTMX per interattività
- Tailwind CSS per styling
- Flask Sessions per autenticazione demo
"""

import os
import uuid
from functools import wraps
from datetime import datetime, timedelta

import requests
from flask import (
    Blueprint, render_template, request, redirect,
    url_for, session, flash, g, make_response, send_file
)
from werkzeug.utils import secure_filename

from database import (
    get_user, get_user_for_auth, get_all_users, get_patient, get_patients_by_ids,
    get_patients_by_reparto, get_all_patients, get_medical_record,
    get_medical_record_by_id, get_all_medical_records, create_medical_record,
    update_medical_record, delete_medical_record, get_medical_records_by_reparto,
    create_patient, update_patient, delete_patient, search_patients,
    assign_patient_to_user, unassign_patient_from_user, get_patient_assignments,
    get_audit_logs, create_patient_document, get_documents_by_medical_record,
    get_patient_document, delete_patient_document
)
from cache import buffer_audit_entry, get_cache_stats, health_check as cache_health_check
from auth import verify_password

# ============================================
# BLUEPRINT SETUP
# ============================================

web_bp = Blueprint(
    'web',
    __name__,
    template_folder='templates',
    static_folder='static'
)

OPA_URL = os.getenv("OPA_URL", "http://localhost:8181")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "/app/uploads")
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10"))
ALLOWED_DOCUMENT_EXTENSIONS = {"jpg", "jpeg", "png", "pdf", "doc", "docx"}
ALLOWED_DOCUMENT_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
}


# ============================================
# DECORATORI AUTENTICAZIONE
# ============================================

def login_required(f):
    """Richiede login per accedere alla route."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.headers.get('HX-Request'):
                response = make_response('')
                response.headers['HX-Redirect'] = url_for('web.login')
                return response
            return redirect(url_for('web.login'))
        return f(*args, **kwargs)
    return decorated_function


def role_required(*roles):
    """Richiede uno dei ruoli specificati."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user' not in session:
                return redirect(url_for('web.login'))
            if session['user']['role'] not in roles:
                return render_template('errors/403.html'), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def admin_required(f):
    """Shortcut per role_required('admin')."""
    return login_required(role_required('admin')(f))


def staff_required(f):
    """Shortcut per personale medico."""
    return login_required(role_required('medico', 'infermiere')(f))


def check_authorization_web(user_id: str, action: str, resource_type: str, patient_id: str = None) -> dict:
    """Verifica autorizzazione OPA per rotte GUI."""
    user = get_user(user_id)
    if not user:
        return {"allowed": False, "reason": "Utente non trovato"}

    opa_input = {
        "input": {
            "user": user,
            "action": action,
            "resource": {
                "type": resource_type,
                "id": None,
                "patient_id": patient_id
            },
            "emergency": False,
            "timestamp": datetime.now().isoformat()
        }
    }

    try:
        response = requests.post(
            f"{OPA_URL}/v1/data/healthcare/rbac/allow",
            json=opa_input,
            timeout=5
        )
        response.raise_for_status()
        allowed = response.json().get("result", False)
        return {
            "allowed": allowed,
            "reason": "Accesso consentito" if allowed else "Accesso negato dalla policy"
        }
    except requests.exceptions.RequestException:
        return {"allowed": False, "reason": "Errore nel sistema di autorizzazione"}


def validate_document_upload(file_obj):
    """Valida file da upload GUI."""
    if not file_obj or not file_obj.filename:
        return None, "Seleziona un file da caricare"

    original_filename = secure_filename(file_obj.filename)
    if not original_filename:
        return None, "Nome file non valido"

    ext = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else ""
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        return None, "Formato non supportato (consentiti: jpg, jpeg, png, pdf, doc, docx)"

    mime_type = (file_obj.content_type or "").lower()
    if mime_type not in ALLOWED_DOCUMENT_MIME_TYPES:
        return None, "Tipo file non supportato"

    file_obj.seek(0, os.SEEK_END)
    file_size = file_obj.tell()
    file_obj.seek(0)

    max_size_bytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size <= 0:
        return None, "File vuoto"
    if file_size > max_size_bytes:
        return None, f"File troppo grande (massimo {MAX_UPLOAD_SIZE_MB}MB)"

    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    storage_path = os.path.join(UPLOAD_DIR, stored_filename)

    return {
        "original_filename": original_filename,
        "stored_filename": stored_filename,
        "mime_type": mime_type,
        "file_size_bytes": file_size,
        "storage_path": storage_path
    }, None


def _forbidden_response():
    """Risposta standard per accesso negato nella GUI."""
    return render_template('errors/403.html'), 403


def enforce_policy(action: str, resource_type: str, patient_id: str = None):
    """
    Enforce autorizzazione OPA nella GUI.
    Ritorna None se consentito, altrimenti una response Flask 403.
    """
    user_id = session.get('user_id')
    auth = check_authorization_web(user_id, action, resource_type, patient_id)
    if auth.get("allowed"):
        return None

    buffer_audit_entry({
        'user_id': user_id,
        'action': action,
        'resource_type': resource_type,
        'patient_id': patient_id,
        'allowed': False,
        'ip_address': request.remote_addr,
        'metadata': {'reason': auth.get("reason", "Accesso negato dalla policy")}
    })
    return _forbidden_response()


def enforce_patient_policy(action: str, resource_type: str, patient_id: str):
    """Backward-compatible wrapper per policy con patient_id."""
    return enforce_policy(action, resource_type, patient_id)


# ============================================
# CONTEXT PROCESSOR
# ============================================

@web_bp.context_processor
def inject_globals():
    """Inietta variabili globali in tutti i template."""
    return {
        'current_user': session.get('user'),
        'is_authenticated': 'user_id' in session,
        'is_admin': session.get('user', {}).get('role') == 'admin',
        'is_staff': session.get('user', {}).get('role') in ['medico', 'infermiere'],
        'now': datetime.now(),
        'get_all_users': get_all_users
    }


# ============================================
# AUTH ROUTES
# ============================================

@web_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Pagina di login con username e password."""
    if request.method == 'POST':
        user_id = request.form.get('user_id', '').strip()
        password = request.form.get('password', '')

        if not user_id or not password:
            flash('Username e password richiesti', 'error')
            return redirect(url_for('web.login'))

        # Recupera utente con password hash
        user = get_user_for_auth(user_id)

        if not user:
            # Timing attack prevention
            verify_password(password, "$2b$12$dummy.hash.for.timing.attack.prevention")
            flash('Credenziali non valide', 'error')
            return redirect(url_for('web.login'))

        if not user.get('active'):
            flash('Utente disattivato', 'error')
            return redirect(url_for('web.login'))

        if not user.get('password_hash'):
            flash('Password non configurata', 'error')
            return redirect(url_for('web.login'))

        # Verifica password
        if not verify_password(password, user['password_hash']):
            # Log tentativo fallito
            buffer_audit_entry({
                'user_id': user_id,
                'action': 'login_failed',
                'resource_type': 'session',
                'allowed': False,
                'ip_address': request.remote_addr
            })
            flash('Credenziali non valide', 'error')
            return redirect(url_for('web.login'))

        # Rimuovi password_hash prima di salvare in sessione
        user_session = {k: v for k, v in user.items() if k != 'password_hash'}

        # Salva in sessione
        session.permanent = True
        session['user_id'] = user_id
        session['user'] = user_session
        session['login_time'] = datetime.now().isoformat()

        # Log audit
        buffer_audit_entry({
            'user_id': user_id,
            'action': 'login',
            'resource_type': 'session',
            'allowed': True,
            'ip_address': request.remote_addr
        })

        # Redirect basato su ruolo
        if user['role'] == 'admin':
            return redirect(url_for('web.admin_dashboard'))
        return redirect(url_for('web.dashboard'))

    # GET: mostra form login
    return render_template('auth/login.html')


@web_bp.route('/logout')
def logout():
    """Logout utente."""
    user_id = session.get('user_id')
    if user_id:
        buffer_audit_entry({
            'user_id': user_id,
            'action': 'logout',
            'resource_type': 'session',
            'allowed': True,
            'ip_address': request.remote_addr
        })

    session.clear()
    flash('Logout effettuato', 'success')
    return redirect(url_for('web.login'))


# ============================================
# STAFF ROUTES
# ============================================

@web_bp.route('/')
@login_required
def index():
    """Redirect alla dashboard appropriata."""
    if session.get('user', {}).get('role') == 'admin':
        return redirect(url_for('web.admin_dashboard'))
    return redirect(url_for('web.dashboard'))


@web_bp.route('/dashboard')
@login_required
def dashboard():
    """Dashboard personale staff."""
    user = session.get('user')

    # Ottieni pazienti in base al ruolo
    if user['role'] == 'medico':
        pazienti = get_patients_by_ids(user.get('assigned_patients', []))
    elif user['role'] == 'infermiere':
        pazienti = get_patients_by_reparto(user.get('reparto'))
    elif user['role'] == 'amministrativo':
        pazienti = get_all_patients()
    else:
        pazienti = []

    return render_template('staff/dashboard.html', pazienti=pazienti)


@web_bp.route('/pazienti')
@login_required
def lista_pazienti():
    """Lista pazienti accessibili."""
    user = session.get('user')

    if user['role'] == 'medico':
        pazienti = get_patients_by_ids(user.get('assigned_patients', []))
    elif user['role'] == 'infermiere':
        pazienti = get_patients_by_reparto(user.get('reparto'))
    elif user['role'] in ['amministrativo', 'admin']:
        pazienti = get_all_patients()
    else:
        pazienti = []

    return render_template('staff/patients.html', pazienti=pazienti)


@web_bp.route('/pazienti/<patient_id>')
@login_required
def dettaglio_paziente(patient_id):
    """Dettaglio singolo paziente."""
    paziente = get_patient(patient_id)

    if not paziente:
        flash('Paziente non trovato', 'error')
        return redirect(url_for('web.lista_pazienti'))

    deny_response = enforce_patient_policy("read", "anagrafica", patient_id)
    if deny_response:
        return deny_response

    # Log accesso
    buffer_audit_entry({
        'user_id': session.get('user_id'),
        'action': 'read',
        'resource_type': 'anagrafica',
        'patient_id': patient_id,
        'allowed': True,
        'ip_address': request.remote_addr
    })

    # Recupera cartelle e assegnazioni
    cartelle = get_all_medical_records(patient_id)
    assegnazioni = get_patient_assignments(patient_id)

    user = session.get('user')
    can_edit = user['role'] in ['admin', 'amministrativo']
    can_delete = user['role'] == 'admin'

    return render_template('staff/patient_detail.html',
                          paziente=paziente,
                          cartelle=cartelle,
                          assegnazioni=assegnazioni,
                          can_edit=can_edit,
                          can_delete=can_delete)


@web_bp.route('/pazienti/nuovo', methods=['GET', 'POST'])
@login_required
@role_required('admin', 'amministrativo')
def nuovo_paziente():
    """Crea nuovo paziente."""
    deny_response = enforce_policy("create", "pazienti")
    if deny_response:
        return deny_response

    if request.method == 'POST':
        patient_id = request.form.get('id', '').strip()
        nome = request.form.get('nome', '').strip()
        cognome = request.form.get('cognome', '').strip()
        codice_fiscale = request.form.get('codice_fiscale', '').strip().upper()
        reparto = request.form.get('reparto', '').strip()
        medico_curante = request.form.get('medico_curante', '').strip() or None
        stato = request.form.get('stato', 'attivo')

        # Validazione
        if not all([patient_id, nome, cognome, codice_fiscale, reparto]):
            flash('Tutti i campi obbligatori devono essere compilati', 'error')
            return redirect(url_for('web.nuovo_paziente'))

        # Verifica ID univoco
        if get_patient(patient_id):
            flash('ID paziente già esistente', 'error')
            return redirect(url_for('web.nuovo_paziente'))

        # Crea paziente
        paziente = create_patient(
            patient_id=patient_id,
            nome=nome,
            cognome=cognome,
            codice_fiscale=codice_fiscale,
            reparto=reparto,
            medico_curante=medico_curante,
            stato=stato
        )

        if paziente:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'create',
                'resource_type': 'paziente',
                'resource_id': patient_id,
                'allowed': True
            })
            flash('Paziente creato con successo', 'success')
            return redirect(url_for('web.dettaglio_paziente', patient_id=patient_id))
        else:
            flash('Errore nella creazione del paziente (CF duplicato?)', 'error')

    # GET: mostra form
    medici = [u for u in get_all_users() if u['role'] == 'medico']
    reparti = ['cardiologia', 'psichiatria', 'ortopedia', 'neurologia', 'pediatria', 'oncologia']

    return render_template('staff/patient_new.html', medici=medici, reparti=reparti)


@web_bp.route('/pazienti/<patient_id>/modifica', methods=['GET', 'POST'])
@login_required
@role_required('admin', 'amministrativo')
def modifica_paziente(patient_id):
    """Modifica paziente esistente."""
    paziente = get_patient(patient_id)

    if not paziente:
        flash('Paziente non trovato', 'error')
        return redirect(url_for('web.lista_pazienti'))

    deny_response = enforce_policy("write", "pazienti", patient_id)
    if deny_response:
        return deny_response

    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        cognome = request.form.get('cognome', '').strip()
        reparto = request.form.get('reparto', '').strip()
        medico_curante = request.form.get('medico_curante', '').strip() or None
        stato = request.form.get('stato')

        if not nome or not cognome or not reparto:
            flash('Nome, cognome e reparto sono obbligatori', 'error')
            return redirect(url_for('web.modifica_paziente', patient_id=patient_id))

        updated = update_patient(
            patient_id=patient_id,
            nome=nome,
            cognome=cognome,
            reparto=reparto,
            medico_curante=medico_curante,
            stato=stato
        )

        if updated:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'update',
                'resource_type': 'paziente',
                'resource_id': patient_id,
                'allowed': True
            })
            flash('Paziente aggiornato', 'success')
            return redirect(url_for('web.dettaglio_paziente', patient_id=patient_id))
        else:
            flash('Errore nell\'aggiornamento', 'error')

    medici = [u for u in get_all_users() if u['role'] == 'medico']
    reparti = ['cardiologia', 'psichiatria', 'ortopedia', 'neurologia', 'pediatria', 'oncologia']

    return render_template('staff/patient_edit.html', paziente=paziente, medici=medici, reparti=reparti)


@web_bp.route('/pazienti/<patient_id>/elimina', methods=['POST'])
@login_required
@role_required('admin')
def elimina_paziente(patient_id):
    """Elimina paziente."""
    paziente = get_patient(patient_id)

    if not paziente:
        flash('Paziente non trovato', 'error')
        return redirect(url_for('web.lista_pazienti'))

    deny_response = enforce_policy("delete", "pazienti", patient_id)
    if deny_response:
        return deny_response

    deleted = delete_patient(patient_id)

    if deleted:
        buffer_audit_entry({
            'user_id': session.get('user_id'),
            'action': 'delete',
            'resource_type': 'paziente',
            'resource_id': patient_id,
            'allowed': True
        })
        flash('Paziente eliminato', 'success')
    else:
        flash('Errore nell\'eliminazione', 'error')

    return redirect(url_for('web.lista_pazienti'))


@web_bp.route('/pazienti/<patient_id>/assegna', methods=['POST'])
@login_required
@role_required('admin', 'amministrativo')
def assegna_paziente_gui(patient_id):
    """Assegna paziente a un medico."""
    paziente = get_patient(patient_id)
    if not paziente:
        flash('Paziente non trovato', 'error')
        return redirect(url_for('web.lista_pazienti'))

    deny_response = enforce_policy("write", "pazienti", patient_id)
    if deny_response:
        return deny_response

    user_id = request.form.get('user_id')

    if not user_id:
        flash('Seleziona un medico', 'error')
        return redirect(url_for('web.dettaglio_paziente', patient_id=patient_id))

    success = assign_patient_to_user(user_id, patient_id)

    if success:
        flash('Paziente assegnato', 'success')
    else:
        flash('Paziente già assegnato a questo medico', 'warning')

    return redirect(url_for('web.dettaglio_paziente', patient_id=patient_id))


@web_bp.route('/pazienti/<patient_id>/rimuovi-assegnazione/<user_id>', methods=['POST'])
@login_required
@role_required('admin', 'amministrativo')
def rimuovi_assegnazione_gui(patient_id, user_id):
    """Rimuove assegnazione paziente."""
    paziente = get_patient(patient_id)
    if not paziente:
        flash('Paziente non trovato', 'error')
        return redirect(url_for('web.lista_pazienti'))

    deny_response = enforce_policy("write", "pazienti", patient_id)
    if deny_response:
        return deny_response

    success = unassign_patient_from_user(user_id, patient_id)

    if success:
        flash('Assegnazione rimossa', 'success')
    else:
        flash('Assegnazione non trovata', 'warning')

    return redirect(url_for('web.dettaglio_paziente', patient_id=patient_id))


# ============================================
# DOCUMENTI CARTELLA CLINICA (GUI)
# ============================================

@web_bp.route('/cartelle/<int:record_id>/documenti/upload', methods=['POST'])
@login_required
def upload_documento_gui(record_id):
    """Upload documento dalla GUI con autorizzazione OPA."""
    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        flash('Cartella non trovata', 'error')
        return redirect(url_for('web.lista_cartelle'))
    patient_id = cartella['patient_id']

    user_id = session.get('user_id')
    auth = check_authorization_web(user_id, "write", "cartella_clinica", patient_id)
    if not auth["allowed"]:
        flash(f"Accesso negato: {auth['reason']}", 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    file_obj = request.files.get('file')
    file_meta, error = validate_document_upload(file_obj)
    if error:
        flash(error, 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    try:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        file_obj.save(file_meta['storage_path'])
    except Exception:
        flash('Errore durante il salvataggio del file', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    doc = create_patient_document(
        patient_id=patient_id,
        medical_record_id=record_id,
        original_filename=file_meta['original_filename'],
        stored_filename=file_meta['stored_filename'],
        mime_type=file_meta['mime_type'],
        file_size_bytes=file_meta['file_size_bytes'],
        storage_path=file_meta['storage_path'],
        uploaded_by=user_id
    )

    if not doc:
        try:
            os.remove(file_meta['storage_path'])
        except OSError:
            pass
        flash('Errore registrazione metadati documento', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    buffer_audit_entry({
        'user_id': user_id,
        'action': 'upload_document',
        'resource_type': 'cartella_clinica',
        'resource_id': str(doc['id']),
        'patient_id': patient_id,
        'allowed': True,
        'ip_address': request.remote_addr
    })

    flash('Documento caricato con successo', 'success')
    return redirect(url_for('web.dettaglio_cartella', record_id=record_id))


@web_bp.route('/cartelle/<int:record_id>/documenti/<int:document_id>/download')
@login_required
def download_documento_gui(record_id, document_id):
    """Download documento dalla GUI con autorizzazione OPA."""
    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        flash('Cartella non trovata', 'error')
        return redirect(url_for('web.lista_cartelle'))
    patient_id = cartella['patient_id']

    user_id = session.get('user_id')
    auth = check_authorization_web(user_id, "read", "cartella_clinica", patient_id)
    if not auth["allowed"]:
        flash(f"Accesso negato: {auth['reason']}", 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    doc = get_patient_document(document_id)
    if (not doc or doc.get('patient_id') != patient_id or
            doc.get('medical_record_id') != record_id):
        flash('Documento non trovato', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    if not os.path.exists(doc['storage_path']):
        flash('File non disponibile su storage', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    buffer_audit_entry({
        'user_id': user_id,
        'action': 'download_document',
        'resource_type': 'cartella_clinica',
        'resource_id': str(document_id),
        'patient_id': patient_id,
        'allowed': True,
        'ip_address': request.remote_addr
    })

    return send_file(
        doc['storage_path'],
        mimetype=doc['mime_type'],
        as_attachment=True,
        download_name=doc['original_filename']
    )


@web_bp.route('/cartelle/<int:record_id>/documenti/<int:document_id>/elimina', methods=['POST'])
@login_required
def elimina_documento_gui(record_id, document_id):
    """Elimina documento dalla GUI con autorizzazione OPA."""
    cartella = get_medical_record_by_id(record_id)
    if not cartella:
        flash('Cartella non trovata', 'error')
        return redirect(url_for('web.lista_cartelle'))
    patient_id = cartella['patient_id']

    user_id = session.get('user_id')
    user = session.get('user', {})

    auth = check_authorization_web(user_id, "delete", "cartella_clinica", patient_id)
    if not auth["allowed"] or user.get('role') not in ['admin', 'medico']:
        flash('Non autorizzato a eliminare documenti', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    doc = get_patient_document(document_id)
    if (not doc or doc.get('patient_id') != patient_id or
            doc.get('medical_record_id') != record_id):
        flash('Documento non trovato', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    deleted = delete_patient_document(document_id)
    if not deleted:
        flash('Errore durante eliminazione documento', 'error')
        return redirect(url_for('web.dettaglio_cartella', record_id=record_id))

    try:
        if os.path.exists(doc['storage_path']):
            os.remove(doc['storage_path'])
    except OSError:
        pass

    buffer_audit_entry({
        'user_id': user_id,
        'action': 'delete_document',
        'resource_type': 'cartella_clinica',
        'resource_id': str(document_id),
        'patient_id': patient_id,
        'allowed': True,
        'ip_address': request.remote_addr
    })

    flash('Documento eliminato', 'success')
    return redirect(url_for('web.dettaglio_cartella', record_id=record_id))


# ============================================
# HTMX PARTIALS
# ============================================

@web_bp.route('/htmx/cartella/<patient_id>')
@login_required
def htmx_cartella(patient_id):
    """Partial HTMX: cartella clinica."""
    cartella = get_medical_record(patient_id)

    # Log accesso
    buffer_audit_entry({
        'user_id': session.get('user_id'),
        'action': 'read',
        'resource_type': 'cartella_clinica',
        'patient_id': patient_id,
        'allowed': cartella is not None,
        'ip_address': request.remote_addr
    })

    if not cartella:
        return '<div class="text-red-500 p-4">Cartella clinica non trovata</div>'

    return render_template('staff/partials/cartella.html', cartella=cartella)


@web_bp.route('/htmx/search')
@login_required
def htmx_search():
    """Partial HTMX: ricerca pazienti."""
    query = request.args.get('q', '').lower().strip()
    user = session.get('user')

    if not query:
        return '<div class="text-gray-500 p-4">Digita per cercare...</div>'

    # Ottieni pazienti accessibili
    if user['role'] == 'medico':
        pazienti = get_patients_by_ids(user.get('assigned_patients', []))
    elif user['role'] == 'infermiere':
        pazienti = get_patients_by_reparto(user.get('reparto'))
    elif user['role'] in ['amministrativo', 'admin']:
        pazienti = get_all_patients()
    else:
        pazienti = []

    # Filtra per query
    risultati = [
        p for p in pazienti
        if query in p.get('nome', '').lower()
        or query in p.get('cognome', '').lower()
        or query in p.get('id', '').lower()
        or query in p.get('codice_fiscale', '').lower()
    ]

    return render_template('staff/partials/search_results.html', risultati=risultati, query=query)


# ============================================
# ADMIN ROUTES
# ============================================

@web_bp.route('/admin')
@login_required
@role_required('admin')
def admin_dashboard():
    """Dashboard amministratore."""
    users = get_all_users()
    pazienti = get_all_patients()
    stats = get_cache_stats()
    health = cache_health_check()

    return render_template('admin/dashboard.html',
                          users=users,
                          pazienti=pazienti,
                          stats=stats,
                          health=health)


@web_bp.route('/admin/utenti')
@login_required
@role_required('admin')
def admin_utenti():
    """Lista utenti."""
    from database import get_all_users_including_inactive
    users = get_all_users_including_inactive()
    return render_template('admin/users.html', users=users)


@web_bp.route('/admin/utenti/<user_id>')
@login_required
@role_required('admin')
def dettaglio_utente(user_id):
    """Dettaglio utente."""
    from database import get_user_for_auth
    user = get_user_for_auth(user_id)

    if not user:
        flash('Utente non trovato', 'error')
        return redirect(url_for('web.admin_utenti'))

    # Rimuovi password_hash per sicurezza
    user.pop('password_hash', None)

    return render_template('admin/user_detail.html', utente=user)


@web_bp.route('/admin/utenti/nuovo', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def nuovo_utente():
    """Crea nuovo utente."""
    from database import (
        create_user, get_user, get_available_roles,
        get_available_reparti, get_available_specializations
    )
    from auth import hash_password

    roles = get_available_roles()
    reparti = get_available_reparti()
    specializations = get_available_specializations()

    if request.method == 'POST':
        user_id = request.form.get('id', '').strip().lower()
        nome = request.form.get('nome', '').strip()
        password = request.form.get('password', '')
        role = request.form.get('role', '').strip()
        reparto = request.form.get('reparto', '').strip() or None
        selected_specs = request.form.getlist('specializations')

        # Validazione
        if not all([user_id, nome, password, role]):
            flash('ID, Nome, Password e Ruolo sono obbligatori', 'error')
            return render_template('admin/user_new.html',
                                 roles=roles, reparti=reparti,
                                 specializations=specializations)

        if len(password) < 8:
            flash('La password deve avere almeno 8 caratteri', 'error')
            return render_template('admin/user_new.html',
                                 roles=roles, reparti=reparti,
                                 specializations=specializations)

        if role in ['medico', 'infermiere'] and not reparto:
            flash('Il reparto è obbligatorio per medici e infermieri', 'error')
            return render_template('admin/user_new.html',
                                 roles=roles, reparti=reparti,
                                 specializations=specializations)

        # Verifica ID univoco
        if get_user(user_id):
            flash('ID utente già esistente', 'error')
            return render_template('admin/user_new.html',
                                 roles=roles, reparti=reparti,
                                 specializations=specializations)

        # Crea utente
        password_hash = hash_password(password)
        user = create_user(
            user_id=user_id,
            nome=nome,
            password_hash=password_hash,
            role=role,
            reparto=reparto,
            specializations=selected_specs if role == 'medico' else None
        )

        if user:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'create',
                'resource_type': 'utente',
                'resource_id': user_id,
                'allowed': True
            })
            flash(f'Utente {user_id} creato con successo', 'success')
            return redirect(url_for('web.dettaglio_utente', user_id=user_id))
        else:
            flash('Errore nella creazione dell\'utente', 'error')

    return render_template('admin/user_new.html',
                          roles=roles, reparti=reparti,
                          specializations=specializations)


@web_bp.route('/admin/utenti/<user_id>/modifica', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def modifica_utente(user_id):
    """Modifica utente esistente."""
    from database import (
        get_user_for_auth, update_user, set_user_specializations, set_user_assigned_patients,
        get_available_roles, get_available_reparti, get_available_specializations, get_all_patients,
        get_user_latest_shift, set_user_shift_window
    )

    utente = get_user_for_auth(user_id)

    if not utente:
        flash('Utente non trovato', 'error')
        return redirect(url_for('web.admin_utenti'))

    roles = get_available_roles()
    reparti = get_available_reparti()
    specializations = get_available_specializations()
    all_patients = get_all_patients()
    current_shift = get_user_latest_shift(user_id)
    current_shift_start = current_shift['shift_start'].strftime('%H:%M') if current_shift else ''
    current_shift_end = current_shift['shift_end'].strftime('%H:%M') if current_shift else ''
    current_shift_active = current_shift['active'] if current_shift else True

    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        role = request.form.get('role', '').strip()
        reparto = request.form.get('reparto', '').strip() or None
        active = request.form.get('active') == 'on'
        selected_specs = request.form.getlist('specializations')
        selected_patients = request.form.getlist('assigned_patients')
        shift_start_time = request.form.get('shift_start_time', '').strip()
        shift_end_time = request.form.get('shift_end_time', '').strip()
        shift_active = request.form.get('shift_active') == 'on'

        # Validazione
        if not nome or not role:
            flash('Nome e Ruolo sono obbligatori', 'error')
            return render_template('admin/user_edit.html',
                                 utente=utente, roles=roles, reparti=reparti,
                                 specializations=specializations, patients=all_patients,
                                 current_shift_start=current_shift_start,
                                 current_shift_end=current_shift_end,
                                 current_shift_active=current_shift_active)

        if role in ['medico', 'infermiere'] and not reparto:
            flash('Il reparto è obbligatorio per medici e infermieri', 'error')
            return render_template('admin/user_edit.html',
                                 utente=utente, roles=roles, reparti=reparti,
                                 specializations=specializations, patients=all_patients,
                                 current_shift_start=current_shift_start,
                                 current_shift_end=current_shift_end,
                                 current_shift_active=current_shift_active)

        if role in ['medico', 'infermiere'] and (not shift_start_time or not shift_end_time):
            flash('Per medici e infermieri è obbligatorio impostare la fascia oraria del turno', 'error')
            return render_template('admin/user_edit.html',
                                 utente=utente, roles=roles, reparti=reparti,
                                 specializations=specializations, patients=all_patients,
                                 current_shift_start=current_shift_start,
                                 current_shift_end=current_shift_end,
                                 current_shift_active=current_shift_active)

        # Aggiorna utente
        updated = update_user(
            user_id=user_id,
            nome=nome,
            role=role,
            reparto=reparto,
            active=active
        )

        if updated:
            # Aggiorna specializzazioni se medico
            if role == 'medico':
                set_user_specializations(user_id, selected_specs)
            else:
                set_user_specializations(user_id, [])

            # Mantieni assegnazioni solo per ruolo medico.
            if role == 'medico':
                assignment_updated = set_user_assigned_patients(user_id, selected_patients)
                if not assignment_updated:
                    flash('Errore aggiornamento assegnazioni pazienti', 'error')
                    return render_template('admin/user_edit.html',
                                         utente=utente, roles=roles, reparti=reparti,
                                         specializations=specializations, patients=all_patients,
                                         current_shift_start=current_shift_start,
                                         current_shift_end=current_shift_end,
                                         current_shift_active=current_shift_active)
            else:
                set_user_assigned_patients(user_id, [])

            # Gestione turno amministrabile da dashboard utenti.
            if role in ['medico', 'infermiere']:
                shift = set_user_shift_window(
                    user_id=user_id,
                    reparto=reparto,
                    start_time_hhmm=shift_start_time,
                    end_time_hhmm=shift_end_time,
                    active=shift_active
                )
                if not shift:
                    flash('Errore aggiornamento turno: verifica formato orario HH:MM', 'error')
                    return render_template('admin/user_edit.html',
                                         utente=utente, roles=roles, reparti=reparti,
                                         specializations=specializations, patients=all_patients,
                                         current_shift_start=current_shift_start,
                                         current_shift_end=current_shift_end,
                                         current_shift_active=current_shift_active)

            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'update',
                'resource_type': 'utente',
                'resource_id': user_id,
                'allowed': True,
                'metadata': {
                    'assigned_patients_count': len(selected_patients) if role == 'medico' else 0,
                    'shift_window': f"{shift_start_time}-{shift_end_time}" if role in ['medico', 'infermiere'] else None,
                    'shift_active': shift_active if role in ['medico', 'infermiere'] else None
                }
            })
            flash('Utente aggiornato', 'success')
            return redirect(url_for('web.dettaglio_utente', user_id=user_id))
        else:
            flash('Errore nell\'aggiornamento', 'error')

    # Rimuovi password_hash per sicurezza
    utente.pop('password_hash', None)

    return render_template('admin/user_edit.html',
                          utente=utente, roles=roles, reparti=reparti,
                          specializations=specializations, patients=all_patients,
                          current_shift_start=current_shift_start,
                          current_shift_end=current_shift_end,
                          current_shift_active=current_shift_active)


@web_bp.route('/admin/utenti/<user_id>/elimina', methods=['POST'])
@login_required
@role_required('admin')
def elimina_utente(user_id):
    """Disattiva utente (soft delete)."""
    from database import delete_user, get_user

    # Impedisci auto-eliminazione
    if user_id == session.get('user_id'):
        flash('Non puoi disattivare il tuo stesso account', 'error')
        return redirect(url_for('web.admin_utenti'))

    utente = get_user(user_id)

    if not utente:
        flash('Utente non trovato', 'error')
        return redirect(url_for('web.admin_utenti'))

    deleted = delete_user(user_id)

    if deleted:
        buffer_audit_entry({
            'user_id': session.get('user_id'),
            'action': 'delete',
            'resource_type': 'utente',
            'resource_id': user_id,
            'allowed': True
        })
        flash(f'Utente {user_id} disattivato', 'success')
    else:
        flash('Errore nella disattivazione', 'error')

    return redirect(url_for('web.admin_utenti'))


@web_bp.route('/admin/utenti/<user_id>/riattiva', methods=['POST'])
@login_required
@role_required('admin')
def riattiva_utente(user_id):
    """Riattiva un utente disattivato."""
    from database import reactivate_user

    reactivated = reactivate_user(user_id)

    if reactivated:
        buffer_audit_entry({
            'user_id': session.get('user_id'),
            'action': 'update',
            'resource_type': 'utente',
            'resource_id': user_id,
            'allowed': True,
            'details': 'riattivazione'
        })
        flash(f'Utente {user_id} riattivato', 'success')
    else:
        flash('Errore nella riattivazione', 'error')

    return redirect(url_for('web.admin_utenti'))


@web_bp.route('/admin/utenti/<user_id>/reset-password', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def reset_password_utente(user_id):
    """Reset password utente."""
    from database import get_user, update_user_password
    from auth import hash_password

    utente = get_user(user_id)

    if not utente:
        flash('Utente non trovato', 'error')
        return redirect(url_for('web.admin_utenti'))

    if request.method == 'POST':
        new_password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        if len(new_password) < 8:
            flash('La password deve avere almeno 8 caratteri', 'error')
            return render_template('admin/user_reset_password.html', utente=utente)

        if new_password != confirm_password:
            flash('Le password non coincidono', 'error')
            return render_template('admin/user_reset_password.html', utente=utente)

        password_hash = hash_password(new_password)
        updated = update_user_password(user_id, password_hash)

        if updated:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'update',
                'resource_type': 'utente',
                'resource_id': user_id,
                'allowed': True,
                'details': 'reset_password'
            })
            flash(f'Password di {user_id} aggiornata', 'success')
            return redirect(url_for('web.dettaglio_utente', user_id=user_id))
        else:
            flash('Errore nel reset della password', 'error')

    return render_template('admin/user_reset_password.html', utente=utente)


@web_bp.route('/admin/audit')
@login_required
@role_required('admin')
def admin_audit():
    """Audit log."""
    page = request.args.get('page', 1, type=int)
    user_filter = request.args.get('user', '')
    limit = 20
    offset = (page - 1) * limit

    logs = get_audit_logs(user_id=user_filter if user_filter else None, limit=limit + 1)

    has_next = len(logs) > limit
    logs = logs[:limit]

    return render_template('admin/audit.html',
                          logs=logs,
                          page=page,
                          has_next=has_next,
                          user_filter=user_filter)


# ============================================
# HTMX ADMIN PARTIALS
# ============================================

@web_bp.route('/htmx/admin/stats')
@login_required
@role_required('admin')
def htmx_admin_stats():
    """Partial HTMX: statistiche admin (auto-refresh)."""
    stats = get_cache_stats()
    health = cache_health_check()

    return render_template('admin/partials/stats.html', stats=stats, health=health)


@web_bp.route('/htmx/admin/audit')
@login_required
@role_required('admin')
def htmx_admin_audit():
    """Partial HTMX: tabella audit log."""
    page = request.args.get('page', 1, type=int)
    user_filter = request.args.get('user', '')
    limit = 20

    logs = get_audit_logs(user_id=user_filter if user_filter else None, limit=limit + 1)

    has_next = len(logs) > limit
    logs = logs[:limit]

    return render_template('admin/partials/audit_table.html',
                          logs=logs,
                          page=page,
                          has_next=has_next,
                          user_filter=user_filter)


# ============================================
# CARTELLE CLINICHE ROUTES
# ============================================

@web_bp.route('/cartelle')
@login_required
def lista_cartelle():
    """Lista cartelle cliniche accessibili all'utente."""
    user = session.get('user')
    patient_id = request.args.get('patient_id')

    if patient_id:
        deny_response = enforce_patient_policy("read", "cartella_clinica", patient_id)
        if deny_response:
            return deny_response
        # Cartelle di un paziente specifico
        cartelle = get_all_medical_records(patient_id)
        paziente = get_patient(patient_id)
    elif user['role'] == 'medico':
        # Cartelle dei pazienti assegnati
        cartelle = []
        for pid in user.get('assigned_patients', []):
            cartelle.extend(get_all_medical_records(pid))
        paziente = None
    elif user['role'] == 'infermiere':
        # Cartelle del reparto
        cartelle = get_medical_records_by_reparto(user.get('reparto', ''))
        paziente = None
    elif user['role'] == 'admin':
        # Admin vede tutto (filtrato per reparto se necessario)
        reparto = request.args.get('reparto')
        cartelle = get_medical_records_by_reparto(reparto) if reparto else []
        paziente = None
    else:
        cartelle = []
        paziente = None

    return render_template('cartelle/lista.html',
                          cartelle=cartelle,
                          paziente=paziente,
                          user=user)


@web_bp.route('/cartelle/nuova', methods=['GET', 'POST'])
@login_required
@role_required('medico', 'admin')
def nuova_cartella():
    """Crea nuova cartella clinica."""
    user = session.get('user')

    if request.method == 'POST':
        patient_id = request.form.get('patient_id')
        diagnosi = request.form.get('diagnosi', '').strip()
        terapia = request.form.get('terapia', '').strip()
        note = request.form.get('note', '').strip()
        record_type = request.form.get('record_type', 'generale')
        confidential = request.form.get('confidential') == 'on'

        if not patient_id or not diagnosi:
            flash('Paziente e diagnosi sono obbligatori', 'error')
            return redirect(url_for('web.nuova_cartella'))

        # Verifica paziente esiste
        paziente = get_patient(patient_id)
        if not paziente:
            flash('Paziente non trovato', 'error')
            return redirect(url_for('web.nuova_cartella'))

        deny_response = enforce_patient_policy("write", "cartella_clinica", patient_id)
        if deny_response:
            return deny_response

        # Crea cartella
        cartella = create_medical_record(
            patient_id=patient_id,
            diagnosi=diagnosi,
            terapia=terapia if terapia else None,
            note=note if note else None,
            record_type=record_type,
            confidential=confidential,
            created_by=session.get('user_id')
        )

        if cartella:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'create',
                'resource_type': 'cartella_clinica',
                'resource_id': str(cartella['id']),
                'patient_id': patient_id,
                'allowed': True
            })
            flash('Cartella creata con successo', 'success')
            return redirect(url_for('web.dettaglio_cartella', record_id=cartella['id']))
        else:
            flash('Errore nella creazione della cartella', 'error')

    # GET: mostra form
    # Ottieni pazienti accessibili
    if user['role'] == 'medico':
        pazienti = get_patients_by_ids(user.get('assigned_patients', []))
    elif user['role'] == 'admin':
        pazienti = get_all_patients()
    else:
        pazienti = []

    return render_template('cartelle/nuova.html', pazienti=pazienti)


@web_bp.route('/cartelle/<int:record_id>')
@login_required
def dettaglio_cartella(record_id):
    """Visualizza dettaglio cartella clinica."""
    cartella = get_medical_record_by_id(record_id)

    if not cartella:
        flash('Cartella non trovata', 'error')
        return redirect(url_for('web.lista_cartelle'))

    # Recupera info paziente
    paziente = get_patient(cartella['patient_id'])
    patient_id = cartella['patient_id']

    deny_response = enforce_patient_policy("read", "cartella_clinica", patient_id)
    if deny_response:
        return deny_response

    # Verifica accesso
    user = session.get('user')
    can_edit = user['role'] in ['medico', 'admin']
    can_delete = user['role'] in ['medico', 'admin']
    user_id = session.get('user_id')

    docs_read_auth = check_authorization_web(user_id, "read", "cartella_clinica", patient_id)
    docs_write_auth = check_authorization_web(user_id, "write", "cartella_clinica", patient_id)
    docs_delete_auth = check_authorization_web(user_id, "delete", "cartella_clinica", patient_id)
    documenti = get_documents_by_medical_record(record_id) if docs_read_auth["allowed"] else []

    return render_template('cartelle/dettaglio.html',
                          cartella=cartella,
                          paziente=paziente,
                          documenti=documenti,
                          can_view_documents=docs_read_auth["allowed"],
                          can_upload_documents=docs_write_auth["allowed"],
                          can_delete_documents=docs_delete_auth["allowed"] and user['role'] in ['admin', 'medico'],
                          can_edit=can_edit,
                          can_delete=can_delete)


@web_bp.route('/cartelle/<int:record_id>/modifica', methods=['GET', 'POST'])
@login_required
@role_required('medico', 'admin')
def modifica_cartella(record_id):
    """Modifica cartella clinica esistente."""
    cartella = get_medical_record_by_id(record_id)

    if not cartella:
        flash('Cartella non trovata', 'error')
        return redirect(url_for('web.lista_cartelle'))

    deny_response = enforce_patient_policy("write", "cartella_clinica", cartella['patient_id'])
    if deny_response:
        return deny_response

    if request.method == 'POST':
        diagnosi = request.form.get('diagnosi', '').strip()
        terapia = request.form.get('terapia', '').strip()
        note = request.form.get('note', '').strip()
        record_type = request.form.get('record_type')
        confidential = request.form.get('confidential') == 'on'

        if not diagnosi:
            flash('La diagnosi è obbligatoria', 'error')
            return redirect(url_for('web.modifica_cartella', record_id=record_id))

        # Aggiorna
        updated = update_medical_record(
            record_id=record_id,
            diagnosi=diagnosi,
            terapia=terapia if terapia else None,
            note=note if note else None,
            record_type=record_type,
            confidential=confidential,
            updated_by=session.get('user_id')
        )

        if updated:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'update',
                'resource_type': 'cartella_clinica',
                'resource_id': str(record_id),
                'patient_id': cartella['patient_id'],
                'allowed': True
            })
            flash('Cartella aggiornata con successo', 'success')
            return redirect(url_for('web.dettaglio_cartella', record_id=record_id))
        else:
            flash('Errore nell\'aggiornamento', 'error')

    paziente = get_patient(cartella['patient_id'])
    return render_template('cartelle/modifica.html', cartella=cartella, paziente=paziente)


@web_bp.route('/cartelle/<int:record_id>/elimina', methods=['POST'])
@login_required
@role_required('medico', 'admin')
def elimina_cartella(record_id):
    """Elimina cartella clinica."""
    cartella = get_medical_record_by_id(record_id)

    if not cartella:
        flash('Cartella non trovata', 'error')
        return redirect(url_for('web.lista_cartelle'))

    deny_response = enforce_patient_policy("delete", "cartella_clinica", cartella['patient_id'])
    if deny_response:
        return deny_response

    patient_id = cartella['patient_id']
    deleted = delete_medical_record(record_id)

    if deleted:
        buffer_audit_entry({
            'user_id': session.get('user_id'),
            'action': 'delete',
            'resource_type': 'cartella_clinica',
            'resource_id': str(record_id),
            'patient_id': patient_id,
            'allowed': True
        })
        flash('Cartella eliminata', 'success')
    else:
        flash('Errore nell\'eliminazione', 'error')

    return redirect(url_for('web.lista_cartelle'))


# ============================================
# GESTIONE API KEYS (Solo Admin)
# ============================================

@web_bp.route('/admin/api-keys')
@login_required
@admin_required
def lista_api_keys():
    """Lista API Keys."""
    from database import get_all_api_keys
    from datetime import datetime

    include_inactive = request.args.get('include_inactive', 'false').lower() == 'true'
    api_keys = get_all_api_keys(include_inactive=include_inactive)

    return render_template(
        'admin/api_keys.html',
        api_keys=api_keys,
        show_inactive=include_inactive,
        now=datetime.now()
    )


@web_bp.route('/admin/api-keys/nuova', methods=['GET', 'POST'])
@login_required
@admin_required
def nuova_api_key():
    """Crea nuova API Key."""
    from database import create_api_key, API_KEY_SCOPES
    from auth import generate_api_key

    # Scopes con descrizioni
    scopes_desc = {
        'read:patients': 'Lettura dati pazienti',
        'write:patients': 'Creazione/modifica pazienti',
        'read:records': 'Lettura cartelle cliniche',
        'write:records': 'Creazione/modifica cartelle cliniche',
        'read:users': 'Lettura dati utenti',
        'admin': 'Accesso completo a tutte le risorse'
    }

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        scopes = request.form.getlist('scopes')
        allowed_ips_str = request.form.get('allowed_ips', '').strip()
        expires_at = request.form.get('expires_at', '').strip()

        if not name:
            flash('Nome obbligatorio', 'error')
            return render_template('admin/api_key_new.html', scopes=scopes_desc)

        # Parse IP whitelist
        allowed_ips = None
        if allowed_ips_str:
            allowed_ips = [ip.strip() for ip in allowed_ips_str.split(',') if ip.strip()]

        # Parse scadenza
        expires_at_value = expires_at if expires_at else None

        # Genera la chiave
        full_key, key_hash, key_prefix = generate_api_key()

        # Salva nel database
        api_key_data = create_api_key(
            name=name,
            key_hash=key_hash,
            key_prefix=key_prefix,
            created_by=session.get('user_id'),
            description=description or None,
            scopes=scopes,
            allowed_ips=allowed_ips,
            expires_at=expires_at_value
        )

        if api_key_data:
            buffer_audit_entry({
                'user_id': session.get('user_id'),
                'action': 'create',
                'resource_type': 'api_key',
                'resource_id': str(api_key_data['id']),
                'allowed': True
            })

            # Mostra la chiave creata (solo una volta!)
            return render_template(
                'admin/api_key_created.html',
                api_key=full_key,
                api_key_data=api_key_data
            )
        else:
            flash('Errore nella creazione della chiave', 'error')

    return render_template('admin/api_key_new.html', scopes=scopes_desc)


@web_bp.route('/admin/api-keys/<int:key_id>')
@login_required
@admin_required
def dettaglio_api_key(key_id):
    """Dettaglio API Key."""
    from database import get_api_key

    api_key = get_api_key(key_id)

    if not api_key:
        flash('API Key non trovata', 'error')
        return redirect(url_for('web.lista_api_keys'))

    return render_template('admin/api_key_detail.html', api_key=api_key)


@web_bp.route('/admin/api-keys/<int:key_id>/revoca', methods=['POST'])
@login_required
@admin_required
def revoca_api_key(key_id):
    """Revoca una API Key."""
    from database import revoke_api_key, get_api_key

    api_key = get_api_key(key_id)

    if not api_key:
        flash('API Key non trovata', 'error')
        return redirect(url_for('web.lista_api_keys'))

    if revoke_api_key(key_id):
        buffer_audit_entry({
            'user_id': session.get('user_id'),
            'action': 'revoke',
            'resource_type': 'api_key',
            'resource_id': str(key_id),
            'allowed': True
        })
        flash(f'API Key "{api_key["name"]}" revocata', 'success')
    else:
        flash('Errore nella revoca', 'error')

    return redirect(url_for('web.lista_api_keys'))
