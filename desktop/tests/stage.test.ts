import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, posix, relative } from "node:path";
import { test } from "node:test";

import { stageConfigTemplates, TEMPLATE_CONFIG_FILES } from "../scripts/stage.mjs";

const EXPECTED_WHITELIST = [
  "app.yaml",
  "channels.yaml",
  "journals/core.yaml",
  "llm.yaml",
  "memory.yaml",
  "retention.yaml",
  "rubrics/default.json",
  "sources.yaml",
  "topics/demo-topic.yaml",
];

function collectFiles(dir: string, root = dir): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...collectFiles(full, root));
    } else if (entry.isFile()) {
      out.push(relative(root, full).replaceAll("\\", "/"));
    }
  }
  return out.sort();
}

test("TEMPLATE_CONFIG_FILES matches the exact 9-file whitelist", () => {
  assert.deepEqual([...TEMPLATE_CONFIG_FILES].sort(), EXPECTED_WHITELIST);
  assert.equal(TEMPLATE_CONFIG_FILES.length, 9);
});

for (const [name, newline] of [["LF", "\n"], ["CRLF", "\r\n"]]) {
  test(`Electron Builder packages the loading pages for both locales (${name})`, () => {
    const root = join(import.meta.dirname, "..");
    const config = readFileSync(join(root, "electron-builder.yml"), "utf-8")
      .replace(/\r?\n/g, newline);
    const files = config.match(/^files:[ \t]*\r?\n((?:[ \t]+- [^\r\n]*\r?\n)+)/m)?.[1] ?? "";
    const patterns = [...files.matchAll(/^\s*- (\S+)\s*$/gm)].map((match) => match[1]);
    for (const page of ["assets/loading.html", "assets/loading-en.html"]) {
      const matching = patterns.findLast((pattern) =>
        posix.matchesGlob(page, pattern.replace(/^!/, "")),
      );
      assert.ok(matching && !matching.startsWith("!"), `${page} is missing from the package`);
      assert.ok(readFileSync(join(root, page), "utf-8").length > 0, `${page} is empty`);
    }
  });
}

test("stageConfigTemplates copies only the 9 whitelisted files and excludes local/personal/bak files", () => {
  const root = mkdtempSync(join(tmpdir(), "litgleaner-stage-whitelist-"));
  try {
    const srcConfig = join(root, "repo", "config");
    const destConfig = join(root, "bundle", "config");

    for (const rel of EXPECTED_WHITELIST) {
      const target = join(srcConfig, rel);
      mkdirSync(dirname(target), { recursive: true });
      writeFileSync(target, `template:${rel}\n`, "utf-8");
    }

    const forbidden = [
      "llm.local.yaml",
      "app.local.yaml",
      "llm.yaml.bak",
      "sources.yaml.bak",
      "topics/topic.yaml",
      "topics/topic.draft.yaml",
      "topics/topic.glossary.yaml",
      "topics/topic-2.yaml",
      "topics/topic-2.draft.yaml",
      "topics/topic-2.glossary.yaml",
      "journals/personal.yaml",
      "rubrics/private.json",
    ];
    for (const rel of forbidden) {
      const target = join(srcConfig, rel);
      mkdirSync(dirname(target), { recursive: true });
      writeFileSync(target, `secret:${rel}\n`, "utf-8");
    }

    const dataFile = join(root, "repo", "data", "litgleaner.db");
    mkdirSync(dirname(dataFile), { recursive: true });
    writeFileSync(dataFile, "sqlite-secret", "utf-8");

    const copied = stageConfigTemplates(srcConfig, destConfig);
    assert.deepEqual([...copied].sort(), EXPECTED_WHITELIST);
    assert.deepEqual(collectFiles(destConfig), EXPECTED_WHITELIST);
    assert.equal(readFileSync(join(destConfig, "retention.yaml"), "utf-8"), "template:retention.yaml\n");
    assert.equal(readFileSync(join(destConfig, "topics/demo-topic.yaml"), "utf-8"), "template:topics/demo-topic.yaml\n");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test("stageConfigTemplates rejects missing files and directory entries instead of recursing", () => {
  const root = mkdtempSync(join(tmpdir(), "litgleaner-stage-guard-"));
  try {
    const srcConfig = join(root, "src");
    const destConfig = join(root, "dest");
    mkdirSync(join(srcConfig, "topics"), { recursive: true });
    writeFileSync(join(srcConfig, "topics", "secret.yaml"), "secret", "utf-8");

    assert.throws(() => stageConfigTemplates(srcConfig, destConfig, ["missing.yaml"]));
    assert.throws(() => stageConfigTemplates(srcConfig, destConfig, ["topics"]));
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test("staging real repository config copies only the 9 tracked templates and zero local files", () => {
  const root = mkdtempSync(join(tmpdir(), "litgleaner-stage-real-"));
  try {
    const repoConfig = join(import.meta.dirname, "..", "..", "config");
    const destConfig = join(root, "bundle", "config");
    stageConfigTemplates(repoConfig, destConfig);
    assert.deepEqual(collectFiles(destConfig), EXPECTED_WHITELIST);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
