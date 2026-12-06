require("@nomicfoundation/hardhat-toolbox");

// Local development network. `npm run node` starts a Hardhat node on http://127.0.0.1:8545
// (or use the Docker Compose service in docker-compose.ethereum.yml, which uses the same chain id).
module.exports = {
  solidity: {
    version: "0.8.24",
    settings: { optimizer: { enabled: true, runs: 200 } },
  },
  networks: {
    localhost: { url: process.env.ETH_RPC_URL || "http://127.0.0.1:8545", chainId: 31337 },
  },
};
