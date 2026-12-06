# Maestro Desk (Electron)

Windows desktop shell for the Maestro desk UI, packaged with **electron-builder**.

## What it does

- Starts the built Next.js desk UI inside Electron
- Opens a native window (no browser chrome)
- Talks to your Maestro API using `apiBase` from config (default `http://127.0.0.1:8000`)

The API is **not** bundled. Run the Maestro backend locally, or point `apiBase` at your live API / Cloudflare tunnel.

## One-time setup

```bat
cd frontend
npm install
npm run build

cd ..\desktop
npm install
npm run prepare-ui
```

## Run locally (dev machine)

1. Start the API on port 8000 (production or development mode).
2. Ensure CORS allows `http://127.0.0.1:17333` (desktop window origin).
3. Launch the desk:

```bat
cd desktop
npm start
```

Config is created at the Electron userData folder from `config.example.json` on first launch.

## Build Windows `.exe`

On a Windows machine (or CI with Windows):

```bat
cd frontend
npm run build

cd ..\desktop
npm install
npm run dist
```

Artifacts land in `desktop/dist/`:

- `Maestro-Desk-*-portable.exe` — portable app
- NSIS installer from the `nsis` target

## Config

`config.example.json`:

```json
{
  "apiBase": "http://127.0.0.1:8000",
  "deskPort": 17333,
  "openDevTools": false
}
```

For a remote API, set `apiBase` to that origin (for example your Cloudflare tunnel). The backend `CORS_ORIGINS` must include `http://127.0.0.1:17333`.

## Notes

- First Windows build downloads Electron binaries (large).
- Code signing is not configured; SmartScreen may warn until you sign the exe.
- Rebuild the frontend whenever desk UI code changes, then `npm run prepare-ui` / `npm run dist` again.
