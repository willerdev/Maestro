"""Live CPU, memory, disk, and network stats for the mining host."""

from __future__ import annotations

import os
import platform
import socket
import time
from pathlib import Path

_CACHE: dict | None = None
_CACHE_AT = 0.0
_CACHE_TTL = 2.0
_PREV_CPU: tuple[float, float] | None = None
_PREV_NET: tuple[float, int, int] | None = None


def collect_host_metrics(*, force: bool = False) -> dict:
    global _CACHE, _CACHE_AT
    now = time.monotonic()
    if not force and _CACHE is not None and now - _CACHE_AT < _CACHE_TTL:
        return dict(_CACHE)
    payload = {
        "hostname": _hostname(),
        "platform": platform.platform(),
        "arch": platform.machine() or "",
        "cpu_model": _cpu_model(),
        "cpu_cores": os.cpu_count() or 0,
        "cpu_percent": _cpu_percent(),
        "load_avg": _load_avg(),
        "ram_total_mb": 0,
        "ram_used_mb": 0,
        "ram_percent": 0.0,
        "disk_total_gb": 0.0,
        "disk_used_gb": 0.0,
        "disk_percent": 0.0,
        "net_bytes_sent": 0,
        "net_bytes_recv": 0,
        "net_send_bps": 0,
        "net_recv_bps": 0,
        "collected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    ram = _memory()
    payload.update(ram)
    disk = _disk("/")
    payload.update(disk)
    net = _network()
    payload.update(net)
    _CACHE = payload
    _CACHE_AT = now
    return dict(payload)


def apply_metrics_to_computer(row, metrics: dict | None = None) -> None:
    body = metrics or collect_host_metrics()
    row.hostname = str(body.get("hostname") or "")[:120]
    row.platform = str(body.get("platform") or "")[:160]
    row.cpu_model = str(body.get("cpu_model") or "")[:160]
    row.cpu_cores = int(body.get("cpu_cores") or 0)
    row.cpu_percent = _num(body.get("cpu_percent"))
    row.ram_total_mb = int(body.get("ram_total_mb") or 0)
    row.ram_used_mb = int(body.get("ram_used_mb") or 0)
    row.ram_percent = _num(body.get("ram_percent"))
    row.disk_total_gb = _num(body.get("disk_total_gb"))
    row.disk_used_gb = _num(body.get("disk_used_gb"))
    row.net_bytes_sent = int(body.get("net_bytes_sent") or 0)
    row.net_bytes_recv = int(body.get("net_bytes_recv") or 0)
    row.metrics_at = _parse_time(body.get("collected_at"))


def computer_metrics_payload(row) -> dict:
    if not getattr(row, "metrics_at", None) and not getattr(row, "cpu_cores", 0):
        return {}
    return {
        "hostname": row.hostname or "",
        "platform": row.platform or "",
        "cpu_model": row.cpu_model or "",
        "cpu_cores": int(row.cpu_cores or 0),
        "cpu_percent": float(row.cpu_percent or 0),
        "ram_total_mb": int(row.ram_total_mb or 0),
        "ram_used_mb": int(row.ram_used_mb or 0),
        "ram_percent": float(row.ram_percent or 0),
        "disk_total_gb": float(row.disk_total_gb or 0),
        "disk_used_gb": float(row.disk_used_gb or 0),
        "net_bytes_sent": int(row.net_bytes_sent or 0),
        "net_bytes_recv": int(row.net_bytes_recv or 0),
        "metrics_at": row.metrics_at.isoformat() if row.metrics_at else "",
    }


def _hostname() -> str:
    try:
        return socket.gethostname()[:120]
    except OSError:
        return ""


def _cpu_model() -> str:
    path = Path("/proc/cpuinfo")
    if not path.exists():
        return platform.processor() or ""
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.lower().startswith("model name"):
            return line.split(":", 1)[-1].strip()[:160]
    return platform.processor() or ""


def _load_avg() -> list[float]:
    try:
        one, five, fifteen = os.getloadavg()
        return [round(one, 2), round(five, 2), round(fifteen, 2)]
    except (AttributeError, OSError):
        return []


def _cpu_times() -> tuple[float, float] | None:
    path = Path("/proc/stat")
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.startswith("cpu "):
            continue
        parts = [float(value) for value in line.split()[1:8]]
        total = sum(parts)
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0.0)
        return total, idle
    return None


def _cpu_percent() -> float:
    global _PREV_CPU
    sample = _cpu_times()
    if sample is None:
        load = _load_avg()
        cores = os.cpu_count() or 1
        return round(min(100.0, (load[0] / cores) * 100.0), 1) if load else 0.0
    total, idle = sample
    prev = _PREV_CPU
    _PREV_CPU = sample
    if prev is None:
        load = _load_avg()
        cores = os.cpu_count() or 1
        return round(min(100.0, (load[0] / cores) * 100.0), 1) if load else 0.0
    d_total = total - prev[0]
    d_idle = idle - prev[1]
    if d_total <= 0:
        return 0.0
    return round(max(0.0, min(100.0, (1.0 - (d_idle / d_total)) * 100.0)), 1)


def _memory() -> dict:
    path = Path("/proc/meminfo")
    if not path.exists():
        return {"ram_total_mb": 0, "ram_used_mb": 0, "ram_percent": 0.0}
    values: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        number = raw.strip().split()[0]
        if number.isdigit():
            values[key] = int(number)
    total_kb = values.get("MemTotal", 0)
    available_kb = values.get("MemAvailable", values.get("MemFree", 0))
    used_kb = max(0, total_kb - available_kb)
    total_mb = total_kb // 1024
    used_mb = used_kb // 1024
    percent = round((used_kb / total_kb) * 100.0, 1) if total_kb else 0.0
    return {"ram_total_mb": total_mb, "ram_used_mb": used_mb, "ram_percent": percent}


def _disk(path: str) -> dict:
    try:
        usage = os.statvfs(path)
    except OSError:
        return {"disk_total_gb": 0.0, "disk_used_gb": 0.0, "disk_percent": 0.0}
    total = usage.f_frsize * usage.f_blocks
    free = usage.f_frsize * usage.f_bavail
    used = max(0, total - free)
    total_gb = round(total / (1024**3), 2)
    used_gb = round(used / (1024**3), 2)
    percent = round((used / total) * 100.0, 1) if total else 0.0
    return {"disk_total_gb": total_gb, "disk_used_gb": used_gb, "disk_percent": percent}


def _network() -> dict:
    global _PREV_NET
    path = Path("/proc/net/dev")
    sent = 0
    recv = 0
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()[2:]:
            if ":" not in line:
                continue
            name, rest = line.split(":", 1)
            iface = name.strip()
            if iface == "lo":
                continue
            cols = rest.split()
            if len(cols) < 9:
                continue
            recv += int(cols[0])
            sent += int(cols[8])
    now = time.monotonic()
    send_bps = 0
    recv_bps = 0
    prev = _PREV_NET
    if prev is not None:
        elapsed = max(0.001, now - prev[0])
        send_bps = max(0, int((sent - prev[1]) / elapsed))
        recv_bps = max(0, int((recv - prev[2]) / elapsed))
    _PREV_NET = (now, sent, recv)
    return {
        "net_bytes_sent": sent,
        "net_bytes_recv": recv,
        "net_send_bps": send_bps,
        "net_recv_bps": recv_bps,
    }


def _num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _parse_time(value):
    from datetime import datetime, timezone

    if not value:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
