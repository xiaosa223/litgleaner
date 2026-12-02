import { execFileSync } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, readdirSync, realpathSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const PYTHON_VERSION = "3.12";
const EXTRAS = ["feishu"];
export const TEMPLATE_CONFIG_FILES = Object.freeze([
  "app.yaml",
  "channels.yaml",
  "llm.yaml",
  "memory.yaml",
  "retention.yaml",
  "sources.yaml",
  "journals/core.yaml",
  "rubrics/default.json",
  "topics/demo-topic.yaml",
]);
const PRUNE_STDLIB = ["test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3"];
const PRUNE_ROOT = ["include", "share"];
const UV_PLATFORMS = {
  "darwin-arm64": { python: "cpython-3.12-macos-aarch64-none", target: "aarch64-apple-darwin" },
  "darwin-x64": { python: "cpython-3.12-macos-x86_64-none", target: "x86_64-apple-darwin" },
  "win32-x64": { python: "cpython-3.12-windows-x86_64-none", target: "x86_64-pc-windows-msvc" },
};

const desktop = resolve(import.meta.dirname, "..");
const repo = resolve(desktop, "..");
const build = join(desktop, "build");
const stage = join(build, "stage");

export function stageConfigTemplates(sourceConfigDir, targetConfigDir, files = TEMPLATE_CONFIG_FILES) {
  const copied = [];
  for (const rel of files) {
    const src = join(sourceConfigDir, rel);
    if (!existsSync(src) || !statSync(src).isFile()) {
      throw new Error(`配置白名单文件缺失或不是常规文件：${src}`);
    }
    const dest = join(targetConfigDir, rel);
    mkdirSync(dirname(dest), { recursive: true });
    copyFileSync(src, dest);
    copied.push(rel);
  }
  return copied;
}

function resolvePlatform(arch) {
  const platformKey = `${process.platform}-${arch}`;
  const platform = UV_PLATFORMS[platformKey];
  if (platform === undefined) {
    throw new Error(`不支持的打包平台 ${platformKey}，可选：${Object.keys(UV_PLATFORMS).join("、")}`);
  }
  return { platformKey, platform };
}

function run(command, args, options = {}) {
  process.stdout.write(`$ ${command} ${args.join(" ")}\n`);
  return execFileSync(command, args, { stdio: "inherit", cwd: repo, ...options });
}

function capture(command, args) {
  return execFileSync(command, args, { cwd: repo, encoding: "utf-8" }).trim();
}

function buildWeb(skipWeb) {
  if (!skipWeb) {
    const cli = process.env.npm_execpath;
    if (cli) {
      run(process.execPath, [cli, "--dir", "web", "build"]);
    } else {
      run("pnpm", ["--dir", "web", "build"]);
    }
  }
  if (!existsSync(join(repo, "src/litgleaner/server/static/index.html"))) {
    throw new Error("没有领读器前端构建产物：先执行 (cd web && pnpm build)，或去掉 --skip-web");
  }
}

function buildWheel() {
  const out = join(build, "wheel");
  rmSync(out, { recursive: true, force: true });
  run("uv", ["build", "--wheel", "--out-dir", out]);
  const wheels = readdirSync(out).filter((name) => name.endsWith(".whl"));
  if (wheels.length !== 1) {
    throw new Error(`期望 1 个 wheel，实际 ${wheels.length} 个：${wheels.join(", ")}`);
  }
  return join(out, wheels[0]);
}

function stagePython(platform) {
  run("uv", ["python", "install", platform.python]);
  const executable = realpathSync(capture("uv", ["python", "find", "--system", "--managed-python", platform.python]));
  const home = process.platform === "win32" ? dirname(executable) : dirname(dirname(executable));
  if (existsSync(join(home, "pyvenv.cfg"))) {
    throw new Error(`${home} 是虚拟环境，不能打包：需要 uv 管理的独立 CPython`);
  }
  const target = join(stage, "python");
  cpSync(home, target, { recursive: true, verbatimSymlinks: true });
  const stdlib = process.platform === "win32" ? join(target, "Lib") : join(target, "lib", `python${PYTHON_VERSION}`);
  for (const name of PRUNE_STDLIB) {
    rmSync(join(stdlib, name), { recursive: true, force: true });
  }
  for (const name of PRUNE_ROOT) {
    rmSync(join(target, name), { recursive: true, force: true });
  }
  const libraries = join(target, "lib");
  for (const name of existsSync(libraries) ? readdirSync(libraries) : []) {
    if (/^(tcl|tk|itcl|thread)\d/.test(name)) {
      rmSync(join(libraries, name), { recursive: true, force: true });
    }
  }
  return process.platform === "win32" ? join(target, "python.exe") : join(target, "bin", "python3");
}

function installPackages(python, wheel, platform) {
  const requirements = join(build, "requirements.txt");
  const extras = EXTRAS.flatMap((extra) => ["--extra", extra]);
  run("uv", ["export", "--frozen", "--no-dev", ...extras, "--no-emit-project", "--format", "requirements-txt", "-o", requirements]);
  const common = ["pip", "install", "--python", python, "--break-system-packages", "--python-platform", platform.target, "--compile-bytecode"];
  run("uv", [...common, "--require-hashes", "-r", requirements]);
  run("uv", [...common, "--no-deps", wheel]);
  run("uv", ["pip", "uninstall", "--python", python, "--break-system-packages", "pip"]);
}

function stageBundle() {
  const bundle = join(stage, "bundle");
  stageConfigTemplates(join(repo, "config"), join(bundle, "config"));
  cpSync(join(repo, "prompts"), join(bundle, "prompts"), { recursive: true });
  writeFileSync(join(bundle, "VERSION"), `${capture("git", ["describe", "--always", "--dirty"])}\n`);
}

function smokeTest(python, platformKey) {
  if (`${process.platform}-${process.arch}` !== platformKey) {
    return;
  }
  run(python, ["-I", "-c", "import litgleaner.cli, litgleaner.service, lark_oapi; print('runtime ok')"]);
}

function main() {
  const { values } = parseArgs({
    options: {
      arch: { type: "string", default: process.arch },
      "skip-web": { type: "boolean", default: false },
    },
  });
  const { platformKey, platform } = resolvePlatform(values.arch);
  rmSync(stage, { recursive: true, force: true });
  mkdirSync(stage, { recursive: true });
  buildWeb(values["skip-web"]);
  const wheel = buildWheel();
  const python = stagePython(platform);
  installPackages(python, wheel, platform);
  stageBundle();
  smokeTest(python, platformKey);
  process.stdout.write(`已准备好 ${platformKey} 的运行时：${stage}\n`);
}

const isCli =
  process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url));
if (isCli) {
  main();
}
