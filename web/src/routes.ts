// 页面地址和解析：纯函数，不依赖浏览器（第 12.8 节的页面结构）。
export type Route =
  | { name: "today" }
  | { name: "topics" }
  | { name: "topic"; topicId: string }
  | { name: "library" }
  | { name: "knowledge" }
  | { name: "review" }
  | { name: "settings" }
  | { name: "paper"; paperId: string }
  | { name: "canvas"; canvasId: string };

const enc = encodeURIComponent;

export const paths = {
  today: "/",
  topics: "/topics",
  topic: (id: string) => `/topics/${enc(id)}`,
  library: "/library",
  knowledge: "/knowledge",
  review: "/knowledge/review",
  settings: "/settings",
  paper: (id: string) => `/papers/${enc(id)}`,
  canvas: (id: string) => `/canvases/${enc(id)}`,
} as const;

function decode(value: string): string | null {
  try {
    return decodeURIComponent(value);
  } catch {
    return null; // 坏的转义：按未知地址处理
  }
}

export function parseRoute(pathname: string): Route {
  const [head, raw, extra] = pathname.split("/").filter(Boolean);
  if (extra !== undefined) return { name: "today" };
  const id = raw === undefined ? null : decode(raw);
  if (raw !== undefined) {
    if (id === null) return { name: "today" };
    if (head === "papers") return { name: "paper", paperId: id };
    if (head === "canvases") return { name: "canvas", canvasId: id };
    if (head === "topics") return { name: "topic", topicId: id };
    if (head === "knowledge" && id === "review") return { name: "review" };
    return { name: "today" };
  }
  if (head === "topics" || head === "library" || head === "knowledge" || head === "settings") return { name: head };
  return { name: "today" };
}

/** 没有应用内历史可退时的返回地址：同源且不是当前页的来源页，否则默认页。 */
export function backTarget(referrer: string, origin: string, current: string, fallback: string): string {
  let url: URL;
  try {
    url = new URL(referrer);
  } catch {
    return fallback;
  }
  const target = url.pathname + url.search + url.hash;
  return url.origin === origin && url.pathname !== current ? target : fallback;
}

/** 在当前地址上改查询参数，空值删除；返回站内相对地址。 */
export function withQuery(href: string, values: Record<string, string | null>): string {
  const url = new URL(href);
  for (const [name, value] of Object.entries(values)) {
    if (value === null || value === "") url.searchParams.delete(name);
    else url.searchParams.set(name, value);
  }
  return url.pathname + url.search + url.hash;
}
