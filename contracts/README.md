# Maestro MinimumDepositVault

```bash
forge install
forge test
# local deploy (Anvil must be running)
export DEPLOYER_PRIVATE_KEY=0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80
forge script script/DeployMinimumDepositVault.s.sol:DeployMinimumDepositVault --rpc-url http://127.0.0.1:8545 --broadcast
```

Public testnet/mainnet: see `../docs/blockchain-vault-deploy.md`. Never commit deployer keys.
