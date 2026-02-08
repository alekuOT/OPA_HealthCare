#!/bin/bash
# ============================================
# Test Suite - OPA Healthcare Authorization
# ============================================
# Esegui prima di ogni push per verificare
# il corretto funzionamento dell'applicazione.
#
# Uso: ./scripts/test-suite.sh
# ============================================

# Non usare set -e per evitare exit premature

# Colori
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Contatori
PASS=0
FAIL=0
SKIP=0

# Base URL
BASE_URL="${BASE_URL:-http://localhost:5000}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://localhost:9090}"
GRAFANA_URL="${GRAFANA_URL:-http://localhost:3000}"

# ============================================
# FUNZIONI HELPER
# ============================================

print_header() {
    echo -e "\n${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
}

test_pass() {
    echo -e "  ${GREEN}✅ $1${NC}"
    ((PASS++))
}

test_fail() {
    echo -e "  ${RED}❌ $1${NC}"
    echo -e "     ${RED}→ $2${NC}"
    ((FAIL++))
}

test_skip() {
    echo -e "  ${YELLOW}⏭️  $1${NC}"
    ((SKIP++))
}

get_token() {
    local user=$1
    local password=${2:-password123}
    curl -s -X POST "$BASE_URL/api/auth/login" \
        -H "Content-Type: application/json" \
        -d "{\"user_id\":\"$user\",\"password\":\"$password\"}" | \
        grep -o '"access_token":"[^"]*' | cut -d'"' -f4
}

http_code() {
    curl -s -o /dev/null -w "%{http_code}" "$@"
}

# ============================================
# VERIFICA SERVIZI
# ============================================

check_services() {
    print_header "1. VERIFICA SERVIZI"

    local services=("backend" "postgres" "redis" "opa-1" "opa-2" "nginx" "minio")

    for svc in "${services[@]}"; do
        if docker ps 2>/dev/null | grep -q "healthcare-$svc"; then
            if docker ps | grep "healthcare-$svc" | grep -q "healthy"; then
                test_pass "$svc: healthy"
            else
                test_pass "$svc: running"
            fi
        else
            test_fail "$svc" "container non trovato"
        fi
    done

    # Servizi opzionali
    for svc in "prometheus" "grafana" "audit-worker"; do
        if docker ps 2>/dev/null | grep -q "healthcare-$svc"; then
            test_pass "$svc: running (opzionale)"
        else
            test_skip "$svc: non avviato (opzionale)"
        fi
    done
}

# ============================================
# TEST SICUREZZA
# ============================================

test_security() {
    print_header "2. SICUREZZA - AUTENTICAZIONE"

    # Test senza autenticazione
    local code=$(http_code "$BASE_URL/api/pazienti")
    if [ "$code" == "401" ]; then
        test_pass "Richiesta senza auth → 401"
    else
        test_fail "Richiesta senza auth" "Expected 401, got $code"
    fi

    # Test bypass X-User-ID (DEVE FALLIRE)
    code=$(http_code "$BASE_URL/api/pazienti" -H "X-User-ID: admin_sistema")
    if [ "$code" == "401" ]; then
        test_pass "Bypass X-User-ID → 401 (bloccato)"
    else
        test_fail "Bypass X-User-ID" "VULNERABILITÀ! Expected 401, got $code"
    fi

    # Test login valido
    TOKEN=$(get_token "admin_sistema")
    if [ -n "$TOKEN" ] && [ "$TOKEN" != "null" ]; then
        test_pass "Login admin_sistema → JWT ottenuto"
    else
        test_fail "Login admin_sistema" "Token non ottenuto"
        return 1
    fi

    # Test login errato
    code=$(http_code -X POST "$BASE_URL/api/auth/login" \
        -H "Content-Type: application/json" \
        -d '{"user_id":"admin_sistema","password":"wrong"}')
    if [ "$code" == "401" ]; then
        test_pass "Login password errata → 401"
    else
        test_fail "Login password errata" "Expected 401, got $code"
    fi

    # Salva token per test successivi
    echo "$TOKEN" > /tmp/test_token_admin
}

# ============================================
# TEST API KEY
# ============================================

test_api_keys() {
    print_header "3. API KEY MANAGEMENT"

    local TOKEN=$(cat /tmp/test_token_admin 2>/dev/null)
    if [ -z "$TOKEN" ]; then
        test_skip "Token admin non disponibile"
        return
    fi

    # Crea API Key
    local resp=$(curl -s -X POST "$BASE_URL/api/admin/api-keys" \
        -H "Authorization: Bearer $TOKEN" \
        -H "Content-Type: application/json" \
        -d '{"name":"Test Suite Key","scopes":["read:patients","write:patients"]}')

    local api_key=$(echo "$resp" | grep -o '"api_key":"[^"]*' | cut -d'"' -f4)
    if [ -n "$api_key" ]; then
        test_pass "Creazione API Key → OK"
        echo "$api_key" > /tmp/test_api_key
    else
        test_fail "Creazione API Key" "Risposta: $resp"
        return
    fi

    # Test lettura con API Key
    local code=$(http_code "$BASE_URL/api/pazienti" -H "X-API-Key: $api_key")
    if [ "$code" == "200" ]; then
        test_pass "GET /pazienti con API Key → 200"
    else
        test_fail "GET /pazienti con API Key" "Expected 200, got $code"
    fi

    # Test scrittura con API Key
    code=$(http_code -X PUT "$BASE_URL/api/pazienti/P001" \
        -H "X-API-Key: $api_key" \
        -H "Content-Type: application/json" \
        -d '{"stato":"attivo"}')
    if [ "$code" == "200" ]; then
        test_pass "PUT /pazienti con API Key → 200"
    else
        test_fail "PUT /pazienti con API Key" "Expected 200, got $code"
    fi

    # Lista API Keys
    code=$(http_code "$BASE_URL/api/admin/api-keys" -H "Authorization: Bearer $TOKEN")
    if [ "$code" == "200" ]; then
        test_pass "Lista API Keys → 200"
    else
        test_fail "Lista API Keys" "Expected 200, got $code"
    fi
}

# ============================================
# TEST CRUD PAZIENTI
# ============================================

test_crud_pazienti() {
    print_header "4. CRUD PAZIENTI"

    local TOKEN=$(cat /tmp/test_token_admin 2>/dev/null)
    if [ -z "$TOKEN" ]; then
        test_skip "Token admin non disponibile"
        return
    fi

    # Lista pazienti (admin)
    local resp=$(curl -s "$BASE_URL/api/pazienti" -H "Authorization: Bearer $TOKEN")
    local count=$(echo "$resp" | grep -o '"count":[0-9]*' | cut -d':' -f2)
    if [ "$count" -gt 0 ] 2>/dev/null; then
        test_pass "Lista pazienti (admin) → $count pazienti"
    else
        test_fail "Lista pazienti (admin)" "Count non valido"
    fi

    # GET paziente specifico
    local code=$(http_code "$BASE_URL/api/pazienti/P001" -H "Authorization: Bearer $TOKEN")
    if [ "$code" == "200" ]; then
        test_pass "GET /pazienti/P001 → 200"
    else
        test_fail "GET /pazienti/P001" "Expected 200, got $code"
    fi

    # PUT paziente
    resp=$(curl -s -X PUT "$BASE_URL/api/pazienti/P001" \
        -H "Authorization: Bearer $TOKEN" \
        -H "Content-Type: application/json" \
        -d '{"stato":"attivo"}')
    if echo "$resp" | grep -q '"stato"'; then
        test_pass "PUT /pazienti/P001 → OK"
    else
        test_fail "PUT /pazienti/P001" "$resp"
    fi

    # Test con ruolo medico
    local TOKEN_MEDICO=$(get_token "dr_rossi")
    if [ -n "$TOKEN_MEDICO" ]; then
        resp=$(curl -s "$BASE_URL/api/pazienti" -H "Authorization: Bearer $TOKEN_MEDICO")
        count=$(echo "$resp" | grep -o '"count":[0-9]*' | cut -d':' -f2)
        if [ "$count" -ge 0 ] 2>/dev/null; then
            test_pass "Lista pazienti (dr_rossi) → $count assegnati"
        else
            test_fail "Lista pazienti (dr_rossi)" "Errore"
        fi
    fi
}

# ============================================
# TEST AUTORIZZAZIONE OPA
# ============================================

test_opa_authorization() {
    print_header "5. AUTORIZZAZIONE OPA"

    # Infermiere non può creare cartelle
    local TOKEN_INF=$(get_token "inf_verdi")
    if [ -n "$TOKEN_INF" ]; then
        local code=$(http_code -X POST "$BASE_URL/api/cartelle" \
            -H "Authorization: Bearer $TOKEN_INF" \
            -H "Content-Type: application/json" \
            -d '{"patient_id":"P001","diagnosi":"Test"}')
        if [ "$code" == "403" ]; then
            test_pass "Infermiere crea cartella → 403 (negato)"
        else
            test_fail "Infermiere crea cartella" "Expected 403, got $code"
        fi
    fi

    # Medico non può accedere a paziente non assegnato
    local TOKEN_MEDICO=$(get_token "dr_rossi")
    if [ -n "$TOKEN_MEDICO" ]; then
        code=$(http_code "$BASE_URL/api/pazienti/P004/cartella" \
            -H "Authorization: Bearer $TOKEN_MEDICO")
        if [ "$code" == "403" ] || [ "$code" == "404" ]; then
            test_pass "Medico accede paziente non suo → $code (negato)"
        else
            test_fail "Medico accede paziente non suo" "Expected 403/404, got $code"
        fi
    fi

    # Admin può tutto
    local TOKEN=$(cat /tmp/test_token_admin 2>/dev/null)
    if [ -n "$TOKEN" ]; then
        code=$(http_code "$BASE_URL/api/pazienti" -H "Authorization: Bearer $TOKEN")
        if [ "$code" == "200" ]; then
            test_pass "Admin lista pazienti → 200"
        else
            test_fail "Admin lista pazienti" "Expected 200, got $code"
        fi
    fi
}

# ============================================
# TEST DATI SENSIBILI
# ============================================

test_sensitive_data() {
    print_header "6. DATI SENSIBILI"

    # dr_bianchi (psichiatra) accede a dati psichiatria
    local TOKEN=$(get_token "dr_bianchi")
    if [ -n "$TOKEN" ]; then
        local code=$(http_code "$BASE_URL/api/pazienti/P004/dati-sensibili/psichiatria" \
            -H "Authorization: Bearer $TOKEN")
        if [ "$code" == "200" ]; then
            test_pass "Psichiatra → dati psichiatria → 200"
        else
            test_fail "Psichiatra dati psichiatria" "Expected 200, got $code"
        fi
    fi

    # dr_rossi (cardiologo) NON può accedere a dati psichiatria
    TOKEN=$(get_token "dr_rossi")
    if [ -n "$TOKEN" ]; then
        local code=$(http_code "$BASE_URL/api/pazienti/P001/dati-sensibili/psichiatria" \
            -H "Authorization: Bearer $TOKEN")
        if [ "$code" == "403" ]; then
            test_pass "Cardiologo → dati psichiatria → 403 (negato)"
        else
            test_fail "Cardiologo dati psichiatria" "Expected 403, got $code"
        fi
    fi
}

# ============================================
# TEST MONITORAGGIO
# ============================================

test_monitoring() {
    print_header "7. MONITORAGGIO"

    # Prometheus
    local code=$(http_code "$PROMETHEUS_URL/-/healthy")
    if [ "$code" == "200" ]; then
        test_pass "Prometheus → healthy"
    else
        test_skip "Prometheus non disponibile ($code)"
    fi

    # Grafana
    code=$(http_code "$GRAFANA_URL/api/health")
    if [ "$code" == "200" ]; then
        test_pass "Grafana → healthy"
    else
        test_skip "Grafana non disponibile ($code)"
    fi

    # Metriche backend
    local resp=$(curl -s "$BASE_URL/metrics" 2>/dev/null | head -20)
    if echo "$resp" | grep -q "python_gc\|healthcare"; then
        test_pass "Backend /metrics → OK"
    else
        test_fail "Backend /metrics" "Metriche non trovate"
    fi
}

# ============================================
# TEST GUI WEB
# ============================================

test_web_gui() {
    print_header "8. GUI WEB"

    # Pagina login
    local code=$(http_code "$BASE_URL/login")
    if [ "$code" == "200" ]; then
        test_pass "Pagina login → 200"
    else
        test_fail "Pagina login" "Expected 200, got $code"
    fi

    # Login POST (deve fare redirect 302)
    code=$(http_code -X POST "$BASE_URL/login" \
        -H "Content-Type: application/x-www-form-urlencoded" \
        -d "user_id=admin_sistema&password=password123")
    if [ "$code" == "302" ] || [ "$code" == "200" ]; then
        test_pass "Login POST → $code (redirect/ok)"
    else
        test_fail "Login POST" "Expected 302/200, got $code"
    fi

    # Pagina API Keys (richiede sessione)
    code=$(http_code -c /tmp/cookies.txt -b /tmp/cookies.txt \
        -X POST "$BASE_URL/login" \
        -H "Content-Type: application/x-www-form-urlencoded" \
        -d "user_id=admin_sistema&password=password123" -L)

    code=$(http_code -b /tmp/cookies.txt "$BASE_URL/admin/api-keys")
    if [ "$code" == "200" ]; then
        test_pass "Pagina API Keys → 200"
    else
        test_fail "Pagina API Keys" "Expected 200, got $code"
    fi
}

# ============================================
# CLEANUP
# ============================================

cleanup() {
    rm -f /tmp/test_token_admin /tmp/test_api_key /tmp/cookies.txt 2>/dev/null
}

# ============================================
# MAIN
# ============================================

main() {
    echo -e "${BLUE}╔══════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║       TEST SUITE - OPA Healthcare Authorization              ║${NC}"
    echo -e "${BLUE}╚══════════════════════════════════════════════════════════════╝${NC}"

    # Verifica che i servizi siano attivi
    if ! docker ps 2>/dev/null | grep -q "healthcare-backend"; then
        echo -e "\n${RED}ERRORE: I servizi non sono attivi.${NC}"
        echo -e "Esegui: ${YELLOW}docker compose up -d${NC}"
        exit 1
    fi

    # Attendi che il backend sia pronto
    echo -e "\n${YELLOW}Attendo che il backend sia pronto...${NC}"
    for i in {1..30}; do
        if curl -s "$BASE_URL/health" > /dev/null 2>&1; then
            break
        fi
        sleep 1
    done

    # Esegui test
    check_services
    test_security
    test_api_keys
    test_crud_pazienti
    test_opa_authorization
    test_sensitive_data
    test_monitoring
    test_web_gui

    # Cleanup
    cleanup

    # Riepilogo
    echo -e "\n${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${BLUE}RIEPILOGO${NC}"
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"

    local TOTAL=$((PASS + FAIL))
    local PERCENT=0
    if [ $TOTAL -gt 0 ]; then
        PERCENT=$((PASS * 100 / TOTAL))
    fi

    echo -e "  ${GREEN}Passati: $PASS${NC}"
    echo -e "  ${RED}Falliti: $FAIL${NC}"
    echo -e "  ${YELLOW}Saltati: $SKIP${NC}"
    echo -e "  ${BLUE}Totale:  $TOTAL ($PERCENT%)${NC}"

    if [ $FAIL -eq 0 ]; then
        echo -e "\n${GREEN}╔══════════════════════════════════════════════════════════════╗${NC}"
        echo -e "${GREEN}║  ✅ TUTTI I TEST PASSATI - PRONTO PER IL PUSH               ║${NC}"
        echo -e "${GREEN}╚══════════════════════════════════════════════════════════════╝${NC}"
        exit 0
    else
        echo -e "\n${RED}╔══════════════════════════════════════════════════════════════╗${NC}"
        echo -e "${RED}║  ❌ ALCUNI TEST FALLITI - NON FARE PUSH                      ║${NC}"
        echo -e "${RED}╚══════════════════════════════════════════════════════════════╝${NC}"
        exit 1
    fi
}

# Esegui
main "$@"
