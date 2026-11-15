// 主题偏好解析成实际的浅色或深色，写到 <html data-theme>（ADR 0014：深色配色只挂在 data-theme 上）。
export type Theme = "system" | "light" | "dark";

export function resolveTheme(pref: Theme, systemDark: boolean): "light" | "dark" {
  if (pref === "system") return systemDark ? "dark" : "light";
  return pref;
}
