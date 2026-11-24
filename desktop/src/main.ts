import { app, BrowserWindow, dialog, Menu, nativeImage, session, shell, Tray } from "electron";
import { join } from "node:path";

import { dataLayout, packagedRuntime } from "./layout.ts";
import { classifyLink, originOf } from "./links.ts";
import { loginShellPath, mergePath } from "./login-env.ts";
import { ServiceProcess, ServiceStartError } from "./service.ts";

const PRODUCT = "拾穗 LitGleaner";
const ALLOWED_PERMISSIONS = new Set(["clipboard-sanitized-write", "notifications", "fullscreen"]);

const data = dataLayout(app.getPath("appData"));
app.setPath("userData", data.shellProfile);
app.setName(PRODUCT);

let service: ServiceProcess | null = null;
let launchUrl: string | null = null;
let window: BrowserWindow | null = null;
let tray: Tray | null = null;
let quitting = false;

function resourcesRoot(): string {
  return app.isPackaged ? process.resourcesPath : join(import.meta.dirname, "..", "build", "stage");
}

function assetPath(name: string): string {
  return join(import.meta.dirname, "..", "assets", name);
}

function serviceOrigin(): string {
  return launchUrl === null ? "" : originOf(launchUrl);
}

function guardNavigation(contents: Electron.WebContents): void {
  contents.setWindowOpenHandler(({ url }) => {
    const target = classifyLink(url, serviceOrigin());
    if (target === "app") {
      void contents.loadURL(url);
    } else if (target === "external") {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });
  contents.on("will-navigate", (event, url) => {
    const target = classifyLink(url, serviceOrigin());
    if (target === "app") {
      return;
    }
    event.preventDefault();
    if (target === "external") {
      void shell.openExternal(url);
    }
  });
}

function restrictPermissions(): void {
  session.defaultSession.setPermissionRequestHandler((_contents, permission, callback) => {
    callback(ALLOWED_PERMISSIONS.has(permission));
  });
}

function createWindow(): BrowserWindow {
  const created = new BrowserWindow({
    width: 1360,
    height: 880,
    minWidth: 960,
    minHeight: 640,
    title: PRODUCT,
    show: false,
    backgroundColor: "#f5f5f7",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      spellcheck: false,
    },
  });
  guardNavigation(created.webContents);
  created.once("ready-to-show", () => created.show());
  created.on("close", (event) => {
    if (!quitting && process.platform === "darwin") {
      event.preventDefault();
      created.hide();
    }
  });
  created.on("closed", () => {
    window = null;
  });
  return created;
}

function showWindow(): void {
  if (window === null) {
    window = createWindow();
    if (launchUrl === null) {
      void window.loadFile(assetPath("loading.html"));
    } else {
      void window.loadURL(launchUrl);
    }
    return;
  }
  if (window.isMinimized()) {
    window.restore();
  }
  window.show();
  window.focus();
}

function openReader(url: string): void {
  launchUrl = url;
  if (window === null) {
    showWindow();
    return;
  }
  void window.loadURL(url);
}

function createTray(): Tray {
  const icon = nativeImage.createFromPath(assetPath("trayTemplate.png"));
  icon.setTemplateImage(true);
  const created = new Tray(icon);
  created.setToolTip(PRODUCT);
  created.setContextMenu(
    Menu.buildFromTemplate([
      { label: "打开领读器", click: showWindow },
      { type: "separator" },
      { label: "退出拾穗", click: () => app.quit() },
    ]),
  );
  return created;
}

async function serviceEnvironment(): Promise<NodeJS.ProcessEnv> {
  if (process.platform === "win32") {
    return { ...process.env };
  }
  const login = await loginShellPath(process.env.SHELL ?? "/bin/zsh");
  return { ...process.env, PATH: mergePath(process.env.PATH, login) };
}

async function reportStartFailure(error: unknown): Promise<void> {
  if (quitting) {
    return;
  }
  const logFile = error instanceof ServiceStartError ? error.logFile : service?.logFile;
  const reason = error instanceof Error ? error.message : String(error);
  const tail = service?.logTail() ?? "";
  await dialog.showMessageBox({
    type: "error",
    title: PRODUCT,
    message: `拾穗没能启动：${reason}`,
    detail: `${tail.trim().split("\n").slice(-12).join("\n")}\n\n完整日志：${logFile ?? "无"}`,
    buttons: ["退出"],
  });
  app.quit();
}

async function onUnexpectedExit(code: number | null): Promise<void> {
  const { response } = await dialog.showMessageBox({
    type: "error",
    title: PRODUCT,
    message: `拾穗的后台服务意外退出（代码 ${code}）`,
    detail: `日志：${service?.logFile ?? ""}`,
    buttons: ["重新启动", "退出"],
    defaultId: 0,
  });
  if (response === 0) {
    await startService();
  } else {
    app.quit();
  }
}

async function startService(): Promise<void> {
  const runtime = packagedRuntime(resourcesRoot(), process.platform);
  const env = await serviceEnvironment();
  if (quitting) {
    return;
  }
  service = new ServiceProcess(runtime, data, env);
  try {
    openReader(await service.start((code) => void onUnexpectedExit(code)));
  } catch (error) {
    await reportStartFailure(error);
  }
}

async function stopAndQuit(): Promise<void> {
  await service?.stop();
  service = null;
  tray?.destroy();
  tray = null;
  app.quit();
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", showWindow);
  app.on("activate", showWindow);
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") {
      app.quit();
    }
  });
  app.on("before-quit", (event) => {
    quitting = true;
    if (service !== null) {
      event.preventDefault();
      void stopAndQuit();
    }
  });
  void app.whenReady().then(async () => {
    restrictPermissions();
    tray = createTray();
    showWindow();
    await startService();
  });
}
