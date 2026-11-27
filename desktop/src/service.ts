import { spawn, type ChildProcess } from "node:child_process";
import { createWriteStream, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";

import { serveArguments, type DataLayout, type RuntimeLayout } from "./layout.ts";
import { launchUrlFrom } from "./links.ts";

const READY_TIMEOUT_MS = 120_000;
const STOP_GRACE_MS = 8_000;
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

  constructor(runtime: RuntimeLayout, data: DataLayout, env: NodeJS.ProcessEnv) {
    this.runtime = runtime;
    this.data = data;
    this.env = env;
    this.logFile = join(data.logs, "service.log");
  }

  start(onUnexpectedExit: (code: number | null) => void): Promise<string> {
    mkdirSync(this.data.logs, { recursive: true });
    const log = createWriteStream(this.logFile, { flags: "a" });
    log.on("error", () => undefined);
    log.write(`\n--- ${new Date().toISOString()} 启动服务 ---\n`);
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
        reject(new ServiceStartError("服务在规定时间内没有就绪", this.logFile));
        void this.stop();
      }, READY_TIMEOUT_MS);
      let ready = false;
      createInterface({ input: child.stdout! }).on("line", (line) => {
        const url = launchUrlFrom(line);
        log.write(url ? "领读器启动链接已就绪\n" : `${line}\n`);
        if (url && !ready) {
          ready = true;
          clearTimeout(timer);
          resolve(url);
        }
      });
      child.on("error", (error) => {
        clearTimeout(timer);
        reject(new ServiceStartError(`无法启动内置 Python：${error.message}`, this.logFile));
      });
      child.on("close", (code) => {
        clearTimeout(timer);
        this.child = null;
        log.end(`--- 服务退出，代码 ${code} ---\n`, () => {
          if (!ready) {
            reject(new ServiceStartError(`服务启动失败（退出代码 ${code}）`, this.logFile));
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
    const child = this.child;
    this.stopping = true;
    if (child === null || child.pid === undefined || child.exitCode !== null) {
      return Promise.resolve();
    }
    const pid = child.pid;
    return new Promise((resolve) => {
      const force = setTimeout(() => killTree(pid, "SIGKILL"), STOP_GRACE_MS);
      child.once("close", () => {
        clearTimeout(force);
        resolve();
      });
      child.stdin?.end();
      killTree(pid, "SIGINT");
    });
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

function killTree(pid: number, signal: NodeJS.Signals): void {
  try {
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true });
    } else {
      process.kill(-pid, signal);
    }
  } catch {
    return;
  }
}
