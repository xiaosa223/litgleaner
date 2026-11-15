// 加载失败时给用户看的话：网络层的失败（服务没在运行）浏览器只给英文的 “Failed to fetch”，换成能照着做的中文提示。
export const OFFLINE = "连不上拾穗的本机服务。请确认拾穗还在运行，然后重试。";

export function loadErrorMessage(error: unknown): string {
  if (error instanceof TypeError) return OFFLINE; // fetch 在连不上服务时抛 TypeError
  if (error instanceof Error && error.message) return error.message;
  return "加载失败，请重试。";
}
