from app.services import app_update_service


def test_app_update_is_public(client, tmp_path, monkeypatch):
    releases = tmp_path / "releases"
    releases.mkdir()
    apk = releases / "maestro.apk"
    apk.write_bytes(b"fake-apk-bytes")
    manifest = releases / "update.json"
    manifest.write_text(
        '{"version":"1.1.6","version_code":17,"min_version_code":1,"released_at":"2026-12-22T00:00:00Z","notes":["In-app updates"],"sha256":"","size_bytes":0}',
        encoding="utf-8",
    )
    monkeypatch.setattr(app_update_service, "RELEASES", releases)
    monkeypatch.setattr(app_update_service, "MANIFEST", manifest)
    monkeypatch.setattr(app_update_service, "APK", apk)
    monkeypatch.setattr("app.api.v1.app_update.apk_path", lambda: apk)

    response = client.get("/api/v1/app/update")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["version"] == "1.1.6"
    assert body["version_code"] == 17
    assert body["apk_available"] is True
    assert body["apk_url"].endswith("/download/maestro.apk")
    assert body["notes"] == ["In-app updates"]
    assert body["sha256"]
    assert "render" not in response.text.lower()

    download = client.get("/download/maestro.apk")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/vnd.android.package-archive")
    assert download.content == b"fake-apk-bytes"

    page = client.get("/download")
    assert page.status_code == 200
    assert "Maestro" in page.text
    assert "render" not in page.text.lower()


def test_apk_missing_returns_404(client, tmp_path, monkeypatch):
    missing = tmp_path / "missing.apk"
    monkeypatch.setattr("app.api.v1.app_update.apk_path", lambda: missing)
    response = client.get("/download/maestro.apk")
    assert response.status_code == 404
