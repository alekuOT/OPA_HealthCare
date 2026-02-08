#!/bin/bash

# ============================================
# Script di Test End-to-End per Healthcare API
# ============================================

BASE_URL="http://localhost:5000"
OPA_URL="http://localhost:8181"

# Colori per output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Contatori
PASSED=0
FAILED=0

# Funzione per testare e mostrare risultato
test_endpoint() {
    local description=$1
    local user_id=$2
    local endpoint=$3
    local expected_status=$4

    echo -e "\n${YELLOW}Test: ${description}${NC}"
    echo "  User: $user_id"
    echo "  Endpoint: $endpoint"

    response=$(curl -s -w "\n%{http_code}" -H "X-User-ID: $user_id" "$BASE_URL$endpoint")
    status_code=$(echo "$response" | tail -n1)
    body=$(echo "$response" | sed '$d')

    if [ "$status_code" == "$expected_status" ]; then
        echo -e "  ${GREEN}✓ PASS${NC} (Status: $status_code)"
        ((PASSED++))
    else
        echo -e "  ${RED}✗ FAIL${NC} (Expected: $expected_status, Got: $status_code)"
        echo "  Response: $body"
        ((FAILED++))
    fi
}

echo "============================================"
echo "Test Healthcare API con OPA"
echo "============================================"

# Verifica che i servizi siano attivi
echo -e "\n${YELLOW}Verifica servizi...${NC}"

if curl -s "$OPA_URL/health" > /dev/null 2>&1; then
    echo -e "${GREEN}OPA: OK${NC}"
else
    echo -e "${RED}OPA: ERRORE - Assicurati che OPA sia in esecuzione${NC}"
    exit 1
fi

if curl -s "$BASE_URL/health" > /dev/null 2>&1; then
    echo -e "${GREEN}Backend: OK${NC}"
else
    echo -e "${RED}Backend: ERRORE - Assicurati che il backend sia in esecuzione${NC}"
    exit 1
fi

# ============================================
# TEST SCENARIO: MEDICO
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: MEDICO (dr_rossi) ===${NC}"

test_endpoint \
    "Medico puo' elencare i propri pazienti" \
    "dr_rossi" \
    "/api/pazienti" \
    "200"

test_endpoint \
    "Medico puo' vedere cartella paziente assegnato (P001)" \
    "dr_rossi" \
    "/api/pazienti/P001/cartella" \
    "200"

test_endpoint \
    "Medico puo' vedere anagrafica paziente assegnato" \
    "dr_rossi" \
    "/api/pazienti/P001" \
    "200"

test_endpoint \
    "Medico NON puo' vedere cartella paziente non assegnato (P004)" \
    "dr_rossi" \
    "/api/pazienti/P004/cartella" \
    "403"

# ============================================
# TEST SCENARIO: MEDICO SPECIALISTA
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: MEDICO SPECIALISTA (dr_bianchi - psichiatra) ===${NC}"

test_endpoint \
    "Psichiatra puo' accedere a dati psichiatrici del suo paziente" \
    "dr_bianchi" \
    "/api/pazienti/P004/dati-sensibili/psichiatria" \
    "200"

test_endpoint \
    "Cardiologo NON puo' accedere a dati psichiatrici" \
    "dr_rossi" \
    "/api/pazienti/P001/dati-sensibili/psichiatria" \
    "403"

# ============================================
# TEST SCENARIO: INFERMIERE
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: INFERMIERE (inf_verdi - cardiologia) ===${NC}"

test_endpoint \
    "Infermiere puo' elencare pazienti del reparto" \
    "inf_verdi" \
    "/api/pazienti" \
    "200"

test_endpoint \
    "Infermiere puo' vedere cartella paziente stesso reparto" \
    "inf_verdi" \
    "/api/pazienti/P001/cartella" \
    "200"

test_endpoint \
    "Infermiere NON puo' vedere cartella paziente altro reparto" \
    "inf_verdi" \
    "/api/pazienti/P004/cartella" \
    "403"

# ============================================
# TEST SCENARIO: AMMINISTRATIVO
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: AMMINISTRATIVO (amm_neri) ===${NC}"

test_endpoint \
    "Amministrativo puo' vedere anagrafica" \
    "amm_neri" \
    "/api/pazienti/P001" \
    "200"

test_endpoint \
    "Amministrativo puo' elencare pazienti (solo anagrafica)" \
    "amm_neri" \
    "/api/pazienti" \
    "200"

test_endpoint \
    "Amministrativo NON puo' vedere cartella clinica" \
    "amm_neri" \
    "/api/pazienti/P001/cartella" \
    "403"

# ============================================
# TEST SCENARIO: ACCESSO NON AUTORIZZATO
# ============================================

echo -e "\n${YELLOW}=== SCENARIO: ACCESSO NON AUTORIZZATO ===${NC}"

test_endpoint \
    "Richiesta senza header X-User-ID" \
    "" \
    "/api/pazienti" \
    "401"

test_endpoint \
    "Utente inesistente" \
    "utente_fake" \
    "/api/pazienti" \
    "403"

# ============================================
# RIEPILOGO
# ============================================

echo -e "\n${YELLOW}============================================${NC}"
echo "RIEPILOGO TEST"
echo "============================================"
echo -e "${GREEN}Passati: $PASSED${NC}"
echo -e "${RED}Falliti: $FAILED${NC}"
echo "============================================"

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}Tutti i test sono passati!${NC}"
    exit 0
else
    echo -e "${RED}Alcuni test sono falliti.${NC}"
    exit 1
fi
