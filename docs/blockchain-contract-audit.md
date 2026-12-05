# Blockchain Contract Audit (Maestro)

Date: 2026-12-05 (Africa/Kampala context). Scope: existing “Blockchain contracts” product before MinimumDepositVault.

## What currently exists

| Area | Reality |
|---|---|
| Product surface | Desk `/contracts`, mobile contract fund/topup/withdraw, accounts with `connection_method=blockchain` |
| Money movement into contracts | **Internal ledger**: debit `asset_transfers` (`direction=contract`, `status=hold`) |
| Yield | **Simulated** working-day profit in `contract_yield.py` + hourly `accrue_all` |
| On-chain code | **None** (no Solidity, no ABI, no vault address) |
| RPC | Read-only public mainnet `eth_call` balanceOf probe (`connectors/blockchain.py`) |
| Cash on-ramp | USDT **TRC20 via NOWPayments**, not an EVM vault |
| DB | `contract_settings`, `contract_stakes`, `contract_yields`, `contract_topups`, `extra_wallets` |

## What needs replacing

- Ledger-only `fund_contract` / `withdraw_contract` / cancel+yield accrual as the source of contract balances
- Generic per-user “paste any contract address” probe as the primary contract model
- Fabricated yield and “held” balances that are not backed by on-chain token custody

## What can be reused

- Auth, roles, desk nav `/contracts`, mobile shell
- Account + ExtraWallets UX for capturing a public EVM wallet
- NOWPayments TRC20 wallet for unrelated USDT products (Project Coin / withdrawals)
- API router layout under `/api/v1/contracts/*`

## What needs upgrading

- Add `MinimumDepositVault` (Solidity), ABI, deploy scripts
- Configurable RPC / chain id / vault + official token addresses via env
- Web3.py integration, event indexer, checkpointed sync
- Desk dashboard driven by on-chain reads + indexed events
- Migrations for indexed blockchain transactions

## Network status

- No Maestro vault deployed yet at audit time.
- EVM probes used Ethereum / BNB / Polygon **mainnet** public RPCs (read-only).
- Production vault network is chosen at deploy time; testnet first, then mainnet only after review.
