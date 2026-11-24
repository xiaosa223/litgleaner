import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

const SOURCE = join(import.meta.dirname, "..", "src");
const IMPORT = /\bfrom\s+"([^"]+)"|\bimport\s*\(\s*"([^"]+)"\s*\)|\brequire\s*\(\s*"([^"]+)"\s*\)/g;
const ALLOWED = /^(node:[\w/]+|electron|\.\/[\w-]+\.ts)$/;

test("desktop shell only imports node builtins, electron and its own modules", () => {
  const violations = readdirSync(SOURCE)
    .filter((name) => name.endsWith(".ts"))
    .flatMap((name) =>
      [...readFileSync(join(SOURCE, name), "utf-8").matchAll(IMPORT)]
        .map((match) => match[1] ?? match[2] ?? match[3])
        .filter((specifier) => !ALLOWED.test(specifier))
        .map((specifier) => `${name}: ${specifier}`),
    );
  assert.deepEqual(
    violations,
    [],
    "桌面外壳只管窗口和进程（ADR 0030）：业务逻辑放进 Python 服务，界面放进 web/ 并通过服务加载，外壳不导入第三方包或 web/ 代码",
  );
});
