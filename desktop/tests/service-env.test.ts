import assert from "node:assert/strict";
import { test } from "node:test";

import { serviceEnvironment } from "../src/service.ts";

test("bundled python ignores the user's python environment and site packages", () => {
  const env = serviceEnvironment({
    PATH: "/usr/bin",
    PYTHONPATH: "/somewhere",
    PYTHONHOME: "/other",
    PYTHONSTARTUP: "/x.py",
    PYTHONUSERBASE: "/u",
  });
  assert.equal(env.PATH, "/usr/bin");
  for (const name of ["PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE"]) {
    assert.equal(name in env, false, name);
  }
  assert.equal(env.PYTHONNOUSERSITE, "1");
  assert.equal(env.PYTHONUNBUFFERED, "1");
});
