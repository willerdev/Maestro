# MinimumDepositVault — deploy & connect

## Audit

See `docs/blockchain-contract-audit.md`.

## Contract

- Source: `contracts/src/MinimumDepositVault.sol`
- Tests: `contracts/test/MinimumDepositVault.t.sol` (`forge test`)
- ABI: `backend/app/contracts/MinimumDepositVault.json`
- Deploy script: `contracts/script/DeployMinimumDepositVault.s.sol`

## Local Anvil (already used in development)

| Field | Value |
|---|---|
| Network | `anvil-local` (chain id **31337**) |
| Vault | `0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512` |
| Mock token | `0x5FbDB2315678afecb367f032d93F642f64180aa3` |
| Vault deploy tx | `0xc5c5c2b36aad6b8c5e58af0e87ce669e7aa03e9fd0c43ee03f99ef2758f40b34` |
| Token deploy tx | `0x0e25691bd2dea2ac3e9193f7606b05906e411d986d265fc6158ffbabd3341578` |
| Min deposit | 2000 × 10^6 units |

**This is not a public testnet or mainnet deployment.** Do not label it production.

## Public testnet / mainnet

1. Choose network (recommend Sepolia testnet first).
2. Set `TOKEN_ADDRESS` to the **official** stablecoin for that chain (Ethereum mainnet USDT `0xdAC17F958D2ee523a2206206994597C13D831ec7`). Never trust a token by symbol alone.
3. Export `DEPLOYER_PRIVATE_KEY` from a secure store (never commit).
4. Run:

```bash
cd contracts
TOKEN_ADDRESS=0x... TOKEN_DECIMALS=6 DEPLOYER_PRIVATE_KEY=0x... \
  forge script script/DeployMinimumDepositVault.s.sol:DeployMinimumDepositVault \
  --rpc-url "$BLOCKCHAIN_RPC_URL" --broadcast --verify
```

5. Put the printed address into app env (`CONTRACT_ADDRESS`, `CHAIN_ID`, `BLOCKCHAIN_RPC_URL`, `EXPLORER_URL`, `BLOCKCHAIN_VAULT_ENABLED=true`).
6. Run Alembic `0031_blockchain_vault`.
7. Restart API so the vault monitor thread starts.

## App env

See `.env.example` for `BLOCKCHAIN_*` / `CONTRACT_ADDRESS` / `TOKEN_*`.

## API

- `GET /api/v1/contracts/overview` — on-chain stats + indexed counts
- `GET /api/v1/contracts/status`
- `GET /api/v1/contracts/transactions|deposits|withdrawals`
- `GET /api/v1/contracts/balance/{wallet}`
- `POST /api/v1/contracts/deposit/prepare`
- `POST /api/v1/contracts/withdraw/prepare`
- `POST /api/v1/contracts/transactions/verify`
- `POST /api/v1/contracts/sync` (admin)

When `BLOCKCHAIN_REPLACE_LEGACY=true` and the vault is enabled, legacy ledger fund/cancel/withdraw returns 409.
