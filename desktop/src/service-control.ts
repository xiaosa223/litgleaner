import { spawn } from "node:child_process";
import { existsSync, renameSync, rmSync, statSync } from "node:fs";

export const LOG_MAX_BYTES = 10 * 1024 * 1024;
export const LOG_BACKUPS = 5;
export const STOP_GRACE_MS = 8_000;

export interface StoppableChild {
  readonly pid?: number;
  readonly exitCode: number | null;
  readonly stdin?: { end(): unknown } | null;
  once(event: "close", listener: () => void): unknown;
}

export interface StopOptions {
  readonly platform?: NodeJS.Platform;
  readonly graceMs?: number;
  readonly killProcessTree?: (pid: number, signal: NodeJS.Signals) => void;
}

export function rotateLogFiles(
  logFile: string,
  maxBytes = LOG_MAX_BYTES,
  maxBackups = LOG_BACKUPS,
): void {
  if (!existsSync(logFile) || statSync(logFile).size < maxBytes) {
    return;
  }
  if (maxBackups < 1) {
    rmSync(logFile, { force: true });
    return;
  }
  rmSync(`${logFile}.${maxBackups}`, { force: true });
  for (let index = maxBackups - 1; index >= 1; index -= 1) {
    const src = `${logFile}.${index}`;
    const dest = `${logFile}.${index + 1}`;
    if (existsSync(src)) {
      rmSync(dest, { force: true });
      renameSync(src, dest);
    }
  }
  renameSync(logFile, `${logFile}.1`);
}

export function killProcessTree(
  pid: number,
  signal: NodeJS.Signals,
  platform: NodeJS.Platform = process.platform,
): void {
  try {
    if (platform === "win32") {
      spawn("taskkill", ["/pid", String(pid), "/T", "/F"], { windowsHide: true });
    } else {
      process.kill(-pid, signal);
    }
  } catch {
    return;
  }
}

export function stopChildProcess(
  child: StoppableChild | null,
  options: StopOptions = {},
): Promise<void> {
  if (child === null || child.pid === undefined || child.exitCode !== null) {
    return Promise.resolve();
  }
  const pid = child.pid;
  const platform = options.platform ?? process.platform;
  const graceMs = options.graceMs ?? STOP_GRACE_MS;
  const terminate =
    options.killProcessTree ?? ((targetPid, sig) => killProcessTree(targetPid, sig, platform));

  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) {
        return;
      }
      settled = true;
      clearTimeout(force);
      resolve();
    };
    const force = setTimeout(() => {
      terminate(pid, "SIGKILL");
    }, graceMs);
    child.once("close", finish);
    child.stdin?.end();
    if (platform !== "win32") {
      terminate(pid, "SIGINT");
    }
  });
}
