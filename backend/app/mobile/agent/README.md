# Maestro mining agent (Windows)

Run this on each remote Windows server that should appear online in the Project Coin desk.

## 1. Register the server in Maestro

On phone or desk, add Project Coin / mining server with:

- IP address
- Specs
- Expire date

Open the registered mining server and tap **Show token** (phone) or **Show token** (desk) to copy the agent token into `config.json`. Tokens are not listed on the normal server page after create.

## 2. Install on the Windows server

1. Copy this **whole folder** to the server (not only the `.py` file).
2. Double-click `install_windows.bat` (installs Python package `psutil`).
3. Edit `config.json`:
   - `api_base` → your Maestro URL (example: `https://maestro-phone.onrender.com`)
   - `agent_token` → token from step 1
4. Double-click **`run_windows.bat`** (keeps the window open).

Do **not** only double-click `maestro_mining_agent.py` — Windows closes the window instantly if config is missing.

Manual start:

```bat
py -3 maestro_mining_agent.py
```

Leave the window open, or install `run_windows.bat` as a Task Scheduler job at logon.

## 3. What the desk shows

Every ~30 seconds the agent posts CPU, RAM, disk, hostname, and hashrate. Servers with a fresh heartbeat show as **online** on:

- Project Coin → Online servers
- Registered mining servers panels

If heartbeats stop for ~3 minutes, the server goes offline.
