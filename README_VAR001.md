# README_VAR001

Questo file riepiloga le modifiche introdotte nella sessione VAR001.

## 1) Avvio ambiente e configurazione

- Risolto il blocco iniziale su `docker compose up -d --build` dovuto a variabile mancante:
  - `POSTGRES_APP_PASSWORD` richiesta in `docker-compose.yml`.
- Gestito il conflitto locale porta `5000` (processo macOS `ControlCenter` che si riavvia automaticamente):
  - backend esposto su `5002` (`BACKEND_PORT=5002`).

## 2) Documenti clinici: da paziente a cartella clinica

- Refactoring modello documentale: i documenti ora appartengono a una **cartella clinica specifica**.
- Aggiornamenti principali:
  - `db/init.sql`: colonna `medical_record_id` + indice.
  - `db/migrations/003_add_patient_documents.sql`: allineata al nuovo modello.
  - `db/migrations/004_link_documents_to_medical_record.sql`: migrazione di collegamento/backfill.
  - `app/database.py`:
    - `create_patient_document(..., medical_record_id, ...)`
    - `get_documents_by_medical_record(record_id)`
    - `get_patient_document(...)` con `medical_record_id`.
  - `app/server.py` (API): endpoint documenti su cartella:
    - `POST /api/cartelle/<record_id>/documenti`
    - `GET /api/cartelle/<record_id>/documenti`
    - `GET /api/cartelle/<record_id>/documenti/<document_id>/download`
    - `DELETE /api/cartelle/<record_id>/documenti/<document_id>`
  - `app/web_routes.py` + template `app/templates/cartelle/dettaglio.html`:
    - upload/download/eliminazione documenti dalla pagina cartella.

## 3) Hardening autorizzativo GUI (anti IDOR/BOLA)

- Aggiunta enforcement centralizzato su route web:
  - `enforce_policy(action, resource_type, patient_id=None)`
  - wrapper compatibile `enforce_patient_policy(...)`
- Verifica OPA applicata anche alle mutate GUI sensibili:
  - `/pazienti/<id>`
  - `/cartelle?patient_id=...`
  - `/cartelle/nuova`
  - `/cartelle/<id>`
  - `/cartelle/<id>/modifica`
  - `/cartelle/<id>/elimina`
  - `/pazienti/nuovo`
  - `/pazienti/<id>/modifica`
  - `/pazienti/<id>/elimina`
  - `/pazienti/<id>/assegna`
  - `/pazienti/<id>/rimuovi-assegnazione/<user_id>`

## 4) Test regressione sicurezza

- Aggiunto/esteso test GUI authorization:
  - `tests/test_web_authorization.sh`
  - copre accessi consentiti admin + denial su URL tampering per utente non autorizzato.

## 5) Verifica comportamento policy Rego

- Confermato che il deny “sempre” percepito era coerente con policy:
  - per `medico`/`infermiere` è richiesto `user_on_shift`.
  - fuori turno, accessi negati anche se utente assegnato.

## 6) Aggiornamento turno infermiere (richiesta finale)

- Turno `inf_verdi` aggiornato a notturno:
  - `20:00 -> 08:00` (giorno successivo).
- Modifica applicata:
  - nel DB runtime (`shifts`).
  - nel seed `db/init.sql` per persistenza ai reset.

## 7) File di test per VAR001

- Creato `test_VAR001.sh`:
  - smoke checks servizi,
  - controllo configurazione turno notturno `inf_verdi`,
  - regressione GUI (`tests/test_web_authorization.sh`),
  - test API documenti per cartella clinica (upload/list/download/delete),
  - verifica presenza sezione admin `Pazienti Assegnati` in `/admin/utenti/<id>/modifica`.

## 8) Miglioria gestione dinamica attributi utente

- Implementata gestione centralizzata dei pazienti assegnati nella pagina admin utente:
  - route: `/admin/utenti/<user_id>/modifica`
  - template: `app/templates/admin/user_edit.html`
- Nuova sezione UI: **Pazienti Assegnati** (multi-selezione) per ruolo `medico`.
- Salvataggio con sincronizzazione completa assegnazioni tramite funzione DB:
  - `set_user_assigned_patients(user_id, patient_ids)` in `app/database.py`
- Comportamento:
  - se ruolo `medico`: aggiorna assegnazioni secondo selezione form;
  - se ruolo diverso: svuota assegnazioni utente per coerenza autorizzativa.

## 9) Esecuzione consigliata

```bash
chmod +x test_VAR001.sh
BASE_URL=http://localhost:5002 ./test_VAR001.sh
```

Se il backend gira su `5000`, omettere `BASE_URL` o impostarlo a `http://localhost:5000`.

## 10) Gestione turni da Admin (nuova)

- Nella pagina `admin/utenti/<id>/modifica` è stata aggiunta la sezione **Turno** per `medico`/`infermiere`:
  - `Inizio turno` (`HH:MM`)
  - `Fine turno` (`HH:MM`)
  - `Turno attivo` (checkbox)
- Salvataggio turno direttamente nel DB (`shifts`) con logica:
  - disattiva i turni attivi precedenti dell'utente;
  - inserisce nuovo turno giornaliero;
  - se `fine <= inizio`, il turno è trattato come **notturno** (fine al giorno successivo).

## 11) Separazione Admin: Utenti vs Pazienti

- Rafforzata la separazione concettuale in dashboard admin:
  - **Utenti** = personale organico della struttura
  - **Pazienti** = categoria dedicata, gestita in sezione separata
- Aggiornamenti UI:
  - menu admin con voce dedicata `Pazienti`
  - dashboard admin con blocco “Pazienti” e quick link “Vedi tutti”
  - contatori dedicati pazienti (totali/attivi/critici)

## 12) Rimozione ruolo `paziente` dalla tabella utenti

- Allineato il modello a “solo staff in `users`”:
  - rimosso ruolo `paziente` da seed/permessi/validazioni/policy
  - rimossa utenza demo `paziente_001`
  - eliminati branch applicativi legacy `role == paziente`
- Migrazione aggiunta:
  - `db/migrations/005_remove_patient_role_from_users.sql`
  - cleanup runtime eseguito: eliminati utenti con ruolo `paziente`, `users.patient_id` azzerati
- Stato finale runtime:
  - ruoli presenti in `users`: `admin`, `amministrativo`, `infermiere`, `medico`
  - `users_with_patient_id = 0`

## 13) Test e regressione (stato finale)

- `test_VAR001.sh` aggiornato:
  - verifica sezione admin `Pazienti Assegnati`
  - verifica nuova sezione `Turno` in `admin/user_edit`
- Esecuzione finale:
  - `Passati: 10`
  - `Falliti: 0`
  - `Saltati: 2` (check host `localhost:5001` non sempre raggiungibile in questa configurazione Docker)
