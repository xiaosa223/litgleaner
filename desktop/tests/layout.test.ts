import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { dataLayout, packagedRuntime, serveArguments } from "../src/layout.ts";

test("data lives in the system app data directory, shell profile kept apart", () => {
  const data = dataLayout("/Users/x/Library/Application Support");
  assert.equal(data.root, join("/Users/x/Library/Application Support", "litgleaner"));
  assert.equal(data.config, join(data.root, "config"));
  assert.notEqual(data.shellProfile, data.config);
});

test("serve gets the data config and the read-only bundle, never opens a browser", () => {
  const runtime = packagedRuntime("/App/Contents/Resources", "darwin");
  assert.equal(runtime.python, join("/App/Contents/Resources", "python", "bin", "python3"));
  const args = serveArguments(runtime, dataLayout("/AppData"));
  assert.deepEqual(args.slice(0, 4), ["-m", "litgleaner.cli", "serve", "--no-open"]);
  assert.ok(args.includes("--exit-on-stdin-close"), "外壳崩溃时服务要随标准输入关闭而停止（ADR 0036）");
  assert.equal(args[args.indexOf("--config") + 1], join("/AppData", "litgleaner", "config"));
  assert.equal(args[args.indexOf("--bundle") + 1], join("/App/Contents/Resources", "bundle"));
});

test("windows runtime uses python.exe at the runtime root", () => {
  assert.equal(packagedRuntime("C:\\R", "win32").python, join("C:\\R", "python", "python.exe"));
});

test("dataLayout follows valid data-dir.json pointer while isolating shellProfile", () => {
  const base = mkdtempSync(join(tmpdir(), "litgleaner-layout-"));
  try {
    const pointerDir = join(base, "litgleaner");
    mkdirSync(pointerDir, { recursive: true });
    const target = join(base, "custom-library");
    writeFileSync(join(pointerDir, "data-dir.json"), JSON.stringify({ data_dir: target }), "utf-8");
    const layout = dataLayout(base);
    assert.equal(layout.root, target);
    assert.equal(layout.config, join(target, "config"));
    assert.equal(layout.logs, join(target, "logs"));
    assert.equal(layout.shellProfile, join(pointerDir, "shell"));
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test("dataLayout ignores corrupted or relative data-dir.json", () => {
  const base = mkdtempSync(join(tmpdir(), "litgleaner-layout-bad-"));
  try {
    const pointerDir = join(base, "litgleaner");
    mkdirSync(pointerDir, { recursive: true });
    writeFileSync(join(pointerDir, "data-dir.json"), JSON.stringify({ data_dir: "relative/path" }), "utf-8");
    assert.equal(dataLayout(base).root, pointerDir);
    writeFileSync(join(pointerDir, "data-dir.json"), "{not json", "utf-8");
    assert.equal(dataLayout(base).root, pointerDir);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});
