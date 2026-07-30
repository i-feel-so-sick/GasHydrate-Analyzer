"use strict";

const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");
const { app, BrowserWindow, dialog } = require("electron");

const APP_NAME = "GasHydrate Analyzer";
const PROJECT_ROOT = path.resolve(__dirname, "..");
const BACKEND_DIRECTORY_NAME = "GasHydrateBackend";
const BACKEND_EXECUTABLE_NAME =
  process.platform === "win32" ? "GasHydrateBackend.exe" : "GasHydrateBackend";
const STARTUP_TIMEOUT_MS = 60_000;
const HEALTH_RETRY_MS = 150;
const HEARTBEAT_INTERVAL_MS = 10_000;

let backendProcess = null;
let backendExit = null;
let heartbeatTimer = null;
let mainWindow = null;
let quitting = false;
let logStream = null;

function backendExecutablePath() {
  const bundleRoot = app.isPackaged
    ? process.resourcesPath
    : path.join(PROJECT_ROOT, ".desktop-build", "backend");

  return path.join(
    bundleRoot,
    BACKEND_DIRECTORY_NAME,
    BACKEND_EXECUTABLE_NAME,
  );
}

function createLogStream() {
  const logDirectory = app.getPath("logs");
  fs.mkdirSync(logDirectory, { recursive: true });
  return fs.createWriteStream(path.join(logDirectory, "desktop.log"), {
    flags: "w",
    encoding: "utf8",
  });
}

function writeLog(message) {
  if (logStream) {
    logStream.write(`[${new Date().toISOString()}] ${message}\n`);
  }
}

function findAvailablePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.once("error", reject);
    server.listen({ host: "127.0.0.1", port: 0 }, () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : null;
      server.close((error) => {
        if (error) {
          reject(error);
        } else if (port === null) {
          reject(new Error("Не удалось выбрать локальный порт backend"));
        } else {
          resolve(port);
        }
      });
    });
  });
}

function startBackend(port, token) {
  const executable = backendExecutablePath();
  if (!fs.existsSync(executable)) {
    throw new Error(
      `Backend не найден: ${executable}\n` +
        "Сначала выполните `npm run desktop:prepare`.",
    );
  }

  backendExit = null;
  backendProcess = spawn(executable, [], {
    env: {
      ...process.env,
      GAS_HYDRATE_DESKTOP_PORT: String(port),
      GAS_HYDRATE_DESKTOP_TOKEN: token,
      PYTHONUNBUFFERED: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });

  backendProcess.stdout.on("data", (chunk) => {
    writeLog(`backend stdout: ${chunk.toString().trimEnd()}`);
  });
  backendProcess.stderr.on("data", (chunk) => {
    writeLog(`backend stderr: ${chunk.toString().trimEnd()}`);
  });
  backendProcess.once("error", (error) => {
    backendExit = { code: null, signal: null, error };
    writeLog(`backend spawn error: ${error.stack || error.message}`);
  });
  backendProcess.once("exit", (code, signal) => {
    backendExit = { code, signal, error: null };
    writeLog(`backend exited: code=${code}, signal=${signal}`);
    backendProcess = null;

    if (!quitting && mainWindow) {
      dialog.showErrorBox(
        APP_NAME,
        "Локальный backend неожиданно завершился. " +
          `Подробности: ${path.join(app.getPath("logs"), "desktop.log")}`,
      );
      app.quit();
    }
  });
}

function healthRequest(port, token) {
  return new Promise((resolve) => {
    const request = http.get(
      {
        host: "127.0.0.1",
        port,
        path: `/_desktop/health/${token}`,
        timeout: 1_000,
      },
      (response) => {
        response.resume();
        resolve(response.statusCode === 200);
      },
    );
    request.once("timeout", () => {
      request.destroy();
      resolve(false);
    });
    request.once("error", () => resolve(false));
  });
}

function heartbeatRequest(port, token) {
  const request = http.request(
    {
      method: "POST",
      host: "127.0.0.1",
      port,
      path: `/_desktop/heartbeat/${token}`,
      timeout: 2_000,
    },
    (response) => response.resume(),
  );
  request.once("timeout", () => request.destroy());
  request.once("error", (error) => {
    writeLog(`heartbeat error: ${error.message}`);
  });
  request.end();
}

function startHeartbeat(port, token) {
  heartbeatTimer = setInterval(
    () => heartbeatRequest(port, token),
    HEARTBEAT_INTERVAL_MS,
  );
  heartbeatTimer.unref();
}

async function waitForBackend(port, token) {
  const deadline = Date.now() + STARTUP_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (backendExit !== null) {
      if (backendExit.error) {
        throw backendExit.error;
      }
      throw new Error(
        `Backend завершился: code=${backendExit.code}, signal=${backendExit.signal}`,
      );
    }
    if (await healthRequest(port, token)) {
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, HEALTH_RETRY_MS));
  }
  throw new Error("Backend не запустился за 60 секунд");
}

async function createMainWindow(port, token) {
  const origin = `http://127.0.0.1:${port}`;
  const window = new BrowserWindow({
    title: APP_NAME,
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 700,
    backgroundColor: "#111827",
    show: false,
    autoHideMenuBar: process.platform !== "darwin",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event, targetUrl) => {
    if (new URL(targetUrl).origin !== origin) {
      event.preventDefault();
    }
  });
  window.once("ready-to-show", () => window.show());
  window.on("closed", () => {
    mainWindow = null;
    app.quit();
  });

  await window.loadURL(`${origin}/_desktop/bootstrap/${token}`);
  return window;
}

function stopBackend() {
  if (!backendProcess) {
    return;
  }

  backendProcess.removeAllListeners("exit");
  backendProcess.kill();
  backendProcess = null;
}

async function startApplication() {
  logStream = createLogStream();
  const port = await findAvailablePort();
  const token = crypto.randomBytes(32).toString("hex");
  writeLog(`starting backend on 127.0.0.1:${port}`);

  startBackend(port, token);
  await waitForBackend(port, token);
  startHeartbeat(port, token);
  mainWindow = await createMainWindow(port, token);
}

const hasSingleInstanceLock = app.requestSingleInstanceLock();
if (!hasSingleInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  app.on("before-quit", () => {
    quitting = true;
    if (heartbeatTimer) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
    }
    stopBackend();
    if (logStream) {
      logStream.end();
      logStream = null;
    }
  });

  app.whenReady().then(startApplication).catch((error) => {
    writeLog(`startup error: ${error.stack || error.message}`);
    dialog.showErrorBox(
      APP_NAME,
      `${error.message}\n\nЛог: ${path.join(app.getPath("logs"), "desktop.log")}`,
    );
    app.quit();
  });
}
