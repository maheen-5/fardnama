"""IpfsStorage against a simulated Kubo node (always runs) and a real node (when available)."""
import base64
import json
import os
import re
import secrets
import uuid
from hashlib import sha256

import httpx
import pytest

from app.services.case_crypto import CaseCrypto, DecryptionError, InMemoryKeyStore, MasterKey
from app.services.ipfs_storage import IpfsError, IpfsStorage, IpfsUnavailableError, is_valid_cid
from app.services.secure_storage import SecureStorage


def raw_cid(data: bytes) -> str:
    """CIDv1 (raw leaf, sha2-256, base32) that Kubo returns for a single-block object."""
    digest = b"\x01\x55\x12\x20" + sha256(data).digest()
    return "b" + base64.b32encode(digest).decode().lower().rstrip("=")


class FakeKubo:
    """In-memory stand-in for the Kubo RPC calls that IpfsStorage uses."""

    def __init__(self):
        self.blocks: dict[str, bytes] = {}
        self.pins: set[str] = set()
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path, params = request.url.path, dict(request.url.params)
        if request.method != "POST":  # Kubo's RPC API only accepts POST
            return httpx.Response(405)
        if path == "/api/v0/version":
            return httpx.Response(200, json={"Version": "0.32.1"})
        if path == "/api/v0/add":
            body = request.content
            match = re.search(rb"\r\n\r\n(.*)\r\n--", body, re.S)
            data = match.group(1)
            cid = raw_cid(data)
            self.blocks[cid] = data
            if params.get("pin") == "true":
                self.pins.add(cid)
            return httpx.Response(200, json={"Name": cid, "Hash": cid, "Size": str(len(data))})
        cid = params.get("arg", "")
        if path == "/api/v0/cat":
            if cid not in self.blocks:
                return httpx.Response(500, json={"Message": "block was not found locally"})
            return httpx.Response(200, content=self.blocks[cid])
        if path == "/api/v0/pin/ls":
            if cid in self.pins:
                return httpx.Response(200, json={"Keys": {cid: {"Type": "recursive"}}})
            return httpx.Response(500, json={"Message": f"path '/ipfs/{cid}' is not pinned"})
        if path == "/api/v0/pin/add":
            if cid not in self.blocks:
                return httpx.Response(500, json={"Message": "block was not found locally"})
            self.pins.add(cid)
            return httpx.Response(200, json={"Pins": [cid]})
        if path == "/api/v0/pin/rm":
            if cid not in self.pins:
                return httpx.Response(500, json={"Message": f"path '/ipfs/{cid}' is not pinned"})
            self.pins.discard(cid)
            return httpx.Response(200, json={"Pins": [cid]})
        return httpx.Response(404)


@pytest.fixture()
def kubo():
    return FakeKubo()


@pytest.fixture()
def ipfs(kubo):
    client = httpx.Client(base_url="http://ipfs:5001", transport=httpx.MockTransport(kubo.handler))
    return IpfsStorage(client=client)


BLOB = b"\x01" + secrets.token_bytes(12) + b"pretend ciphertext" + secrets.token_bytes(16)


# ---- save / load / exists ----------

def test_save_then_load_returns_the_same_bytes(ipfs):
    cid = ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    assert ipfs.load(cid) == BLOB


def test_save_returns_a_valid_content_address(ipfs):
    cid = ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    assert is_valid_cid(cid) and cid == raw_cid(BLOB)


def test_same_content_gives_the_same_cid(ipfs):
    assert ipfs.save(str(uuid.uuid4()), ".enc", BLOB) == ipfs.save(str(uuid.uuid4()), ".enc", BLOB)


def test_save_uses_the_adr_flags_and_pins(ipfs, kubo):
    cid = ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    params = dict(kubo.requests[0].url.params)
    assert params["cid-version"] == "1" and params["raw-leaves"] == "true"
    assert params["pin"] == "true"
    assert ipfs.exists(cid) and ipfs.is_pinned(cid)


def test_only_the_given_bytes_are_sent_to_the_node(ipfs, kubo):
    ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    assert BLOB in kubo.requests[0].content


def test_exists_is_false_for_an_unknown_or_malformed_cid(ipfs):
    assert ipfs.exists(raw_cid(b"never stored")) is False
    assert ipfs.exists("../../etc/passwd") is False
    assert ipfs.exists("") is False


def test_load_of_an_unknown_cid_raises(ipfs):
    with pytest.raises(IpfsError):
        ipfs.load(raw_cid(b"never stored"))


@pytest.mark.parametrize("bad", ["", "Qm123", "../x", "bafk/../x", "bafk with space", None, 5])
def test_malformed_references_are_rejected_before_any_request(ipfs, kubo, bad):
    with pytest.raises(ValueError):
        ipfs.load(bad)
    with pytest.raises(ValueError):
        ipfs.pin(bad)
    with pytest.raises(ValueError):
        ipfs.unpin(bad)
    assert kubo.requests == []


def test_save_validates_its_inputs(ipfs):
    with pytest.raises(ValueError):
        ipfs.save("not-a-uuid", ".enc", BLOB)
    with pytest.raises(ValueError):
        ipfs.save(str(uuid.uuid4()), ".enc", b"")
    with pytest.raises(ValueError):
        ipfs.save(str(uuid.uuid4()), ".enc", "text")


def test_verify_stored_compares_the_stored_bytes_hash(ipfs):
    cid = ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    assert ipfs.verify_stored(cid, sha256(BLOB).hexdigest()) is True
    assert ipfs.verify_stored(cid, sha256(b"other").hexdigest()) is False


# ---- pin / unpin ----------

def test_unpin_removes_the_pin_once(ipfs):
    cid = ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    assert ipfs.unpin(cid) is True
    assert ipfs.exists(cid) is False
    assert ipfs.unpin(cid) is False


def test_pin_restores_a_pin_for_stored_data(ipfs):
    cid = ipfs.save(str(uuid.uuid4()), ".enc", BLOB)
    ipfs.unpin(cid)
    ipfs.pin(cid)
    assert ipfs.exists(cid)


def test_pinning_unknown_data_raises(ipfs):
    with pytest.raises(IpfsError):
        ipfs.pin(raw_cid(b"never stored"))


# ---- errors and limits ----------

def test_an_unreachable_node_raises_a_clear_error():
    def refuse(request):
        raise httpx.ConnectError("connection refused")

    store = IpfsStorage(client=httpx.Client(base_url="http://ipfs:5001",
                                            transport=httpx.MockTransport(refuse)))
    for call in (lambda: store.save(str(uuid.uuid4()), ".enc", BLOB),
                 lambda: store.load(raw_cid(BLOB)),
                 lambda: store.exists(raw_cid(BLOB)),
                 store.health):
        with pytest.raises(IpfsUnavailableError):
            call()


def test_node_errors_become_ipfs_errors():
    transport = httpx.MockTransport(lambda r: httpx.Response(500, json={"Message": "boom"}))
    store = IpfsStorage(client=httpx.Client(base_url="http://ipfs:5001", transport=transport))
    with pytest.raises(IpfsError, match="boom"):
        store.save(str(uuid.uuid4()), ".enc", BLOB)


def test_unexpected_responses_are_rejected():
    for body in ({"Name": "x"}, {"Hash": "not-a-cid"}):
        transport = httpx.MockTransport(lambda r, b=body: httpx.Response(200, json=b))
        store = IpfsStorage(client=httpx.Client(base_url="http://ipfs:5001", transport=transport))
        with pytest.raises(IpfsError):
            store.save(str(uuid.uuid4()), ".enc", BLOB)


def test_load_refuses_objects_larger_than_the_limit(kubo):
    client = httpx.Client(base_url="http://ipfs:5001", transport=httpx.MockTransport(kubo.handler))
    store = IpfsStorage(client=client, max_bytes=100)
    cid = store.save(str(uuid.uuid4()), ".enc", b"x" * 101)
    with pytest.raises(IpfsError, match="larger"):
        store.load(cid)


def test_health_returns_the_version(ipfs):
    assert ipfs.health() == "0.32.1"


def test_api_url_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("IPFS_API_URL", "http://example.test:5001")
    assert str(IpfsStorage.from_env()._client.base_url).startswith("http://example.test:5001")


# ---- With SecureStorage: only ciphertext reaches IPFS ----------

CASE = str(uuid.uuid4())
COMMIT = secrets.token_bytes(32)
ITEM = str(uuid.uuid4())
PLAIN = b"SYNTHETIC SCREENSHOT BYTES " * 50


def make_secure(ipfs_store: IpfsStorage) -> SecureStorage:
    crypto = CaseCrypto(MasterKey.generate(), InMemoryKeyStore())
    crypto.provision_case_key(CASE, COMMIT)
    return SecureStorage(ipfs_store, crypto)


def test_secure_storage_on_ipfs_round_trip_and_node_sees_only_ciphertext(ipfs, kubo):
    secure = make_secure(ipfs)
    stored = secure.store(CASE, COMMIT, ITEM, "original", PLAIN)
    assert secure.retrieve(CASE, COMMIT, ITEM, "original", stored.ref, stored.sha256) == PLAIN
    assert all(PLAIN not in block and PLAIN[:30] not in block for block in kubo.blocks.values())
    assert ipfs.exists(stored.ref)


def test_swapped_cids_are_detected(ipfs):
    secure = make_secure(ipfs)
    original = secure.store(CASE, COMMIT, ITEM, "original", PLAIN)
    working = secure.store(CASE, COMMIT, ITEM, "copy", b"working copy")
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE, COMMIT, ITEM, "original", working.ref, original.sha256)


def test_a_replaced_object_at_a_cid_is_detected(ipfs, kubo):
    secure = make_secure(ipfs)
    stored = secure.store(CASE, COMMIT, ITEM, "original", PLAIN)
    kubo.blocks[stored.ref] = bytes(len(kubo.blocks[stored.ref]))  # a node serving wrong bytes
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE, COMMIT, ITEM, "original", stored.ref, stored.sha256)


# ---- Against a REAL Kubo node (skipped when none is reachable) ----------

def _real_node():
    url = os.getenv("IPFS_API_URL")
    if not url:
        return None
    try:
        store = IpfsStorage(api_url=url, timeout=10)
        store.health()
        return store
    except IpfsError:
        return None


REAL = _real_node()
real_node = pytest.mark.skipif(REAL is None, reason="set IPFS_API_URL to a running Kubo node")


@real_node
def test_real_node_cid_matches_the_independently_computed_cid():
    data = b"real node check " + secrets.token_bytes(40)
    assert REAL.save(str(uuid.uuid4()), ".enc", data) == raw_cid(data)


@real_node
def test_real_node_round_trip_pin_and_unpin():
    data = secrets.token_bytes(3 * 1024 * 1024)  # several chunks, so the CID is a DAG root
    cid = REAL.save(str(uuid.uuid4()), ".enc", data)
    assert cid.startswith("bafy")  # dag-pb root for a multi-chunk file
    assert REAL.load(cid) == data and REAL.exists(cid)
    assert REAL.unpin(cid) is True and REAL.exists(cid) is False


@real_node
def test_real_node_unknown_pin_is_reported_not_pinned():
    assert REAL.exists(raw_cid(secrets.token_bytes(20))) is False


@real_node
def test_real_node_with_secure_storage_end_to_end():
    secure = make_secure(REAL)
    stored = secure.store(CASE, COMMIT, ITEM, "original", PLAIN)
    on_node = REAL.load(stored.ref)
    assert PLAIN not in on_node and on_node[0] == 1  # ciphertext only, blob version 1
    assert secure.retrieve(CASE, COMMIT, ITEM, "original", stored.ref, stored.sha256) == PLAIN
    other = secure.store(CASE, COMMIT, ITEM, "copy", b"another object")
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE, COMMIT, ITEM, "original", other.ref, stored.sha256)
    assert json.dumps({"cid": stored.ref})  # the CID is plain text, safe to record
