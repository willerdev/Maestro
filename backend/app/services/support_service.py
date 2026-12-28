"""In-app support answers grounded in Maestro rules and the signed-in account."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import AssetTransfer, InvestorDesk, SupportMessage, SupportThread, User

DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"

TOPICS = [
    {
        "id": "pending_withdraw",
        "title": "Pending withdrawal",
        "question": "Why is my withdrawal still pending?",
    },
    {
        "id": "pending_deposit",
        "title": "Pending deposit",
        "question": "Why is my deposit still pending?",
    },
    {
        "id": "account_closure",
        "title": "Account closure",
        "question": "How do I close my Maestro account?",
    },
    {
        "id": "asset_transfer",
        "title": "Asset transfer",
        "question": "How do I transfer assets?",
    },
    {
        "id": "investor",
        "title": "Investor program",
        "question": "How does the Investor program work?",
    },
    {
        "id": "flash_yield",
        "title": "Flash Yield",
        "question": "How does Flash Yield work?",
    },
    {
        "id": "mining",
        "title": "Project Coin mining",
        "question": "How do I mine Project Coin and use the balance?",
    },
    {
        "id": "wallet",
        "title": "Wallet deposit and withdraw",
        "question": "How do I deposit or withdraw USDT?",
    },
    {
        "id": "metatrader",
        "title": "MetaTrader connection",
        "question": "How do I connect or recover a MetaTrader 5 account?",
    },
    {
        "id": "license",
        "title": "License key",
        "question": "Why does the app ask for a license key?",
    },
    {
        "id": "rewards",
        "title": "Maestro Rewards",
        "question": "How do Maestro Rewards work?",
    },
]

KNOWLEDGE = """
Maestro is a trading and wallet app. Answer only from these rules. Do not invent fees, times, or balances.

Wallet:
- The main wallet is USDT on TRC20. Open Wallet for balances, Deposit, Withdraw, and History.
- A deposit stays pending until the USDT TRC20 transfer is confirmed. The user can paste the Tronscan transaction hash on the deposit screen to track it.
- A USDT withdrawal needs a TRC20 address and an available balance. Each withdrawal charges a 1.30 USDT fee. It is submitted as requested and stays pending until an administrator approves and pays it.
- Only one withdrawal can be active. A later request is held as paused until the earlier withdrawal is finished.
- Fiat withdrawal holds USDT and waits for desk approval. It does not send crypto.

Investor:
- Opt in on the Investor screen, then move USDT from the wallet into Investor.
- Earning starts 24 hours after funding. Daily results are between 10% and 12% of the funded amount.
- Investor withdrawals open at 00:00 UTC and take an 8% commission. Confirmed funds move to the Maestro wallet.

Asset transfer:
- USDT leaves the wallet from Wallet, then Withdraw. A crypto withdrawal goes to a TRC20 address. A fiat withdrawal goes to a bank name, account name, and account number.
- Both withdrawal kinds stay pending until the desk approves them. Only one withdrawal can be active; a later request is held as paused.
- Project Coin can be sent from the coin wallet with Send PCoin to an address that starts with pcoin1. A network fee is charged, and the transfer stays pending until it is confirmed.
- Mined PCoin converts to wallet USDT from Project Coin, then Convert to USDT, after it has worked for 24 hours, at 1000 PCoin = 1 USDT.
- Investor funds move from the Maestro wallet into Investor. Confirmed Investor funds return to the wallet after a withdrawal at 00:00 UTC.

Project Coin:
- Mining rewards are PCoin. The coin wallet shows the available balance.
- Mined PCoin can be converted to wallet USDT after it has worked for 24 hours, at 1000 PCoin = 1 USDT.
- Premium mining plans add extra PCoin while mining is running.

Flash Yield:
- Flash Yield is a USDT rise/fall product. It is visible when the wallet has at least 700 USDT or an admin grants access.
- Stop and withdraw stay locked while Flash Yield is on hold, including a weekend or a bank-holiday pause.

MetaTrader 5:
- Connect from Accounts with MetaAPI or a local MT5 login. Maestro already holds the default MetaAPI token.
- If the account stays on connecting, use Recover connection on that account.

License:
- A normal login needs a license key on that computer or phone. Super admin does not.
- A license binds to one device. An unused key can be entered on the license screen.

Account closure:
- The app has no self-serve close button. The user should withdraw available wallet funds first, then ask support to close the login.
- Never ask for a password, license key, MetaAPI token, wallet private key, or seed phrase.

Rewards:
- Maestro Rewards, when visible, tracks points and missions. A paused rewards login keeps its points.

Support limits:
- Use the account snapshot for this login only. Do not mention other members.
- If the snapshot shows a pending deposit or withdrawal, say so and give its amount and status.
- If you cannot confirm a payment, tell the user which screen to open. Do not promise that money has arrived.
""".strip()

FALLBACK = {
    "pending_withdraw": "A USDT withdrawal stays pending until it is approved and paid. Open Wallet, then History, to see the status. If another withdrawal is already open, a new request waits as paused until the first one finishes.",
    "pending_deposit": "A deposit stays pending until the USDT TRC20 transfer is confirmed. Open Wallet, then Deposit, and paste the Tronscan transaction hash if you have it.",
    "account_closure": "Maestro has no close-account button. Withdraw available wallet funds first, then send a message here asking to close the login. Do not send your password.",
    "asset_transfer": "USDT leaves from Wallet, then Withdraw, to a TRC20 address or as a fiat bank withdrawal. Both wait for desk approval. PCoin can be sent from Project Coin with Send PCoin to a pcoin1 address. Mined PCoin converts to wallet USDT after 24 hours at 1000 PCoin = 1 USDT.",
    "investor": "Open Investor, opt in, and move USDT from the wallet. Earning starts 24 hours after funding. Daily results are between 10% and 12%. Investor withdrawals open at 00:00 UTC with an 8% commission.",
    "flash_yield": "Flash Yield appears when the wallet has at least 700 USDT or access is granted. Stop and withdraw stay locked while Flash Yield is on hold.",
    "mining": "Open Project Coin to start mining. Rewards are PCoin. After mined PCoin has worked for 24 hours, it can be converted to wallet USDT at 1000 PCoin = 1 USDT.",
    "wallet": "Open Wallet to deposit USDT TRC20 or request a withdrawal to a TRC20 address. Deposits wait for confirmation. Withdrawals wait for approval and charge a 1.30 USDT fee.",
    "metatrader": "Open Accounts to connect MetaTrader 5. If it stays on connecting, open that account and use Recover connection.",
    "license": "Enter an unused Maestro license key on the license screen. The key binds to this device. Super admin does not need a key.",
    "rewards": "If Maestro Rewards is visible, open it from More to see points and missions. A paused rewards login keeps its points.",
    "general": "I can help with deposits, withdrawals, Investor, asset transfers, mining, Flash Yield, MetaTrader, licenses, and account closure. Ask a question or pick a topic.",
}


class SupportError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_tables(db: Session) -> None:
    bind = db.get_bind()
    SupportThread.__table__.create(bind=bind, checkfirst=True)
    SupportMessage.__table__.create(bind=bind, checkfirst=True)


def home(db: Session, user: User) -> dict:
    ensure_tables(db)
    threads = db.scalars(
        select(SupportThread).where(SupportThread.user_id == user.id).order_by(SupportThread.updated_at.desc()).limit(20)
    ).all()
    snapshot = _account_snapshot(db, user)
    open_items = []
    for line in snapshot.splitlines():
        if line.startswith("Open items:") and not line.endswith("none"):
            open_items = [part.strip() for part in line.replace("Open items:", "").split(";") if part.strip()]
    return {
        "greeting": _first_name(user),
        "assistant": "Maestro",
        "topics": TOPICS,
        "threads": [_thread_summary(db, row) for row in threads],
        "open_items": open_items,
        "ai_ready": bool(get_settings().deepseek_api_key.strip()),
    }


def read_thread(db: Session, user: User, thread_id: UUID) -> dict:
    ensure_tables(db)
    thread = _owned(db, user, thread_id)
    return _thread_detail(db, thread)


def ask(db: Session, user: User, message: str, *, thread_id: UUID | None = None, topic: str = "") -> dict:
    ensure_tables(db)
    text = " ".join(str(message or "").split())
    if len(text) < 2:
        raise SupportError(400, "Enter a question")
    if len(text) > 1000:
        raise SupportError(400, "Keep the question under 1000 characters")
    topic_id = _topic_id(topic, text)
    if thread_id is None:
        thread = SupportThread(organization_id=user.organization_id, user_id=user.id, topic=topic_id, status="open")
        db.add(thread)
        db.flush()
        db.add(
            SupportMessage(
                thread_id=thread.id,
                role="assistant",
                body=f"Welcome to Maestro support. How may we help you today?",
            )
        )
    else:
        thread = _owned(db, user, thread_id)
        thread.topic = topic_id or thread.topic
    db.add(SupportMessage(thread_id=thread.id, role="user", body=text))
    db.flush()
    answer = _answer(db, user, thread, text, topic_id)
    db.add(SupportMessage(thread_id=thread.id, role="assistant", body=answer))
    thread.updated_at = datetime.now(timezone.utc)
    db.flush()
    return _thread_detail(db, thread)


def _answer(db: Session, user: User, thread: SupportThread, question: str, topic_id: str) -> str:
    snapshot = _account_snapshot(db, user)
    key = get_settings().deepseek_api_key.strip()
    if key:
        try:
            reply = _deepseek(key, db, thread, question, snapshot)
            if reply:
                return reply[:2000]
        except Exception:
            pass
    base = FALLBACK.get(topic_id) or FALLBACK["general"]
    extra = _snapshot_sentence(snapshot, topic_id)
    return f"{base} {extra}".strip()


def _deepseek(key: str, db: Session, thread: SupportThread, question: str, snapshot: str) -> str:
    history = db.scalars(
        select(SupportMessage).where(SupportMessage.thread_id == thread.id).order_by(SupportMessage.created_at.asc()).limit(16)
    ).all()
    messages = [
        {
            "role": "system",
            "content": (
                "You are Maestro support. Be brief and clear. "
                "Use only the Maestro rules and the account snapshot.\n\n"
                f"{KNOWLEDGE}\n\nAccount snapshot:\n{snapshot}"
            ),
        }
    ]
    for row in history:
        if row.role in {"user", "assistant"} and row.body:
            messages.append({"role": row.role, "content": row.body[:1000]})
    if not any(item["role"] == "user" and item["content"] == question for item in messages):
        messages.append({"role": "user", "content": question})
    with httpx.Client(timeout=30) as client:
        response = client.post(
            DEEPSEEK_URL,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": DEEPSEEK_MODEL, "temperature": 0.2, "max_tokens": 400, "messages": messages},
        )
    if response.status_code >= 300:
        raise SupportError(502, "Support could not answer just now")
    content = response.json()["choices"][0]["message"]["content"]
    return str(content or "").strip()


def _account_snapshot(db: Session, user: User) -> str:
    rows = db.scalars(
        select(AssetTransfer)
        .where(AssetTransfer.user_id == user.id, AssetTransfer.direction.in_(("deposit", "withdraw")))
        .order_by(AssetTransfer.created_at.desc())
        .limit(8)
    ).all()
    lines = [f"Name: {_first_name(user)}"]
    pending = []
    for row in rows:
        if row.direction == "deposit" and row.status in {"pending", "confirming"}:
            pending.append(f"deposit {format(Decimal(row.amount), 'f')} {row.currency} status {row.status}")
        if row.direction == "withdraw" and row.status in {"requested", "pending", "paused", "processing"}:
            pending.append(f"withdrawal {format(Decimal(row.amount), 'f')} {row.currency} status {row.status}")
    if pending:
        lines.append("Open items: " + "; ".join(pending))
    else:
        lines.append("Open items: none")
    try:
        from app.services.investor_desk_service import ensure_tables as ensure_investor

        ensure_investor(db)
        desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user.id))
        if desk is not None and desk.consented_at is not None:
            lines.append(f"Investor: opted in, funded amount {format(Decimal(desk.funded_amount), 'f')} USDT, status {desk.status}")
        else:
            lines.append("Investor: not opted in")
    except Exception:
        lines.append("Investor: unavailable")
    return "\n".join(lines)


def _snapshot_sentence(snapshot: str, topic_id: str) -> str:
    if topic_id not in {"pending_withdraw", "pending_deposit", "wallet"}:
        return ""
    for line in snapshot.splitlines():
        if line.startswith("Open items:"):
            if line.endswith("none"):
                return "This login has no pending deposit or withdrawal right now."
            return line.replace("Open items:", "On this login:")
    return ""


def _topic_id(topic: str, text: str) -> str:
    wanted = str(topic or "").strip()
    known = {row["id"] for row in TOPICS}
    if wanted in known:
        return wanted
    lowered = text.lower()
    for row in TOPICS:
        if row["question"].lower() in lowered or row["title"].lower() in lowered:
            return row["id"]
    if "withdraw" in lowered:
        return "pending_withdraw"
    if "deposit" in lowered:
        return "pending_deposit"
    if "close" in lowered or "closure" in lowered:
        return "account_closure"
    if "transfer" in lowered:
        return "asset_transfer"
    return "general"


def _owned(db: Session, user: User, thread_id: UUID) -> SupportThread:
    thread = db.get(SupportThread, thread_id)
    if thread is None or thread.user_id != user.id:
        raise SupportError(404, "Conversation not found")
    return thread


def _thread_summary(db: Session, thread: SupportThread) -> dict:
    last = db.scalar(
        select(SupportMessage).where(SupportMessage.thread_id == thread.id).order_by(SupportMessage.created_at.desc()).limit(1)
    )
    return {
        "id": str(thread.id),
        "topic": thread.topic,
        "status": thread.status,
        "preview": (last.body if last is not None else "")[:140],
        "updated_at": thread.updated_at.isoformat() if thread.updated_at else "",
    }


def _thread_detail(db: Session, thread: SupportThread) -> dict:
    rows = db.scalars(
        select(SupportMessage).where(SupportMessage.thread_id == thread.id).order_by(SupportMessage.created_at.asc())
    ).all()
    return {
        "id": str(thread.id),
        "topic": thread.topic,
        "status": thread.status,
        "messages": [
            {"id": str(row.id), "role": row.role, "body": row.body, "created_at": row.created_at.isoformat() if row.created_at else ""}
            for row in rows
        ],
    }


def _first_name(user: User) -> str:
    name = (user.full_name or "").strip().split(" ")[0]
    return name or "there"
