export const pairedIdentityKey = "paired-app-identity";
export const bridgeConfigKey = "bridge-config";

export function loopbackOrigin(value) {
  const url = URL.parse(value ?? "");
  return url?.protocol === "http:" && ["127.0.0.1", "localhost"].includes(url.hostname) ? url.origin : null;
}

export function validIdentity(value) {
  return typeof value === "string" && /^[A-Za-z0-9_-]{32,128}$/.test(value);
}

export async function pairedWith(storage, identity) {
  if (!validIdentity(identity)) return false;
  return (await storage.get(pairedIdentityKey))[pairedIdentityKey] === identity;
}
