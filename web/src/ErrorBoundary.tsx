// 页面里任何一处出错都不该让整个界面变成空白：显示可读的提示和恢复办法。
import { Component, type ErrorInfo, type ReactNode } from "react";
import { getUILanguage, MESSAGES } from "./i18n/helpers";

export class ErrorBoundary extends Component<{ children: ReactNode }, { message: string | null }> {
  state = { message: null as string | null };

  static getDerivedStateFromError(error: unknown): { message: string } {
    return { message: error instanceof Error ? error.message : String(error) };
  }

  componentDidCatch(error: unknown, info: ErrorInfo): void {
    // 浏览器控制台是这个本机应用唯一能留下错误现场的地方
    console.error("UI error", error, info.componentStack);
  }

  render(): ReactNode {
    if (this.state.message === null) return this.props.children;
    const t = MESSAGES[getUILanguage()].errorBoundary;
    return (
      <div className="empty" role="alert" style={{ paddingTop: "20vh" }}>
        <h2>{t.title}</h2>
        <p>{t.body}</p>
        <p className="tag">{this.state.message}</p>
        <button className="primary" onClick={() => window.location.reload()}>{t.reload}</button>{" "}
        <button className="ghost" onClick={() => { window.location.href = "/"; }}>{t.home}</button>
      </div>
    );
  }
}
