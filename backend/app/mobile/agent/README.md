# Maestro mining agent (Windows)

Run this on each remote Windows server that should appear online in the Project Coin desk.

## 1. Register the server in Maestro

On phone or desk, add Project Coin / mining server with:

- IP address
- Specs
- Expire date

Click the server (or **Show token**) on desk/phone to copy the agent token. Use **Restart agent** to queue a remote restart while the agent is running.

## 2. Install on the Windows server

1. Copy this folder to the server.
2. Edit `config.json`:
   - `api_base` → your Maestro URL (example: `https://maestro-1-pniv.onrender.com` or the phone service URL)
   - `agent_token` → token from step 1
3. Double-click `install_windows.bat` (installs `psutil`).
4. Run:

```bat
py -3 maestro_mining_agent.py
```

Leave the window open, or install it as a Windows Task Scheduler job that runs at logon.

## 3. What the desk shows

Every ~30 seconds the agent posts CPU, RAM, disk, hostname, and hashrate. Servers with a fresh heartbeat show as **online** on:

- Project Coin → Online servers
- Registered mining servers panels

If heartbeats stop for ~3 minutes, the server goes offline.

Remote **Restart agent** from the desk/phone sets a pending command. On the next heartbeat the agent relaunches itself (keep using agent 1.0.2+).
