import { existsSync, readFileSync } from "node:fs";
import { isAbsolute, join } from "node:path";

export interface RuntimeLayout {
  readonly python: string;
  readonly bundle: string;
}

export interface DataLayout {
  readonly root: string;
  readonly config: string;
  readonly shellProfile: string;
  readonly logs: string;
}

export function packagedRuntime(resourcesPath: string, platform: NodeJS.Platform): RuntimeLayout {
  const python =
    platform === "win32"
      ? join(resourcesPath, "python", "python.exe")
      : join(resourcesPath, "python", "bin", "python3");
  return { python, bundle: join(resourcesPath, "bundle") };
}

function configuredRoot(defaultRoot: string): string {
  const pointer = join(defaultRoot, "data-dir.json");
  if (!existsSync(pointer)) return defaultRoot;
  try {
    const raw = JSON.parse(readFileSync(pointer, "utf-8")) as { data_dir?: unknown };
    const candidate = typeof raw.data_dir === "string" ? raw.data_dir.trim() : "";
    return candidate && isAbsolute(candidate) ? candidate : defaultRoot;
  } catch {
    return defaultRoot;
  }
}

export function dataLayout(appDataPath: string): DataLayout {
  const defaultRoot = join(appDataPath, "litgleaner");
  const root = configuredRoot(defaultRoot);
  return {
    root,
    config: join(root, "config"),
    shellProfile: join(defaultRoot, "shell"),
    logs: join(root, "logs"),
  };
}

export function serveArguments(runtime: RuntimeLayout, data: DataLayout): readonly string[] {
  return [
    "-m",
    "litgleaner.cli",
    "serve",
    "--no-open",
    "--exit-on-stdin-close",
    "--config",
    data.config,
    "--bundle",
    runtime.bundle,
  ];
}
