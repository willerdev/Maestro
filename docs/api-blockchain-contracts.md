# Contracts API (MinimumDepositVault)

Auth: existing session / JWT. Permissions: `accounts.read` / `accounts.write` / `users.manage` as noted.

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/api/v1/contracts` | accounts.read | Alias of overview |
| GET | `/api/v1/contracts/overview` | accounts.read | On-chain stats + indexed counts |
| GET | `/api/v1/contracts/status` | accounts.read | Live RPC health + balances |
| GET | `/api/v1/contracts/transactions` | accounts.read | Indexed events |
| GET | `/api/v1/contracts/deposits` | accounts.read | Deposit events |
| GET | `/api/v1/contracts/withdrawals` | accounts.read | Withdrawal events |
| GET | `/api/v1/contracts/balance/{wallet}` | accounts.read | `getUserBalance` + token wallet balance |
| GET | `/api/v1/contracts/user/{user_id}` | accounts.read (self) / users.manage | Linked wallets + txs |
| POST | `/api/v1/contracts/deposit/prepare` | accounts.write | Calldata for approve + deposit |
| POST | `/api/v1/contracts/withdraw/prepare` | accounts.write | Calldata for withdraw |
| POST | `/api/v1/contracts/transactions/verify` | accounts.write | Receipt check + ingest |
| POST | `/api/v1/contracts/sync` | users.manage | Force event sync |
| GET | `/api/v1/contracts/desk` | accounts.read | Legacy desk + `vault` object |

Legacy `POST /contracts/fund` and stake cancel/withdraw return **409** when the vault is enabled and `BLOCKCHAIN_REPLACE_LEGACY=true`.
