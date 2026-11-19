import assert from "node:assert/strict";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const root = fileURLToPath(new URL("../", import.meta.url));

async function buildSurveyAssets(revision: string) {
  const result = await build({
    root,
    logLevel: "silent",
    build: { write: false, reportCompressedSize: false },
    plugins: [{
      name: "survey-stage-build-test",
      transform(code, id) {
        if (id.endsWith("/src/main.tsx")) return `${code}\ndocument.documentElement.dataset.buildTest = ${JSON.stringify(revision)};`;
      },
    }],
  });
  assert.ok("output" in result, "调研舞台检查需要一次完整构建");
  const files = new Map(result.output.map((file) => [file.fileName, file]));
  const chunks = result.output.filter((file) => file.type === "chunk");
  const entry = chunks.find((chunk) => chunk.isEntry);
  const stage = chunks.find((chunk) => chunk.facadeModuleId?.endsWith("/stagePainter.ts"));
  assert.ok(entry, "构建应输出主入口");
  assert.ok(stage?.isDynamicEntry, "调研进度应通过 SurveyStage 按需加载舞台渲染模块");

  const staticFiles = (rootFile: string) => {
    const loaded = new Set([rootFile]);
    for (const fileName of loaded) {
      const file = files.get(fileName);
      assert.ok(file, `构建缺少依赖资源 ${fileName}`);
      if (file.type !== "chunk") continue;
      for (const dependency of file.imports) loaded.add(dependency);
    }
    return loaded;
  };

  assert.ok(!staticFiles(entry.fileName).has(stage.fileName), "在 SurveyStage 首次显示时加载 3D 渲染模块");
  return { entryFile: entry.fileName, stageFiles: [...staticFiles(stage.fileName)].sort() };
}

test("主入口更新后，已打开的页面仍能加载原来的调研舞台", async () => {
  const before = await buildSurveyAssets("before");
  const after = await buildSurveyAssets("after");
  assert.notEqual(before.entryFile, after.entryFile, "测试必须生成两个不同版本的主入口");
  assert.deepEqual(before.stageFiles, after.stageFiles, "主入口更新使旧标签丢失舞台资源。请在 web/vite.config.ts 中将舞台和主入口共用的进度模块独立分包");
});
