#!/usr/bin/env bash
# Docker Compose with the one env file (../.env).
#
#   ./up.sh                       start or update the stack (up -d)
#   ./up.sh ps | logs backend     any other compose command
#   FARDNAMA_DEMO=1 ./up.sh       also apply docker-compose.demo.yml (inspector live tests)
set -euo pipefail

dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
env_file="${dir}/../.env"

if [ ! -f "${env_file}" ]; then
  printf 'Missing %s. Create it first:  cp .env.example .env\n' "${env_file}" >&2
  exit 1
fi

files=(-f "${dir}/docker-compose.yml")
if [ "${FARDNAMA_DEMO:-0}" = "1" ]; then
  files+=(-f "${dir}/docker-compose.demo.yml")
fi

if [ "$#" -eq 0 ]; then
  set -- up -d
fi

exec docker compose --env-file "${env_file}" "${files[@]}" "$@"
