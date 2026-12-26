from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from app.services.app_update_service import AppUpdateError, apk_path, update_view

router = APIRouter(tags=["app-update"])


@router.get("/app/update")
def app_update(request: Request):
    try:
        return update_view(request)
    except AppUpdateError as exc:
        raise HTTPException(exc.status, exc.detail) from exc


def download_apk():
    path = apk_path()
    if not path.is_file():
        raise HTTPException(404, "The latest Maestro app is not available yet")
    return FileResponse(
        path,
        media_type="application/vnd.android.package-archive",
        filename="Maestro.apk",
        headers={"Cache-Control": "no-store"},
    )


def download_page(request: Request):
    try:
        body = update_view(request)
    except AppUpdateError:
        body = {"version": "", "apk_available": False, "apk_url": "/download/maestro.apk", "notes": []}
    version = body.get("version") or ""
    notes = "".join(f"<li>{note}</li>" for note in body.get("notes") or [])
    ready = bool(body.get("apk_available"))
    button = (
        f'<a class="button" href="{body.get("apk_url") or "/download/maestro.apk"}" download="Maestro.apk">Download Maestro.apk</a>'
        if ready
        else "<p>The latest app file is not published yet.</p>"
    )
    html = f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Download Maestro{f" {version}" if version else ""}</title>
    <style>
      body {{ font-family: sans-serif; margin: 2rem; line-height: 1.4; background: #33415c; color: #f8fafc; }}
      a.button {{
        display: inline-block;
        margin-top: 1rem;
        padding: 0.9rem 1.2rem;
        background: #ffffff;
        color: #33415c;
        text-decoration: none;
        border-radius: 8px;
        font-weight: 700;
      }}
    </style>
  </head>
  <body>
    <h1>Maestro</h1>
    <p>Android app{f" version {version}" if version else ""}. Download the file, wait until it finishes, then open it to install. If an earlier download will not install, delete that file and download this one again.</p>
    {f"<ul>{notes}</ul>" if notes else ""}
    {button}
  </body>
</html>
"""
    return HTMLResponse(html)
