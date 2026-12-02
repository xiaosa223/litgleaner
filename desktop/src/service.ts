import { spawn, type ChildProcess } from "node:child_process";
import { createWriteStream, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";

import { desktopMessages, formatDesktopMessage, type DesktopLocale } from "./i18n.ts";
import { serveArguments, type DataLayout, type RuntimeLayout } from "./layout.ts";
import { launchUrlFrom } from "./links.ts";
import { rotateLogFiles, stopChildProcess } from "./service-control.ts";

const READY_TIMEOUT_MS = 120_000;
const LOG_TAIL_BYTES = 4_000;

export class ServiceStartError extends Error {
  readonly logFile: string;

  constructor(message: string, logFile: string) {
    super(message);
    this.logFile = logFile;
  }
}

export class ServiceProcess {
  private child: ChildProcess | null = null;
  private stopping = false;
  readonly logFile: string;

  private readonly runtime: RuntimeLayout;
  private readonly data: DataLayout;
  private readonly env: NodeJS.ProcessEnv;
  private readonly locale: DesktopLocale;

  constructor(runtime: RuntimeLayout, data: DataLayout, env: NodeJS.ProcessEnv, locale: DesktopLocale = "zh-CN") {
    this.runtime = runtime;
    this.data = data;
    this.env = env;
    this.locale = locale;
    this.logFile = join(data.logs, "service.log");
  }

  start(onUnexpectedExit: (code: number | null) => void): Promise<string> {
    const m = desktopMessages(this.locale);
    mkdirSync(this.data.logs, { recursive: true });
    rotateLogFiles(this.logFile);
    const log = createWriteStream(this.logFile, { flags: "a" });
    log.on("error", () => undefined);
    log.write(`\n${formatDesktopMessage(m.logStarting, { timestamp: new Date().toISOString() })}\n`);
    const child = spawn(this.runtime.python, serveArguments(this.runtime, this.data), {
      env: serviceEnvironment(this.env),
      stdio: ["pipe", "pipe", "pipe"],
      detached: process.platform !== "win32",
      windowsHide: true,
    });
    this.child = child;
    child.stderr?.pipe(log, { end: false });
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        reject(new ServiceStartError(m.startTimeout, this.logFile));
        void this.stop();
      }, READY_TIMEOUT_MS);
      let ready = false;
      createInterface({ input: child.stdout! }).on("line", (line) => {
        const url = launchUrlFrom(line);
        log.write(url ? `${m.launchUrlReady}\n` : `${line}\n`);
        if (url && !ready) {
          ready = true;
          clearTimeout(timer);
          resolve(url);
        }
      });
      child.on("error", (error) => {
        clearTimeout(timer);
        reject(new ServiceStartError(formatDesktopMessage(m.pythonSpawnFailed, { reason: error.message }), this.logFile));
      });
      child.on("close", (code) => {
        clearTimeout(timer);
        this.child = null;
        log.end(`${formatDesktopMessage(m.logExited, { code: String(code) })}\n`, () => {
          if (!ready) {
            reject(new ServiceStartError(formatDesktopMessage(m.startFailedExit, { code: String(code) }), this.logFile));
          } else if (!this.stopping) {
            onUnexpectedExit(code);
          }
        });
      });
    });
  }

  logTail(): string {
    try {
      const text = readFileSync(this.logFile, "utf-8");
      return text.slice(-LOG_TAIL_BYTES);
    } catch {
      return "";
    }
  }

  stop(): Promise<void> {
    this.stopping = true;
    return stopChildProcess(this.child);
  }
}

const INHERITED_PYTHON_VARIABLES = ["PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE"];

export function serviceEnvironment(base: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  const kept = Object.entries(base).filter(([name]) => !INHERITED_PYTHON_VARIABLES.includes(name));
  return {
    ...Object.fromEntries(kept),
    PYTHONUNBUFFERED: "1",
    PYTHONIOENCODING: "utf-8",
    PYTHONNOUSERSITE: "1",
  };
}
