from __future__ import annotations

from decimal import Decimal, InvalidOperation
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.payments import (
    PaymentProviderError,
    canonical_status,
    connector_for,
    cryptomus_signature_matches,
    nowpayments_signature_matches,
)
from app.core.config import get_settings
from app.core.encryption import decrypt_json, encrypt_json
from app.domain.audit import write_audit
from app.models.entities import CryptoPayment, PaymentProviderConfig, User

PURPOSES = {"subscription", "deposit", "other", "mining_upgrade"}


class PaymentError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def public_deposit_address(db: Session, organization_id) -> str:
    """Return only the public USDT TRC20 deposit address. Never include wallet secrets."""
    row = _config(db, organization_id)
    stored: dict = {}
    if row is not None:
        try:
            opened = decrypt_json(row.secret_nonce, row.secret_ciphertext)
            if isinstance(opened, dict):
                stored = opened
        except Exception:
            stored = {}
    return _deposit_address_from(stored)


def provider_status(db: Session, organization_id) -> dict:
    row = _config(db, organization_id)
    if row is None:
        return {"configured": False, "provider": "", "wallet": "", "sandbox": False, "enabled": False, "callback_url": ""}
    wallet = _wallet_kind(row)
    return {
        "configured": True,
        "provider": row.provider,
        "wallet": wallet,
        "sandbox": row.sandbox,
        "enabled": row.enabled,
        "callback_url": "" if wallet == "hosted" else _callback_url(row),
    }


def save_provider(
    db: Session,
    user: User,
    payload: dict,
    ip: str,
    *,
    client: httpx.Client | None = None,
) -> dict:
    wallet = str(payload.get("wallet") or "external").strip().lower()
    if wallet not in {"hosted", "external"}:
        raise PaymentError(400, "Choose the default self-hosted wallet or an external wallet")
    provider = "nowpayments" if wallet == "hosted" else str(payload.get("provider") or "").strip().lower()
    connector = connector_for(provider)
    if connector is None:
        raise PaymentError(400, "Choose Cryptomus for an external wallet")
    existing = _config(db, user.organization_id)
    previous: dict = {}
    if existing is not None:
        try:
            previous = decrypt_json(existing.secret_nonce, existing.secret_ciphertext)
        except Exception:
            previous = {}
    if wallet == "hosted":
        incoming = dict(payload.get("credentials") or {})
        sandbox = False
        if str(incoming.get("api_key") or "").strip():
            credentials = _merge_hosted_credentials({**previous, **incoming})
            probe_live = bool(credentials.get("api_key"))
        else:
            credentials, probe_live = _hosted_save_plan()
            credentials = _merge_hosted_credentials({**previous, **credentials, **incoming})
            if not str(credentials.get("api_key") or "").strip() and str(previous.get("api_key") or "").strip():
                credentials["api_key"] = str(previous.get("api_key") or "")
                credentials["api_url"] = str(previous.get("api_url") or credentials.get("api_url") or "")
                credentials["ipn_secret"] = str(previous.get("ipn_secret") or credentials.get("ipn_secret") or "")
                credentials["payout_email"] = str(previous.get("payout_email") or credentials.get("payout_email") or "")
                credentials["payout_password"] = previous.get("payout_password") or credentials.get("payout_password") or ""
                probe_live = bool(credentials.get("api_key"))
        if probe_live and credentials.get("ipn_secret") and credentials.get("payout_email") and credentials.get("payout_password"):
            probed = connector.probe(credentials, sandbox=sandbox, client=client)
            if not probed["ok"]:
                raise PaymentError(400, "The default self-hosted wallet is not ready.")
    else:
        credentials = dict(payload.get("credentials") or {})
        sandbox = bool(payload.get("sandbox"))
        if provider == "cryptomus":
            sandbox = False
        probed = connector.probe(credentials, sandbox=sandbox, client=client)
        if not probed["ok"]:
            raise PaymentError(400, _public_wallet_detail(probed["detail"]) if provider == "nowpayments" else probed["detail"])
    stored = _public_credentials(provider, credentials)
    stored["hosted"] = wallet == "hosted"
    nonce, ciphertext = encrypt_json(stored)
    row = existing
    before = None if row is None else {"provider": row.provider, "sandbox": row.sandbox, "enabled": row.enabled}
    if row is None:
        row = PaymentProviderConfig(
            organization_id=user.organization_id,
            provider=provider,
            sandbox=sandbox,
            enabled=True,
            secret_nonce=nonce,
            secret_ciphertext=ciphertext,
        )
        db.add(row)
    else:
        row.provider = provider
        row.sandbox = sandbox
        row.enabled = True
        row.secret_nonce = nonce
        row.secret_ciphertext = ciphertext
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="payment_provider_saved",
        entity_type="payment_provider",
        entity_id=str(row.id),
        before=before,
        after={"provider": provider, "sandbox": sandbox, "enabled": True},
        ip_address=ip,
    )
    return provider_status(db, user.organization_id)


def create_payment(
    db: Session,
    user: User,
    payload: dict,
    ip: str,
    *,
    client: httpx.Client | None = None,
    amount_scale: Decimal = Decimal("0.01"),
) -> dict:
    row = _config(db, user.organization_id)
    if row is None or not row.enabled:
        raise PaymentError(400, "Connect a payment wallet before requesting a crypto payment")
    amount = _amount(payload.get("price_amount"), amount_scale)
    currency = str(payload.get("price_currency") or "USD").strip().upper()
    if len(currency) < 2 or len(currency) > 20:
        raise PaymentError(400, "Enter a price currency")
    pay_currency = str(payload.get("pay_currency") or "").strip()
    purpose = str(payload.get("purpose") or "deposit").strip().lower()
    if purpose not in PURPOSES:
        raise PaymentError(400, "Purpose must be subscription, deposit, mining_upgrade, or other")
    description = str(payload.get("description") or "").strip()[:240]
    order_id = uuid4().hex
    connector = connector_for(row.provider)
    credentials = _credentials_for(row)
    created: dict | None = None
    if str(credentials.get("api_key") or "").strip():
        try:
            created = connector.create_payment(
                credentials,
                sandbox=row.sandbox,
                price_amount=amount,
                price_currency=currency,
                pay_currency=pay_currency,
                order_id=order_id,
                description=description,
                callback_url=_callback_url(row),
                client=client,
            )
        except PaymentProviderError as exc:
            created = _static_deposit_payment(
                credentials,
                amount=amount,
                pay_currency=pay_currency,
                order_id=order_id,
                reason=exc.detail,
            )
            if created is None:
                raise PaymentError(exc.status, _public_wallet_detail(exc.detail)) from exc
        except Exception as exc:
            created = _static_deposit_payment(
                credentials,
                amount=amount,
                pay_currency=pay_currency,
                order_id=order_id,
                reason=str(exc),
            )
            if created is None:
                raise PaymentError(502, "The default wallet did not answer. Try again.") from exc
    else:
        created = _static_deposit_payment(
            credentials,
            amount=amount,
            pay_currency=pay_currency,
            order_id=order_id,
            reason="static",
        )
        if created is None:
            raise PaymentError(400, "The default wallet cannot create a USDT TRC20 address yet.")
    if not str(created.get("pay_address") or "").strip():
        fallback = _static_deposit_payment(
            credentials,
            amount=amount,
            pay_currency=pay_currency,
            order_id=order_id,
            reason="missing_address",
        )
        if fallback is not None:
            created = fallback
    if not str(created.get("pay_address") or "").strip() and not str(created.get("invoice_url") or "").strip():
        raise PaymentError(502, "The default wallet did not return a deposit address")
    status = canonical_status(row.provider, created["provider_status"])
    if status == "paid":
        status = "confirming"
    payment = CryptoPayment(
        organization_id=user.organization_id,
        provider=row.provider,
        order_id=order_id,
        purpose=purpose,
        description=description,
        price_amount=amount,
        price_currency=currency,
        pay_currency=str(created.get("pay_currency") or pay_currency),
        pay_amount=_optional_amount(created.get("pay_amount")),
        pay_address=str(created.get("pay_address") or ""),
        invoice_url=str(created.get("invoice_url") or ""),
        provider_payment_id=str(created.get("provider_payment_id") or ""),
        provider_status=str(created.get("provider_status") or ""),
        status=status,
    )
    db.add(payment)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="crypto_payment_requested",
        entity_type="crypto_payment",
        entity_id=str(payment.id),
        after={"provider": row.provider, "order_id": order_id, "status": status, "purpose": purpose, "price_amount": str(amount), "price_currency": currency},
        ip_address=ip,
    )
    return _payment_payload(payment)


def list_payments(db: Session, organization_id) -> list[dict]:
    rows = db.scalars(
        select(CryptoPayment).where(CryptoPayment.organization_id == organization_id).order_by(CryptoPayment.created_at.desc())
    ).all()
    return [_payment_payload(row) for row in rows]


def apply_nowpayments_ipn(db: Session, organization_id, body: dict, signature: str) -> dict:
    row = _config(db, organization_id)
    if row is None or row.provider != "nowpayments" or not row.enabled:
        raise PaymentError(404, "Payment provider is not configured")
    try:
        credentials = _credentials_for(row)
    except PaymentError as exc:
        raise PaymentError(exc.status, exc.detail) from exc
    if not nowpayments_signature_matches(body, str(credentials.get("ipn_secret") or ""), signature):
        raise PaymentError(401, "Payment notification signature did not match")
    order_id = str(body.get("order_id") or "")
    if order_id:
        result = _apply_provider_update(db, row, order_id, str(body.get("payment_status") or ""), body)
        from app.services.asset_service import settle_asset_deposit

        settle_asset_deposit(db, row.organization_id, order_id, result["status"], body)
        from app.services.mining_plan_service import settle_mining_upgrade

        settle_mining_upgrade(db, row.organization_id, order_id, result["status"], body)
        return result
    from app.services.asset_service import settle_asset_payout

    settled = settle_asset_payout(db, row.organization_id, body)
    if settled is None:
        return {"status": "ignored", "reason": "unknown_order"}
    return settled


def apply_cryptomus_ipn(db: Session, organization_id, body: dict) -> dict:
    row = _config(db, organization_id)
    if row is None or row.provider != "cryptomus" or not row.enabled:
        raise PaymentError(404, "Payment provider is not configured")
    try:
        credentials = decrypt_json(row.secret_nonce, row.secret_ciphertext)
    except Exception as exc:
        raise PaymentError(400, "The payment wallet secrets could not be opened") from exc
    if not cryptomus_signature_matches(body, str(credentials.get("api_key") or ""), str(body.get("sign") or "")):
        raise PaymentError(401, "Payment notification signature did not match")
    result = _apply_provider_update(db, row, str(body.get("order_id") or ""), str(body.get("status") or body.get("payment_status") or ""), body)
    from app.services.mining_plan_service import settle_mining_upgrade

    settle_mining_upgrade(db, row.organization_id, str(body.get("order_id") or ""), result["status"], body)
    return result


def _apply_provider_update(db: Session, config: PaymentProviderConfig, order_id: str, raw_status: str, body: dict) -> dict:
    payment = db.scalar(
        select(CryptoPayment).where(CryptoPayment.organization_id == config.organization_id, CryptoPayment.order_id == order_id)
    )
    if payment is None:
        write_audit(
            db,
            organization_id=config.organization_id,
            actor_type="payment_provider",
            action="crypto_payment_unknown",
            entity_type="payment_provider",
            entity_id=str(config.id),
            after={"order_id": order_id, "provider_status": raw_status},
        )
        return {"status": "ignored", "reason": "unknown_order"}
    mapped = canonical_status(config.provider, raw_status)
    if mapped == "pending":
        mapped = payment.status
    before = payment.status
    payment.provider_status = raw_status
    payment.status = mapped
    address = body.get("pay_address") or body.get("address") or body.get("from")
    if address:
        payment.pay_address = str(address)
    pay_amount = body.get("pay_amount") or body.get("payer_amount") or body.get("payment_amount")
    parsed = _optional_amount(pay_amount)
    if parsed is not None:
        payment.pay_amount = parsed
    pay_currency = body.get("pay_currency") or body.get("payer_currency")
    if pay_currency:
        payment.pay_currency = str(pay_currency)
    provider_id = body.get("payment_id") or body.get("uuid")
    if provider_id:
        payment.provider_payment_id = str(provider_id)
    if before != payment.status:
        write_audit(
            db,
            organization_id=config.organization_id,
            actor_type="payment_provider",
            action="crypto_payment_updated",
            entity_type="crypto_payment",
            entity_id=str(payment.id),
            before={"status": before},
            after={"status": payment.status, "provider_status": raw_status},
        )
    return {"status": payment.status, "order_id": payment.order_id}


def _config(db: Session, organization_id) -> PaymentProviderConfig | None:
    return db.scalar(select(PaymentProviderConfig).where(PaymentProviderConfig.organization_id == organization_id))


def _callback_url(row: PaymentProviderConfig) -> str:
    base = get_settings().public_base_url.rstrip("/")
    return f"{base}/api/v1/payments/ipn/{row.provider}/{row.organization_id}"


def _hosted_save_plan() -> tuple[dict, bool]:
    settings = get_settings()
    if _hosted_wallet_ready():
        return _hosted_nowpayments_credentials(), True
    return {
        "api_key": "",
        "api_url": (settings.nowpayments_api_url or "https://api.nowpayments.io/v1").strip().rstrip("/"),
        "ipn_secret": "",
        "payout_email": "",
        "payout_password": "",
        "deposit_address": str(settings.deposit_trc20_address or "").strip(),
    }, False


def _hosted_wallet_ready() -> bool:
    settings = get_settings()
    return all(
        (
            settings.nowpayments_api_key.strip(),
            settings.nowpayments_ipn_secret.strip(),
            settings.nowpayments_payout_email.strip(),
            settings.nowpayments_payout_password,
        )
    )


def _hosted_deposit_credentials(stored: dict | None = None) -> dict:
    settings = get_settings()
    stored = stored if isinstance(stored, dict) else {}
    api_key = str(stored.get("api_key") or settings.nowpayments_api_key or "").strip()
    if not api_key:
        raise PaymentError(400, "The default wallet cannot create a USDT TRC20 address yet.")
    return {
        "api_key": api_key,
        "api_url": str(stored.get("api_url") or settings.nowpayments_api_url or "https://api.nowpayments.io/v1").strip().rstrip("/"),
        "ipn_secret": str(stored.get("ipn_secret") or settings.nowpayments_ipn_secret or "").strip(),
        "payout_email": str(stored.get("payout_email") or settings.nowpayments_payout_email or "").strip(),
        "payout_password": stored.get("payout_password") or settings.nowpayments_payout_password,
        "deposit_address": str(stored.get("deposit_address") or settings.deposit_trc20_address or "").strip(),
    }


def _credentials_for(row: PaymentProviderConfig) -> dict:
    """Read wallet secrets. If the sealed blob cannot be opened, fall back to hosted env keys."""
    try:
        credentials = decrypt_json(row.secret_nonce, row.secret_ciphertext)
    except Exception:
        credentials = {"hosted": True}
    if not isinstance(credentials, dict):
        credentials = {"hosted": True}
    if credentials.get("hosted") or not str(credentials.get("api_key") or "").strip():
        try:
            return {**_hosted_deposit_credentials(credentials), "hosted": True}
        except PaymentError:
            address = _deposit_address_from(credentials)
            if address:
                return {
                    "api_key": "",
                    "api_url": "",
                    "ipn_secret": "",
                    "payout_email": "",
                    "payout_password": "",
                    "deposit_address": address,
                    "hosted": True,
                }
            raise
    if "deposit_address" not in credentials:
        credentials = {**credentials, "deposit_address": _deposit_address_from(credentials)}
    return credentials


def _deposit_address_from(credentials: dict | None = None) -> str:
    settings = get_settings()
    stored = credentials if isinstance(credentials, dict) else {}
    for key in ("deposit_address", "pay_address", "trc20_address", "address"):
        value = str(stored.get(key) or "").strip()
        if value:
            return value
    return str(settings.deposit_trc20_address or "").strip()


def _static_deposit_payment(
    credentials: dict,
    *,
    amount: Decimal,
    pay_currency: str,
    order_id: str,
    reason: str = "",
) -> dict | None:
    address = _deposit_address_from(credentials)
    if not address:
        return None
    pay = (pay_currency or "usdttrc20").lower()
    if pay in {"usdt", "trc20"}:
        pay = "usdttrc20"
    return {
        "provider_payment_id": f"static-{order_id[:16]}",
        "invoice_url": "",
        "pay_address": address,
        "pay_amount": amount,
        "pay_currency": pay,
        "provider_status": "waiting",
        "detail": reason,
    }


def _merge_hosted_credentials(incoming: dict) -> dict:
    current = _hosted_save_plan()[0]
    merged = dict(current)
    for key in ("api_key", "api_url", "ipn_secret", "payout_email", "payout_password", "public_key", "deposit_address"):
        value = incoming.get(key)
        if value not in (None, ""):
            merged[key] = value
    if not merged.get("deposit_address"):
        merged["deposit_address"] = str(get_settings().deposit_trc20_address or "").strip()
    return merged


def _hosted_nowpayments_credentials() -> dict:
    credentials = _hosted_deposit_credentials()
    if not credentials["ipn_secret"] or not credentials["payout_email"] or not credentials["payout_password"]:
        raise PaymentError(400, "The default wallet cannot send a payout yet.")
    return credentials


def _public_wallet_detail(detail: str) -> str:
    text = str(detail or "").strip()
    if not text:
        return "The payment wallet rejected the request"
    return text.replace("NOWPayments", "The default wallet").replace("nowpayments.io", "the wallet")


def _wallet_kind(row: PaymentProviderConfig) -> str:
    try:
        stored = decrypt_json(row.secret_nonce, row.secret_ciphertext)
    except Exception:
        return "external"
    return "hosted" if stored.get("hosted") else "external"


def _public_credentials(provider: str, credentials: dict) -> dict:
    deposit_address = str(credentials.get("deposit_address") or get_settings().deposit_trc20_address or "").strip()
    if provider == "nowpayments":
        return {
            "api_key": str(credentials.get("api_key") or "").strip(),
            "api_url": str(credentials.get("api_url") or "").strip().rstrip("/"),
            "ipn_secret": str(credentials.get("ipn_secret") or "").strip(),
            "payout_email": str(credentials.get("payout_email") or "").strip(),
            "payout_password": str(credentials.get("payout_password") or ""),
            "deposit_address": deposit_address,
        }
    return {
        "merchant_id": str(credentials.get("merchant_id") or "").strip(),
        "api_key": str(credentials.get("api_key") or "").strip(),
        "deposit_address": deposit_address,
    }


def _amount(value: object, scale: Decimal = Decimal("0.01")) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise PaymentError(400, "Enter a payment amount") from exc
    if amount <= 0:
        raise PaymentError(400, "Payment amount must be positive")
    return amount.quantize(scale)


def _optional_amount(value: object) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _payment_payload(row: CryptoPayment) -> dict:
    return {
        "id": str(row.id),
        "provider": row.provider,
        "order_id": row.order_id,
        "purpose": row.purpose,
        "description": row.description,
        "price_amount": f"{row.price_amount:.2f}",
        "price_currency": row.price_currency,
        "pay_currency": row.pay_currency,
        "pay_amount": None if row.pay_amount is None else f"{row.pay_amount:.8f}",
        "pay_address": row.pay_address,
        "invoice_url": row.invoice_url,
        "provider_payment_id": row.provider_payment_id,
        "provider_status": row.provider_status,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "ledger_posted": False,
    }
