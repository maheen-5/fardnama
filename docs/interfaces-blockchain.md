# FardNama: Interfaces Provided by Section 3 (Blockchain Anchoring)

|                 |                                                                      |
|-----------------|----------------------------------------------------------------------|
| **Status**      | Draft v0.1, for review                                               |
| **Owner**       | Zainab Waqas (Section 3)                                             |
| **Pushed by**   | Maheen Ahmad                                                         |
| **Used by**     | Section 1 (pipeline), Section 2 (disclosure verify), Section 9 (report) |
| **Companion to**| `docs/interfaces.md` and `docs/interfaces-pipeline.md`. The rules in section 0 of `docs/interfaces.md` apply here too. |

This file records the interfaces of the Blockchain Gateway, in the same style as
`docs/interfaces-pipeline.md`. It is based only on:

- `backend/app/services/blockchain_gateway.py` (the web3 client and the case-ledger join),
- `blockchain/contracts/EvidenceRegistry.sol` (the registry contract),
- the `anchor` object returned by `POST /api/evidence/upload` (`backend/app/api/evidence.py`).

---

## 1. What goes on the chain

Each anchor stores exactly three values, keyed by the case commitment:

| Value | Type (contract) | What it is |
|-------|-----------------|------------|
| Case commitment | `bytes32` | `H(case_id_bytes \|\| case_salt)`: SHA-256 of the 16-byte case UUID and the case's 32-byte salt. The salt stays off-chain. |
| Merkle root | `bytes32` | The case's Merkle root over its custody entries, as recorded in the case's root history. |
| Event count | `uint64` | How many custody events the root covers. |

The contract adds the block `timestamp` and `blockNumber` itself.

**Never on the chain:** the case id, any file, any CID, any name or any text. Without the salt
nobody can link a commitment to a case.

---

## 2. Contract rules (`EvidenceRegistry.sol`)

These rules mirror `backend/app/services/root_history.py`.

| Rule | Enforced by | Revert |
|------|-------------|--------|
| Anchors are only ever appended; an existing anchor never changes and cannot be deleted. | No update or delete function exists. | |
| A root already anchored for a commitment cannot be anchored again. | `anchorRoot` | `RootAlreadyAnchored()` |
| The event count strictly increases for each commitment (a case's leaf list only grows). | `anchorRoot` | `EventCountMustIncrease(previous, given)` |
| The event count is at least 1. | `anchorRoot` | `EventCountMustBePositive()` |
| Neither the commitment nor the root may be all zeros. | `anchorRoot` | `ZeroCommitment()`, `ZeroRoot()` |
| Only an authorised anchorer (the backend's account) can anchor. | `onlyAnchorer` | `NotAnchorer()` |

Time never goes backwards, because the stored timestamp is the block's timestamp.

### Contract functions

| Function | Returns | Notes |
|----------|---------|-------|
| `anchorRoot(bytes32 commitment, bytes32 root, uint64 eventCount)` | `uint256 index` | Anchorer only. Emits `RootAnchored(commitment, index, root, eventCount, timestamp)`; `commitment` and `index` are indexed. |
| `anchorCount(bytes32 commitment)` | `uint256` | Number of anchors for the commitment. |
| `getAnchor(bytes32 commitment, uint256 index)` | `(root, eventCount, timestamp, blockNumber)` | Index 0 is the oldest. Reverts `NoSuchAnchor()` when out of range. |
| `latestAnchor(bytes32 commitment)` | `(index, root, eventCount, timestamp, blockNumber)` | Reverts `NoSuchAnchor()` when nothing is anchored. |
| `isAnchored(bytes32 commitment, bytes32 root)` | `bool` | |
| `indexOf(bytes32 commitment, bytes32 root)` | `(bool found, uint256 index)` | |
| `setAnchorer(address account, bool allowed)` | | Owner only. Reverts `ZeroAddress()` for address 0. Emits `AnchorerChanged`. |
| `transferOwnership(address newOwner)` | | Owner only. Reverts `ZeroAddress()` for address 0. Emits `OwnershipTransferred`. |

The deployer becomes the owner and the first authorised anchorer.

---

## 3. Environment variables

Read by `BlockchainGateway.from_env`.

| Variable | Required | Meaning |
|----------|----------|---------|
| `ETH_RPC_URL` | Yes, to anchor | JSON-RPC endpoint, e.g. `http://ethereum:8545`. HTTP requests to it time out after 15 seconds. |
| `REGISTRY_ADDRESS` | Yes, to anchor | Address printed by `npm run deploy:local` in `blockchain/`. |
| `ANCHOR_PRIVATE_KEY` | No | Private key of an authorised anchorer. Optional on a local development node whose accounts are unlocked; then the node's first account is used. **Never commit a key.** Well-known local test keys are for local nodes only. |
| `ETH_TX_TIMEOUT` | No | Seconds to wait for a transaction to be mined. Default `60`. |

Anchoring is optional: when `ETH_RPC_URL` or `REGISTRY_ADDRESS` is not set, the upload skips it
(section 6).

The compiled contract is read from `backend/app/services/abi/EvidenceRegistry.json`
(`{"abi": [...], "bytecode": "0x..."}`), produced by `npm run export-artifact` in `blockchain/`.

---

## 4. `BlockchainGateway` (`app/services/blockchain_gateway.py`)

All hashes are 32 raw `bytes`. A wrong length raises `ValueError("<name> must be 32 bytes")`.

### Construction

| Signature | Returns | Notes |
|-----------|---------|-------|
| `BlockchainGateway(w3, address: str, private_key: Optional[str] = None, tx_timeout: int = 60, artifact: Optional[dict] = None)` | | `artifact` defaults to `load_artifact()`. |
| `BlockchainGateway.from_env(env: Optional[dict] = None)` | `BlockchainGateway` | Reads section 3's variables (default `os.environ`). |
| `BlockchainGateway.deploy(w3, deployer: Optional[str] = None, **kwargs)` | `BlockchainGateway` | Deploys a fresh registry. Development and tests only. `deployer` defaults to the node's first account. |
| `load_artifact(path: Path = ARTIFACT_PATH)` | `dict` | The compiled contract. |
| `cached_gateway()` | `Optional[BlockchainGateway]` | One gateway per process, built from the environment on first use. `None` when anchoring is not configured. A build failure is raised and not cached. |
| `reset_cached_gateway()` | `None` | Forgets the cached gateway (tests, config reload). |
| `anchoring_configured(env: Optional[dict] = None)` | `bool` | True when `ETH_RPC_URL` and `REGISTRY_ADDRESS` are both set. |

### Properties

| Name | Type | Meaning |
|------|------|---------|
| `address` | `str` | Checksummed registry address. |
| `sender` | `str` | Account that signs anchoring transactions. Without a private key, the node's first unlocked account. |
| `is_connected()` | `bool` | `False` on any error. |

### Writing

| Signature | Returns |
|-----------|---------|
| `submit_root(commitment: bytes, root: bytes, event_count: int)` | `AnchorReceipt` |

`event_count` must be a positive `int`, otherwise `ValueError`. The call waits for the receipt for up
to `ETH_TX_TIMEOUT` seconds.

```python
@dataclass(frozen=True)
class AnchorReceipt:
    index: int          # position in the commitment's on-chain history
    tx_hash: str        # "0x…"
    block_number: int
    root: bytes
    event_count: int
```

### Reading

| Signature | Returns | Notes |
|-----------|---------|-------|
| `anchor_count(commitment)` | `int` | |
| `get_anchor(commitment, index)` | `OnChainAnchor` | `GatewayError` if there is none. |
| `latest_anchor(commitment)` | `Optional[OnChainAnchor]` | `None` when nothing is anchored. |
| `is_anchored(commitment, root)` | `bool` | |
| `index_of(commitment, root)` | `Optional[int]` | `None` when not anchored. |
| `verify(commitment, root)` | `bool` | Same as `is_anchored`. Matches `disclosure.AnchorCheck`: `(case_commitment, case_root) -> bool`. |
| `find_transaction(commitment, index)` | `Optional[tuple[str, int]]` | `(tx_hash, block_number)` from the `RootAnchored` event, used for crash recovery. |

```python
@dataclass(frozen=True)
class OnChainAnchor:
    index: int
    root: bytes
    event_count: int
    timestamp: int
    block_number: int
```

---

## 5. Joining the gateway to the case ledger

### `anchor_case(ledger: CaseLedger, gateway: BlockchainGateway, case_id: str) -> list[AnchorOutcome]`

1. Records the case's current root (`ledger.record_root`, idempotent). This refuses to run over a
   ledger that does not verify.
2. Goes through every recorded root, oldest first:
   - already has a `tx_hash` in the database: `already_recorded`, nothing is sent;
   - not on the chain: `submit_root`, status `anchored`;
   - on the chain but not recorded (an earlier call crashed after sending): the transaction is found
     from its event, status `recovered`, and no second transaction is sent.
3. Stores the transaction hash and block number with the root (`CaseLedger.record_anchor`).

It is safe to call again after a failure. The caller commits the database session.

```python
@dataclass
class AnchorOutcome:
    index: int
    root: bytes
    status: str                  # "anchored", "recovered" or "already_recorded"
    tx_hash: Optional[str]
    block_number: Optional[int]
```

### `check_case_anchors(ledger: CaseLedger, gateway: BlockchainGateway, case_id: str) -> AnchorReport`

Recomputes the case's roots from its custody events and compares them with the chain. This is the
tamper test: an altered file gives a root mismatch.

```python
@dataclass
class AnchorReport:
    ok: bool
    problems: list[str] = []     # empty when ok
    pending: list[int] = []      # indexes of recorded roots not anchored yet
    checked: int = 0             # anchored roots compared with the chain
```

| Field | Meaning |
|-------|---------|
| `ok` | `True` only when `problems` is empty. Roots in `pending` do not make it fail. |
| `problems` | The ledger's own verification problems, plus any of the messages below. |
| `pending` | Root indexes with no `tx_hash` yet. |
| `checked` | Number of anchored roots compared with the chain. |

Problem messages:

| Message | Cause |
|---------|-------|
| `root {i} is not on the chain` | The database says it is anchored, but the chain has no anchor at that index. |
| `root {i} differs from the anchored root` | The root does not match the chain. |
| `root {i} covers a different number of events` | The event count does not match. |
| `root {i} was anchored in a different block` | The block number does not match. |
| `the chain holds more anchored roots than the case history` | The chain has anchors the database does not remember. |

A stored root history that cannot be read (`LedgerError`) is added to `problems` as well.

---

## 6. Upload response: the `anchor` object (Section 1)

`POST /api/evidence/upload` (see `docs/interfaces-pipeline.md` section 1) now returns an `anchor`
object next to `ledger`. No existing field was renamed or removed.

Anchoring runs after the case's root is recorded (`pipeline.finish`) and before the ledger is
verified, inside a database SAVEPOINT. **A failed anchor never fails the upload:** the response is
still 201, and the evidence and custody events are still saved. Only the anchoring is rolled back.

| `status` | When | Other fields |
|----------|------|--------------|
| `disabled` | `ETH_RPC_URL` or `REGISTRY_ADDRESS` is not set. | None. |
| `pending` | The gateway could not be built, or anchoring raised any error (`GatewayError`, a web3 or connection error, or anything else). The error is logged with `logger.error`; the case id is not logged. A later `anchor_case` call anchors the root. | None. |
| `anchored` | `anchor_case` succeeded. Values come from the last `AnchorOutcome`. | `tx_hash` (`"0x…"`), `block_number` (int). |

```json
"anchor": {"status": "anchored", "tx_hash": "0x5c1e…a9f2", "block_number": 42}
```

```json
"anchor": {"status": "pending"}
```

```json
"anchor": {"status": "disabled"}
```

---

## 7. Error handling

Every chain or registry problem is raised as `GatewayError`. Contract reverts are reported by their
custom error name (for example `anchoring failed: NotAnchorer` or
`anchoring failed: RootAlreadyAnchored`). Different nodes report reverts in different forms, and all
of them are matched against the contract's error selectors.

| Message | Raised by |
|---------|-----------|
| `ETH_RPC_URL and REGISTRY_ADDRESS must be set` | `from_env` |
| `REGISTRY_ADDRESS is not a valid address` | constructor |
| `ANCHOR_PRIVATE_KEY is not a valid private key` | constructor |
| ``cannot read the contract artifact {path}; run `npm run export-artifact` in blockchain/`` | `load_artifact` |
| `could not deploy the registry: {error}` | `deploy` |
| `no ANCHOR_PRIVATE_KEY is set and the node has no unlocked account` | `sender` |
| `anchoring failed: {revert name or connection error}` | `submit_root` |
| `the anchoring transaction was reverted` | `submit_root` (receipt status is not 1) |
| `the transaction did not emit exactly one RootAnchored event` | `submit_root` |
| `the registry could not be read: {revert name or connection error}` | every read |
| `the root is on the chain but its transaction was not found` | `anchor_case` |
| `the chain placed this root at index {i} but the case history has it at {j}: the chain holds a root this case history does not know` | `anchor_case` |

Not `GatewayError`: invalid arguments raise `ValueError` (a hash that is not 32 bytes, or an
`event_count` that is not a positive int). `anchor_case` can also raise `LedgerError` from
`record_root` when the case's ledger does not verify.

---

## 8. Who uses it

| Section | Uses |
|---------|------|
| 1 Pipeline (upload) | `cached_gateway()` and `anchor_case(pipeline.ledger, gateway, case_id)` after `pipeline.finish`, returned as the `anchor` object (section 6). |
| 2 Disclosure verify | `gateway.verify` as the `anchor_check` argument of `verify_disclosure(package, anchor_check=…)`. The disclosure package's `anchor` field (`tx_hash`, `block_number`, `index`) is filled from the recorded root when it has been anchored. If the check raises, the result is `anchored = False` with reason `anchor check could not be completed`. |
| 9 Report | The `tx_hash` and `block_number` that `anchor_case` stored with each root. The report's `integrity.roots[]` marks each root as `anchored`, and the PDF's "Integrity and anchoring" table shows `tx …, block …` or `not anchored`. The report reads these from the database and does not call the chain. |
