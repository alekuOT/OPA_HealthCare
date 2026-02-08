#!/bin/bash

# ============================================
# Regressione sicurezza GUI (IDOR/BOLA)
# ============================================

set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:5002}"
COOKIE_FILE="/tmp/hc_web_auth_cookies.txt"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

PASSED=0
FAILED=0

assert_status() {
    local description="$1"
    local method="$2"
    local path="$3"
    local expected="$4"
    local body="${5:-}"

    local status
    if [ "$method" = "GET" ]; then
        status=$(curl -s -o /tmp/hc_web_auth_last_body.txt -w "%{http_code}" \
            -b "$COOKIE_FILE" "$BASE_URL$path")
    else
        status=$(curl -s -o /tmp/hc_web_auth_last_body.txt -w "%{http_code}" \
            -X "$method" -b "$COOKIE_FILE" "$BASE_URL$path" \
            -H "Content-Type: application/x-www-form-urlencoded" \
            --data "$body")
    fi

    if [ "$status" = "$expected" ]; then
        echo -e "${GREEN}✓${NC} $description ($status)"
        PASSED=$((PASSED + 1))
    else
        echo -e "${RED}✗${NC} $description (expected $expected, got $status)"
        echo "---- Response body ----"
        cat /tmp/hc_web_auth_last_body.txt
        echo
        FAILED=$((FAILED + 1))
    fi
}

login_as() {
    local user_id="$1"
    local password="$2"
    local login_status

    rm -f "$COOKIE_FILE"
    login_status=$(curl -s -o /tmp/hc_web_login_body.txt -w "%{http_code}" \
        -c "$COOKIE_FILE" -X POST "$BASE_URL/login" \
        -H "Content-Type: application/x-www-form-urlencoded" \
        --data "user_id=$user_id&password=$password")

    if [ "$login_status" != "302" ]; then
        echo -e "${RED}Login fallito per $user_id (status $login_status)${NC}"
        cat /tmp/hc_web_login_body.txt
        exit 1
    fi
}

echo -e "${YELLOW}Verifica disponibilita servizio...${NC}"
curl -s "$BASE_URL/health" > /dev/null

echo -e "${YELLOW}Login come admin_sistema (test consentiti)...${NC}"
login_as "admin_sistema" "password123"
echo -e "${YELLOW}Test accessi consentiti${NC}"
assert_status "admin puo vedere paziente P001" "GET" "/pazienti/P001" "200"
assert_status "admin puo vedere cartella #1" "GET" "/cartelle/1" "200"
assert_status "admin puo aprire modifica paziente P001" "GET" "/pazienti/P001/modifica" "200"
assert_status "admin puo aprire creazione nuovo paziente" "GET" "/pazienti/nuovo" "200"

echo -e "${YELLOW}Login come dr_rossi (test IDOR negati)...${NC}"
login_as "dr_rossi" "password123"
echo -e "${YELLOW}Test accessi negati (regressione IDOR)${NC}"
assert_status "dr_rossi NON puo vedere paziente non assegnato P004" "GET" "/pazienti/P004" "403"
assert_status "dr_rossi NON puo vedere cartella non assegnata #4" "GET" "/cartelle/4" "403"
assert_status "dr_rossi NON puo aprire modifica cartella non assegnata #4" "GET" "/cartelle/4/modifica" "403"
assert_status "dr_rossi NON puo filtrare cartelle con patient_id non assegnato" "GET" "/cartelle?patient_id=P004" "403"
assert_status "dr_rossi NON puo creare cartella per paziente non assegnato P004" "POST" "/cartelle/nuova" "403" "patient_id=P004&diagnosi=Test+non+autorizzato&record_type=visita"
assert_status "dr_rossi NON puo aprire modifica paziente" "GET" "/pazienti/P001/modifica" "403"
assert_status "dr_rossi NON puo creare nuovo paziente da GUI" "GET" "/pazienti/nuovo" "403"
assert_status "dr_rossi NON puo eliminare paziente via URL" "POST" "/pazienti/P001/elimina" "403"
assert_status "dr_rossi NON puo assegnare paziente via URL" "POST" "/pazienti/P001/assegna" "403" "user_id=dr_bianchi"
assert_status "dr_rossi NON puo rimuovere assegnazione via URL" "POST" "/pazienti/P001/rimuovi-assegnazione/dr_bianchi" "403"

echo -e "\n${YELLOW}Riepilogo${NC}"
echo -e "${GREEN}Passati: $PASSED${NC}"
echo -e "${RED}Falliti: $FAILED${NC}"

if [ "$FAILED" -gt 0 ]; then
    exit 1
fi
