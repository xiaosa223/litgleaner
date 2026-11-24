export type LinkTarget = "app" | "external" | "blocked";

const LAUNCH_LINE = /^http:\/\/127\.0\.0\.1:\d{1,5}\/launch\?token=[A-Za-z0-9_-]+$/;

export function launchUrlFrom(line: string): string | null {
  const candidate = line.trim();
  return LAUNCH_LINE.test(candidate) ? candidate : null;
}

export function classifyLink(url: string, serviceOrigin: string): LinkTarget {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return "blocked";
  }
  if (parsed.origin === serviceOrigin) {
    return "app";
  }
  if (parsed.protocol === "https:" || parsed.protocol === "http:" || parsed.protocol === "mailto:") {
    return "external";
  }
  return "blocked";
}

export function originOf(url: string): string {
  return new URL(url).origin;
}
