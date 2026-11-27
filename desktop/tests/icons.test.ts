import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import {
  DEFAULT_ICON_SIZES,
  buildIcoFromPng,
  parseIcoEntries,
} from "../scripts/icons.mjs";

test("icons.mjs builds multi-size PNG-in-ICO matching icon.png", () => {
  const resources = join(import.meta.dirname, "..", "build-resources");
  const ico = buildIcoFromPng(readFileSync(join(resources, "icon.png")));
  const entries = parseIcoEntries(ico);
  assert.deepEqual(
    entries.map((entry) => entry.width),
    DEFAULT_ICON_SIZES,
  );
  assert.ok(entries.every((entry) => entry.isPng && entry.size > 0));
});
