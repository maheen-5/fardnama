"""Blockchain Gateway (Section 3): submit Merkle roots to the EvidenceRegistry and read them back.

Two layers, so the chain code stays small and the case logic stays testable:

``BlockchainGateway``
    The web3 client. ``submit_root`` anchors one root for a case commitment, ``get_anchor`` /
    ``latest_anchor`` / ``is_anchored`` read the registry, and ``verify`` has the exact signature
    the disclosure verifier expects (``AnchorCheck``: ``(case_commitment, case_root) -> bool``).

``anchor_case`` and ``check_case_anchors``
    Join the gateway to the case ledger (Section 2). ``anchor_case`` records the case's current
    root, then anchors every recorded root that is not anchored yet, oldest first, and stores the
    transaction hash and block number with the root (``CaseLedger.record_anchor``).
    ``check_case_anchors`` recomputes the roots from the custody events and compares them with
    what is on the chain: this is the tamper test ("altered file, root mismatch").

Only a case COMMITMENT and a Merkle ROOT ever go on the chain: no case id, no file, no text.

Configuration (environment variables, read by ``BlockchainGateway.from_env``)
    ETH_RPC_URL          JSON-RPC endpoint, e.g. http://ethereum:8545
    REGISTRY_ADDRESS     address printed by ``npm run deploy:local`` in blockchain/
    ANCHOR_PRIVATE_KEY   private key of an authorised anchorer. Optional on a local development
                         node whose accounts are unlocked (then the node's first account is used).
                         NEVER commit a key; well-known local test keys are for local nodes only.
    ETH_TX_TIMEOUT       seconds to wait for a transaction to be mined (default 60)
"""
from __future__ import annotations

import ast
import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.services.case_ledger import CaseLedger, LedgerError

ARTIFACT_PATH = Path(__file__).with_name("abi") / "EvidenceRegistry.json"
HASH_LEN = 32
DEFAULT_TX_TIMEOUT = 60


class GatewayError(Exception):
    """The chain could not be reached, or the registry refused or contradicted a request."""


def load_artifact(path: Path = ARTIFACT_PATH) -> dict:
    """The compiled contract: ``{"abi": [...], "bytecode": "0x..."}`` (see export-artifact.js)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GatewayError(
            f"cannot read the contract artifact {path}; run `npm run export-artifact` "
            "in blockchain/"
        ) from exc


def _check32(value: bytes, name: str) -> bytes:
    if not isinstance(value, (bytes, bytearray)) or len(value) != HASH_LEN:
        raise ValueError(f"{name} must be {HASH_LEN} bytes")
    return bytes(value)


@dataclass(frozen=True)
class OnChainAnchor:
    """One anchor as stored in the registry."""

    index: int
    root: bytes
    event_count: int
    timestamp: int
    block_number: int


@dataclass(frozen=True)
class AnchorReceipt:
    """The result of ``submit_root``: what to store next to the root in the database."""

    index: int
    tx_hash: str
    block_number: int
    root: bytes
    event_count: int


class BlockchainGateway:
    def __init__(
        self, w3: Any, address: str, private_key: Optional[str] = None,
        tx_timeout: int = DEFAULT_TX_TIMEOUT, artifact: Optional[dict] = None,
    ) -> None:
        self._w3 = w3
        artifact = artifact or load_artifact()
        self._abi = artifact["abi"]
        try:
            self._address = w3.to_checksum_address(address)
        except (ValueError, TypeError) as exc:
            raise GatewayError("REGISTRY_ADDRESS is not a valid address") from exc
        self._contract = w3.eth.contract(address=self._address, abi=self._abi)
        self._timeout = tx_timeout
        self._key = private_key
        if private_key:
            try:
                self._account = w3.eth.account.from_key(private_key)
            except (ValueError, TypeError) as exc:
                raise GatewayError("ANCHOR_PRIVATE_KEY is not a valid private key") from exc
            self._sender = self._account.address
        else:
            self._account = None
            self._sender = None  # chosen lazily from the node's own (development) accounts

    # ---- construction -------------------------------------------------------------------
    @classmethod
    def from_env(cls, env: Optional[dict] = None) -> "BlockchainGateway":
        """Build a gateway from ETH_RPC_URL, REGISTRY_ADDRESS and ANCHOR_PRIVATE_KEY."""
        env = os.environ if env is None else env
        url, address = env.get("ETH_RPC_URL"), env.get("REGISTRY_ADDRESS")
        if not url or not address:
            raise GatewayError("ETH_RPC_URL and REGISTRY_ADDRESS must be set")
        from web3 import Web3  # imported here so the rest of the backend works without web3

        w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 15}))
        return cls(
            w3, address, env.get("ANCHOR_PRIVATE_KEY") or None,
            int(env.get("ETH_TX_TIMEOUT", DEFAULT_TX_TIMEOUT)),
        )

    @classmethod
    def deploy(cls, w3: Any, deployer: Optional[str] = None, **kwargs: Any) -> "BlockchainGateway":
        """Deploy a fresh registry (development and tests only) and return a gateway for it.

        ``deployer`` is an unlocked account of the node; it defaults to the first one.
        """
        artifact = load_artifact()
        sender = deployer or w3.eth.accounts[0]
        factory = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
        try:
            tx_hash = factory.constructor().transact({"from": sender})
            receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=DEFAULT_TX_TIMEOUT)
        except Exception as exc:
            raise GatewayError(f"could not deploy the registry: {exc}") from exc
        gateway = cls(w3, receipt["contractAddress"], artifact=artifact, **kwargs)
        gateway._sender = sender
        return gateway

    # ---- properties ---------------------------------------------------------------------
    @property
    def address(self) -> str:
        return self._address

    @property
    def sender(self) -> str:
        """The account that signs anchoring transactions."""
        if self._sender is None:
            accounts = self._w3.eth.accounts
            if not accounts:
                raise GatewayError(
                    "no ANCHOR_PRIVATE_KEY is set and the node has no unlocked account"
                )
            self._sender = accounts[0]
        return self._sender

    def is_connected(self) -> bool:
        try:
            return bool(self._w3.is_connected())
        except Exception:
            return False

    # ---- writing ------------------------------------------------------------------------
    def submit_root(self, commitment: bytes, root: bytes, event_count: int) -> AnchorReceipt:
        """Anchor ``root`` for ``commitment``. Returns the index, transaction hash and block."""
        commitment = _check32(commitment, "commitment")
        root = _check32(root, "root")
        if not isinstance(event_count, int) or event_count < 1:
            raise ValueError("event_count must be a positive integer")
        function = self._contract.functions.anchorRoot(commitment, root, event_count)
        try:
            tx_hash = self._send(function)
            receipt = self._w3.eth.wait_for_transaction_receipt(tx_hash, timeout=self._timeout)
        except GatewayError:
            raise
        except Exception as exc:
            raise GatewayError(f"anchoring failed: {self._explain(exc)}") from exc
        if receipt["status"] != 1:
            raise GatewayError("the anchoring transaction was reverted")
        index = self._index_from_receipt(receipt)
        return AnchorReceipt(
            index=index, tx_hash=_hex(tx_hash), block_number=int(receipt["blockNumber"]),
            root=root, event_count=event_count,
        )

    def _send(self, function: Any) -> bytes:
        if self._account is None:
            return function.transact({"from": self.sender})
        tx = function.build_transaction({
            "from": self._sender,
            "nonce": self._w3.eth.get_transaction_count(self._sender, "pending"),
            "chainId": self._w3.eth.chain_id,
        })
        signed = self._account.sign_transaction(tx)
        raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction
        return self._w3.eth.send_raw_transaction(raw)

    def _index_from_receipt(self, receipt: Any) -> int:
        events = self._contract.events.RootAnchored().process_receipt(receipt)
        if len(events) != 1:
            raise GatewayError("the transaction did not emit exactly one RootAnchored event")
        return int(events[0]["args"]["index"])

    # ---- reading ------------------------------------------------------------------------
    def anchor_count(self, commitment: bytes) -> int:
        return int(self._call(
            self._contract.functions.anchorCount(_check32(commitment, "commitment"))))

    def get_anchor(self, commitment: bytes, index: int) -> OnChainAnchor:
        """The anchor at ``index`` (0 is the oldest). Raises ``GatewayError`` if there is none."""
        root, count, stamp, block = self._call(
            self._contract.functions.getAnchor(_check32(commitment, "commitment"), index)
        )
        return OnChainAnchor(index, bytes(root), int(count), int(stamp), int(block))

    def latest_anchor(self, commitment: bytes) -> Optional[OnChainAnchor]:
        """The newest anchor, or ``None`` if nothing is anchored for this commitment."""
        count = self.anchor_count(commitment)
        return self.get_anchor(commitment, count - 1) if count else None

    def is_anchored(self, commitment: bytes, root: bytes) -> bool:
        return bool(self._call(self._contract.functions.isAnchored(
            _check32(commitment, "commitment"), _check32(root, "root"))))

    def index_of(self, commitment: bytes, root: bytes) -> Optional[int]:
        """Where ``root`` sits in the commitment's on-chain history, or ``None``."""
        found, index = self._call(self._contract.functions.indexOf(
            _check32(commitment, "commitment"), _check32(root, "root")))
        return int(index) if found else None

    def verify(self, commitment: bytes, root: bytes) -> bool:
        """Was this exact root anchored for this commitment? Matches ``disclosure.AnchorCheck``."""
        return self.is_anchored(commitment, root)

    def find_transaction(self, commitment: bytes, index: int) -> Optional[tuple[str, int]]:
        """Look up ``(tx_hash, block_number)`` of an anchor from its event (crash recovery)."""
        logs = self._contract.events.RootAnchored().get_logs(
            from_block=0,
            argument_filters={"commitment": _check32(commitment, "commitment"), "index": index},
        )
        if not logs:
            return None
        return _hex(logs[0]["transactionHash"]), int(logs[0]["blockNumber"])

    # ---- helpers ------------------------------------------------------------------------
    def _call(self, function: Any) -> Any:
        try:
            return function.call()
        except Exception as exc:
            raise GatewayError(f"the registry could not be read: {self._explain(exc)}") from exc

    def _explain(self, exc: Exception) -> str:
        """Turn a revert (custom error) or connection problem into a short message.

        Different nodes report a custom error differently: as ``exc.data`` (``0x`` + hex) or only
        inside the message, as hex or as a Python bytes literal (the in-memory test chain). All
        are matched against the 4-byte selectors of the contract's errors.
        """
        names = self._error_names()
        for selector in _selectors_in(exc):
            if selector in names:
                return names[selector]
        return str(exc) or exc.__class__.__name__

    def _error_names(self) -> dict[str, str]:
        names: dict[str, str] = {}
        for item in self._abi:
            if item.get("type") == "error":
                signature = f"{item['name']}({','.join(i['type'] for i in item['inputs'])})"
                names[bytes(self._w3.keccak(text=signature))[:4].hex()] = item["name"]
        return names


def _selectors_in(exc: Exception) -> list[str]:
    """Every 4-byte value (as 8 hex characters) that could be a revert selector in ``exc``."""
    found: list[str] = []
    data = getattr(exc, "data", None)
    if isinstance(data, (bytes, bytearray)):
        found.append(bytes(data)[:4].hex())
    elif isinstance(data, str) and data.startswith("0x"):
        found.append(data[2:10].lower())
    text = str(exc)
    for match in re.finditer(r"0x([0-9a-fA-F]{8})", text):
        found.append(match.group(1).lower())
    for match in re.finditer(r"""b(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""", text):
        try:
            value = ast.literal_eval(match.group(0))
        except (ValueError, SyntaxError):
            continue
        if isinstance(value, bytes) and len(value) >= 4:
            found.append(value[:4].hex())
    return found


def _hex(value: Any) -> str:
    text = value.hex() if hasattr(value, "hex") else str(value)
    return text if text.startswith("0x") else "0x" + text


# ---------------------------------------------------------------------------------------------
# One gateway per process
# ---------------------------------------------------------------------------------------------

_UNSET = object()
_cached: Any = _UNSET
_cache_lock = threading.Lock()


def anchoring_configured(env: Optional[dict] = None) -> bool:
    """True when ETH_RPC_URL and REGISTRY_ADDRESS are both set (anchoring is optional)."""
    env = os.environ if env is None else env
    return bool(env.get("ETH_RPC_URL")) and bool(env.get("REGISTRY_ADDRESS"))


def cached_gateway() -> Optional[BlockchainGateway]:
    """The process-wide gateway, built from the environment on first use.

    Returns ``None`` when anchoring is not configured. A failure to build the gateway (bad
    address or key, missing artifact, web3 not installed) is raised and NOT cached, so the next
    call tries again. ``reset_cached_gateway`` forgets the cached value (tests, config reload).
    """
    global _cached
    with _cache_lock:
        if _cached is _UNSET:
            _cached = BlockchainGateway.from_env() if anchoring_configured() else None
        return _cached


def reset_cached_gateway() -> None:
    global _cached
    with _cache_lock:
        _cached = _UNSET


# ---------------------------------------------------------------------------------------------
# Joining the gateway to the case ledger
# ---------------------------------------------------------------------------------------------

@dataclass
class AnchorOutcome:
    """What ``anchor_case`` did for one recorded root."""

    index: int
    root: bytes
    status: str  # "anchored", "recovered" (already on chain, recorded now) or "already_recorded"
    tx_hash: Optional[str]
    block_number: Optional[int]


def anchor_case(
    ledger: CaseLedger, gateway: BlockchainGateway, case_id: str
) -> list[AnchorOutcome]:
    """Record the case's current root and anchor every root that is not anchored yet.

    Safe to call again after a failure: a root that reached the chain but whose transaction was
    not stored is found again from its event and recorded (status ``recovered``) without a second
    transaction. The caller commits the database session afterwards.
    """
    ledger.record_root(case_id)  # idempotent; refuses to run over a ledger that does not verify
    commitment = ledger.commitment_for(case_id)
    outcomes: list[AnchorOutcome] = []
    for entry in ledger.root_history(case_id).entries:
        if entry.tx_hash:
            outcomes.append(AnchorOutcome(
                entry.index, entry.root, "already_recorded", entry.tx_hash, entry.block_number))
            continue
        on_chain = gateway.index_of(commitment, entry.root)
        if on_chain is None:
            receipt = gateway.submit_root(commitment, entry.root, entry.event_count)
            status, tx_hash, block, chain_index = (
                "anchored", receipt.tx_hash, receipt.block_number, receipt.index)
        else:
            found = gateway.find_transaction(commitment, on_chain)
            if found is None:
                raise GatewayError("the root is on the chain but its transaction was not found")
            status, (tx_hash, block), chain_index = "recovered", found, on_chain
        if chain_index != entry.index:
            raise GatewayError(
                f"the chain placed this root at index {chain_index} but the case history has it "
                f"at {entry.index}: the chain holds a root this case history does not know"
            )
        ledger.record_anchor(case_id, entry.index, tx_hash, block)
        outcomes.append(AnchorOutcome(entry.index, entry.root, status, tx_hash, block))
    return outcomes


@dataclass
class AnchorReport:
    """Result of comparing a case's roots with the chain."""

    ok: bool
    problems: list[str] = field(default_factory=list)
    pending: list[int] = field(default_factory=list)  # recorded roots not anchored yet
    checked: int = 0  # anchored roots compared with the chain


def check_case_anchors(
    ledger: CaseLedger, gateway: BlockchainGateway, case_id: str
) -> AnchorReport:
    """Recompute the case's roots from its custody events and compare them with the chain.

    ``ok`` is False if the ledger itself no longer verifies (an event was changed or removed), if
    an anchored root differs from the chain in root, event count or block, or if the chain holds
    more anchors for this case than the database remembers. Roots not yet anchored are listed in
    ``pending`` and do not make the report fail.
    """
    report = AnchorReport(ok=True)
    check = ledger.verify_case(case_id)
    report.problems.extend(check.problems)
    try:
        entries = ledger.root_history(case_id).entries
    except LedgerError as exc:
        report.problems.append(str(exc))
        entries = ()
    commitment = ledger.commitment_for(case_id)
    anchored = 0
    for entry in entries:
        if not entry.tx_hash:
            report.pending.append(entry.index)
            continue
        anchored += 1
        report.checked += 1
        try:
            chain = gateway.get_anchor(commitment, entry.index)
        except GatewayError:
            report.problems.append(f"root {entry.index} is not on the chain")
            continue
        if chain.root != entry.root:
            report.problems.append(f"root {entry.index} differs from the anchored root")
        if chain.event_count != entry.event_count:
            report.problems.append(f"root {entry.index} covers a different number of events")
        if entry.block_number is not None and chain.block_number != entry.block_number:
            report.problems.append(f"root {entry.index} was anchored in a different block")
    if gateway.anchor_count(commitment) > anchored + len(report.pending):
        report.problems.append("the chain holds more anchored roots than the case history")
    report.ok = not report.problems
    return report
