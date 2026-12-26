from __future__ import annotations

from app.connectors.options_platforms import normalize_platform, platform_label
from app.connectors.pocketoption import format_ssid, parse_auth_frame, parse_balance_frame, read_session
from app.services.pocket_browser import PocketLoginError

_MAX_FRAMES = 24
_MAX_FRAME = 4000


def _frames(payload: dict) -> list[str]:
    raw = payload.get("pocket_frames")
    if raw is None:
        raw = payload.get("frames")
    if not isinstance(raw, list):
        return []
    frames: list[str] = []
    for item in raw[:_MAX_FRAMES]:
        text = str(item or "").strip()
        if text:
            frames.append(text[:_MAX_FRAME])
    return frames


def phone_credentials(payload: dict) -> dict:
    """Turn captured Pocket Option websocket frames into stored credentials.

    The returned dict includes the session wires. Callers must not send those
    wires back to the phone.
    """
    try:
        platform = normalize_platform(payload.get("options_platform") or payload.get("platform") or "pocketoption")
    except ValueError as exc:
        raise PocketLoginError(str(exc)) from exc
    if platform != "pocketoption":
        raise PocketLoginError("Sign in on Pocket Option in the app")
    mode = str(payload.get("pocket_mode") or payload.get("active_mode") or payload.get("mode") or "").strip().lower()
    if mode not in {"demo", "real"}:
        mode = "real"
    frames = _frames(payload)
    if not frames:
        raise PocketLoginError("Sign in on Pocket Option first")

    uid = ""
    demo_ssid = ""
    real_ssid = ""
    demo_balance = ""
    real_balance = ""
    demo_currency = "USD"
    real_currency = "USD"
    last_demo: bool | None = None
    for frame in frames:
        auth = parse_auth_frame(frame)
        if auth:
            if auth.get("uid"):
                uid = str(auth["uid"])
            last_demo = bool(auth.get("is_demo"))
            wire = str(auth.get("wire") or "")
            if wire:
                if last_demo:
                    demo_ssid = wire
                else:
                    real_ssid = wire
        money = parse_balance_frame(frame)
        if not money:
            continue
        demo_flag = money.get("is_demo")
        if demo_flag is None:
            demo_flag = last_demo
        if demo_flag is True:
            demo_balance = str(money.get("balance") or demo_balance)
            demo_currency = str(money.get("currency") or demo_currency or "USD")
        elif demo_flag is False:
            real_balance = str(money.get("balance") or real_balance)
            real_currency = str(money.get("currency") or real_currency or "USD")

    if not uid or not (demo_ssid or real_ssid):
        raise PocketLoginError("Sign in on Pocket Option first")
    if mode == "demo" and not demo_ssid and real_ssid:
        demo_ssid = format_ssid(real_ssid, True, uid)
    if mode == "real" and not real_ssid and demo_ssid:
        real_ssid = format_ssid(demo_ssid, False, uid)

    for ssid, is_demo in ((demo_ssid, True), (real_ssid, False)):
        if not ssid:
            continue
        live = read_session(ssid, is_demo, uid)
        if not live:
            continue
        if live.get("uid"):
            uid = str(live["uid"])
        balance = str(live.get("balance") or "")
        currency = str(live.get("currency") or "USD")
        if is_demo:
            if balance:
                demo_balance = balance
            demo_currency = currency or demo_currency
        else:
            if balance:
                real_balance = balance
            real_currency = currency or real_currency

    return {
        "options_platform": platform,
        "uid": uid,
        "active_mode": mode,
        "demo_ssid": demo_ssid,
        "real_ssid": real_ssid,
        "demo_balance": demo_balance,
        "demo_currency": demo_currency or "USD",
        "real_balance": real_balance,
        "real_currency": real_currency or "USD",
    }


def phone_snapshot(credentials: dict) -> dict:
    mode = str(credentials.get("active_mode") or "real")
    demo = _book(credentials, "demo")
    real = _book(credentials, "real")
    preferred = demo if mode == "demo" else real
    book = "Demo" if mode == "demo" else "Real"
    if preferred and preferred.get("balance") not in (None, "", "—"):
        detail = f"{book} {preferred['balance']} {preferred.get('currency') or 'USD'}"
        other = real if mode == "demo" else demo
        if other and other.get("balance") not in (None, "", "—"):
            other_name = "Real" if mode == "demo" else "Demo"
            detail = f"{detail} · {other_name} {other['balance']} {other.get('currency') or 'USD'}"
    else:
        detail = f"Signed in. {platform_label(str(credentials.get('options_platform') or 'pocketoption'))} book saved."
    return {
        "status": "captured",
        "detail": detail,
        "uid": str(credentials.get("uid") or ""),
        "preferred_mode": mode,
        "platform": "pocketoption",
        "platform_label": "Pocket Option",
        "demo": demo,
        "real": real,
    }


def _book(credentials: dict, mode: str) -> dict | None:
    ssid = str(credentials.get(f"{mode}_ssid") or "").strip()
    balance = str(credentials.get(f"{mode}_balance") or "").strip()
    if not ssid and not balance:
        return None
    return {
        "uid": str(credentials.get("uid") or ""),
        "balance": balance or "—",
        "currency": str(credentials.get(f"{mode}_currency") or "USD"),
    }
