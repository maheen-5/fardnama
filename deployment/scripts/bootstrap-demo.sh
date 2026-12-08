#!/usr/bin/env bash
# First-time setup of a demo server (or a laptop), from the repository root:
#
#   ADMIN_EMAIL=ops@example.org DEMO_EMAIL=demo.victim@example.org \
#     deployment/scripts/bootstrap-demo.sh
#
# 1. creates .env from .env.example if it is missing
# 2. creates the secrets (never overwrites them)
# 3. starts the stack and waits for /health
# 4. deploys the EvidenceRegistry contract and turns anchoring on
# 5. creates the operator (admin) account if there is none (asks for a password)
# 6. seeds a demo victim case when DEMO_EMAIL is set (asks for a password)
#
# Safe to run again: every step skips what already exists.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
deploy_dir="$(cd "${script_dir}/.." && pwd)"
repo_root="$(cd "${deploy_dir}/.." && pwd)"
compose="${deploy_dir}/up.sh"

if [ ! -f "${repo_root}/.env" ]; then
  cp "${repo_root}/.env.example" "${repo_root}/.env"
  printf 'Created .env from .env.example. Review it (APP_ENV, POSTGRES_PASSWORD) later.\n'
fi

bash "${script_dir}/gen-secrets.sh"

model="${repo_root}/fardnama-data/models/svm_v6_no_s1.joblib"
if [ ! -f "${model}" ]; then
  printf 'WARNING: %s is missing; texts will not be classified until it is copied there.\n' \
    "${model}" >&2
fi

"${compose}" up -d

printf 'Waiting for the backend'
for _ in $(seq 1 90); do
  if curl -sf http://127.0.0.1:8000/health > /dev/null; then
    printf ' up.\n'
    break
  fi
  printf '.'
  sleep 2
done
curl -sf http://127.0.0.1:8000/health > /dev/null \
  || { printf '\nThe backend did not become healthy; see ./up.sh logs backend\n' >&2; exit 1; }

bash "${script_dir}/deploy-registry.sh"

if "${compose}" exec -T backend python -m app.cli has-admin; then
  printf 'An operator account already exists.\n'
elif [ -n "${ADMIN_EMAIL:-}" ]; then
  printf 'Creating the operator account %s\n' "${ADMIN_EMAIL}"
  "${compose}" exec backend python -m app.cli create-admin --email "${ADMIN_EMAIL}"
else
  printf 'No operator account yet. Set ADMIN_EMAIL and run this again, or:\n'
  printf '  deployment/up.sh exec backend python -m app.cli create-admin --email you@example.org\n'
fi

if [ -n "${DEMO_EMAIL:-}" ]; then
  bash "${script_dir}/seed-demo.sh" "${DEMO_EMAIL}"
fi

curl -s http://127.0.0.1:8000/health
printf '\nDone.\n'
