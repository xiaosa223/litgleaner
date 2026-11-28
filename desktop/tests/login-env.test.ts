import assert from "node:assert/strict";
import { delimiter, resolve } from "node:path";
import { test } from "node:test";

import { mergePath, pathFromShellOutput } from "../src/login-env.ts";

const p = (...parts: string[]) => resolve("/", ...parts);

test("mergePath puts login shell entries first and drops duplicates", () => {
  const current = [p("usr", "bin"), p("bin")].join(delimiter);
  const login = [p("opt", "homebrew", "bin"), p("usr", "bin"), p("Users", "x", ".local", "bin")].join(delimiter);
  assert.equal(
    mergePath(current, login),
    [p("opt", "homebrew", "bin"), p("usr", "bin"), p("Users", "x", ".local", "bin"), p("bin")].join(delimiter),
  );
});

test("mergePath keeps the current PATH when the login shell gave nothing", () => {
  const current = [p("usr", "bin"), p("bin")].join(delimiter);
  assert.equal(mergePath(current, undefined), current);
  assert.equal(mergePath(undefined, undefined), "");
});

test("pathFromShellOutput ignores noise printed by shell startup files", () => {
  const output = "Welcome!\n__LITGLEANER_PATH__/a:/b__LITGLEANER_PATH__";
  assert.equal(pathFromShellOutput(output), "/a:/b");
  assert.equal(pathFromShellOutput("no marker"), undefined);
});

test("mergePath drops relative entries that could hijack commands", () => {
  const usrBin = p("usr", "bin");
  const brewBin = p("opt", "homebrew", "bin");
  assert.equal(mergePath(usrBin, [".", "bin", brewBin].join(delimiter)), [brewBin, usrBin].join(delimiter));
});
