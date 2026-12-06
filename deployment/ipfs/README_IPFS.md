# Private IPFS node and storage switch (Section 4)

Evidence is encrypted (AES-256-GCM) before it reaches IPFS, so the node only ever holds ciphertext.
This folder makes the node itself **private** (a swarm key, no public peers, API on this machine
only), and `backend/app/services/storage_factory.py` lets the app save to it.

| File | Purpose |
|---|---|
| `docker-compose.ipfs.yml` | The Kubo node (`ipfs/kubo:v0.43.2`, container `fd-ipfs`) |
| `init.sh` | Private configuration, run by Kubo each time the container starts |
| `swarm.key` | The secret that makes the network private. **Git-ignored. Never commit or paste it.** |

## 1. Create the swarm key (once)

From the repo root:

```powershell
python -c "import secrets; open('deployment/ipfs/swarm.key','w',newline='\n').write('/key/swarm/psk/1.0.0/\n/base16/\n'+secrets.token_hex(32)+'\n')"
git check-ignore -v deployment/ipfs/swarm.key
```

The second command must print a `.gitignore` line. Keep a copy of the key somewhere safe: every node
that joins this private network needs the same key. A teammate who runs their own node makes their
own key, and the two nodes are then separate networks.

## 2. Keep `init.sh` in Linux line endings

`.gitattributes` must contain:

```
deployment/ipfs/init.sh text eol=lf
```

Windows line endings (CRLF) would break the script inside the container.

## 3. Start the node

```powershell
docker compose -f deployment/ipfs/docker-compose.ipfs.yml up -d
docker compose -f deployment/ipfs/docker-compose.ipfs.yml ps
```

After about 30 seconds the status is `Up ... (healthy)` and the port shows `127.0.0.1:5001->5001/tcp`.
After editing `init.sh`, apply it with `docker restart fd-ipfs`.

## 4. Check that it is private

```powershell
docker exec fd-ipfs ipfs swarm peers
docker exec fd-ipfs ipfs bootstrap list
docker exec fd-ipfs ipfs config Routing.Type
docker exec fd-ipfs ls /data/ipfs
```

Expected: the first two print nothing, the third prints `none`, and the list includes `swarm.key`.
The log (`docker logs fd-ipfs --tail 25`) contains `Swarm is limited to private network of peers
with the swarm key` and ends with `Daemon is ready`.

## 5. Run the real-node tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:IPFS_API_URL = "http://127.0.0.1:5001"
python -m pytest tests\test_ipfs_storage.py -q
```

Without `IPFS_API_URL` the real-node tests are skipped. With it they run (CID check, multi-chunk
round trip, pin and unpin, ciphertext only on the node).

## 6. Switch the app to IPFS

Environment variables:

```
STORAGE_BACKEND=ipfs
IPFS_API_URL=http://127.0.0.1:5001     # http://ipfs:5001 when the backend runs in Docker Compose
```

Where the pipeline is built, use the factory instead of `LocalStorage`:

```python
from app.services.storage_factory import build_storage
backend = build_storage(local_dir=UPLOAD_DIR)   # local by default, IPFS when STORAGE_BACKEND=ipfs
```

With `ipfs` selected, `build_storage` checks the node at start-up and stops with a clear error if it
cannot be reached.

**Do not switch a database that already holds evidence.** Local storage saves a file name, IPFS saves
a CID, and neither backend can read the other's references. Start with a fresh database after switching.

## Things that look like errors but are not

The log shows two `ERROR` lines at start-up (AutoTLS, and `ShareTCPListener`). Both only say that
those features are not available on a private network. The node works.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Restarting (1)` in `docker compose ps` | Read the reason: `docker logs fd-ipfs --tail 30 2>&1` |
| `AutoConf cannot use the default mainnet URL` | AutoConf must be off on a private network. `init.sh` sets `AutoConf.Enabled false`; make sure the mounted `init.sh` is current, then `docker restart fd-ipfs` |
| Container refuses to start with no `swarm.key` | Intended (`LIBP2P_FORCE_PNET=1`): the node is private or it is off |
| `swarm peers` is not empty | The node is not private. Check that `swarm.key` is mounted and `Bootstrap` is `[]` |
| Port 5001 reachable from another machine | The API has no login. The compose file must say `127.0.0.1:5001:5001`, never `5001:5001` |

## Replacing an older, non-private node

Stop and remove it (`docker stop fd-ipfs`, `docker rm -v fd-ipfs`) and run step 3. Everything stored on
the old node is deleted; fine for test data only.
