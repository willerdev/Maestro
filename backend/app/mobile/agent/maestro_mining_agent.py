#!/usr/bin/env python3
"""Maestro mining agent for Windows (and Linux) servers.

Install once:
  py -3 -m pip install psutil

Configure:
  Copy config.example.json to config.json and set api_base + agent_token.

Run:
  py -3 maestro_mining_agent.py

The agent heartbeats live CPU/RAM/disk stats to the Maestro desk API so Project Coin
can show which servers are online. Optional local hash work reports a hashrate.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

AGENT_VERSION = "1.0.1"
DEFAULT_INTERVAL = 30
CONFIG_NAMES = ("config.json", "maestro-agent.json")


def load_config() -> dict:
    here = Path(__file__).resolve().parent
    candidates = [here / name for name in CONFIG_NAMES]
    env_path = os.environ.get("MAESTRO_AGENT_CONFIG")
    if env_path:
        candidates.insert(0, Path(env_path))
    for path in candidates:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            data["_config_path"] = str(path)
            return data
    config_path = here / "config.json"
    example = {
        "api_base": "https://maestro-phone.onrender.com",
        "agent_token": "PASTE_TOKEN_FROM_DESK_AFTER_ADDING_SERVER",
        "interval_seconds": 30,
        "mining_enabled": True,
    }
    config_path.write_text(json.dumps(example, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(
        f"Created {config_path.name} next to this script.\n"
        "1) Open config.json\n"
        "2) Set api_base to your Maestro URL\n"
        "3) Set agent_token from Maestro (Show token on the mining server)\n"
        "4) Save, then run again with run_windows.bat (do not only double-click the .py)"
    )


def collect_metrics() -> dict:
    hostname = socket.gethostname()
    payload = {
        "hostname": hostname,
        "platform": platform.platform(),
        "cpu_model": platform.processor() or platform.machine(),
        "cpu_cores": os.cpu_count() or 0,
        "cpu_percent": 0.0,
        "ram_total_mb": 0,
        "ram_used_mb": 0,
        "ram_percent": 0.0,
        "disk_total_gb": 0.0,
        "disk_used_gb": 0.0,
        "ip_address": _local_ip(),
        "agent_version": AGENT_VERSION,
    }
    try:
        import psutil  # type: ignore

        payload["cpu_percent"] = float(psutil.cpu_percent(interval=0.4))
        mem = psutil.virtual_memory()
        payload["ram_total_mb"] = int(mem.total / (1024 * 1024))
        payload["ram_used_mb"] = int(mem.used / (1024 * 1024))
        payload["ram_percent"] = float(mem.percent)
        disk = psutil.disk_usage("C:\\" if os.name == "nt" else "/")
        payload["disk_total_gb"] = round(disk.total / (1024**3), 2)
        payload["disk_used_gb"] = round(disk.used / (1024**3), 2)
        if not payload["cpu_model"] or payload["cpu_model"] == platform.machine():
            payload["cpu_model"] = _cpu_model_fallback() or payload["cpu_model"]
    except Exception:
        payload.update(_fallback_metrics())
    return payload


def sample_hashrate(seconds: float = 1.0) -> float:
    """Lightweight local hash work so the desk can see mining activity from this server."""
    end = time.perf_counter() + max(0.2, seconds)
    nonce = 0
    seed = f"{socket.gethostname()}-{time.time_ns()}".encode()
    while time.perf_counter() < end:
        hashlib.sha256(seed + nonce.to_bytes(8, "little")).digest()
        nonce += 1
    elapsed = max(0.001, time.perf_counter() - (end - max(0.2, seconds)))
    return round(nonce / elapsed, 2)


def post_heartbeat(api_base: str, token: str, body: dict) -> dict:
    url = api_base.rstrip("/") + "/api/v1/chain/mining/agent/heartbeat"
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Mining-Agent-Token": token,
            "User-Agent": f"MaestroMiningAgent/{AGENT_VERSION}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"HTTP {exc.code}: {detail or exc.reason}") from exc


def main() -> int:
    config = load_config()
    api_base = str(config.get("api_base") or "").strip().rstrip("/")
    token = str(config.get("agent_token") or "").strip()
    interval = int(config.get("interval_seconds") or DEFAULT_INTERVAL)
    mining = bool(config.get("mining_enabled", True))
    if not api_base or not token:
        raise SystemExit("config.json must include api_base and agent_token")
    if "PASTE_TOKEN" in token or token.lower() in {"changeme", "token", "your_token"}:
        raise SystemExit(
            "Edit config.json and replace agent_token with the real token from Maestro "
            "(Project Coin → registered mining server → Show token)."
        )
    print(f"Maestro mining agent {AGENT_VERSION}")
    print(f"API: {api_base}")
    print(f"Config: {config.get('_config_path')}")
    print(f"Mining work: {'on' if mining else 'off'}")
    print("Heartbeating… keep this window open.", flush=True)
    while True:
        try:
            body = collect_metrics()
            body["mining_active"] = mining
            body["hashrate"] = sample_hashrate(0.8) if mining else 0.0
            result = post_heartbeat(api_base, token, body)
            print(
                time.strftime("%Y-%m-%d %H:%M:%S"),
                "ok",
                f"online={result.get('online')}",
                f"cpu={body['cpu_percent']}%",
                f"ram={body['ram_percent']}%",
                f"hashrate={body['hashrate']} H/s",
                flush=True,
            )
        except Exception as exc:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "error", exc, flush=True)
        time.sleep(max(10, interval))


def _local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        value = sock.getsockname()[0]
        sock.close()
        return value
    except OSError:
        return ""


def _cpu_model_fallback() -> str:
    if os.name == "nt":
        try:
            import subprocess

            out = subprocess.check_output(
                ["wmic", "cpu", "get", "Name"],
                text=True,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            lines = [line.strip() for line in out.splitlines() if line.strip() and line.strip().lower() != "name"]
            return lines[0] if lines else ""
        except Exception:
            return ""
    path = Path("/proc/cpuinfo")
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[-1].strip()
    return ""


def _fallback_metrics() -> dict:
    total = used = percent = 0
    disk_total = disk_used = 0.0
    if os.name == "nt":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            total = int(stat.ullTotalPhys / (1024 * 1024))
            avail = int(stat.ullAvailPhys / (1024 * 1024))
            used = max(0, total - avail)
            percent = float(stat.dwMemoryLoad)
        except Exception:
            pass
    return {
        "cpu_percent": 0.0,
        "ram_total_mb": total,
        "ram_used_mb": used,
        "ram_percent": percent,
        "disk_total_gb": disk_total,
        "disk_used_gb": disk_used,
        "cpu_model": _cpu_model_fallback() or platform.processor() or platform.machine(),
    }


def _pause_if_windows(message: str = "") -> None:
    if os.name != "nt":
        return
    if message:
        print(message)
    try:
        input("\nPress Enter to close this window…")
    except EOFError:
        time.sleep(8)


if __name__ == "__main__":
    code = 0
    try:
        code = main() or 0
    except KeyboardInterrupt:
        print("\nStopped.")
        code = 0
    except SystemExit as exc:
        raw = exc.code
        if raw is None:
            code = 0
        elif isinstance(raw, int):
            code = raw
        else:
            print(raw, flush=True)
            code = 1
        if code:
            _pause_if_windows()
        raise SystemExit(code) from None
    except Exception as exc:
        code = 1
        print("Agent failed:", exc, flush=True)
        _pause_if_windows()
        raise SystemExit(code) from exc
    if code:
        _pause_if_windows()
    raise SystemExit(code)
