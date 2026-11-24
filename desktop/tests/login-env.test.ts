import assert from "node:assert/strict";
import { test } from "node:test";

import { mergePath, pathFromShellOutput } from "../src/login-env.ts";

test("mergePath puts login shell entries first and drops duplicates", () => {
  assert.equal(
    mergePath("/usr/bin:/bin", "/opt/homebrew/bin:/usr/bin:/Users/x/.local/bin"),
    "/opt/homebrew/bin:/usr/bin:/Users/x/.local/bin:/bin",
  );
});

test("mergePath keeps the current PATH when the login shell gave nothing", () => {
  assert.equal(mergePath("/usr/bin:/bin", undefined), "/usr/bin:/bin");
  assert.equal(mergePath(undefined, undefined), "");
});

test("pathFromShellOutput ignores noise printed by shell startup files", () => {
  const output = "Welcome!\n__LITGLEANER_PATH__/a:/b__LITGLEANER_PATH__";
  assert.equal(pathFromShellOutput(output), "/a:/b");
  assert.equal(pathFromShellOutput("no marker"), undefined);
});

test("mergePath drops relative entries that could hijack commands", () => {
  assert.equal(mergePath("/usr/bin", ".:bin:/opt/homebrew/bin"), "/opt/homebrew/bin:/usr/bin");
});
