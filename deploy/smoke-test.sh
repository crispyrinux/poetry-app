#!/usr/bin/env bash
# Smoke test dasar terhadap stack yang sedang berjalan.
# Pemakaian: bash deploy/smoke-test.sh http://localhost:8080
set -euo pipefail

BASE="${1:-http://localhost:8080}"

check() {
  local path="$1"
  local expected="$2"
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' "${BASE}${path}")"
  if [ "$code" = "$expected" ]; then
    echo "OK    ${path} -> ${code}"
  else
    echo "GAGAL ${path} -> ${code} (diharapkan ${expected})"
    exit 1
  fi
}

echo "Smoke test terhadap ${BASE}"
check "/health" "200"
check "/api/feed?limit=1" "200"
check "/api/search?q=hujan&limit=1" "200"
check "/api/auth/me" "401"   # tanpa token harus ditolak

echo "Semua pemeriksaan lolos."
