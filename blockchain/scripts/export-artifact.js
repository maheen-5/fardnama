// Copies the compiled contract's ABI and bytecode to a small JSON file that the Python backend
// (app/services/blockchain_gateway.py) loads. Run after `npm run compile`:
//
//   npm run export-artifact
//
// The output path is ../backend/app/services/abi/EvidenceRegistry.json (commit the file).
const fs = require("fs");
const path = require("path");
const { artifacts } = require("hardhat");

async function main() {
  const artifact = await artifacts.readArtifact("EvidenceRegistry");
  const target = path.join(
    __dirname, "..", "..", "backend", "app", "services", "abi", "EvidenceRegistry.json"
  );
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const out = { contractName: artifact.contractName, abi: artifact.abi, bytecode: artifact.bytecode };
  fs.writeFileSync(target, JSON.stringify(out, null, 2) + "\n");
  console.log("Wrote", path.relative(process.cwd(), target));
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
