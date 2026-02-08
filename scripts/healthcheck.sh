#!/bin/bash
# ============================================
# Healthcare Stack - Health Check Script
# ============================================

set -e

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "============================================"
echo "  Healthcare Stack - Health Check"
echo "============================================"
echo ""

check_service() {
    local name=$1
    local check_cmd=$2
    printf "%-20s" "$name:"

    if eval "$check_cmd" > /dev/null 2>&1; then
        echo -e "${GREEN}OK${NC}"
        return 0
    else
        echo -e "${RED}FAIL${NC}"
        return 1
    fi
}

check_http() {
    local name=$1
    local url=$2
    printf "%-20s" "$name:"

    status=$(curl -s -o /dev/null -w "%{http_code}" "$url" 2>/dev/null || echo "000")

    if [ "$status" = "200" ]; then
        echo -e "${GREEN}OK${NC} (HTTP $status)"
        return 0
    else
        echo -e "${RED}FAIL${NC} (HTTP $status)"
        return 1
    fi
}

FAILED=0

echo "--- Infrastructure Services ---"

# PostgreSQL
if ! check_service "PostgreSQL" "docker exec healthcare-postgres pg_isready -q"; then
    FAILED=$((FAILED + 1))
fi

# Redis
if ! check_service "Redis" "docker exec healthcare-redis redis-cli ping | grep -q PONG"; then
    FAILED=$((FAILED + 1))
fi

# MinIO
if ! check_http "MinIO" "http://localhost:9000/minio/health/live"; then
    FAILED=$((FAILED + 1))
fi

echo ""
echo "--- Application Services ---"

# OPA-1
if ! check_service "OPA-1" "docker exec healthcare-opa-1 /opa eval 1"; then
    FAILED=$((FAILED + 1))
fi

# OPA-2
if ! check_service "OPA-2" "docker exec healthcare-opa-2 /opa eval 1"; then
    FAILED=$((FAILED + 1))
fi

# External Data
if ! check_http "External Data" "http://localhost:5001/health"; then
    FAILED=$((FAILED + 1))
fi

# Backend
if ! check_http "Backend" "http://localhost:5000/health"; then
    FAILED=$((FAILED + 1))
fi

# Nginx
if ! check_http "Nginx (OPA LB)" "http://localhost:8181/health"; then
    FAILED=$((FAILED + 1))
fi

if ! check_http "Nginx (Backend LB)" "http://localhost:80/health"; then
    FAILED=$((FAILED + 1))
fi

echo ""
echo "--- Bundle & Policy Check ---"

# Verifica bundle caricato
printf "%-20s" "OPA Bundle:"
if curl -s http://localhost:8181/v1/data/healthcare/rbac 2>/dev/null | grep -q "allow"; then
    echo -e "${GREEN}OK${NC} (Policy loaded)"
else
    echo -e "${YELLOW}PENDING${NC} (Bundle not yet loaded)"
fi

echo ""
echo "============================================"

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}All services healthy!${NC}"
    exit 0
else
    echo -e "${RED}$FAILED service(s) failed!${NC}"
    exit 1
fi
