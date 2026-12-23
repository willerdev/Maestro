# Maestro Rewards

Maestro Rewards is a points programme inside the existing desk, phone app, and API. Points are not money. They cannot be withdrawn, and they never change a wallet balance.

The module ships switched off. Customers see it only after an administrator turns it on. Turning it on is refused until every launch gate passes.

## What earns points

Points come from verified activity, not from how much someone deposits, holds, or earns.

| Activity | What counts as proof |
| --- | --- |
| Security verification | Setup finished and the authenticator app is on. This is not KYC. |
| First deposit | A finished provider payment, or a transaction hash confirmed on chain. Admin credits and internal transfers do not count. |
| First withdrawal | A finished provider payout, or a transaction hash an administrator records and the chain confirms. A withdrawal marked completed is not enough on its own. |
| Trading bot days | Separate days with real broker activity on an enabled strategy or copy link. |
| Second service | A second eligible Maestro service. Investor, Flash Yield, Contracts, and the Investment project do not count while their returns are calculated by the app. |
| Lessons | A short lesson and a quiz marked on the server. |
| Tenure | Days since the account was created, with at least one sign-in in each 30-day window. No balance is required. |

Deposit size, capital, profit, trade count, and volume are not reward metrics. A mission cannot be built on them. Withdrawing money never lowers a tier.

Starting point values, five tiers, five loyalty milestones, missions, lessons, and store items are seeded the first time an organization opens Rewards. Administrators can edit them.

## How awards are posted

A background loop runs about once a minute. It reads existing records and posts points. Deposit and withdrawal code is not hooked.

Each award has a source key. The ledger accepts one row per organization and source key, so a second pass cannot pay the same award twice. Ledger rows are append-only. A mistake is corrected with a reversal, and the original row stays.

The processor does nothing while Rewards is off, and nothing on a database that does not yet have the rewards tables. A Postgres advisory lock keeps the pass to one worker.

History from before the start date is not paid unless an administrator approves it. A dry run shows what would be paid.

## Store and budget

A member redeems in one transaction: the account row is locked, eligibility and limits are checked, points are deducted, and a voucher is issued. A repeated request key cannot charge twice.

Monthly and campaign budgets start at 0. An item with a cash cost stays unavailable until an administrator records a funded allocation and its source. Vouchers go to an administrator fulfilment queue. Points never become withdrawable money.

## Screens and API

Members use `/rewards` on the desk and Maestro Rewards on the phone. The phone menu item stays hidden until `GET /api/v1/auth/me` reports `rewards.visible`.

Administrators use `/rewards-admin` for launch checks, members, redemptions, rules, levels, missions, the store, campaigns, budget, the ledger, and reconciliation.

Member routes are under `/api/v1/rewards`. Administrator routes are under `/api/v1/admin/rewards`. Staff can preview their own empty account before launch. Members receive "not available" until Rewards is on.

Permissions:

- `rewards.read` — see Rewards
- `rewards.manage` — change configuration
- `rewards.adjust` — adjustments, reversals, and suspensions, each with a reason

SUPER_ADMIN and ADMIN run the programme and do not collect points from it.

## Fraud controls

- Awards need the evidence above. A posted wallet row is not treated as a deposit or a payout by itself.
- Investor, Flash Yield, Contracts, and the Investment project earn no points and no tier credit while their returns are calculated by the app.
- The points ledger cannot be updated or deleted.
- Redemption is rate-limited.
- An administrator can suspend a member. Points stay, and earning stops.
- Reconciliation compares account balances with the ledger.

## Launch gates

Rewards cannot be switched on while any of these is open:

1. Customer money is in Investor, Flash Yield, Contracts, or the Investment project, whose returns are calculated by the app.
2. A completed withdrawal has no payout ID, transaction hash, or recorded payout proof. Moving wallet money into Investor is not a payout.
3. The API still accepts a login token whose signature does not verify, or the administrator has not confirmed that every API host uses the same signing secret.
4. No backup reference is recorded, or the database revision is below the rewards migration.
5. No funded allocation and monthly budget are recorded.

There is no override. Switching Rewards off is always allowed. Balances, vouchers, and history stay.

## Deployment

Migration `0040_rewards` only adds tables. Its downgrade drops those tables and the ledger guard.

The live phone database is stamped with a revision that is not in this repository, so `alembic upgrade head` cannot be the way those tables are created there. Create the rewards tables on that database directly, and leave the existing stamp unchanged. The API already treats missing rewards tables as Rewards being unavailable, so login keeps working if the new code starts before the tables exist.

After the API and the desk are deployed, publish the phone build that contains the Rewards screen. The screen stays hidden until Rewards is on.
