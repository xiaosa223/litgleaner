import { app, BrowserWindow, dialog, Menu, nativeImage, nativeTheme, session, shell, Tray } from "electron";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import {
  desktopMessages,
  formatDesktopMessage,
  readConfiguredLocale,
  resolveDesktopLocale,
  type DesktopLocale,
} from "./i18n.ts";
import { dataLayout, packagedRuntime } from "./layout.ts";
import { classifyLink, originOf } from "./links.ts";
import { loginShellPath, mergePath } from "./login-env.ts";
import { ServiceProcess, ServiceStartError } from "./service.ts";
import {
  createWindowLifecycle,
  shouldHideOnWindowClose,
  shouldQuitOnAllWindowsClosed,
  shouldRestoreOnTrayClick,
  tintTemplatePng,
  trayIconChoice,
} from "./window-lifecycle.ts";

const ALLOWED_PERMISSIONS = new Set(["clipboard-sanitized-write", "notifications", "fullscreen"]);

const data = dataLayout(app.getPath("appData"));
let locale: DesktopLocale = readConfiguredLocale(data.config) ?? "zh-CN";
function messages() {
  return desktopMessages(locale);
}

app.setPath("userData", data.shellProfile);
app.setName(messages().productName);

let service: ServiceProcess | null = null;
let launchUrl: string | null = null;
let window: BrowserWindow | null = null;
let tray: Tray | null = null;
let themeListener: (() => void) | null = null;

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
    title: messages().productName,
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
    if (shouldHideOnWindowClose({ platform: process.platform, quitting: lifecycle.isQuitting(), hasTray: tray !== null })) {
      lifecycle.onWindowClose(event, created);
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
      void window.loadFile(assetPath(messages().loadingAsset));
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

function buildApplicationMenu(currentLocale: DesktopLocale): Menu {
  const m = desktopMessages(currentLocale);
  const fileMenu: Electron.MenuItemConstructorOptions = {
    label: m.menuFile,
    submenu: [
      { label: m.trayOpenReader, click: showWindow },
      { type: "separator" },
      process.platform === "darwin"
        ? { label: m.menuCloseWindow, role: "close" }
        : { label: m.menuQuit, role: "quit" },
    ],
  };
  const editMenu: Electron.MenuItemConstructorOptions = { label: m.menuEdit, role: "editMenu" };
  const viewMenu: Electron.MenuItemConstructorOptions = { label: m.menuView, role: "viewMenu" };
  const windowMenu: Electron.MenuItemConstructorOptions = { label: m.menuWindow, role: "windowMenu" };

  if (process.platform === "darwin") {
    const appMenu: Electron.MenuItemConstructorOptions = {
      label: m.productName,
      submenu: [
        { label: m.trayOpenReader, click: showWindow },
        { type: "separator" },
        { label: m.menuHide, role: "hide" },
        { label: m.menuHideOthers, role: "hideOthers" },
        { label: m.menuShowAll, role: "unhide" },
        { type: "separator" },
        { label: m.menuQuit, role: "quit" },
      ],
    };
    return Menu.buildFromTemplate([appMenu, fileMenu, editMenu, viewMenu, windowMenu]);
  }
  return Menu.buildFromTemplate([fileMenu, editMenu, viewMenu, windowMenu]);
}

function buildTrayIcon(): Electron.NativeImage {
  const choice = trayIconChoice(process.platform, nativeTheme.shouldUseDarkColors);
  const path = assetPath(choice.asset);
  if (choice.tintRgb !== null) {
    try {
      return nativeImage.createFromBuffer(tintTemplatePng(readFileSync(path), choice.tintRgb));
    } catch {
      return nativeImage.createFromPath(path);
    }
  }
  const icon = nativeImage.createFromPath(path);
  if (choice.template) {
    icon.setTemplateImage(true);
  }
  return icon;
}

function createTray(): Tray {
  const m = messages();
  const created = new Tray(buildTrayIcon());
  created.setToolTip(m.productName);
  created.setContextMenu(
    Menu.buildFromTemplate([
      { label: m.trayOpenReader, click: showWindow },
      { type: "separator" },
      { label: m.trayQuit, click: () => app.quit() },
    ]),
  );
  if (shouldRestoreOnTrayClick(process.platform)) {
    const restore = () => lifecycle.onTrayClick();
    created.on("click", restore);
    created.on("double-click", restore);
  }
  if (trayIconChoice(process.platform, nativeTheme.shouldUseDarkColors).tintRgb !== null) {
    themeListener = () => tray?.setImage(buildTrayIcon());
    nativeTheme.on("updated", themeListener);
  }
  return created;
}

const lifecycle = createWindowLifecycle({
  platform: process.platform,
  hasTray: () => tray !== null,
  hasService: () => service !== null,
  onShowWindow: showWindow,
  stopService: async () => {
    await service?.stop();
    service = null;
  },
  destroyTray: () => {
    if (themeListener !== null) {
      nativeTheme.off("updated", themeListener);
      themeListener = null;
    }
    tray?.destroy();
    tray = null;
  },
  quitApp: () => app.quit(),
});

async function serviceEnvironment(): Promise<NodeJS.ProcessEnv> {
  if (process.platform === "win32") {
    return { ...process.env };
  }
  const login = await loginShellPath(process.env.SHELL ?? "/bin/zsh");
  return { ...process.env, PATH: mergePath(process.env.PATH, login) };
}

async function reportStartFailure(error: unknown): Promise<void> {
  if (lifecycle.isQuitting()) {
    return;
  }
  const m = messages();
  const logFile = error instanceof ServiceStartError ? error.logFile : service?.logFile;
  const reason = error instanceof Error ? error.message : String(error);
  const tail = service?.logTail() ?? "";
  await dialog.showMessageBox({
    type: "error",
    title: m.productName,
    message: formatDesktopMessage(m.startFailureMessage, { reason }),
    detail: formatDesktopMessage(m.startFailureDetail, {
      tail: tail.trim().split("\n").slice(-12).join("\n"),
      logFile: logFile ?? m.logNone,
    }),
    buttons: [m.quitButton],
  });
  app.quit();
}

async function onUnexpectedExit(code: number | null): Promise<void> {
  const m = messages();
  const { response } = await dialog.showMessageBox({
    type: "error",
    title: m.productName,
    message: formatDesktopMessage(m.unexpectedExitMessage, { code: String(code) }),
    detail: formatDesktopMessage(m.unexpectedExitDetail, { logFile: service?.logFile ?? "" }),
    buttons: [m.restartButton, m.quitButton],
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
  if (lifecycle.isQuitting()) {
    return;
  }
  service = new ServiceProcess(runtime, data, env, locale);
  try {
    openReader(await service.start((code) => void onUnexpectedExit(code)));
  } catch (error) {
    await reportStartFailure(error);
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", showWindow);
  app.on("activate", showWindow);
  app.on("window-all-closed", () => {
    if (shouldQuitOnAllWindowsClosed({ platform: process.platform, quitting: lifecycle.isQuitting(), hasTray: tray !== null })) {
      lifecycle.onWindowAllClosed();
    }
  });
  app.on("before-quit", (event) => {
    void lifecycle.onBeforeQuit(event);
  });
  void app.whenReady().then(async () => {
    locale = resolveDesktopLocale(data.config, app.getLocale());
    app.setName(messages().productName);
    Menu.setApplicationMenu(buildApplicationMenu(locale));
    restrictPermissions();
    tray = createTray();
    showWindow();
    await startService();
  });
}
