export function shouldReport(navigation, injectedUrl, current) {
  if (current?.url !== injectedUrl) return false;
  return !navigation || current.status === "complete";
}
