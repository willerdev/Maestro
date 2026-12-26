from datetime import datetime, timezone
from decimal import Decimal


def _auth(client, email="investor-desk@tradeguard.example"):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Sup3rSecret12", "full_name": "Ada", "organization_name": "Investor Desk"},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _seed_mt5(email: str, *, account_number: str = "88001", with_loss: bool = True):
    from app.core.database import SessionLocal
    from app.models.entities import Account, AccountGrant, AccountState, ClosedTrade, User
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email))
        account = Account(
            organization_id=user.organization_id,
            display_name="Investor MT5",
            broker="Qamar",
            server="Qamar-Live",
            account_number=account_number,
            connection_method="metaapi",
            status="connected",
            last_sync_at=datetime.now(timezone.utc),
        )
        db.add(account)
        db.flush()
        db.add(AccountGrant(account_id=account.id, user_id=user.id))
        db.add(AccountState(account_id=account.id, balance=Decimal("1000"), equity=Decimal("1000"), stale=False))
        if with_loss:
            db.add(
                ClosedTrade(
                    account_id=account.id,
                    ticket="1",
                    symbol="EURUSD",
                    side="buy",
                    volume=Decimal("0.10"),
                    entry_price=Decimal("1.1"),
                    close_price=Decimal("1.2"),
                    profit=Decimal("-12.50"),
                    swap=Decimal("0"),
                    commission=Decimal("-0.50"),
                    close_time=datetime.now(timezone.utc),
                )
            )
        db.commit()
        return str(account.id), str(user.id)
    finally:
        db.close()


def test_investor_results_include_losses_and_withdrawals_take_eight_percent(client):
    token = _auth(client)
    headers = _headers(token)
    account_id, _user_id = _seed_mt5("investor-desk@tradeguard.example")

    empty = client.get("/api/v1/investor-desk", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["opted_in"] is False
    assert "24 hours" in empty.json()["disclosure"]
    assert "10%" in empty.json()["disclosure"]
    assert "12%" in empty.json()["disclosure"]
    assert "admin" not in empty.json()["disclosure"].lower()

    opted = client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    assert opted.status_code == 200, opted.text
    linked = client.post("/api/v1/investor-desk/link", headers=headers, json={"account_id": account_id})
    assert linked.status_code == 200, linked.text
    assert linked.json()["status"] == "linked"
    funded = client.post("/api/v1/investor-desk/funded", headers=headers, json={"amount": "200"})
    assert funded.status_code == 200, funded.text
    body = client.get("/api/v1/investor-desk", headers=headers).json()
    assert body["today_status"] == "confirmed"
    assert Decimal(body["today_pnl"]) == Decimal("-13.00")
    assert Decimal(body["funded_amount"]) == Decimal("1000.00")
    assert Decimal(body["settled_balance"]) == Decimal("987.00")

    quote = client.get("/api/v1/investor-desk/withdrawals/quote?amount=100", headers=headers)
    assert quote.status_code == 200, quote.text
    assert quote.json()["fee"] == "8.00"
    assert quote.json()["net"] == "92.00"
    rounded = client.get("/api/v1/investor-desk/withdrawals/quote?amount=10.01", headers=headers)
    assert rounded.json()["fee"] == "0.80"
    assert rounded.json()["net"] == "9.21"

    requested = client.post("/api/v1/investor-desk/withdrawals", headers=headers, json={"amount": "100"})
    assert requested.status_code == 200, requested.text
    withdrawal_id = requested.json()["id"]
    again = client.post("/api/v1/investor-desk/withdrawals", headers=headers, json={"amount": "10"})
    assert again.status_code == 409

    settled = client.post(
        f"/api/v1/investor-desk/withdrawals/{withdrawal_id}/settle",
        headers=headers,
        json={"settlement_ref": "QAMAR-1"},
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["status"] == "settled"
    duplicate = client.post(
        f"/api/v1/investor-desk/withdrawals/{withdrawal_id}/settle",
        headers=headers,
        json={"settlement_ref": "QAMAR-1"},
    )
    assert duplicate.status_code == 200
    wallet = client.get("/api/v1/assets", headers=headers)
    assert wallet.status_code == 200, wallet.text
    usdt = next(row for row in wallet.json()["balances"] if "usdt" in row["currency"])
    assert Decimal(usdt["available"]) == Decimal("92")


def test_live_qamar_signup_stays_closed_until_verified(client, monkeypatch):
    token = _auth(client, email="investor-closed@tradeguard.example")
    headers = _headers(token)
    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "synthetic"})
    blocked = client.post("/api/v1/investor-desk/signup", headers=headers)
    assert blocked.status_code == 409


def test_admin_sees_investor_enrollments_and_can_mark_account_created(client):
    token = _auth(client, email="investor-admin-list@tradeguard.example")
    headers = _headers(token)
    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    listed = client.get("/api/v1/investor-desk/enrollments", headers=headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()["enrollments"]
    match = next(row for row in rows if row["email"] == "investor-admin-list@tradeguard.example")
    assert match["needs_account"] is True
    marked = client.post(
        f"/api/v1/investor-desk/enrollments/{match['user_id']}/account",
        headers=headers,
        json={"broker_ref": "QAMAR-MANUAL-1"},
    )
    assert marked.status_code == 200, marked.text
    again = client.get("/api/v1/investor-desk/enrollments", headers=headers).json()["enrollments"]
    saved = next(row for row in again if row["email"] == "investor-admin-list@tradeguard.example")
    assert saved["broker_ref"] == "QAMAR-MANUAL-1"
    assert saved["account_created"] is True

    created = client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": "investor-trader-list@tradeguard.example", "password": "Sup3rSecret12", "full_name": "Trader", "role": "TRADER"},
    )
    assert created.status_code == 200, created.text
    login = client.post("/api/v1/auth/login", json={"email": "investor-trader-list@tradeguard.example", "password": "Sup3rSecret12"})
    blocked = client.get("/api/v1/investor-desk/enrollments", headers=_headers(login.json()["access_token"]))
    assert blocked.status_code == 403


def test_funded_investor_earns_after_twenty_four_hours_without_qamar(client):
    token = _auth(client, email="investor-earn@tradeguard.example")
    headers = _headers(token)
    from datetime import timedelta

    from app.core.database import SessionLocal
    from app.models.entities import AssetTransfer, InvestorDesk, User
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "investor-earn@tradeguard.example"))
        db.add(
            AssetTransfer(
                organization_id=user.organization_id,
                user_id=user.id,
                currency="usdttrc20",
                direction="deposit",
                amount=Decimal("100"),
                status="posted",
                provider_id="manual_deposit",
                note="Confirmed",
                order_id="DEP100EARN",
            )
        )
        db.commit()
    finally:
        db.close()

    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    funded = client.post("/api/v1/investor-desk/fund", headers=headers, json={"amount": "100"})
    assert funded.status_code == 200, funded.text
    waiting = client.get("/api/v1/investor-desk", headers=headers).json()
    assert waiting["status"] == "funded"
    assert waiting["earning_active"] is False
    assert waiting["today_status"] == "pending"
    assert Decimal(waiting["settled_balance"]) == Decimal("100.00")

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "investor-earn@tradeguard.example"))
        desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user.id))
        desk.funded_at = datetime.now(timezone.utc) - timedelta(hours=25)
        db.commit()
    finally:
        db.close()

    earned = client.get("/api/v1/investor-desk", headers=headers).json()
    assert earned["earning_active"] is True
    assert earned["today_status"] == "confirmed"
    pnl = Decimal(earned["today_pnl"])
    assert pnl > 0
    assert Decimal(earned["settled_balance"]) > Decimal("100.00")
    signup = client.post("/api/v1/investor-desk/signup", headers=headers)
    assert signup.status_code == 409


def test_investor_real_market_orders_wait_for_a_session(client, monkeypatch):
    token = _auth(client, email="investor-session@tradeguard.example")
    headers = _headers(token)
    account_id, _user_id = _seed_mt5("investor-session@tradeguard.example")
    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    client.post("/api/v1/investor-desk/link", headers=headers, json={"account_id": account_id})
    monkeypatch.setattr("app.services.investor_desk_service.session_status", lambda moment=None: {"real_market_open": False, "open": []})
    blocked = client.post(
        f"/api/v1/accounts/{account_id}/orders",
        headers=headers,
        json={"action": "open", "symbol": "EURUSD", "side": "buy", "volume": "0.01"},
    )
    assert blocked.status_code == 400
    assert "Asian, London, or New York" in blocked.json()["detail"]


def test_zero_return_day_is_confirmed_and_other_logins_stay_isolated(client):
    token = _auth(client, email="investor-zero@tradeguard.example")
    headers = _headers(token)
    account_id, _user_id = _seed_mt5("investor-zero@tradeguard.example", with_loss=False)
    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    client.post("/api/v1/investor-desk/link", headers=headers, json={"account_id": account_id})
    body = client.get("/api/v1/investor-desk", headers=headers).json()
    assert body["today_status"] == "confirmed"
    assert Decimal(body["today_pnl"]) == Decimal("0.00")

    created = client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": "investor-trader@tradeguard.example", "password": "Sup3rSecret12", "full_name": "Trader", "role": "TRADER"},
    )
    assert created.status_code == 200, created.text
    login = client.post("/api/v1/auth/login", json={"email": "investor-trader@tradeguard.example", "password": "Sup3rSecret12"})
    assert login.status_code == 200, login.text
    other = _headers(login.json()["access_token"])
    isolated = client.get("/api/v1/investor-desk", headers=other)
    assert isolated.status_code == 200, isolated.text
    assert isolated.json()["opted_in"] is False
    stolen = client.post("/api/v1/investor-desk/link", headers=other, json={"account_id": account_id})
    assert stolen.status_code in {400, 403, 404}


def test_wallet_deposit_can_fund_investor_and_stay_in_history(client):
    token = _auth(client, email="investor-fund@tradeguard.example")
    headers = _headers(token)
    from app.core.database import SessionLocal
    from app.models.entities import AssetTransfer, User
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "investor-fund@tradeguard.example"))
        db.add(
            AssetTransfer(
                organization_id=user.organization_id,
                user_id=user.id,
                currency="usdttrc20",
                direction="deposit",
                amount=Decimal("50"),
                status="posted",
                provider_id="manual_deposit",
                note="Confirmed",
                order_id="DEP50TEST",
            )
        )
        db.commit()
    finally:
        db.close()

    before = client.get("/api/v1/assets", headers=headers).json()
    assert any(row["direction"] == "deposit" and Decimal(row["amount"]) == Decimal("50") for row in before["transfers"])
    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    funded = client.post("/api/v1/investor-desk/fund", headers=headers, json={"amount": "50"})
    assert funded.status_code == 200, funded.text
    assert Decimal(funded.json()["funded_amount"]) == Decimal("50.00")
    assert funded.json()["status"] == "funded"
    after = client.get("/api/v1/assets", headers=headers).json()
    assert any(row["direction"] == "deposit" and Decimal(row["amount"]) == Decimal("50") for row in after["transfers"])
    assert any(row["note"] == "Investor funding" and Decimal(row["amount"]) == Decimal("50") for row in after["transfers"])
    usdt = next((row for row in after["balances"] if "usdt" in row["currency"]), {"available": "0"})
    assert Decimal(usdt["available"]) == Decimal("0")


def test_live_settlement_stays_closed_until_verified(client, monkeypatch):
    token = _auth(client, email="investor-settle-closed@tradeguard.example")
    headers = _headers(token)
    account_id, _user_id = _seed_mt5("investor-settle-closed@tradeguard.example")
    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    client.post("/api/v1/investor-desk/link", headers=headers, json={"account_id": account_id})
    requested = client.post("/api/v1/investor-desk/withdrawals", headers=headers, json={"amount": "100"})
    assert requested.status_code == 200, requested.text

    class Live:
        environment = "production"
        qamar_settlement_verified = False
        qamar_onboarding_verified = False
        qamar_signup_url = ""

    monkeypatch.setattr("app.services.investor_desk_service.get_settings", lambda: Live())
    blocked = client.post(
        f"/api/v1/investor-desk/withdrawals/{requested.json()['id']}/settle",
        headers=headers,
        json={"settlement_ref": "QAMAR-LIVE"},
    )
    assert blocked.status_code == 409


def test_investor_desk_can_use_a_fixed_daily_rate(client):
    token = _auth(client, email="investor-fixed-rate@tradeguard.example")
    headers = _headers(token)
    from datetime import timedelta

    from app.core.database import SessionLocal
    from app.models.entities import AssetTransfer, InvestorDesk, User
    from sqlalchemy import select

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "investor-fixed-rate@tradeguard.example"))
        db.add(
            AssetTransfer(
                organization_id=user.organization_id,
                user_id=user.id,
                currency="usdttrc20",
                direction="deposit",
                amount=Decimal("100"),
                status="posted",
                provider_id="manual_deposit",
                note="Confirmed",
                order_id="DEP100FIXED",
            )
        )
        db.commit()
    finally:
        db.close()

    client.post("/api/v1/investor-desk/consent", headers=headers, json={"accepted": True, "market_mode": "real"})
    funded = client.post("/api/v1/investor-desk/fund", headers=headers, json={"amount": "100"})
    assert funded.status_code == 200, funded.text

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "investor-fixed-rate@tradeguard.example"))
        desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user.id))
        desk.daily_rate_bps = 500
        desk.funded_at = datetime.now(timezone.utc) - timedelta(hours=25)
        db.commit()
    finally:
        db.close()

    earned = client.get("/api/v1/investor-desk", headers=headers).json()
    assert earned["earning_active"] is True
    assert earned["daily_rate"] == "5%"
    assert "5%" in earned["disclosure"]
    assert "10%" not in earned["disclosure"]
    assert Decimal(earned["today_pnl"]) == Decimal("5.00")
    assert Decimal(earned["settled_balance"]) == Decimal("105.00")

