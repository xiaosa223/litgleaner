export const pairedOriginKey = "paired-app-origin";

export function loopbackOrigin(value) {
  const url = URL.parse(value ?? "");
  return url?.protocol === "http:" && ["127.0.0.1", "localhost"].includes(url.hostname) ? url.origin : null;
}
