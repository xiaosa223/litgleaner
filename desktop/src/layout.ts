import { join } from "node:path";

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

export function dataLayout(appDataPath: string): DataLayout {
  const root = join(appDataPath, "litgleaner");
  return {
    root,
    config: join(root, "config"),
    shellProfile: join(root, "shell"),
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
