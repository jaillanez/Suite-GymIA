#!/usr/bin/env bash

set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost}"
ADMIN_EMAIL="${SMOKE_ADMIN_EMAIL:-admin@gymia.com}"
# El registro exige gimnasio: subdominio de un gimnasio existente en el entorno probado.
GYM_SUBDOMAIN="${SMOKE_GYM_SUBDOMAIN:-gymia}"
ADMIN_PASSWORD="${SMOKE_ADMIN_PASSWORD:-admin123}"

pass() {
  printf "[PASS] %s\n" "$1"
}

fail() {
  printf "[FAIL] %s\n" "$1"
  exit 1
}

post_json() {
  local url="$1"
  local body="$2"
  local outfile="$3"
  local code
  code=$(curl -sS -o "$outfile" -w "%{http_code}" -X POST "$url" -H "Content-Type: application/json" -d "$body") || return 1
  printf "%s" "$code"
}

admin_login_code=$(post_json "$BASE_URL/api/auth/login" "{\"email\":\"$ADMIN_EMAIL\",\"password\":\"$ADMIN_PASSWORD\"}" "/tmp/gymia_phase1_admin_login.json") || fail "Admin login network error"
[[ "$admin_login_code" == "200" ]] || fail "Admin login failed ($admin_login_code)"

ADMIN_TOKEN=$(python3 - <<'PY'
import json
from pathlib import Path
data=json.loads(Path('/tmp/gymia_phase1_admin_login.json').read_text())
print(data.get('token',''))
PY
)
[[ -n "$ADMIN_TOKEN" ]] || fail "Admin token missing"
pass "Admin login"

admin_users_code=$(curl -sS -o /tmp/gymia_phase1_admin_users.json -w "%{http_code}" "$BASE_URL/api/admin/users" -H "Authorization: Bearer $ADMIN_TOKEN") || fail "Admin users network error"
[[ "$admin_users_code" == "200" ]] || fail "Admin users failed ($admin_users_code)"
pass "Admin access control"

CLIENT_EMAIL="phase1.$(date +%s)@gymia.test"
client_register_code=$(post_json "$BASE_URL/api/auth/register" "{\"name\":\"Phase One\",\"email\":\"$CLIENT_EMAIL\",\"password\":\"123456\",\"gym_subdomain\":\"$GYM_SUBDOMAIN\"}" "/tmp/gymia_phase1_client_register.json") || fail "Client register network error"
[[ "$client_register_code" == "201" ]] || fail "Client register failed ($client_register_code)"

CLIENT_TOKEN=$(python3 - <<'PY'
import json
from pathlib import Path
data=json.loads(Path('/tmp/gymia_phase1_client_register.json').read_text())
print(data.get('token',''))
PY
)
[[ -n "$CLIENT_TOKEN" ]] || fail "Client token missing"
pass "Client register"

client_admin_code=$(curl -sS -o /tmp/gymia_phase1_client_admin.json -w "%{http_code}" "$BASE_URL/api/admin/users" -H "Authorization: Bearer $CLIENT_TOKEN") || fail "Client admin check network error"
[[ "$client_admin_code" == "403" ]] || fail "Client should not access admin users ($client_admin_code)"
pass "Client blocked from admin endpoints"

self_freeze_code=$(curl -sS -o /dev/null -w "%{http_code}" \
  -X POST "$BASE_URL/api/billing/subscription/freeze" \
  -H "Authorization: Bearer $CLIENT_TOKEN" -H "Content-Type: application/json" -d '{"days":7}') || fail "Self freeze network error"
[[ "$self_freeze_code" == "403" ]] || fail "Client should not freeze own subscription ($self_freeze_code)"
pass "Client cannot freeze own subscription"

FREEZE_MEMBER_ID=$(python3 -c "import json;print(json.load(open('/tmp/gymia_phase1_client_register.json'))['user']['id'])")
PLAN_END=$(python3 -c "from datetime import date,timedelta;print(date.today()+timedelta(days=30))")
plan_code=$(curl -sS -o /dev/null -w "%{http_code}" -X PATCH "$BASE_URL/api/v1/admin/members/$FREEZE_MEMBER_ID" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d "{\"plan_end_date\":\"$PLAN_END\"}") || fail "Set plan end network error"
[[ "$plan_code" == "200" ]] || fail "Set plan end failed ($plan_code)"

for action in freeze reactivate; do
  action_code=$(curl -sS -o /tmp/gymia_phase1_plan.json -w "%{http_code}" -X POST "$BASE_URL/api/v1/admin/members/$FREEZE_MEMBER_ID/$action" \
    -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"days":7}') || fail "Admin $action network error"
  [[ "$action_code" == "200" ]] || fail "Admin $action failed ($action_code)"
  action_status=$(python3 -c "import json;print(json.load(open('/tmp/gymia_phase1_plan.json'))['member']['plan_status'])")
  [[ "$action" == "freeze" && "$action_status" == "frozen" || "$action" == "reactivate" && "$action_status" == "active" ]] || fail "Admin $action left status $action_status"
  pass "Admin subscription $action"
done

FUTURE_DATE=$(python3 - <<'PY'
from datetime import datetime, timedelta
print((datetime.utcnow() + timedelta(days=2)).replace(microsecond=0).isoformat() + 'Z')
PY
)

SCHEDULE_PAYLOAD=$(python3 - <<PY
import json
print(json.dumps({
  'class_type':'Spinning',
  'instructor':'Carlos García',
  'date':'$FUTURE_DATE',
  'room':'spinning'
}))
PY
)

IDEMP_KEY="phase1-schedule-$(date +%s)"

first_schedule_code=$(curl -sS -o /tmp/gymia_phase1_schedule_first.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/schedules" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $CLIENT_TOKEN" \
  -H "Idempotency-Key: $IDEMP_KEY" \
  -d "$SCHEDULE_PAYLOAD") || fail "First schedule booking network error"

[[ "$first_schedule_code" == "201" ]] || fail "First schedule booking failed ($first_schedule_code)"

second_schedule_code=$(curl -sS -o /tmp/gymia_phase1_schedule_second.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/schedules" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $CLIENT_TOKEN" \
  -H "Idempotency-Key: $IDEMP_KEY" \
  -d "$SCHEDULE_PAYLOAD") || fail "Second schedule booking network error"

[[ "$second_schedule_code" == "201" ]] || fail "Second schedule booking failed ($second_schedule_code)"

IDEMP_REPLAY=$(python3 - <<'PY'
import json
from pathlib import Path
data=json.loads(Path('/tmp/gymia_phase1_schedule_second.json').read_text())
print(str(data.get('idempotent_replay', False)).lower())
PY
)

[[ "$IDEMP_REPLAY" == "true" ]] || fail "Idempotency replay not detected"
pass "Idempotent schedule booking"

SESSION_STARTS_AT=$(python3 - <<'PY'
from datetime import datetime, timedelta
print((datetime.utcnow() + timedelta(days=1)).replace(microsecond=0).isoformat() + 'Z')
PY
)

create_session_code=$(curl -sS -o /tmp/gymia_phase1_session_create.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/v1/operations/class-sessions" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"class_type\":\"Spinning\",\"instructor\":\"Carlos García\",\"starts_at\":\"$SESSION_STARTS_AT\",\"room\":\"spinning\",\"capacity\":1}") || fail "Create class session network error"
[[ "$create_session_code" == "201" ]] || fail "Create class session failed ($create_session_code)"

SESSION_ID=$(python3 - <<'PY'
import json
from pathlib import Path
data = json.loads(Path('/tmp/gymia_phase1_session_create.json').read_text())
print(data.get('session',{}).get('id',''))
PY
)
[[ -n "$SESSION_ID" ]] || fail "Session ID missing"
pass "Class session create"

CLIENT2_EMAIL="phase1b.$(date +%s)@gymia.test"
client2_register_code=$(post_json "$BASE_URL/api/auth/register" "{\"name\":\"Phase One B\",\"email\":\"$CLIENT2_EMAIL\",\"password\":\"123456\",\"gym_subdomain\":\"$GYM_SUBDOMAIN\"}" "/tmp/gymia_phase1_client2_register.json") || fail "Second client register network error"
[[ "$client2_register_code" == "201" ]] || fail "Second client register failed ($client2_register_code)"

CLIENT2_TOKEN=$(python3 - <<'PY'
import json
from pathlib import Path
print(json.loads(Path('/tmp/gymia_phase1_client2_register.json').read_text()).get('token',''))
PY
)
[[ -n "$CLIENT2_TOKEN" ]] || fail "Second client token missing"

# Reservar consume créditos de clases: el admin les carga a ambos clientes antes de reservar.
CREDITS_UNTIL=$(python3 -c "from datetime import date, timedelta; print(date.today() + timedelta(days=30))")
for register_file in /tmp/gymia_phase1_client_register.json /tmp/gymia_phase1_client2_register.json; do
  client_id=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['user']['id'])" "$register_file") \
    || fail "Client id missing in $register_file"
  credits_code=$(curl -sS -o /tmp/gymia_phase1_credits.json -w "%{http_code}" \
    -X POST "$BASE_URL/api/v1/admin/users/$client_id/class-credits/add" \
    -H "Authorization: Bearer $ADMIN_TOKEN" \
    -H "Content-Type: application/json" \
    -d "{\"quantity\":5,\"class_credits_until\":\"$CREDITS_UNTIL\"}") || fail "Add class credits network error"
  [[ "$credits_code" == "200" ]] || fail "Add class credits failed ($credits_code)"
done
pass "Admin adds class credits"

book1_code=$(curl -sS -o /tmp/gymia_phase1_session_book1.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/v1/operations/class-sessions/$SESSION_ID/book" \
  -H "Authorization: Bearer $CLIENT_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: phase1-session-book1-$SESSION_ID" \
  -d '{}') || fail "First session booking network error"
[[ "$book1_code" == "201" ]] || fail "First session booking failed ($book1_code)"

book2_code=$(curl -sS -o /tmp/gymia_phase1_session_book2.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/v1/operations/class-sessions/$SESSION_ID/book" \
  -H "Authorization: Bearer $CLIENT2_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: phase1-session-book2-$SESSION_ID" \
  -d '{}') || fail "Second session booking network error"
[[ "$book2_code" == "201" ]] || fail "Second session booking failed ($book2_code)"

book2_status=$(python3 - <<'PY'
import json
from pathlib import Path
data = json.loads(Path('/tmp/gymia_phase1_session_book2.json').read_text())
print(data.get('booking',{}).get('status',''))
PY
)
[[ "$book2_status" == "waitlist" ]] || fail "Second booking should be waitlist"
pass "Waitlist booking"

cancel1_code=$(curl -sS -o /tmp/gymia_phase1_session_cancel1.json -w "%{http_code}" \
  -X DELETE "$BASE_URL/api/v1/operations/class-sessions/$SESSION_ID/book" \
  -H "Authorization: Bearer $CLIENT_TOKEN") || fail "Cancel first booking network error"
[[ "$cancel1_code" == "200" ]] || fail "Cancel first booking failed ($cancel1_code)"

sessions_code=$(curl -sS -o /tmp/gymia_phase1_sessions_list.json -w "%{http_code}" \
  "$BASE_URL/api/v1/operations/class-sessions" \
  -H "Authorization: Bearer $CLIENT2_TOKEN") || fail "List class sessions network error"
[[ "$sessions_code" == "200" ]] || fail "List class sessions failed ($sessions_code)"
pass "Class sessions list"

book2_recheck_code=$(curl -sS -o /tmp/gymia_phase1_session_book2_recheck.json -w "%{http_code}" \
  -X POST "$BASE_URL/api/v1/operations/class-sessions/$SESSION_ID/book" \
  -H "Authorization: Bearer $CLIENT2_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: phase1-session-book2-recheck-$SESSION_ID" \
  -d '{}') || fail "Recheck promoted booking network error"
[[ "$book2_recheck_code" == "200" ]] || fail "Recheck promoted booking failed ($book2_recheck_code)"

book2_recheck_status=$(python3 - <<'PY'
import json
from pathlib import Path
data = json.loads(Path('/tmp/gymia_phase1_session_book2_recheck.json').read_text())
print(data.get('booking',{}).get('status',''))
PY
)
[[ "$book2_recheck_status" == "confirmed" ]] || fail "Waitlist promotion failed"
pass "Waitlist promotion"

printf "All Phase 1 smoke tests passed.\n"
