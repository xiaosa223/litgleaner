import { execFile } from "node:child_process";
import { delimiter, isAbsolute } from "node:path";

const MARKER = "__LITGLEANER_PATH__";
const TIMEOUT_MS = 5000;

export function mergePath(current: string | undefined, login: string | undefined): string {
  const entries = [...(login ?? "").split(delimiter), ...(current ?? "").split(delimiter)];
  return [...new Set(entries.filter((entry) => isAbsolute(entry)))].join(delimiter);
}

export function pathFromShellOutput(output: string): string | undefined {
  const start = output.indexOf(MARKER);
  const end = output.lastIndexOf(MARKER);
  if (start < 0 || end <= start) {
    return undefined;
  }
  return output.slice(start + MARKER.length, end);
}

export function loginShellPath(shell: string): Promise<string | undefined> {
  const script = `printf '%s%s%s' '${MARKER}' "$PATH" '${MARKER}'`;
  return new Promise((resolve) => {
    execFile(shell, ["-ilc", script], { timeout: TIMEOUT_MS }, (error, stdout) => {
      resolve(error ? undefined : pathFromShellOutput(stdout));
    });
  });
}
