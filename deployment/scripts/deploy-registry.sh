#!/usr/bin/env bash
# Deploys EvidenceRegistry to the stack's local chain (the one-shot registry-deploy
# service), writes its address into ../.env as REGISTRY_ADDRESS and restarts the
# backend so anchoring turns on. Skips the deployment when the address already
# set in .env still has contract code (pass --force to deploy a new one).
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
deploy_dir="$(cd "${script_dir}/.." && pwd)"
repo_root="$(cd "${deploy_dir}/.." && pwd)"
env_file="${repo_root}/.env"
compose="${deploy_dir}/up.sh"

force=0
if [ "${1:-}" = "--force" ]; then
  force=1
fi

current="$(sed -n 's/^REGISTRY_ADDRESS=\(0x[0-9a-fA-F]\{40\}\).*/\1/p' "${env_file}" | tail -n 1)"

"${compose}" up -d --wait ethereum

if [ -n "${current}" ] && [ "${force}" -eq 0 ]; then
  code="$("${compose}" exec -T ethereum cast code "${current}" --rpc-url http://127.0.0.1:8545 || true)"
  if [ -n "${code}" ] && [ "${code}" != "0x" ]; then
    printf 'EvidenceRegistry is already deployed at %s (use --force for a new one).\n' "${current}"
    exit 0
  fi
  printf 'No contract at %s on this chain; deploying a new one.\n' "${current}"
fi

"${compose}" --profile setup run --rm registry-deploy

address="$(sed -n 's/.*"address": *"\(0x[0-9a-fA-F]\{40\}\)".*/\1/p' \
  "${repo_root}/blockchain/deployments/localhost.json")"
if [ -z "${address}" ]; then
  printf 'No address in blockchain/deployments/localhost.json\n' >&2
  exit 1
fi

if grep -q '^REGISTRY_ADDRESS=' "${env_file}"; then
  sed -i.bak "s/^REGISTRY_ADDRESS=.*/REGISTRY_ADDRESS=${address}/" "${env_file}"
  rm -f "${env_file}.bak"
else
  printf 'REGISTRY_ADDRESS=%s\n' "${address}" >> "${env_file}"
fi
printf 'REGISTRY_ADDRESS=%s written to %s\n' "${address}" "${env_file}"

"${compose}" up -d --force-recreate --no-deps backend
printf 'Backend restarted with anchoring on.\n'
