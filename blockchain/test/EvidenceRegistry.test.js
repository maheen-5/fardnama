const { expect } = require("chai");
const { ethers } = require("hardhat");
const { loadFixture, time } = require("@nomicfoundation/hardhat-toolbox/network-helpers");
// Matches any value in `.withArgs` (the timestamp is not known before the transaction is mined).
const { anyValue } = require("@nomicfoundation/hardhat-chai-matchers/withArgs");

// 32-byte values like the backend produces: commitment = H(case_id || salt), root = Merkle root.
const h = (text) => ethers.keccak256(ethers.toUtf8Bytes(text));
const ZERO = ethers.ZeroHash;

describe("EvidenceRegistry", function () {
  async function deploy() {
    const [owner, backend, stranger] = await ethers.getSigners();
    const registry = await (await ethers.getContractFactory("EvidenceRegistry")).deploy();
    await registry.waitForDeployment();
    return { registry, owner, backend, stranger };
  }

  const caseA = h("commitment-A");
  const caseB = h("commitment-B");

  describe("deployment", function () {
    it("makes the deployer the owner and an anchorer", async function () {
      const { registry, owner } = await loadFixture(deploy);
      expect(await registry.owner()).to.equal(owner.address);
      expect(await registry.isAnchorer(owner.address)).to.equal(true);
    });

    it("starts empty", async function () {
      const { registry } = await loadFixture(deploy);
      expect(await registry.anchorCount(caseA)).to.equal(0);
      expect(await registry.isAnchored(caseA, h("r1"))).to.equal(false);
    });
  });

  describe("anchoring a root", function () {
    it("stores the root, the event count, the time and the block number", async function () {
      const { registry } = await loadFixture(deploy);
      const tx = await registry.anchorRoot(caseA, h("r1"), 6);
      const receipt = await tx.wait();
      const block = await ethers.provider.getBlock(receipt.blockNumber);

      const stored = await registry.getAnchor(caseA, 0);
      expect(stored.root).to.equal(h("r1"));
      expect(stored.eventCount).to.equal(6);
      expect(stored.timestamp).to.equal(block.timestamp);
      expect(stored.blockNumber).to.equal(receipt.blockNumber);
      expect(await registry.anchorCount(caseA)).to.equal(1);
    });

    it("emits RootAnchored with the commitment and index", async function () {
      const { registry } = await loadFixture(deploy);
      await expect(registry.anchorRoot(caseA, h("r1"), 6))
        .to.emit(registry, "RootAnchored")
        .withArgs(caseA, 0, h("r1"), 6, anyValue);
    });

    it("keeps the whole history, oldest first", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 3);
      await registry.anchorRoot(caseA, h("r2"), 6);
      await registry.anchorRoot(caseA, h("r3"), 7);
      expect(await registry.anchorCount(caseA)).to.equal(3);
      expect((await registry.getAnchor(caseA, 0)).root).to.equal(h("r1"));
      expect((await registry.getAnchor(caseA, 2)).root).to.equal(h("r3"));
      const latest = await registry.latestAnchor(caseA);
      expect(latest.index).to.equal(2);
      expect(latest.root).to.equal(h("r3"));
      expect(latest.eventCount).to.equal(7);
    });

    it("keeps cases separate", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 3);
      expect(await registry.isAnchored(caseA, h("r1"))).to.equal(true);
      expect(await registry.isAnchored(caseB, h("r1"))).to.equal(false);
      expect(await registry.anchorCount(caseB)).to.equal(0);
      await registry.anchorRoot(caseB, h("r9"), 2); // its own count, unrelated to case A
      expect(await registry.anchorCount(caseB)).to.equal(1);
    });

    it("reports where a root sits in the history", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 3);
      await registry.anchorRoot(caseA, h("r2"), 6);
      expect(await registry.indexOf(caseA, h("r2"))).to.deep.equal([true, 1n]);
      expect(await registry.indexOf(caseA, h("nope"))).to.deep.equal([false, 0n]);
    });

    it("records later anchors at later times", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 3);
      await time.increase(60);
      await registry.anchorRoot(caseA, h("r2"), 6);
      const first = await registry.getAnchor(caseA, 0);
      const second = await registry.getAnchor(caseA, 1);
      expect(second.timestamp).to.be.gte(first.timestamp + 60n);
      expect(second.blockNumber).to.be.gt(first.blockNumber);
    });
  });

  describe("append-only rules (the same as root_history.py)", function () {
    it("refuses a root that is already anchored for the case", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 3);
      await expect(registry.anchorRoot(caseA, h("r1"), 9))
        .to.be.revertedWithCustomError(registry, "RootAlreadyAnchored");
    });

    it("refuses an event count that does not increase", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 6);
      await expect(registry.anchorRoot(caseA, h("r2"), 6))
        .to.be.revertedWithCustomError(registry, "EventCountMustIncrease").withArgs(6, 6);
      await expect(registry.anchorRoot(caseA, h("r2"), 4))
        .to.be.revertedWithCustomError(registry, "EventCountMustIncrease").withArgs(6, 4);
    });

    it("refuses a zero commitment, a zero root and a zero event count", async function () {
      const { registry } = await loadFixture(deploy);
      await expect(registry.anchorRoot(ZERO, h("r1"), 3))
        .to.be.revertedWithCustomError(registry, "ZeroCommitment");
      await expect(registry.anchorRoot(caseA, ZERO, 3))
        .to.be.revertedWithCustomError(registry, "ZeroRoot");
      await expect(registry.anchorRoot(caseA, h("r1"), 0))
        .to.be.revertedWithCustomError(registry, "EventCountMustBePositive");
    });

    it("leaves the earlier anchors unchanged after a refused attempt", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 6);
      await expect(registry.anchorRoot(caseA, h("r1"), 8)).to.be.reverted;
      const stored = await registry.getAnchor(caseA, 0);
      expect(stored.root).to.equal(h("r1"));
      expect(stored.eventCount).to.equal(6);
      expect(await registry.anchorCount(caseA)).to.equal(1);
    });

    it("has no function that changes or removes an anchor", async function () {
      const { registry } = await loadFixture(deploy);
      const names = registry.interface.fragments
        .filter((f) => f.type === "function")
        .filter((f) => f.stateMutability !== "view" && f.stateMutability !== "pure")
        .map((f) => f.name)
        .sort();
      expect(names).to.deep.equal(["anchorRoot", "setAnchorer", "transferOwnership"]);
    });
  });

  describe("reading a case with nothing anchored", function () {
    it("reverts on getAnchor and latestAnchor", async function () {
      const { registry } = await loadFixture(deploy);
      await expect(registry.getAnchor(caseA, 0)).to.be.revertedWithCustomError(registry, "NoSuchAnchor");
      await expect(registry.latestAnchor(caseA)).to.be.revertedWithCustomError(registry, "NoSuchAnchor");
    });

    it("reverts on an index past the end", async function () {
      const { registry } = await loadFixture(deploy);
      await registry.anchorRoot(caseA, h("r1"), 3);
      await expect(registry.getAnchor(caseA, 1)).to.be.revertedWithCustomError(registry, "NoSuchAnchor");
    });
  });

  describe("who may anchor", function () {
    it("refuses an account that is not an anchorer", async function () {
      const { registry, stranger } = await loadFixture(deploy);
      await expect(registry.connect(stranger).anchorRoot(caseA, h("r1"), 3))
        .to.be.revertedWithCustomError(registry, "NotAnchorer");
    });

    it("lets the owner authorise the backend account", async function () {
      const { registry, backend } = await loadFixture(deploy);
      await expect(registry.setAnchorer(backend.address, true))
        .to.emit(registry, "AnchorerChanged").withArgs(backend.address, true);
      await registry.connect(backend).anchorRoot(caseA, h("r1"), 3);
      expect(await registry.anchorCount(caseA)).to.equal(1);
    });

    it("lets the owner withdraw that permission, and keeps old anchors", async function () {
      const { registry, backend } = await loadFixture(deploy);
      await registry.setAnchorer(backend.address, true);
      await registry.connect(backend).anchorRoot(caseA, h("r1"), 3);
      await registry.setAnchorer(backend.address, false);
      await expect(registry.connect(backend).anchorRoot(caseA, h("r2"), 6))
        .to.be.revertedWithCustomError(registry, "NotAnchorer");
      expect(await registry.isAnchored(caseA, h("r1"))).to.equal(true);
    });

    it("lets only the owner manage anchorers and ownership", async function () {
      const { registry, stranger } = await loadFixture(deploy);
      await expect(registry.connect(stranger).setAnchorer(stranger.address, true))
        .to.be.revertedWithCustomError(registry, "NotOwner");
      await expect(registry.connect(stranger).transferOwnership(stranger.address))
        .to.be.revertedWithCustomError(registry, "NotOwner");
    });

    it("moves ownership, and refuses the zero address", async function () {
      const { registry, owner, backend } = await loadFixture(deploy);
      await expect(registry.transferOwnership(ethers.ZeroAddress))
        .to.be.revertedWithCustomError(registry, "ZeroAddress");
      await expect(registry.setAnchorer(ethers.ZeroAddress, true))
        .to.be.revertedWithCustomError(registry, "ZeroAddress");
      await expect(registry.transferOwnership(backend.address))
        .to.emit(registry, "OwnershipTransferred").withArgs(owner.address, backend.address);
      expect(await registry.owner()).to.equal(backend.address);
      await expect(registry.setAnchorer(owner.address, false))
        .to.be.revertedWithCustomError(registry, "NotOwner");
    });
  });
});
