#!/usr/bin/env bash

set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:5002}"
COOKIE_FILE="/tmp/hc_var001_cookie.txt"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

PASSED=0
FAILED=0
SKIPPED=0

cleanup() {
  rm -f "$COOKIE_FILE" \
    /tmp/hc_var001_resp.json \
    /tmp/hc_var001_body.txt \
    /tmp/hc_var001_download.bin \
    /tmp/hc_var001_upload.pdf
}
trap cleanup EXIT

pass() {
  echo -e "${GREEN}✓${NC} $1"
  PASSED=$((PASSED + 1))
}

fail() {
  echo -e "${RED}✗${NC} $1"
  FAILED=$((FAILED + 1))
}

skip() {
  echo -e "${YELLOW}-${NC} $1"
  SKIPPED=$((SKIPPED + 1))
}

assert_http() {
  local description="$1"
  local method="$2"
  local url="$3"
  local expected="$4"
  local data="${5:-}"

  local status
  if [[ "$method" == "GET" ]]; then
    status=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" "$url")
  else
    status=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" -X "$method" "$url" --data "$data")
  fi

  if [[ "$status" == "$expected" ]]; then
    pass "$description ($status)"
  else
    fail "$description (atteso $expected, ottenuto $status)"
    cat /tmp/hc_var001_body.txt
  fi
}

web_login() {
  local user_id="$1"
  local password="$2"
  local status

  rm -f "$COOKIE_FILE"
  status=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" \
    -c "$COOKIE_FILE" \
    -X POST "$BASE_URL/login" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    --data "user_id=$user_id&password=$password")

  [[ "$status" == "302" ]]
}

api_login_token() {
  local user_id="$1"
  local password="$2"

  curl -s -X POST "$BASE_URL/api/auth/login" \
    -H "Content-Type: application/json" \
    -d "{\"user_id\":\"$user_id\",\"password\":\"$password\"}" \
    > /tmp/hc_var001_resp.json

  grep -o '"access_token":"[^"]*"' /tmp/hc_var001_resp.json | head -n1 | cut -d'"' -f4
}

echo -e "${YELLOW}== VAR001 Test Suite ==${NC}"
echo "BASE_URL=$BASE_URL"

echo -e "${YELLOW}[1/5] Smoke servizi${NC}"
assert_http "health backend" "GET" "$BASE_URL/health" "200"
if curl -s --max-time 3 "http://localhost:5001/health" >/tmp/hc_var001_resp.json 2>/dev/null; then
  pass "health external-data (via host)"
else
  skip "health external-data (via host) non raggiungibile: check saltato"
fi

echo -e "${YELLOW}[2/5] Verifica turno notturno inf_verdi${NC}"
if curl -s --max-time 3 "http://localhost:5001/shifts/inf_verdi/all" > /tmp/hc_var001_resp.json 2>/dev/null; then
  if rg -q '"shift_start":"[^"]*T20:00:00"' /tmp/hc_var001_resp.json && rg -q '"shift_end":"[^"]*T08:00:00"' /tmp/hc_var001_resp.json; then
    pass "turno inf_verdi configurato 20:00 -> 08:00"
  else
    fail "turno inf_verdi NON configurato come 20:00 -> 08:00"
    cat /tmp/hc_var001_resp.json
  fi
else
  skip "endpoint turni non raggiungibile da host: verifica turno saltata"
fi

echo -e "${YELLOW}[3/5] Regressione GUI authorization${NC}"
if bash tests/test_web_authorization.sh >/tmp/hc_var001_body.txt 2>&1; then
  pass "tests/test_web_authorization.sh"
else
  fail "tests/test_web_authorization.sh"
  cat /tmp/hc_var001_body.txt
fi

echo -e "${YELLOW}[3b] Vista unica admin utente${NC}"
if web_login "admin_sistema" "password123"; then
  USER_EDIT_STATUS=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" \
    -b "$COOKIE_FILE" \
    "$BASE_URL/admin/utenti/dr_rossi/modifica")
  if [[ "$USER_EDIT_STATUS" == "200" ]] && rg -q "Pazienti Assegnati" /tmp/hc_var001_body.txt && rg -q "Inizio turno" /tmp/hc_var001_body.txt; then
    pass "sezioni Pazienti Assegnati e Turno presenti in admin/user_edit"
  else
    fail "sezioni Pazienti Assegnati/Turno non trovate in admin/user_edit (status $USER_EDIT_STATUS)"
    cat /tmp/hc_var001_body.txt
  fi
else
  fail "login web admin_sistema per test vista admin utente"
fi

echo -e "${YELLOW}[4/5] API documenti per cartella (admin)${NC}"
TOKEN="$(api_login_token "admin_sistema" "password123" || true)"
if [[ -z "${TOKEN:-}" ]]; then
  fail "login API admin_sistema"
  cat /tmp/hc_var001_resp.json
else
  pass "login API admin_sistema"
fi

if [[ -n "${TOKEN:-}" ]]; then
  printf '%s\n' "VAR001 document test $(date -u +%Y-%m-%dT%H:%M:%SZ)" > /tmp/hc_var001_upload.pdf

  UPLOAD_STATUS=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" \
    -X POST "$BASE_URL/api/cartelle/1/documenti" \
    -H "Authorization: Bearer $TOKEN" \
    -F "file=@/tmp/hc_var001_upload.pdf;type=application/pdf")
  if [[ "$UPLOAD_STATUS" == "201" ]]; then
    pass "upload documento su cartella #1"
  else
    fail "upload documento su cartella #1 (atteso 201, ottenuto $UPLOAD_STATUS)"
    cat /tmp/hc_var001_body.txt
  fi

  LIST_STATUS=$(curl -s -o /tmp/hc_var001_resp.json -w "%{http_code}" \
    -H "Authorization: Bearer $TOKEN" \
    "$BASE_URL/api/cartelle/1/documenti")
  if [[ "$LIST_STATUS" == "200" ]]; then
    pass "lista documenti cartella #1"
  else
    fail "lista documenti cartella #1 (atteso 200, ottenuto $LIST_STATUS)"
    cat /tmp/hc_var001_resp.json
  fi

  DOC_ID="$(grep -o '"id":[0-9]\+' /tmp/hc_var001_resp.json | head -n1 | cut -d: -f2 || true)"
  if [[ -n "${DOC_ID:-}" ]]; then
    pass "document_id estratto: $DOC_ID"
  else
    fail "impossibile estrarre document_id"
    cat /tmp/hc_var001_resp.json
  fi

  if [[ -n "${DOC_ID:-}" ]]; then
    DL_STATUS=$(curl -s -L -o /tmp/hc_var001_download.bin -w "%{http_code}" \
      -H "Authorization: Bearer $TOKEN" \
      "$BASE_URL/api/cartelle/1/documenti/$DOC_ID/download")
    if [[ "$DL_STATUS" == "200" ]]; then
      pass "download documento #$DOC_ID"
    else
      fail "download documento #$DOC_ID (atteso 200, ottenuto $DL_STATUS)"
    fi

    DEL_STATUS=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" \
      -X DELETE \
      -H "Authorization: Bearer $TOKEN" \
      "$BASE_URL/api/cartelle/1/documenti/$DOC_ID")
    if [[ "$DEL_STATUS" == "200" ]]; then
      pass "delete documento #$DOC_ID"
    else
      fail "delete documento #$DOC_ID (atteso 200, ottenuto $DEL_STATUS)"
      cat /tmp/hc_var001_body.txt
    fi
  fi
fi

echo -e "${YELLOW}[5/5] API auth negativa (utente non assegnato)${NC}"
TOKEN_ROSSI="$(api_login_token "dr_rossi" "password123" || true)"
if [[ -z "${TOKEN_ROSSI:-}" ]]; then
  fail "login API dr_rossi"
  cat /tmp/hc_var001_resp.json
else
  STATUS_P004=$(curl -s -o /tmp/hc_var001_body.txt -w "%{http_code}" \
    -H "Authorization: Bearer $TOKEN_ROSSI" \
    "$BASE_URL/api/pazienti/P004")
  if [[ "$STATUS_P004" == "403" ]]; then
    pass "dr_rossi non può leggere anagrafica P004"
  else
    fail "dr_rossi non bloccato su P004 (atteso 403, ottenuto $STATUS_P004)"
    cat /tmp/hc_var001_body.txt
  fi
fi

echo
echo -e "${YELLOW}== Riepilogo ==${NC}"
echo -e "${GREEN}Passati: $PASSED${NC}"
echo -e "${RED}Falliti: $FAILED${NC}"
echo -e "${YELLOW}Saltati: $SKIPPED${NC}"

if [[ "$FAILED" -gt 0 ]]; then
  exit 1
fi
