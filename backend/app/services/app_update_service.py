"""Published Android APK metadata for in-app updates."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi import Request

RELEASES = Path(__file__).resolve().parent.parent / "releases"
MANIFEST = RELEASES / "update.json"
APK = RELEASES / "maestro.apk"


class AppUpdateError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def public_origin(request: Request) -> str:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    return f"{proto}://{host}".rstrip("/")


def apk_path() -> Path:
    return APK


def load_manifest() -> dict:
    if not MANIFEST.is_file():
        raise AppUpdateError(503, "No app update is published yet")
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AppUpdateError(503, "The app update listing could not be read") from exc
    if not isinstance(data, dict):
        raise AppUpdateError(503, "The app update listing could not be read")
    return data


def apk_sha256() -> str:
    digest = hashlib.sha256()
    with APK.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def update_view(request: Request) -> dict:
    data = load_manifest()
    origin = public_origin(request)
    available = APK.is_file()
    size = APK.stat().st_size if available else int(data.get("size_bytes") or 0)
    sha = str(data.get("sha256") or "").strip().lower()
    if available and not sha:
        sha = apk_sha256()
    notes = data.get("notes") if isinstance(data.get("notes"), list) else []
    notes = [str(item).strip() for item in notes if str(item).strip()]
    apk_url = str(data.get("apk_url") or "").strip() or f"{origin}/download/maestro.apk"
    download_url = str(data.get("download_url") or "").strip() or f"{origin}/download"
    if apk_url.startswith("/"):
        apk_url = f"{origin}{apk_url}"
    if download_url.startswith("/"):
        download_url = f"{origin}{download_url}"
    remote_apk = apk_url.startswith("https://")
    return {
        "version": str(data.get("version") or "").strip(),
        "version_code": int(data.get("version_code") or 0),
        "min_version_code": int(data.get("min_version_code") or 0),
        "released_at": str(data.get("released_at") or ""),
        "notes": notes,
        "apk_url": apk_url,
        "download_url": download_url,
        "sha256": sha,
        "size_bytes": size,
        "apk_available": available or remote_apk,
    }
