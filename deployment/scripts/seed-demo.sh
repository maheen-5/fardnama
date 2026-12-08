#!/usr/bin/env bash
# Creates a demo VICTIM account (asks for its password) with one case built from
# backend/forensics_samples: an original screenshot, an edited JPEG and a short
# Roman-Urdu threat message. Synthetic data only.
#
#   deployment/scripts/seed-demo.sh demo.victim@example.org
set -euo pipefail

if [ "$#" -ne 1 ]; then
  printf 'Usage: %s EMAIL\n' "$0" >&2
  exit 2
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
deploy_dir="$(cd "${script_dir}/.." && pwd)"
repo_root="$(cd "${deploy_dir}/.." && pwd)"
compose="${deploy_dir}/up.sh"
samples="/tmp/fardnama-samples"

# The image holds only app/, so copy the sample files into the running container.
"${compose}" exec -T backend rm -rf "${samples}"
"${compose}" cp "${repo_root}/backend/forensics_samples" "backend:${samples}"
"${compose}" exec backend python -m app.cli seed-demo --email "$1" --samples-dir "${samples}"
