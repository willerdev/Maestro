const { contextBridge, ipcRenderer } = require("electron");

const config = ipcRenderer.sendSync("maestro:get-config") || {};

contextBridge.exposeInMainWorld("maestroDesktop", {
  isDesktop: true,
  apiBase: String(config.apiBase || "http://127.0.0.1:8000").replace(/\/$/, ""),
  deskPort: Number(config.deskPort || 17333),
});
