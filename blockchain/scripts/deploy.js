// Deploys EvidenceRegistry to the network given by --network (default: the in-process one)
// and writes its address to deployments/<network>.json for the backend to read.
//
//   npm run node            (terminal 1: local chain)   or:  docker compose up ethereum
//   npm run deploy:local    (terminal 2)
//
// Optional: ANCHORER_ADDRESS=0x... also authorises that account to anchor (the backend's account,
// when it is not the deployer).
const fs = require("fs");
const path = require("path");
const { ethers, network } = require("hardhat");

async function main() {
  const [deployer] = await ethers.getSigners();
  const registry = await (await ethers.getContractFactory("EvidenceRegistry")).deploy();
  await registry.waitForDeployment();
  const address = await registry.getAddress();
  const receipt = await registry.deploymentTransaction().wait();

  const anchorer = process.env.ANCHORER_ADDRESS;
  if (anchorer) {
    await (await registry.setAnchorer(anchorer, true)).wait();
    console.log("Authorised anchorer:", anchorer);
  }

  const outDir = path.join(__dirname, "..", "deployments");
  fs.mkdirSync(outDir, { recursive: true });
  const info = {
    network: network.name,
    chainId: Number((await ethers.provider.getNetwork()).chainId),
    address,
    deployer: deployer.address,
    blockNumber: receipt.blockNumber,
    transactionHash: receipt.hash,
  };
  fs.writeFileSync(path.join(outDir, `${network.name}.json`), JSON.stringify(info, null, 2) + "\n");
  console.log("EvidenceRegistry deployed to", address);
  console.log("Put this in the backend environment:  REGISTRY_ADDRESS=" + address);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
