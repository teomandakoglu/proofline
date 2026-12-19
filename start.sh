#!/usr/bin/env bash
# Start Proofline on any computer with Docker Desktop: macOS, Linux, or Windows (Git Bash / WSL).
# First run: creates .env with new random secrets, builds the image (tests run inside the build),
# starts the app and PostgreSQL, and loads the demo data. Later runs just start it again.
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null || { echo "Docker is not installed: https://www.docker.com/products/docker-desktop/"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is installed but not running. Open Docker Desktop, wait until it is ready, run again."; exit 1; }

random() { head -c 48 /dev/urandom | od -An -tx1 | tr -d ' \n' | cut -c1-"$1"; }
if [ ! -f .env ]; then
  {
    echo "POSTGRES_PASSWORD=$(random 32)"
    echo "SECRET_KEY=$(random 64)"
    echo "DEMO_PASSWORD=$(random 16)"
  } > .env
  echo "Created .env with new random secrets (it is git-ignored; keep it private)."
fi

docker compose up -d --build --wait
if out=$(docker compose exec -T app flask --app wsgi seed-demo 2>&1); then
  echo "$out"
elif echo "$out" | grep -q "already exist"; then
  echo "Demo data is already there."
else
  echo "$out"; exit 1
fi

port="${HOST_PORT:-$(grep -E "^HOST_PORT=" .env | cut -d= -f2 || true)}"
echo
echo "Ready: http://localhost:${port:-8080}"
echo "Users: deniz (PM), elif (analyst), mert (QA). Password: the DEMO_PASSWORD line in .env"
echo "Stop:  docker compose down      (add -v to delete the data)"
