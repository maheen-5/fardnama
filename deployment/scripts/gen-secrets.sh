#!/usr/bin/env bash
# Creates the private IPFS swarm key and the backend secrets (KEK, JWT secret) once.
# Existing files are never overwritten: replacing fardnama_kek makes stored evidence unreadable.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"
ipfs_dir="${repo_root}/ipfs"
secrets_dir="${repo_root}/secrets"

mkdir -p "${ipfs_dir}" "${secrets_dir}"
chmod 700 "${ipfs_dir}" "${secrets_dir}"

if [ ! -f "${ipfs_dir}/swarm.key" ]; then
  {
    printf '/key/swarm/psk/1.0.0/\n'
    printf '/base16/\n'
    openssl rand -hex 32
  } > "${ipfs_dir}/swarm.key"
  # 644 so the non-root users inside the containers (ipfs, app) can read the bind-mounted file; the parent directory is 700, so other users on the host still cannot reach it.
  chmod 644 "${ipfs_dir}/swarm.key"
  printf 'Created %s\n' "${ipfs_dir}/swarm.key"
else
  printf 'Already exists: %s\n' "${ipfs_dir}/swarm.key"
fi

if [ ! -f "${secrets_dir}/fardnama_kek" ]; then
  openssl rand -hex 32 > "${secrets_dir}/fardnama_kek"
  # 644 so the non-root users inside the containers (ipfs, app) can read the bind-mounted file; the parent directory is 700, so other users on the host still cannot reach it.
  chmod 644 "${secrets_dir}/fardnama_kek"
  printf 'Created %s\n' "${secrets_dir}/fardnama_kek"
else
  printf 'Already exists: %s\n' "${secrets_dir}/fardnama_kek"
fi

if [ ! -f "${secrets_dir}/jwt_secret" ]; then
  # signs the 15-minute access tokens; rotating it signs everyone out
  openssl rand -hex 32 > "${secrets_dir}/jwt_secret"
  # 644 for the non-root app user in the container; the 700 parent keeps other host users out.
  chmod 644 "${secrets_dir}/jwt_secret"
  printf 'Created %s\n' "${secrets_dir}/jwt_secret"
else
  printf 'Already exists: %s\n' "${secrets_dir}/jwt_secret"
fi
