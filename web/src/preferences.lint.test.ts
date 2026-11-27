import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL(".", import.meta.url));

function sources(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

test("前端不用 localStorage 保存偏好", () => {
  const offenders = sources(root)
    .filter((path) => /\blocalStorage\b/.test(readFileSync(path, "utf8")))
    .map((path) => relative(root, path));
  assert.deepEqual(
    offenders,
    [],
    "浏览器本地存储按端口隔离，服务每次启动换端口后就丢了（ADR 0037）。偏好和进行中任务的编号改用 web/src/prefs.ts 的 usePref、readPref、writePref 或 savedTask、saveTask，它们存在服务的 /api/preferences。",
  );
});
