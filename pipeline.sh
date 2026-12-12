#!/usr/bin/env bash
# Local pipeline with the same stages as CI (Week 8). Every stage runs; the quality gate
# fails at the end if any stage failed.
# Usage: ./pipeline.sh            (all stages)
#        ./pipeline.sh lint test  (only some stages)
set -u
cd "$(dirname "$0")" || exit 1
FAILED=()
RESULTS=()
REPORT="$(mktemp)"
trap 'rm -f "$REPORT"' EXIT

stage() {  # stage NAME COMMAND...
  local name="$1"; shift
  echo
  echo "=== STAGE: $name ==="
  if "$@"; then RESULTS+=("PASS  $name"); else RESULTS+=("FAIL  $name"); FAILED+=("$name"); fi
}
want() {  # true if no stage list was given, or NAME is in it
  [ "$#" -eq 1 ] && return 0
  local n="$1"; shift
  for s in "$@"; do [ "$s" = "$n" ] && return 0; done
  return 1
}

stage_lint()    { ruff check . ; }
stage_test()    { python -m pytest -q -p no:cacheprovider --cov=tracker --cov-report=term-missing --cov-fail-under=80 ; }
stage_sast()    { bandit -q -r tracker wsgi.py gunicorn.conf.py -ll -f custom --msg-template "{relpath}:{line}  {test_id} {severity}: {msg}" ; }
stage_secrets() {
  # Scan every file that could be committed (tracked or new, not git-ignored). The real .env is
  # ignored on purpose: it is where the secrets belong. detect-secrets always exits 0, so read its
  # report and fail if anything was found. Only file, line and type are printed, never the value.
  local files
  files=$(git ls-files --cached --others --exclude-standard) || return 1
  # shellcheck disable=SC2086
  detect-secrets scan $files > "$REPORT" || return 1
  python - "$REPORT" <<'PY'
import json, sys
found = json.load(open(sys.argv[1]))["results"]
for path, items in found.items():
    for item in items:
        print(f"{path}:{item['line_number']}  {item['type']}")
sys.exit(1 if found else 0)
PY
}
stage_deps()    { pip-audit -r requirements.txt ; }
unpinned_images() {  # print external base images without a version tag, or tagged latest
  local stages image
  stages=$(awk 'toupper($1)=="FROM" && toupper($3)=="AS" {print $4}' Dockerfile)
  for image in $(awk 'toupper($1)=="FROM" {print $2}' Dockerfile); do
    if grep -qxF "$image" <<<"$stages"; then continue; fi   # "FROM deps" = an earlier stage
    case "$image" in
      (*:latest|*:latest@*) echo "$image" ;;
      (*:*) ;;
      (*) echo "$image" ;;
    esac
  done
}
stage_docker()  {
  local ok=0 bad
  bad=$(unpinned_images)
  if [ -n "$bad" ]; then
    echo "Dockerfile: base image not pinned to a version: $bad"; ok=1
  fi
  if ! grep -Eq '^USER +[^ ]+' Dockerfile || grep -Eq '^USER +(root|0)\b' Dockerfile; then
    echo "Dockerfile: the container must run as a non-root USER"; ok=1
  fi
  if ! grep -Eq '^HEALTHCHECK ' Dockerfile; then
    echo "Dockerfile: no HEALTHCHECK"; ok=1
  fi
  if grep -Eiq '^(ENV|ARG) +[A-Z_]*(PASSWORD|SECRET|TOKEN|KEY)[A-Z_]*=' Dockerfile; then
    echo "Dockerfile: a secret is set in the image"; ok=1
  fi
  return $ok
}

ALL=(lint test sast secrets deps docker)
for s in "${ALL[@]}"; do
  if want "$s" "$@"; then stage "$s" "stage_$s"; fi
done
echo
echo "=== SUMMARY ==="
printf '%s\n' "${RESULTS[@]}"
if [ "${#FAILED[@]}" -gt 0 ]; then
  echo
  echo "QUALITY GATE: FAILED (${#FAILED[@]} stage(s): ${FAILED[*]})"
  exit 1
fi
echo
echo "QUALITY GATE: PASSED"
