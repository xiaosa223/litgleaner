import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { EventEmitter } from "node:events";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import {
  rotateLogFiles,
  stopChildProcess,
  type StoppableChild,
} from "../src/service-control.ts";

class FakeChild extends EventEmitter implements StoppableChild {
  readonly pid = 4242;
  exitCode: number | null = null;
  stdinEnded = false;
  readonly stdin = {
    end: () => {
      this.stdinEnded = true;
    },
  };
}

test("win32 stop closes stdin cleanly without immediate taskkill", async () => {
  const child = new FakeChild();
  const kills: Array<{ pid: number; signal: string }> = [];
  const pending = stopChildProcess(child, {
    platform: "win32",
    graceMs: 50,
    killProcessTree: (pid, signal) => {
      kills.push({ pid, signal });
    },
  });
  assert.equal(child.stdinEnded, true);
  assert.deepEqual(kills, []);
  child.exitCode = 0;
  child.emit("close");
  await pending;
  assert.deepEqual(kills, []);
});

test("win32 stop falls back to force kill only after grace period expires", async () => {
  const child = new FakeChild();
  const kills: Array<{ pid: number; signal: string }> = [];
  await stopChildProcess(child, {
    platform: "win32",
    graceMs: 15,
    killProcessTree: (pid, signal) => {
      kills.push({ pid, signal });
      child.exitCode = 1;
      child.emit("close");
    },
  });
  assert.deepEqual(kills, [{ pid: 4242, signal: "SIGKILL" }]);
});

test("posix stop closes stdin and sends immediate SIGINT", async () => {
  const child = new FakeChild();
  const kills: Array<{ pid: number; signal: string }> = [];
  const pending = stopChildProcess(child, {
    platform: "darwin",
    graceMs: 50,
    killProcessTree: (pid, signal) => {
      kills.push({ pid, signal });
      child.exitCode = 0;
      child.emit("close");
    },
  });
  await pending;
  assert.equal(child.stdinEnded, true);
  assert.deepEqual(kills, [{ pid: 4242, signal: "SIGINT" }]);
});

test("rotateLogFiles rotates oversized logs up to configured backup count", () => {
  const dir = mkdtempSync(join(tmpdir(), "litgleaner-log-rot-"));
  try {
    const log = join(dir, "service.log");
    writeFileSync(log, "v1-data");
    rotateLogFiles(log, 100, 3);
    assert.equal(readFileSync(log, "utf-8"), "v1-data");

    writeFileSync(log, "A".repeat(120));
    rotateLogFiles(log, 100, 2);
    assert.equal(readFileSync(`${log}.1`, "utf-8"), "A".repeat(120));

    writeFileSync(log, "B".repeat(120));
    rotateLogFiles(log, 100, 2);
    assert.equal(readFileSync(`${log}.1`, "utf-8"), "B".repeat(120));
    assert.equal(readFileSync(`${log}.2`, "utf-8"), "A".repeat(120));

    writeFileSync(log, "C".repeat(120));
    rotateLogFiles(log, 100, 2);
    assert.equal(readFileSync(`${log}.1`, "utf-8"), "C".repeat(120));
    assert.equal(readFileSync(`${log}.2`, "utf-8"), "B".repeat(120));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
