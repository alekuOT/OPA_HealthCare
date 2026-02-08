# Guida al Troubleshooting

## Diagnosi Rapida

### Comando Generale

```bash
# Verifica stato di tutti i servizi
docker compose ps

# Health check completo
./scripts/healthcheck.sh

# Log di tutti i servizi
docker compose logs --tail=50
```

### Verifica Singoli Componenti

```bash
# Backend
curl http://localhost:5000/health

# OPA (via nginx)
curl http://localhost:8181/health

# External Data
curl http://localhost:5001/health

# PostgreSQL
docker exec healthcare-postgres pg_isready

# Redis
docker exec healthcare-redis redis-cli ping
```

---

## Problemi Comuni

### 1. Container non si avvia

**Sintomo**: `docker compose ps` mostra container in stato "Exited" o "Restarting"

**Diagnosi**:
```bash
docker compose logs <nome-servizio>
```

**Cause comuni**:

#### PostgreSQL non si avvia
```bash
docker logs healthcare-postgres
```
- **Errore porta in uso**: Altra istanza PostgreSQL in esecuzione
  ```bash
  sudo lsof -i :5432
  # Ferma il servizio locale
  sudo systemctl stop postgresql
  ```
- **Errore permessi volume**: Elimina il volume e ricrea
  ```bash
  docker compose down -v
  docker compose up -d
  ```

#### OPA non si avvia
```bash
docker logs healthcare-opa-1
```
- **Bundle non trovato**: Il bundle generator non ha ancora caricato
  ```bash
  # Verifica MinIO
  docker logs healthcare-bundle-generator
  # Attendi il primo upload
  ```
- **Errore configurazione YAML**:
  ```bash
  # Valida la configurazione
  docker run --rm -v $(pwd)/opa:/config openpolicyagent/opa:latest \
    run --config-file=/config/opa-config.yaml --dry-run
  ```

### 2. Accesso sempre negato (403)

**Sintomo**: Tutte le richieste restituiscono 403 Forbidden

**Diagnosi**:
```bash
# Verifica che l'utente esista
docker exec healthcare-postgres psql -U healthcare_user -d healthcare \
  -c "SELECT * FROM users WHERE id = 'dr_rossi';"

# Verifica turno attivo
curl http://localhost:5001/shifts/dr_rossi/active

# Verifica policy OPA
curl -X POST http://localhost:8181/v1/data/healthcare/rbac/allow \
  -H "Content-Type: application/json" \
  -d '{"input":{"user":{"id":"dr_rossi","role":"medico","assigned_patients":["P001"]},"action":"read","resource":{"type":"cartella_clinica","patient_id":"P001"}}}'
```

**Cause e soluzioni**:

#### Utente non in turno
```bash
# Aggiorna il turno per includere l'ora corrente
docker exec healthcare-postgres psql -U healthcare_user -d healthcare \
  -c "UPDATE shifts SET shift_start = NOW() - INTERVAL '1 hour', shift_end = NOW() + INTERVAL '8 hours' WHERE user_id = 'dr_rossi';"
```

#### Cache con decisione vecchia
```bash
# Svuota la cache Redis
docker exec healthcare-redis redis-cli FLUSHALL
```

#### Bundle non caricato
```bash
# Verifica stato bundle in OPA
curl http://localhost:8181/v1/status/bundle

# Forza rigenerazione
docker restart healthcare-bundle-generator
```

### 3. Errore "Utente non trovato"

**Sintomo**: Risposta `{"allowed": false, "reason": "Utente non trovato"}`

**Diagnosi**:
```bash
# Verifica utente nel database
docker exec healthcare-postgres psql -U healthcare_user -d healthcare \
  -c "SELECT * FROM v_users_complete WHERE id = 'dr_rossi';"

# Verifica utente nel bundle
curl http://localhost:8181/v1/data/users | python3 -m json.tool
```

**Soluzioni**:
```bash
# Se utente manca nel database, aggiungilo
docker exec healthcare-postgres psql -U healthcare_user -d healthcare \
  -c "INSERT INTO users (id, nome, role, reparto) VALUES ('nuovo_user', 'Nome', 'medico', 'cardiologia');"

# Attendi sync bundle (60s) o forza
docker restart healthcare-bundle-generator
```

### 4. OPA non raggiungibile

**Sintomo**: Backend restituisce errore di connessione a OPA

**Diagnosi**:
```bash
# Verifica OPA risponde
curl http://localhost:8181/health

# Verifica network Docker
docker network inspect healthcare-network

# Test da dentro il container backend
docker exec healthcare-backend curl http://nginx:8181/health
```

**Soluzioni**:

#### Entrambe le istanze OPA down
```bash
docker compose restart opa-1 opa-2
```

#### Network issue
```bash
# Ricrea la rete
docker compose down
docker network rm healthcare-network 2>/dev/null
docker compose up -d
```

### 5. Bundle non si aggiorna

**Sintomo**: Modifiche alle policy o dati non hanno effetto

**Diagnosi**:
```bash
# Log del bundle generator
docker logs healthcare-bundle-generator --tail=30

# Verifica bundle in MinIO
docker exec healthcare-minio mc ls local/opa-bundles/healthcare/

# Verifica revision in OPA
curl http://localhost:8181/v1/status/bundle
```

**Soluzioni**:

#### MinIO non raggiungibile
```bash
docker logs healthcare-minio
docker restart healthcare-minio
```

#### Errore nel generator
```bash
docker restart healthcare-bundle-generator
```

#### Policy con errori sintattici
```bash
# Valida le policy localmente
docker run --rm -v $(pwd)/policies:/policies openpolicyagent/opa:latest \
  check /policies
```

### 6. Performance lente

**Sintomo**: Risposte lente (>500ms)

**Diagnosi**:
```bash
# Verifica hit rate cache
curl -H "X-User-ID: admin_sistema" http://localhost:5000/api/stats/cache

# Verifica latenza OPA
time curl -s http://localhost:8181/v1/data/healthcare/rbac/allow \
  -d '{"input":{}}'
```

**Soluzioni**:

#### Cache hit rate basso
```bash
# Aumenta TTL cache in .env
CACHE_TTL=600  # 10 minuti
docker compose up -d backend
```

#### Redis lento
```bash
# Verifica memoria Redis
docker exec healthcare-redis redis-cli INFO memory

# Se necessario, aumenta il limite
docker compose down redis
# Modifica docker-compose.yml: --maxmemory 512mb
docker compose up -d redis
```

### 7. Audit log non salvati

**Sintomo**: `audit_log` tabella vuota nonostante le richieste

**Diagnosi**:
```bash
# Verifica buffer Redis
docker exec healthcare-redis redis-cli LLEN audit:buffer

# Verifica log applicazione
docker logs healthcare-backend | grep AUDIT
```

**Cause**:
- Gli audit sono bufferizzati in Redis
- Il flush su PostgreSQL non è ancora implementato (TODO)
- Gli audit sono visibili nei log del container

### 8. MinIO Console non accessibile

**Sintomo**: http://localhost:9001 non risponde

**Diagnosi**:
```bash
docker logs healthcare-minio
docker exec healthcare-minio mc ready local
```

**Soluzioni**:
```bash
# Riavvia MinIO
docker restart healthcare-minio

# Verifica porta non in uso
sudo lsof -i :9001
```

### 9. Errore 429 (Rate Limit)

**Sintomo**: Richieste restituiscono `429 Too Many Requests`

**Diagnosi**:
```bash
# Verifica response headers
curl -I http://localhost:5000/api/auth/login
```

**Cause e soluzioni**:

#### Limite login superato (5/min)
```bash
# Attendi 60 secondi prima di riprovare
# Oppure usa un IP diverso (in sviluppo)
```

#### Limite API superato (30/sec)
```bash
# Verifica se c'è un loop o script mal configurato
# Riduci la frequenza delle richieste
```

#### In sviluppo (disabilitare temporaneamente)
```nginx
# In nginx/nginx.conf, commenta le linee limit_req per test
# limit_req zone=login_limit burst=3 nodelay;
docker restart healthcare-nginx
```

### 10. Metriche non disponibili

**Sintomo**: `/metrics` restituisce errore o dati vuoti

**Diagnosi**:
```bash
# Verifica endpoint
curl http://localhost:5000/metrics

# Verifica import prometheus-client
docker exec healthcare-backend pip list | grep prometheus
```

**Soluzioni**:

#### Modulo non installato
```bash
# Rebuild container
docker compose build backend
docker compose up -d backend
```

#### Metriche vuote
Le metriche si popolano con l'uso. Esegui alcune richieste:
```bash
curl http://localhost:5000/health
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"dr_rossi","password":"password123"}'
# Poi verifica
curl http://localhost:5000/metrics | head -30
```

### 11. Security Headers mancanti

**Sintomo**: Headers di sicurezza non presenti nelle risposte

**Diagnosi**:
```bash
curl -I http://localhost:5000/ 2>/dev/null | grep -E "(Content-Security|X-Frame|Strict-Transport)"
```

**Soluzioni**:

#### Nginx non aggiornato
```bash
# Verifica configurazione nginx
docker exec healthcare-nginx cat /etc/nginx/nginx.conf | grep -A5 "add_header"

# Ricarica configurazione
docker exec healthcare-nginx nginx -s reload
```

#### Headers non configurati
Verifica che `nginx/nginx.conf` contenga le direttive `add_header` nel blocco `server`.

### 12. Audit Worker non funziona

**Sintomo**: Gli audit log non vengono salvati in PostgreSQL

**Diagnosi**:
```bash
# Verifica stato worker
docker compose ps audit-worker

# Log del worker
docker compose logs audit-worker

# Verifica buffer Redis
docker exec healthcare-redis redis-cli -a $REDIS_PASSWORD LLEN audit:buffer

# Verifica audit in PostgreSQL
docker exec healthcare-postgres psql -U healthcare_app -d healthcare \
  -c "SELECT COUNT(*) FROM audit_log;"
```

**Cause e soluzioni**:

#### Worker non avviato
```bash
# Avvia il worker
docker compose up -d audit-worker

# Verifica log
docker compose logs -f audit-worker
```

#### Errore connessione Redis/PostgreSQL
```bash
# Verifica che i servizi siano healthy
docker compose ps

# Riavvia il worker
docker compose restart audit-worker
```

#### Buffer pieno ma nessun flush
```bash
# Verifica log per errori di inserimento
docker compose logs audit-worker | grep -i error

# Verifica permessi utente database
docker exec healthcare-postgres psql -U healthcare_app -d healthcare \
  -c "INSERT INTO audit_log (user_id, action, allowed) VALUES ('test', 'test', true);"
```

---

## Comandi di Debug Utili

### Log in Tempo Reale

```bash
# Tutti i servizi
docker compose logs -f

# Singolo servizio
docker compose logs -f backend

# Con timestamp
docker compose logs -f --timestamps backend
```

### Ispeziona Container

```bash
# Shell nel container
docker exec -it healthcare-backend /bin/bash

# Variabili d'ambiente
docker exec healthcare-backend env

# Processi in esecuzione
docker exec healthcare-backend ps aux
```

### Query Database

```bash
# Connessione interattiva
docker exec -it healthcare-postgres psql -U healthcare_user -d healthcare

# Query diretta
docker exec healthcare-postgres psql -U healthcare_user -d healthcare \
  -c "SELECT * FROM users;"
```

### Ispeziona Redis

```bash
# CLI Redis
docker exec -it healthcare-redis redis-cli

# Comandi utili
KEYS *           # Lista tutte le chiavi
GET <key>        # Valore di una chiave
TTL <key>        # TTL di una chiave
LLEN audit:buffer  # Lunghezza lista audit
HGETALL opa:stats  # Statistiche
```

### Test Policy OPA

```bash
# Query interattiva
curl -X POST http://localhost:8181/v1/data/healthcare/rbac \
  -H "Content-Type: application/json" \
  -d '{
    "input": {
      "user": {"id": "dr_rossi", "role": "medico", "assigned_patients": ["P001"]},
      "action": "read",
      "resource": {"type": "cartella_clinica", "patient_id": "P001"}
    }
  }' | python3 -m json.tool
```

---

## Reset Completo

Se tutto il resto fallisce:

```bash
# Stop e rimuovi tutto
docker compose down -v

# Rimuovi immagini build
docker rmi $(docker images 'progetto_opa*' -q) 2>/dev/null

# Pulisci cache Docker
docker system prune -f

# Ricrea da zero
docker compose up -d --build
```

---

## Contatti e Supporto

Per problemi non risolti:
1. Apri una issue su GitHub con:
   - Output di `docker compose ps`
   - Output di `./scripts/healthcheck.sh`
   - Log rilevanti (`docker compose logs <servizio>`)
   - Descrizione del problema e passi per riprodurlo
