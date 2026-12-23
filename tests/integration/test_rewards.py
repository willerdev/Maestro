from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text

PASSWORD = "Sup3rSecret12"
WALLET = "TQQT6kXxuvdbkW9thqQiTQobDno7sUFy7J"
CUSTOMER = "TCustomerWalletAddress1234567890AB"
NOW = datetime.now(timezone.utc)


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _db():
    from app.core.database import SessionLocal

    return SessionLocal()


@pytest.fixture
def desk(client):
    from app.api.v1 import rewards as routes
    from app.services.rewards import evidence

    routes._limiter.reset()
    evidence._chain_cache.clear()
    made = client.post(
        "/api/v1/auth/register",
        json={"email": "owner@rewards.example", "password": PASSWORD, "full_name": "Owner", "organization_name": "Rewards"},
    )
    assert made.status_code == 200, made.text
    admin = _headers(made.json()["access_token"])
    people = {}
    for name in ("ada", "ben"):
        created = client.post(
            "/api/v1/users", headers=admin, json={"email": f"{name}@rewards.example", "password": PASSWORD, "full_name": name.title(), "role": "TRADER"}
        )
        assert created.status_code == 200, created.text
        login = client.post("/api/v1/auth/login", json={"email": f"{name}@rewards.example", "password": PASSWORD}).json()
        people[name] = SimpleNamespace(id=UUID(login["user"]["id"]) if "user" in login else None, headers=_headers(login["access_token"]))
    from app.models.entities import User

    with _db() as db:
        for name, person in people.items():
            row = db.scalar(select(User).where(User.email == f"{name}@rewards.example"))
            person.id, person.org = row.id, row.organization_id
    client.cookies.clear()
    assert client.get("/api/v1/admin/rewards/settings", headers=admin).status_code == 200
    return SimpleNamespace(client=client, admin=admin, ada=people["ada"], ben=people["ben"], org=people["ada"].org)


def _live(desk, *, start=NOW - timedelta(days=1000), history=False, **values):
    from app.models.reward_entities import RewardSettings

    with _db() as db:
        row = db.scalar(select(RewardSettings).where(RewardSettings.organization_id == desk.org))
        row.enabled, row.starts_at, row.include_history = True, start, history
        for name, value in values.items():
            setattr(row, name, value)
        db.commit()


def _tick(lookup=None, now=None):
    from app.services.rewards.engine import tick

    with _db() as db:
        count = tick(db, lookup=lookup or (lambda _hash: {}), now=now)
        db.commit()
        return count


def _ledger(user_id):
    from app.models.reward_entities import RewardTransaction

    with _db() as db:
        return list(db.scalars(select(RewardTransaction).where(RewardTransaction.user_id == user_id).order_by(RewardTransaction.created_at)))


def _earned(user_id):
    return {row.source_key.rsplit(f":{user_id}", 1)[0]: row.points for row in _ledger(user_id) if row.kind == "earn"}


def _transfer(desk, user_id, **values):
    from app.models.entities import AssetTransfer

    data = {"direction": "deposit", "status": "posted", "currency": "usdttrc20", "amount": Decimal("100"), "address": WALLET, "created_at": NOW}
    with _db() as db:
        row = AssetTransfer(organization_id=desk.org, user_id=user_id, **{**data, **values})
        db.add(row)
        db.commit()
        return row.id


def _payment(desk, order_id, status="paid", purpose="deposit"):
    from app.models.entities import CryptoPayment

    with _db() as db:
        db.add(
            CryptoPayment(
                organization_id=desk.org, provider="nowpayments", order_id=order_id, purpose=purpose, price_amount=Decimal("100"), price_currency="usd", status=status
            )
        )
        db.commit()


def _chain(**changes):
    info = {
        "confirmed": True,
        "contract_ret": "SUCCESS",
        "block": 123,
        "token": "USDT",
        "to_address": WALLET,
        "from_address": CUSTOMER,
        "amount": "100",
    }
    return lambda tx_hash: {**info, "tx_hash": tx_hash, **changes}


def _grant(desk, user_id, points, tier="BRONZE"):
    from app.models.entities import User
    from app.models.reward_entities import RewardAccount
    from app.services.rewards import ledger

    with _db() as db:
        ledger.post(db, db.get(User, user_id), kind="adjust", points=points, source_key=f"test:{uuid4()}", description="Test points")
        db.scalar(select(RewardAccount).where(RewardAccount.user_id == user_id)).tier_code = tier
        db.commit()


def _item(desk, **values):
    data = {"code": f"item-{uuid4().hex[:8]}", "name": "Course", "points": 300, "cost_cents": 0, "active": True, **values}
    body = desk.client.post("/api/v1/admin/rewards/catalog", headers=desk.admin, json=data)
    assert body.status_code == 200, body.text
    return body.json()["id"]


def _redeem(desk, person, item_id, key=None):
    return desk.client.post("/api/v1/rewards/redeem", headers=person.headers, json={"item_id": item_id, "request_key": key or uuid4().hex})


def _fund(desk, cents, monthly=1_000_000):
    body = desk.client.post(
        "/api/v1/admin/rewards/allocations",
        headers=desk.admin,
        json={"amount_cents": cents, "source_kind": "promotional_budget", "source_ref": "PROMO-2026-01"},
    )
    assert body.status_code == 200, body.text
    assert desk.client.post("/api/v1/admin/rewards/settings", headers=desk.admin, json={"monthly_budget_cents": monthly}).status_code == 200


# --- off by default, permissions ---------------------------------------------------------------


def test_off_by_default_hides_the_module_and_awards_nothing(desk):
    assert desk.client.get("/api/v1/auth/me", headers=desk.ada.headers).json()["rewards"] == {"visible": False}
    for path in ("overview", "membership", "missions", "catalog", "loyalty-journey", "points-history", "lessons"):
        assert desk.client.get(f"/api/v1/rewards/{path}", headers=desk.ada.headers).status_code == 404
    _transfer(desk, desk.ada.id, order_id="A1")
    _payment(desk, "A1")
    assert _tick() == 0
    assert _ledger(desk.ada.id) == []


def test_switching_on_needs_every_gate(desk, monkeypatch):
    refused = desk.client.post("/api/v1/admin/rewards/settings", headers=desk.admin, json={"enabled": True})
    assert refused.status_code == 409
    assert "budget" in refused.json()["detail"]
    from app.services.rewards import admin

    monkeypatch.setattr(admin, "launch_gates", lambda db, settings: [{"label": "x", "passed": True}])
    on = desk.client.post("/api/v1/admin/rewards/settings", headers=desk.admin, json={"enabled": True})
    assert on.status_code == 200 and on.json()["enabled"] and on.json()["starts_at"]
    assert desk.client.get("/api/v1/auth/me", headers=desk.ada.headers).json()["rewards"] == {"visible": True}
    monkeypatch.undo()
    off = desk.client.post("/api/v1/admin/rewards/settings", headers=desk.admin, json={"enabled": False})
    assert off.status_code == 200 and off.json()["enabled"] is False


def test_gates_catch_calculated_returns_and_unproven_payouts(desk):
    from app.models.entities import InvestorDesk

    def gate(code):
        body = desk.client.get("/api/v1/admin/rewards/settings", headers=desk.admin).json()
        return next(row for row in body["gates"] if row["code"] == code)

    assert gate("returns")["passed"] and gate("payouts")["passed"]
    assert not gate("database")["passed"] and not gate("budget")["passed"]
    with _db() as db:
        db.add(InvestorDesk(organization_id=desk.org, user_id=desk.ada.id, funded_amount=Decimal("50")))
        db.commit()
    _transfer(desk, desk.ada.id, direction="withdraw", note="Approved")
    _transfer(desk, desk.ada.id, direction="withdraw", provider_id="investor_fund")
    assert not gate("returns")["passed"]
    assert gate("payouts")["detail"].endswith("hash: 1.")


def test_members_cannot_reach_admin_routes_or_set_their_own_points(desk):
    _live(desk)
    client, headers = desk.client, desk.ada.headers
    for path in ("settings", "users", "analytics", "rules", "missions", "catalog", "transactions", "redemptions", "allocations", "reconciliation", "dry-run", "export/users"):
        assert client.get(f"/api/v1/admin/rewards/{path}", headers=headers).status_code == 403, path
    adjust = {"user_id": str(desk.ada.id), "points": 500, "reason": "please", "request_key": uuid4().hex}
    assert client.post("/api/v1/admin/rewards/adjustments", headers=headers, json=adjust).status_code == 403
    assert client.post("/api/v1/rewards/redeem", headers=headers, json={"item_id": str(uuid4()), "request_key": uuid4().hex, "points": 1}).status_code == 422
    assert client.get("/api/v1/rewards/overview").status_code == 401
    assert _ledger(desk.ada.id) == []


# --- earning -----------------------------------------------------------------------------------


def test_first_deposit_pays_once_from_a_finished_provider_payment(desk):
    _live(desk)
    for order in ("D1", "D2"):
        _transfer(desk, desk.ada.id, order_id=order)
        _payment(desk, order)
    assert _tick() == 1
    assert _tick() == 0
    assert _earned(desk.ada.id) == {"rule:first_deposit": 150}


def test_internal_credits_and_unfinished_payments_are_not_deposits(desk):
    _live(desk)
    for provider in ("bonus", "earnings", "manual_deposit", "flash_yield", "contract_yield", "trading_profit", ""):
        _transfer(desk, desk.ada.id, provider_id=provider, note="Confirmed")
    _transfer(desk, desk.ada.id, note="Operating expense from ben@rewards.example")
    _transfer(desk, desk.ada.id, order_id="W1", status="pending")
    _payment(desk, "W1", status="waiting")
    _transfer(desk, desk.ada.id, order_id="W2", status="failed")
    _payment(desk, "W2")
    _tick()
    assert _earned(desk.ada.id) == {}


def test_on_chain_deposit_needs_a_confirmed_usdt_transfer_to_our_wallet(desk, monkeypatch):
    from app.services import payment_service
    from app.services.rewards import evidence

    monkeypatch.setattr(payment_service, "public_deposit_address", lambda db, org: WALLET)
    _live(desk)
    _transfer(desk, desk.ada.id, provider_id="a" * 64)
    for bad in ({"contract_ret": "REVERT"}, {"to_address": CUSTOMER}, {"token": "FAKE"}, {"confirmed": False}, {"block": ""}, {"from_address": WALLET}):
        evidence._chain_cache.clear()
        _tick(_chain(**bad))
        assert _earned(desk.ada.id) == {}, bad
    evidence._chain_cache.clear()
    _tick(_chain())
    assert _earned(desk.ada.id) == {"rule:first_deposit": 150}


def test_one_chain_payment_claimed_by_two_logins_pays_neither(desk, monkeypatch):
    from app.services import payment_service

    monkeypatch.setattr(payment_service, "public_deposit_address", lambda db, org: WALLET)
    _live(desk)
    for person in (desk.ada, desk.ben):
        _transfer(desk, person.id, provider_id="b" * 64)
    _tick(_chain())
    assert _earned(desk.ada.id) == {} and _earned(desk.ben.id) == {}
    report = desk.client.get("/api/v1/admin/rewards/reconciliation", headers=desk.admin).json()
    assert report["shared_deposit_hashes"] == [{"tx_hash": "b" * 64, "logins": 2}]


def test_withdrawal_marked_complete_is_not_enough(desk):
    _live(desk)
    _transfer(desk, desk.ada.id, direction="withdraw", note="Approved", address=CUSTOMER)
    _transfer(desk, desk.ada.id, direction="withdraw", provider_id="investor_fund")
    _tick()
    assert _earned(desk.ada.id) == {}
    _transfer(desk, desk.ada.id, direction="withdraw", provider_id="5012345678")
    _tick()
    assert _earned(desk.ada.id) == {"rule:first_withdrawal": 50}


def test_admin_can_prove_a_withdrawal_on_chain_without_editing_it(desk, monkeypatch):
    from app.models.entities import AssetTransfer
    from app.services import tronscan_service

    _live(desk)
    transfer = _transfer(desk, desk.ada.id, direction="withdraw", note="Approved", address=CUSTOMER)

    def prove(**changes):
        monkeypatch.setattr(tronscan_service, "lookup_transaction", _chain(to_address=CUSTOMER, from_address=WALLET, amount="99", **changes))
        return desk.client.post("/api/v1/admin/rewards/payout-proofs", headers=desk.admin, json={"transfer_id": str(transfer), "tx_hash": "c" * 64})

    assert prove(contract_ret="REVERT").status_code == 400
    monkeypatch.setattr(tronscan_service, "lookup_transaction", _chain(to_address=WALLET, amount="99"))
    body = {"transfer_id": str(transfer), "tx_hash": "c" * 64}
    assert desk.client.post("/api/v1/admin/rewards/payout-proofs", headers=desk.admin, json=body).status_code == 400
    monkeypatch.setattr(tronscan_service, "lookup_transaction", _chain(to_address=CUSTOMER, amount="20"))
    assert desk.client.post("/api/v1/admin/rewards/payout-proofs", headers=desk.admin, json=body).status_code == 400
    assert prove().status_code == 200
    assert prove().status_code == 409
    _tick()
    assert _earned(desk.ada.id) == {"rule:first_withdrawal": 50}
    with _db() as db:
        row = db.get(AssetTransfer, transfer)
        assert (row.status, row.provider_id, row.note, row.amount) == ("posted", "", "Approved", Decimal("100"))


def _bot(desk, user_id, days, *, magic=77, trade_magic=77, method="metaapi", status="active"):
    from app.models.entities import Account, AccountGrant, ClosedTrade, Strategy, StrategyAccount

    with _db() as db:
        account = Account(organization_id=desk.org, display_name="Bot", account_number=uuid4().hex[:8], connection_method=method, status="connected")
        plan = Strategy(organization_id=desk.org, name=uuid4().hex[:8], magic_number=magic, status=status)
        db.add_all([account, plan])
        db.flush()
        db.add_all([AccountGrant(account_id=account.id, user_id=user_id), StrategyAccount(strategy_id=plan.id, account_id=account.id)])
        for day in range(days):
            for copy in range(3):
                db.add(
                    ClosedTrade(
                        account_id=account.id, ticket=f"{day}-{copy}", symbol="EURUSD", side="buy", volume=Decimal("1"), entry_price=Decimal("1"),
                        close_price=Decimal("1"), profit=Decimal("500"), magic_number=trade_magic, open_time=NOW - timedelta(days=30 - day),
                    )
                )
        db.commit()


def test_bot_reward_counts_separate_days_not_trades(desk):
    _live(desk)
    _bot(desk, desk.ada.id, 6)
    _bot(desk, desk.ben.id, 7)
    _tick()
    assert "rule:bot_seven_days" not in _earned(desk.ada.id)
    assert _earned(desk.ben.id)["rule:bot_seven_days"] == 100


@pytest.mark.parametrize("values", [{"trade_magic": 5}, {"method": "webhook"}, {"status": "paused"}, {"magic": None}])
def test_manual_unverified_or_disabled_bot_activity_earns_nothing(desk, values):
    _live(desk)
    _bot(desk, desk.ada.id, 10, **values)
    _tick()
    assert _earned(desk.ada.id) == {}


def test_products_with_calculated_returns_earn_nothing(desk):
    from app.models.chain_entities import ContractStake
    from app.models.entities import Account, AccountGrant, FlashYieldPosition, InvestorDayResult, InvestorDesk, User

    _live(desk)
    with _db() as db:
        plan = InvestorDesk(organization_id=desk.org, user_id=desk.ada.id, status="active", funded_amount=Decimal("9000"))
        account = Account(organization_id=desk.org, display_name="Contract", account_number="C1", connection_method="blockchain", status="connected")
        db.add_all([plan, account])
        db.flush()
        db.add(AccountGrant(account_id=account.id, user_id=desk.ada.id))
        db.add(InvestorDayResult(desk_id=plan.id, user_id=desk.ada.id, as_of=date.today(), realized_pnl=Decimal("990"), status="confirmed", source="investor"))
        db.add(FlashYieldPosition(organization_id=desk.org, user_id=desk.ada.id, principal=Decimal("5000"), ends_at=NOW + timedelta(days=2)))
        db.add(
            ContractStake(
                organization_id=desk.org, user_id=desk.ada.id, account_id=account.id, principal=Decimal("5000"), status="hold", last_yield_on=date.today(),
            )
        )
        db.get(User, desk.ada.id).investment_project = True
        db.commit()
    _tick()
    assert _earned(desk.ada.id) == {}


def test_second_service_and_security_and_lesson_rules(desk):
    from app.models.entities import MfaFactor, Organization

    _live(desk)
    _bot(desk, desk.ada.id, 1)
    _transfer(desk, desk.ada.id, order_id="S1")
    _payment(desk, "S1")
    with _db() as db:
        db.get(Organization, desk.org).setup_completed_at = NOW
        db.add(MfaFactor(user_id=desk.ada.id, enabled=True, secret_ciphertext=b"x", secret_nonce=b"y"))
        db.add(MfaFactor(user_id=desk.ben.id, enabled=False, secret_ciphertext=b"x", secret_nonce=b"y"))
        db.commit()
    lessons = desk.client.get("/api/v1/rewards/lessons", headers=desk.ada.headers).json()["lessons"]
    assert all("answer" not in question for lesson in lessons for question in lesson["questions"])
    url = "/api/v1/rewards/lessons/risk-basics/answers"
    assert desk.client.post(url, headers=desk.ada.headers, json={"answers": [0, 1, 0]}).json()["passed"] is False
    assert "rule:education_module" not in _earned(desk.ada.id)
    assert desk.client.post(url, headers=desk.ada.headers, json={"answers": [1, 0, 2]}).json()["passed"] is True
    assert desk.client.post(url, headers=desk.ada.headers, json={"answers": [1, 0, 2]}).json()["passed"] is True
    _tick()
    rules = {key: value for key, value in _earned(desk.ada.id).items() if key.startswith("rule:")}
    assert rules == {"rule:first_deposit": 150, "rule:second_service": 200, "rule:account_verification": 100, "rule:education_module": 100}
    assert _earned(desk.ben.id) == {}


# --- tenure, milestones, tiers -----------------------------------------------------------------


def _age(user_id, days, active_windows):
    from app.models.entities import Session as AuthSession
    from app.models.entities import User

    with _db() as db:
        start = NOW - timedelta(days=days)
        db.get(User, user_id).created_at = start
        for row in db.scalars(select(AuthSession).where(AuthSession.user_id == user_id)):
            row.created_at = start - timedelta(days=1)
        for index in active_windows:
            db.add(AuthSession(user_id=user_id, refresh_token_hash=uuid4().hex, expires_at=NOW + timedelta(days=9), created_at=start + timedelta(days=index * 30, hours=1)))
        db.commit()


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (29, {}),
        (31, {"milestone:30": 200}),
        (91, {"milestone:30": 200, "milestone:90": 500}),
        (181, {"milestone:30": 200, "milestone:90": 500, "milestone:180": 1200}),
        (366, {"milestone:30": 200, "milestone:90": 500, "milestone:180": 1200, "milestone:365": 3000}),
        (731, {"milestone:30": 200, "milestone:90": 500, "milestone:180": 1200, "milestone:365": 3000, "milestone:730": 5000}),
    ],
)
def test_milestones_pay_the_configured_points_once(desk, days, expected):
    _live(desk)
    _age(desk.ada.id, days, range(days // 30 + 1))
    _tick(now=NOW)
    _tick(now=NOW)
    assert {key: value for key, value in _earned(desk.ada.id).items() if key.startswith("milestone")} == expected


def test_a_quiet_period_pauses_tenure_without_resetting_it():
    from app.services.rewards.evidence import Evidence, tenure

    start = NOW - timedelta(days=125)
    active = [Evidence(start + timedelta(days=offset), "", "session") for offset in (1, 2, 95, 121)]
    days, reached = tenure(start, active, NOW)
    assert days == 65
    assert reached(30) == start + timedelta(days=30)
    assert reached(60) == start + timedelta(days=120)
    assert reached(90) is None


def test_tier_rises_and_is_kept_after_withdrawing_everything(desk):
    _live(desk)
    _age(desk.ada.id, 91, range(4))
    _transfer(desk, desk.ada.id, order_id="T1")
    _payment(desk, "T1")
    _bot(desk, desk.ada.id, 7)
    _tick(now=NOW)
    # 200 + 500 + 150 + 100 + 200, and the monthly bot mission may also count.
    tier = desk.client.get("/api/v1/rewards/membership", headers=desk.ada.headers).json()
    assert tier["tier"]["code"] == "GOLD"
    assert tier["next_tier"]["code"] == "PLATINUM"
    _transfer(desk, desk.ada.id, direction="withdraw", provider_id="600001", amount=Decimal("100"))
    _tick(now=NOW)
    assert desk.client.get("/api/v1/rewards/membership", headers=desk.ada.headers).json()["tier"]["code"] == "GOLD"


def test_a_large_deposit_earns_and_ranks_the_same_as_a_small_one(desk):
    _live(desk)
    for person, amount in ((desk.ada, "10"), (desk.ben, "250000")):
        _transfer(desk, person.id, order_id=f"Z{amount}", amount=Decimal(amount))
        _payment(desk, f"Z{amount}")
    _tick()
    assert _earned(desk.ada.id) == _earned(desk.ben.id) == {"rule:first_deposit": 150}


def test_activity_before_launch_pays_only_after_history_is_approved(desk):
    _live(desk, start=NOW + timedelta(hours=1))
    _age(desk.ada.id, 91, range(4))
    _transfer(desk, desk.ada.id, order_id="H1")
    _payment(desk, "H1")
    _tick(now=NOW)
    assert _earned(desk.ada.id) == {}
    report = desk.client.get("/api/v1/admin/rewards/dry-run", headers=desk.admin).json()
    ada = next(row for row in report["people"] if row["email"].startswith("ada"))
    assert (ada["due_points"], ada["history_points"]) == (0, 850)
    assert _earned(desk.ada.id) == {}
    _live(desk, start=NOW + timedelta(hours=1), history=True)
    _tick(now=NOW)
    assert sum(value for key, value in _earned(desk.ada.id).items() if not key.startswith("mission")) == 850


# --- missions ----------------------------------------------------------------------------------


def _mission(desk, **values):
    data = {"name": "Mission", "metric": "active_days", "target": 1, "period": "daily", "points": 10, "status": "active", **values}
    return desk.client.post("/api/v1/admin/rewards/missions", headers=desk.admin, json=data)


def test_mission_tracks_progress_pays_once_a_period_and_keeps_history(desk):
    from app.services.rewards.engine import period_window

    _live(desk)
    mission = _mission(desk).json()["id"]
    _tick()
    _tick()
    mine = [row for row in _ledger(desk.ada.id) if row.source_key.startswith(f"mission:{mission}")]
    assert [row.points for row in mine] == [10]
    body = desk.client.get("/api/v1/rewards/missions", headers=desk.ada.headers).json()
    card = next(row for row in body["active"] if row["id"] == mission)
    assert card["completed"] and card["paid"] and card["progress"] == 1 and card["ends_at"]
    assert any(row["points"] == 10 for row in body["history"])
    assert period_window("weekly", datetime(2027, 1, 1, tzinfo=timezone.utc))[0] == "2026-W53"
    assert period_window("monthly", datetime(2026, 12, 23, tzinfo=timezone.utc))[2] == datetime(2027, 1, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("metric", ["deposit_amount", "trade_count", "volume", "profit", "first_deposit", "first_withdrawal", "referrals"])
def test_missions_that_push_money_or_trading_are_refused(desk, metric):
    assert _mission(desk, metric=metric).status_code == 400


def test_paused_expired_and_higher_tier_missions_do_not_pay(desk):
    _live(desk)
    past = (NOW - timedelta(days=1)).isoformat()
    ids = [
        _mission(desk, status="paused").json()["id"],
        _mission(desk, status="expired").json()["id"],
        _mission(desk, ends_at=past).json()["id"],
        _mission(desk, min_tier="GOLD").json()["id"],
    ]
    _tick()
    assert not [row for row in _ledger(desk.ada.id) if any(mission in row.source_key for mission in ids)]


def test_campaign_points_stop_at_the_budget(desk):
    _live(desk)
    campaign = desk.client.post(
        "/api/v1/admin/rewards/campaigns", headers=desk.admin, json={"name": "Launch", "status": "active", "budget_points": 15}
    ).json()["id"]
    _mission(desk, campaign_id=campaign)
    _tick()
    paid = [row for person in (desk.ada, desk.ben) for row in _ledger(person.id) if str(row.campaign_id) == campaign]
    assert len(paid) == 1


# --- store -------------------------------------------------------------------------------------


def test_redeem_deducts_once_and_refund_returns_points(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 1000)
    item = _item(desk, stock=5)
    first = _redeem(desk, desk.ada, item, key="same-request")
    again = _redeem(desk, desk.ada, item, key="same-request")
    assert first.status_code == 200, first.text
    assert first.json()["voucher_code"] == again.json()["voucher_code"]
    overview = desk.client.get("/api/v1/rewards/overview", headers=desk.ada.headers).json()
    assert (overview["balance"], overview["lifetime_earned"], overview["lifetime_redeemed"]) == (700, 1000, 300)
    url = f"/api/v1/admin/rewards/redemptions/{first.json()['id']}"
    assert desk.client.post(f"{url}/fulfil", headers=desk.admin, json={}).status_code == 400
    done = desk.client.post(f"{url}/fulfil", headers=desk.admin, json={"note": "Course link sent"}).json()
    assert done["status"] == "fulfilled" and done["expires_at"]
    assert desk.client.post(f"{url}/cancel", headers=desk.admin, json={"note": "Link was broken"}).status_code == 200
    assert desk.client.post(f"{url}/cancel", headers=desk.admin, json={"note": "Link was broken"}).status_code == 409
    overview = desk.client.get("/api/v1/rewards/overview", headers=desk.ada.headers).json()
    assert (overview["balance"], overview["lifetime_redeemed"]) == (1000, 0)
    assert desk.client.get("/api/v1/admin/rewards/reconciliation", headers=desk.admin).json()["balance_drift"] == []


def test_redeem_refuses_what_is_not_allowed(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 350)
    soon, ago = (NOW + timedelta(days=1)).isoformat(), (NOW - timedelta(days=1)).isoformat()
    for values in ({"points": 351}, {"active": False}, {"stock": 0}, {"min_tier": "GOLD"}, {"expires_at": ago}, {"starts_at": soon}, {"cost_cents": 1}):
        refused = _redeem(desk, desk.ada, _item(desk, **values))
        assert refused.status_code == 409, values
    once = _item(desk, points=10)
    assert _redeem(desk, desk.ada, once).status_code == 200
    assert _redeem(desk, desk.ada, once).status_code == 409
    assert _redeem(desk, desk.ada, str(uuid4())).status_code == 404


def _at_once(desk, calls):
    from app.models.entities import User
    from app.services.rewards.common import RewardError
    from app.services.rewards.store import redeem

    def run(call):
        user_id, item_id, key = call
        with _db() as db:
            try:
                redeem(db, db.get(User, user_id), ["TRADER"], UUID(item_id), key, "")
                db.commit()
                return "ok"
            except RewardError as exc:
                db.rollback()
                return exc.detail

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(run, calls))


def test_concurrent_redemptions_cannot_overspend_points(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 1000)
    item = _item(desk, points=300, per_user_limit=0)
    results = _at_once(desk, [(desk.ada.id, item, uuid4().hex) for _ in range(12)])
    assert results.count("ok") == 3
    assert sum(row.points for row in _ledger(desk.ada.id)) == 100


def test_concurrent_repeats_of_one_request_charge_once(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 1000)
    item = _item(desk, points=300, per_user_limit=0)
    assert _at_once(desk, [(desk.ada.id, item, "double-click")] * 10).count("ok") == 10
    assert sum(row.points for row in _ledger(desk.ada.id)) == 700


def test_concurrent_redemptions_cannot_oversell_stock_or_budget(desk):
    _live(desk)
    for person in (desk.ada, desk.ben):
        _grant(desk, person.id, 10_000)
    people = [desk.ada.id, desk.ben.id]
    scarce = _item(desk, points=10, stock=3, per_user_limit=0)
    assert _at_once(desk, [(people[n % 2], scarce, uuid4().hex) for n in range(12)]).count("ok") == 3
    _fund(desk, 2500)
    costly = _item(desk, points=10, cost_cents=1000, per_user_limit=0)
    assert _at_once(desk, [(people[n % 2], costly, uuid4().hex) for n in range(12)]).count("ok") == 2
    budget = desk.client.get("/api/v1/admin/rewards/analytics", headers=desk.admin).json()["budget"]
    assert (budget["allocated_cents"], budget["outstanding_cents"], budget["available_cents"]) == (2500, 2000, 500)


def test_monthly_budget_caps_spending(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 1000)
    _fund(desk, 100_000, monthly=1500)
    item = _item(desk, points=10, cost_cents=1000, per_user_limit=0)
    assert _redeem(desk, desk.ada, item).status_code == 200
    assert _redeem(desk, desk.ada, item).status_code == 409


def test_budget_accepts_only_named_sources_and_never_strands_issued_rewards(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 1000)
    _fund(desk, 1000)
    url = "/api/v1/admin/rewards/allocations"
    for source in ("customer_deposits", "investment_principal", "unrealized_returns"):
        assert desk.client.post(url, headers=desk.admin, json={"amount_cents": 1, "source_kind": source, "source_ref": "REF-1"}).status_code == 400
    assert _redeem(desk, desk.ada, _item(desk, points=10, cost_cents=800)).status_code == 200
    back = {"amount_cents": -300, "source_kind": "promotional_budget", "source_ref": "PROMO-2026-01"}
    assert desk.client.post(url, headers=desk.admin, json=back).status_code == 409


def test_rewards_never_touch_the_wallet(desk):
    from app.models.entities import AssetTransfer, LedgerJournal

    _live(desk)
    _transfer(desk, desk.ada.id, order_id="N1")
    _payment(desk, "N1")

    def wallet():
        with _db() as db:
            rows = [(row.id, row.status, row.amount, row.note, row.provider_id) for row in db.scalars(select(AssetTransfer).order_by(AssetTransfer.id))]
            return rows, len(db.scalars(select(LedgerJournal)).all())

    before = wallet()
    _tick()
    _grant(desk, desk.ada.id, 500)
    done = _redeem(desk, desk.ada, _item(desk)).json()
    desk.client.post(f"/api/v1/admin/rewards/redemptions/{done['id']}/cancel", headers=desk.admin, json={"note": "Test refund"})
    assert wallet() == before


# --- administration ----------------------------------------------------------------------------


def test_adjust_reverse_and_suspend_need_reasons_and_leave_an_audit_trail(desk):
    from app.models.entities import AuditLog

    _live(desk)
    client, admin = desk.client, desk.admin
    url = "/api/v1/admin/rewards/adjustments"
    body = {"user_id": str(desk.ada.id), "points": 400, "reason": "Goodwill for outage", "request_key": "adjust-0001"}
    assert client.post(url, headers=admin, json={**body, "reason": ""}).status_code == 400
    made = client.post(url, headers=admin, json=body)
    assert made.status_code == 200, made.text
    assert client.post(url, headers=admin, json=body).status_code == 409
    assert client.post(url, headers=admin, json={**body, "points": -401, "request_key": "adjust-0002"}).status_code == 400
    undo = f"/api/v1/admin/rewards/transactions/{made.json()['id']}/reverse"
    assert client.post(undo, headers=admin, json={"reason": "Wrong person"}).status_code == 200
    assert client.post(undo, headers=admin, json={"reason": "Wrong person"}).status_code == 409
    assert sum(row.points for row in _ledger(desk.ada.id)) == 0

    hold = f"/api/v1/admin/rewards/users/{desk.ada.id}/suspension"
    assert client.post(hold, headers=admin, json={"suspended": True, "reason": "Shared deposit hash"}).status_code == 200
    _transfer(desk, desk.ada.id, order_id="P1")
    _payment(desk, "P1")
    _grant(desk, desk.ada.id, 1000)
    _tick()
    assert _earned(desk.ada.id) == {}
    assert _redeem(desk, desk.ada, _item(desk)).status_code == 409
    assert client.post(hold, headers=admin, json={"suspended": False, "reason": "Checked and cleared"}).status_code == 200
    _tick()
    assert _earned(desk.ada.id)["rule:first_deposit"] == 150
    with _db() as db:
        actions = set(db.scalars(select(AuditLog.action)))
    assert {"reward_adjusted", "reward_reversed", "reward_suspended", "reward_restored"} <= actions


def test_staff_cannot_earn_or_be_given_points(desk):
    from app.models.entities import User

    _live(desk)
    with _db() as db:
        owner = db.scalar(select(User.id).where(User.email == "owner@rewards.example"))
    _transfer(desk, owner, order_id="O1")
    _payment(desk, "O1")
    _tick()
    assert _ledger(owner) == []
    body = {"user_id": str(owner), "points": 10, "reason": "For me please", "request_key": "adjust-self"}
    assert desk.client.post("/api/v1/admin/rewards/adjustments", headers=desk.admin, json=body).status_code == 403


def test_edited_rule_values_apply_and_identifiers_are_fixed(desk):
    _live(desk)
    rules = desk.client.get("/api/v1/admin/rewards/rules", headers=desk.admin).json()["rules"]
    rule = next(row for row in rules if row["code"] == "first_deposit")
    fields = {key: rule[key] for key in ("id", "code", "name", "description", "metric", "threshold", "points", "active")}
    url = "/api/v1/admin/rewards/rules"
    assert desk.client.post(url, headers=desk.admin, json={**fields, "points": 175}).status_code == 200
    assert desk.client.post(url, headers=desk.admin, json={**fields, "points": 1.5}).status_code == 422
    assert desk.client.post(url, headers=desk.admin, json={**fields, "code": "first_deposit_2"}).status_code == 400
    assert desk.client.post(url, headers=desk.admin, json={**fields, "metric": "deposit_amount"}).status_code == 400
    _transfer(desk, desk.ada.id, order_id="E1")
    _payment(desk, "E1")
    _tick()
    assert _earned(desk.ada.id) == {"rule:first_deposit": 175}


def test_reversed_deposit_is_reported(desk):
    from app.models.entities import AssetTransfer

    _live(desk)
    transfer = _transfer(desk, desk.ada.id, order_id="R1")
    _payment(desk, "R1")
    _tick()
    with _db() as db:
        db.get(AssetTransfer, transfer).status = "failed"
        db.commit()
    report = desk.client.get("/api/v1/admin/rewards/reconciliation", headers=desk.admin).json()
    assert [row["now"] for row in report["awards_without_source"]] == ["failed"]


def test_ledger_rows_cannot_be_changed_or_deleted(desk):
    _live(desk)
    _grant(desk, desk.ada.id, 100)
    for statement in ("UPDATE reward_transactions SET points = 999999", "DELETE FROM reward_transactions"):
        with _db() as db, pytest.raises(Exception, match="immutable"):
            db.execute(text(statement))


def test_export_defuses_spreadsheet_formulas(desk):
    from app.models.entities import User

    _live(desk)
    _grant(desk, desk.ada.id, 1000)
    item = _item(desk, name="=HYPERLINK(1)")
    assert _redeem(desk, desk.ada, item).status_code == 200
    out = desk.client.get("/api/v1/admin/rewards/export/redemptions", headers=desk.admin)
    assert out.headers["content-type"].startswith("text/csv")
    assert "'=HYPERLINK(1)" in out.text
    with _db() as db:
        assert db.scalar(select(User.email).where(User.id == desk.ada.id)) in out.text


def test_redeem_is_rate_limited(desk):
    _live(desk)
    codes = [_redeem(desk, desk.ada, str(uuid4())).status_code for _ in range(12)]
    assert codes[:10] == [404] * 10 and codes[10:] == [429, 429]


def test_processor_is_quiet_on_a_database_without_the_migration(desk):
    from app.models.reward_entities import REWARD_TABLES

    with _db() as db:
        for model in reversed(REWARD_TABLES):
            db.execute(text(f"DROP TABLE IF EXISTS {model.__tablename__} CASCADE"))
        db.commit()
    assert _tick() == 0
    assert desk.client.get("/api/v1/auth/me", headers=desk.ada.headers).json()["rewards"] == {"visible": False}
    assert desk.client.get("/api/v1/admin/rewards/settings", headers=desk.admin).status_code == 503
