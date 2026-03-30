#!/usr/bin/env bash

set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost}"
MAIN_API_URL="${MAIN_API_URL:-http://localhost:5001}"
BILLING_API_URL="${BILLING_API_URL:-http://localhost:5002}"
EMAIL="${SMOKE_EMAIL:-admin@gymia.com}"
PASSWORD="${SMOKE_PASSWORD:-admin123}"

pass() {
  printf "[PASS] %s\n" "$1"
}

fail() {
  printf "[FAIL] %s\n" "$1"
  exit 1
}

require_200() {
  local url="$1"
  local name="$2"
  local code
  code=$(curl -sS -o /tmp/gymia_smoke_body.json -w "%{http_code}" "$url") || fail "$name (network error)"
  [[ "$code" == "200" ]] || fail "$name (status $code)"
  pass "$name"
}

printf "Running Phase 0 smoke tests...\n"

require_200 "$MAIN_API_URL/api/health" "Main API health"
require_200 "$MAIN_API_URL/api/v1/health" "Main API v1 health"
require_200 "$BILLING_API_URL/api/health" "Billing API health"
require_200 "$BILLING_API_URL/api/v1/health" "Billing API v1 health"

LOGIN_CODE=$(curl -sS -o /tmp/gymia_smoke_login.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}") || fail "Login endpoint (network error)"

[[ "$LOGIN_CODE" == "200" ]] || fail "Login endpoint (status $LOGIN_CODE)"

TOKEN=$(python3 - <<'PY'
import json
from pathlib import Path

data = json.loads(Path('/tmp/gymia_smoke_login.json').read_text())
print(data.get('token', ''))
PY
)

[[ -n "$TOKEN" ]] || fail "Login token missing"
pass "Login endpoint"

SETTINGS_CODE=$(curl -sS -o /tmp/gymia_smoke_settings.json -w "%{http_code}" \
  "$BASE_URL/api/gym/settings" \
  -H "Authorization: Bearer $TOKEN") || fail "Gym settings endpoint (network error)"

[[ "$SETTINGS_CODE" == "200" ]] || fail "Gym settings endpoint (status $SETTINGS_CODE)"
pass "Gym settings endpoint"

require_200 "$BASE_URL/index.html" "Index page"
require_200 "$BASE_URL/Menu.html" "Menu page"
require_200 "$BASE_URL/reservas.html" "Reservas page"
require_200 "$BASE_URL/facturacion.html" "Facturacion page"

printf "All Phase 0 smoke tests passed.\n"
