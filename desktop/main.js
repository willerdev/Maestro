const { app, BrowserWindow, ipcMain, shell, dialog } = require("electron");
const path = require("path");
const fs = require("fs");
const http = require("http");
const { spawn } = require("child_process");

const DEFAULT_PORT = 17333;
const DEFAULT_API = "http://127.0.0.1:8000";
const ALLOWED_UNLICENSED = [
  "/login",
  "/activate-license",
  "/register",
  "/join",
  "/forgot-password",
  "/reset-password",
  "/account-recovery",
  "/pending",
];

let mainWindow = null;
let uiProcess = null;
let shuttingDown = false;
let deskBaseUrl = "";

function userDataConfigPath() {
  return path.join(app.getPath("userData"), "config.json");
}

function licenseStatePath() {
  return path.join(app.getPath("userData"), "license-state.json");
}

function bundledConfigExamplePath() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "config.example.json");
  }
  return path.join(__dirname, "config.example.json");
}

function loadConfig() {
  const defaults = {
    apiBase: DEFAULT_API,
    deskPort: DEFAULT_PORT,
    openDevTools: false,
    requireLocalLicense: true,
  };
  const target = userDataConfigPath();
  try {
    if (!fs.existsSync(target)) {
      const example = bundledConfigExamplePath();
      if (fs.existsSync(example)) {
        fs.mkdirSync(path.dirname(target), { recursive: true });
        fs.copyFileSync(example, target);
      } else {
        fs.mkdirSync(path.dirname(target), { recursive: true });
        fs.writeFileSync(target, JSON.stringify(defaults, null, 2));
      }
    }
    const raw = JSON.parse(fs.readFileSync(target, "utf8"));
    return {
      apiBase: String(raw.apiBase || defaults.apiBase).replace(/\/$/, ""),
      deskPort: Number(raw.deskPort || defaults.deskPort) || DEFAULT_PORT,
      openDevTools: Boolean(raw.openDevTools),
      requireLocalLicense: raw.requireLocalLicense !== false,
    };
  } catch (err) {
    console.error("Failed to load desktop config", err);
    return defaults;
  }
}

function readLicenseState() {
  try {
    const raw = JSON.parse(fs.readFileSync(licenseStatePath(), "utf8"));
    return Boolean(raw && raw.licensed === true && raw.activatedAt);
  } catch {
    return false;
  }
}

function writeLicenseState(licensed) {
  const target = licenseStatePath();
  fs.mkdirSync(path.dirname(target), { recursive: true });
  if (!licensed) {
    if (fs.existsSync(target)) fs.unlinkSync(target);
    return false;
  }
  fs.writeFileSync(
    target,
    JSON.stringify(
      {
        licensed: true,
        activatedAt: new Date().toISOString(),
      },
      null,
      2,
    ),
  );
  return true;
}

function uiRoot() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "app.asar.unpacked", "ui");
  }
  return path.join(__dirname, "ui");
}

function resolveUiServer() {
  const root = uiRoot();
  const serverJs = path.join(root, "server.js");
  if (!fs.existsSync(serverJs)) {
    return null;
  }
  return { root, serverJs };
}

function waitForUrl(url, timeoutMs = 60000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      const req = http.get(url, (res) => {
        res.resume();
        if (res.statusCode && res.statusCode < 500) {
          resolve();
          return;
        }
        retry();
      });
      req.on("error", retry);
      req.setTimeout(2000, () => {
        req.destroy();
        retry();
      });
    };
    const retry = () => {
      if (Date.now() - started > timeoutMs) {
        reject(new Error(`Desk UI did not become ready at ${url}`));
        return;
      }
      setTimeout(tick, 400);
    };
    tick();
  });
}

function startUiServer(config) {
  const resolved = resolveUiServer();
  if (!resolved) {
    throw new Error(
      "Desk UI build is missing. Run `npm run prepare-ui` in desktop/ after `npm run build` in frontend/.",
    );
  }
  const env = {
    ...process.env,
    NODE_ENV: "production",
    PORT: String(config.deskPort),
    HOSTNAME: "127.0.0.1",
    INTERNAL_API_URL: config.apiBase,
  };
  uiProcess = spawn(process.execPath, [resolved.serverJs], {
    cwd: resolved.root,
    env: {
      ...env,
      ELECTRON_RUN_AS_NODE: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  uiProcess.stdout.on("data", (chunk) => process.stdout.write(`[ui] ${chunk}`));
  uiProcess.stderr.on("data", (chunk) => process.stderr.write(`[ui] ${chunk}`));
  uiProcess.on("exit", (code, signal) => {
    uiProcess = null;
    if (!shuttingDown && code) {
      dialog.showErrorBox("Maestro Desk", `UI server exited (${code || signal}).`);
      app.quit();
    }
  });
  return `http://127.0.0.1:${config.deskPort}`;
}

function pathAllowedWithoutLicense(pathname) {
  const clean = (pathname || "/").split("?")[0];
  return ALLOWED_UNLICENSED.some((prefix) => clean === prefix || clean.startsWith(`${prefix}/`));
}

function enforceLicenseNavigation(config) {
  if (!mainWindow || !config.requireLocalLicense) return;
  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (readLicenseState()) return;
    try {
      const parsed = new URL(url);
      if (parsed.origin !== new URL(deskBaseUrl).origin) return;
      if (!pathAllowedWithoutLicense(parsed.pathname)) {
        event.preventDefault();
        mainWindow.loadURL(`${deskBaseUrl}/activate-license`);
      }
    } catch {
      /* ignore bad URLs */
    }
  });
  mainWindow.webContents.on("did-navigate", (_event, url) => {
    if (readLicenseState()) return;
    try {
      const parsed = new URL(url);
      if (parsed.origin !== new URL(deskBaseUrl).origin) return;
      if (!pathAllowedWithoutLicense(parsed.pathname)) {
        mainWindow.loadURL(`${deskBaseUrl}/activate-license`);
      }
    } catch {
      /* ignore */
    }
  });
}

async function createWindow(config) {
  deskBaseUrl = startUiServer(config);
  await waitForUrl(deskBaseUrl);

  // Always land on login; activate-license is enforced after auth and by navigation guards.
  const startPath = "/login";

  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1100,
    minHeight: 700,
    title: "Maestro Desk",
    backgroundColor: "#0b0f14",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });

  if (config.openDevTools) {
    mainWindow.webContents.openDevTools({ mode: "detach" });
  }

  enforceLicenseNavigation(config);
  await mainWindow.loadURL(`${deskBaseUrl}${startPath}`);
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function stopUiServer() {
  if (!uiProcess) return;
  shuttingDown = true;
  try {
    uiProcess.kill("SIGTERM");
  } catch {
    /* ignore */
  }
  uiProcess = null;
}

ipcMain.on("maestro:get-config", (event) => {
  event.returnValue = loadConfig();
});

ipcMain.on("maestro:is-licensed", (event) => {
  event.returnValue = readLicenseState();
});

ipcMain.handle("maestro:mark-licensed", () => writeLicenseState(true));
ipcMain.handle("maestro:clear-licensed", () => writeLicenseState(false));

app.whenReady().then(async () => {
  const config = loadConfig();
  try {
    await createWindow(config);
  } catch (err) {
    dialog.showErrorBox("Maestro Desk", err instanceof Error ? err.message : String(err));
    app.quit();
  }
});

app.on("window-all-closed", () => {
  stopUiServer();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  stopUiServer();
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) {
    createWindow(loadConfig()).catch((err) => {
      dialog.showErrorBox("Maestro Desk", err instanceof Error ? err.message : String(err));
    });
  }
});
