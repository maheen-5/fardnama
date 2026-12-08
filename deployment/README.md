# Deployment guide (AWS EC2)

FardNama runs as one Docker Compose stack on a single Linux VM. This guide uses
an AWS EC2 instance; any Ubuntu VM with Docker works the same way.

| Service | What it does | Reachable from |
|---|---|---|
| `backend` | FastAPI API, auth, pipeline | the VM only (`127.0.0.1:8000`) |
| `postgres` | metadata (PostgreSQL 16 + pgvector) | Compose network |
| `redis` | shared login/sign-up rate limits | Compose network |
| `ipfs` | private Kubo node, ciphertext only | Compose network |
| `ethereum` | local Anvil chain for EvidenceRegistry | the VM only (`127.0.0.1:8545`) |
| `ollama` | Phi-4-mini summary model (profile `slm`) | Compose network |
| `registry-deploy` | one-shot contract deployment (profile `setup`) | runs and exits |

No port is public except SSH. You reach the API through an SSH tunnel, and the
Flutter web app runs on your laptop (`http://localhost:5000`), an origin the
backend allows by default.

## One env file

All settings live in **`.env` at the repository root** (copy `.env.example`).
`deployment/up.sh` passes it to Compose for variable substitution
(`COMPOSE_PROFILES`, `BACKEND_TAG`, `FARDNAMA_SLM_URL`, ...), and the backend
reads it as its environment. Use `deployment/up.sh` instead of `docker compose`:

```bash
deployment/up.sh                 # up -d
deployment/up.sh ps
deployment/up.sh logs -f backend
deployment/up.sh exec backend python -m app.cli has-admin
```

Secrets are files, not variables, created once by
`deployment/scripts/gen-secrets.sh` under `deployment/secrets/` (Git-ignored):

- `fardnama_kek`: the master key-encryption key. **Back it up. Losing or
  replacing it makes every stored item unreadable.**
- `jwt_secret`: signs the 15-minute access tokens. Replacing it signs everyone out.
- `deployment/ipfs/swarm.key`: makes the IPFS network private.

`registrar_key` is no longer used: on the local Anvil chain the unlocked
development account signs anchors (`ANCHOR_PRIVATE_KEY` stays empty).

## Local quick start (laptop with Docker)

```bash
cp .env.example .env
ADMIN_EMAIL=ops@example.org DEMO_EMAIL=demo.victim@example.org \
  bash deployment/scripts/bootstrap-demo.sh
```

`bootstrap-demo.sh` creates the secrets, starts the stack, waits for `/health`,
deploys the contract (anchoring on), creates the operator account and seeds a
demo victim case. It asks for the two passwords. Running it again skips
whatever already exists. Then start the web app: `cd frontend; .\run.ps1`.

Without Docker, `scripts/run-backend-local.ps1` runs the backend alone in
development mode (SQLite, local storage, no anchoring).

## AWS EC2 setup

1. **Launch an instance.** Ubuntu Server 24.04 LTS, **x86_64** (the image is
   built for `linux/amd64` only). Size: `t3.large` (8 GB) without the summary
   model, `t3.xlarge` (16 GB) with `COMPOSE_PROFILES=slm`. Storage: 40 GB gp3.
   Use an SSH key pair.
2. **Security group:** inbound **TCP 22 from your own IP only**. Nothing else:
   ports 8000, 8545, 5001, 5432 and 6379 must never be public.
3. **Install Docker** (Engine + Compose plugin) and let `ubuntu` use it:

   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker ubuntu   # log out and back in
   ```

4. **Clone the repository** into `~/fardnama` (deploy key or HTTPS token for a
   private repo), then `cp .env.example .env` and edit it:
   - `APP_ENV=production` (missing secrets then fail loudly instead of being generated)
   - a strong `POSTGRES_PASSWORD`, and the same password inside `DATABASE_URL`
   - `COMPOSE_PROFILES=slm` if the instance is large enough for the summary model
5. **Copy the classifier** (not in Git, about 34 MB) from your laptop:

   ```bash
   ssh ubuntu@VM_HOST 'mkdir -p ~/fardnama/fardnama-data/models'
   scp fardnama-data/models/svm_v6_no_s1.joblib ubuntu@VM_HOST:~/fardnama/fardnama-data/models/
   ```

   The backend checks its SHA-256 before loading it
   (`FARDNAMA_CLASSIFIER_SHA256`, pinned in Compose).
6. **Log in to GHCR once** so the VM can pull the backend image (a token with
   `read:packages`), or skip this if the package is public:
   `echo TOKEN | docker login ghcr.io -u GITHUB_USER --password-stdin`.
7. **Bootstrap:**

   ```bash
   cd ~/fardnama
   ADMIN_EMAIL=ops@example.org DEMO_EMAIL=demo.victim@example.org \
     bash deployment/scripts/bootstrap-demo.sh
   ```

8. **Summary model** (only with `COMPOSE_PROFILES=slm`), once:
   `deployment/up.sh exec ollama ollama pull phi4-mini:3.8b-q4_K_M`.

### Using the demo from a laptop

```bash
ssh -N -L 8000:127.0.0.1:8000 ubuntu@VM_HOST
```

Keep that running, then start the web app on the laptop
(`cd frontend; .\run.ps1`). It calls `http://localhost:8000`, which the tunnel
forwards to the VM.

### Accounts

- Operator: `deployment/up.sh exec backend python -m app.cli create-admin --email you@example.org`
- Forgotten password: `... python -m app.cli reset-password --email you@example.org`
  (also signs that account out everywhere)
- Demo victim case: `bash deployment/scripts/seed-demo.sh demo.victim@example.org`

### Contract

`bash deployment/scripts/deploy-registry.sh` runs the one-shot
`registry-deploy` service (Node 22 + Hardhat against the `ethereum` service),
writes `REGISTRY_ADDRESS` into `.env` and restarts the backend. It does nothing
if the address in `.env` still has a contract; `--force` deploys a new one.
The chain state persists in the `anvildata` volume.

## GitHub secrets for CD

Settings → Secrets and variables → Actions → New repository secret:

| Secret | Value |
|---|---|
| `VM_HOST` | the instance's public DNS name or Elastic IP |
| `VM_USER` | `ubuntu` |
| `VM_SSH_KEY` | a private key whose public half is in `~ubuntu/.ssh/authorized_keys` |

Use a dedicated deploy key, not your personal one. GitHub's runners connect
from changing addresses, so port 22 must accept them while CD runs; if your
security group only allows your IP, run the deployment by hand instead
(`git pull && deployment/up.sh pull backend && deployment/up.sh`).

## How CI and CD work

- **CI** (`.github/workflows/ci.yml`) on pushes to `develop`, `main` and
  `feature/**`, and on pull requests into `develop` or `main`: flake8 and
  pytest, `flutter analyze` and the widget tests, the Hardhat tests,
  `docker compose config` for every profile plus shellcheck on all scripts, and
  a smoke test that starts the stack, signs up a user, uploads evidence, deploys
  the contract with `deploy-registry.sh` and checks that the next upload is
  anchored.
- **CD** (`.github/workflows/deploy.yml`) on pushes to `main`: builds the backend
  image for `linux/amd64`, pushes it to GHCR tagged with the commit SHA, then over
  SSH pulls the code and that image, restarts the stack and checks `/health` on
  the VM itself. The job skips itself while `VM_HOST` is not set.

## Backups

- `fardnama_kek` and `jwt_secret`: copy them off the VM once, encrypted.
- Database: `deployment/up.sh exec -T postgres pg_dump -U fardnama fardnama | gzip > backup.sql.gz`,
  stored off-host and encrypted.
- IPFS: snapshot the `ipfsdata` volume (EBS snapshots of the instance cover all
  volumes). It holds ciphertext only.
- Test a restore before relying on it.

## Host hardening

- SSH keys only; password login disabled (the Ubuntu AMI default).
- Security group: port 22 only, from known addresses.
- Keep unattended security upgrades on (`unattended-upgrades`, on by default).
- Containers run as non-root where the images allow it (the backend does).
- The Pipeline Inspector stays off unless `INSPECTOR_TOKEN` is set; it shows
  evidence text, so use it only with synthetic data.

## Known limitations

- No HTTPS reverse proxy: access is through the SSH tunnel only.
- The chain is a local Anvil chain controlled by the operator; it shows
  tamper-evidence within this deployment, not public timestamping.
- One IPFS node and one database: no replication.
