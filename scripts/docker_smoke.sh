#!/usr/bin/env bash
# Smoke-test a built image: start it, check that it answers, stop it.
#
#   scripts/docker_smoke.sh app    fraud-review:<tag>          page and API answer
#   scripts/docker_smoke.sh bundle fraud-review-bundle:<tag>   also scores a transaction with the real model
#
# DOCKER (default "docker") and PORT (default 18080) can be overridden.
set -euo pipefail

MODE="$1"
IMAGE="$2"
DOCKER="${DOCKER:-docker}"
PORT="${PORT:-18080}"
NAME="fraud-smoke-$$"
URL="http://localhost:${PORT}"

fail() {
  echo "FAIL: $1"
  $DOCKER logs "$NAME" 2>&1 | tail -40 || true
  exit 1
}
cleanup() { $DOCKER rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

$DOCKER run -d --name "$NAME" -p "${PORT}:8080" -e STREAM_ON_START=false "$IMAGE" >/dev/null

for _ in $(seq 1 90); do
  curl -sf "$URL/" >/dev/null 2>&1 && break
  sleep 2
done

curl -sf "$URL/" | grep -q "<title>Fraud review</title>" || fail "the review page did not load"
[ "$(curl -sf "$URL/api/v1/transactions")" = "[]" ] || fail "the transaction list did not answer"
echo "ok: page and API answer"

if [ "$MODE" = "bundle" ]; then
  curl -sf "$URL/api/v1/health" | grep -q '"model_source":"dir"' || fail "health does not report the baked-in model"
  echo "ok: health reports the baked-in model"

  # One ordinary daytime purchase, scored by the real model inside the container.
  result=$(curl -sf --max-time 600 -X POST "$URL/api/v1/transactions" \
    -H "content-type: application/json" \
    -d '{"txn_id": "smoke-1", "time": "2026-12-25T14:10:00", "card_id": "card_smoke",
         "merchant": "Corner Hardware", "category": "home", "amount": 35.20,
         "age": 41, "city_pop": 25000}') || fail "scoring a transaction failed"
  echo "$result" | python3 -c '
import json, sys
record = json.load(sys.stdin)
probability = record["probability"]
status = record["status"]
assert 0.0 <= probability <= 1.0, probability
assert status in ("approved", "held"), status
print(f"ok: scored by the model: probability {probability:.4f}, status {status}")
' || fail "the scored record looks wrong"
fi

echo "PASS: $IMAGE ($MODE)"
