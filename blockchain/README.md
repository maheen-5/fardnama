# FardNama blockchain anchoring (Section 3)

`EvidenceRegistry` stores, for each case, the history of its Merkle roots on a local Ethereum chain.
Only a **case commitment** (`H(case_id || salt)`) and a **root** go on the chain. No case id, file,
name, CID or text. Rules are the same as `backend/app/services/root_history.py`: append-only, no
repeated root, the event count must strictly increase.

## Run the contract tests (no node needed)

```powershell
cd blockchain
npm install
npm test
```
Expect `20 passing`. You need Node.js 22 LTS (`node --version`). The first run downloads the Solidity compiler.

## Run a local chain and deploy

```powershell
npm run node                 # terminal 1: chain on http://127.0.0.1:8545
npm run deploy:local         # terminal 2: prints REGISTRY_ADDRESS=0x...
npm run export-artifact      # only after you change the contract: refreshes the ABI the backend loads
```
Or start the node with Docker: see `docker-compose.ethereum.yml`.

## Backend settings (environment variables)

| Name | Meaning |
|---|---|
| `ETH_RPC_URL` | `http://127.0.0.1:8545` (or `http://ethereum:8545` inside Docker Compose) |
| `REGISTRY_ADDRESS` | the address printed by `deploy:local` |
| `ANCHOR_PRIVATE_KEY` | optional on a local node (its first unlocked account is used); required anywhere else. Never commit it. |

## Use it from the backend

```python
from app.services.blockchain_gateway import BlockchainGateway, anchor_case, check_case_anchors

gateway = BlockchainGateway.from_env()
outcomes = anchor_case(pipeline.ledger, gateway, case_id)   # records the root, anchors what is pending
session.commit()                                            # the caller owns the transaction
report = check_case_anchors(pipeline.ledger, gateway, case_id)   # recomputed roots vs the chain
```
`gateway.verify` can be passed to `verify_disclosure(package, anchor_check=gateway.verify)`.
