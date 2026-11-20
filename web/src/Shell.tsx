import { Compass, GraduationCap, Library, PanelLeft, PanelRight, Plus, Search, Settings as SettingsIcon, Sun, X, type LucideIcon } from "lucide-react";
import { useContext, useEffect, useRef, type MouseEvent, type ReactNode } from "react";
import type { AssistantContext } from "./chat/assistantContext";
import { GoalProfiles } from "./GoalLabel";
import { LibraryAssistant } from "./chat/LibraryAssistant";
import { useMedia } from "./prefs";
import { useColumn } from "./useColumn";
import { useScreenPosition } from "./useScreenPosition";
import mark from "./assets/mark.svg";
import { MOD } from "./platform";
import { navigate, paths, type Route } from "./router";

const NAV: { name: Route["name"]; also?: Route["name"]; label: string; path: string; icon: LucideIcon }[] = [
  { name: "today", label: "今天", path: paths.today, icon: Sun },
  { name: "topics", also: "topic", label: "课题", path: paths.topics, icon: Compass },
  { name: "library", label: "文库", path: paths.library, icon: Library },
  { name: "knowledge", label: "知识库", path: paths.knowledge, icon: GraduationCap },
];

function NavLink({ path, label, icon: Icon, active }: { path: string; label: string; icon: LucideIcon; active: boolean }) {
  const go = (event: MouseEvent) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey) return; // 新标签页打开交给浏览器
    event.preventDefault();
    navigate(path);
  };
  return (
    <a className="nav-item" href={path} onClick={go} aria-current={active ? "page" : undefined} title={label} aria-label={label}>
      <Icon size={16} aria-hidden /><span className="nav-lbl">{label}</span>
    </a>
  );
}

export function Shell({ route, onAdd, onSearch, children }: {
  route: Route; onAdd: () => void; onSearch: () => void; children: ReactNode;
}) {
  const screen = useScreenPosition();
  const desktop = useMedia("(min-width: 961px)");
  const docked = useMedia("(min-width: 1080px)");
  const nav = useColumn("workspace-nav", { docked: desktop, autoOpen: true, yielding: false });
  const right = useColumn("assistant", { docked, autoOpen: false, yielding: false });
  const assistant = right.open;
  const topics = useContext(GoalProfiles);
  const openButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!assistant || docked) return;
    const close = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector(".modal, .menu")) return;
      right.toggle();
      openButton.current?.focus();
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [assistant, docked, right]);
  return (
    <div className={`shell${nav.open ? " nav-open" : ""}${assistant ? " assistant-open" : ""}`}>
      <header className="workspace-bar">
        <button className="ghost iconbtn" aria-label="主导航" aria-controls="workspace-nav" aria-expanded={nav.open} onClick={nav.toggle}><PanelLeft size={16} aria-hidden /></button>
        <button ref={openButton} className="ghost iconbtn" aria-label="阅读助手" aria-controls="workspace-assistant" aria-expanded={assistant} onClick={right.toggle}>
          <PanelRight size={16} aria-hidden /><span>助手</span>
        </button>
      </header>
      <nav id="workspace-nav" className="side-nav" aria-label="主导航" hidden={!nav.open}>
        <div className="brand"><img src={mark} alt="" width={22} height={22} /><span className="brand-name">拾穗</span><small>LitGleaner</small></div>
        <button className="nav-btn add" onClick={onAdd} title="添加论文" aria-label="添加论文">
          <Plus size={16} aria-hidden /><span className="nav-lbl">添加论文</span>
        </button>
        <button className="nav-btn find" onClick={onSearch} title={`搜索（${MOD} K）`} aria-label="搜索">
          <Search size={16} aria-hidden /><span className="nav-lbl grow">搜索</span><kbd>{MOD} K</kbd>
        </button>
        <div className="nav-list">
          {NAV.map((item) => (
            <NavLink key={item.name} path={item.path} label={item.label} icon={item.icon}
              active={route.name === item.name || route.name === item.also} />
          ))}
        </div>
        <div className="nav-foot">
          <NavLink path={paths.settings} label="设置" icon={SettingsIcon} active={route.name === "settings"} />
        </div>
      </nav>
      <main className={`screen screen-${route.name}`} ref={screen}>{children}</main>
      <aside id="workspace-assistant" className="panel workspace-assistant" aria-label="阅读助手" hidden={!assistant}>
        {assistant && <>
          <div className="workspace-assistant-head">
            <b>阅读助手</b>
            <button className="iconx" aria-label="收起助手" onClick={() => { right.toggle(); openButton.current?.focus(); }}><X size={16} aria-hidden /></button>
          </div>
          <LibraryAssistant context={pageContext(route, topics)} />
        </>}
      </aside>
    </div>
  );
}

function pageContext(route: Route, topics: readonly { id: string; name: string }[]): AssistantContext {
  if (route.name === "topic") {
    const topic = topics.find(item => item.id === route.topicId);
    return topic ? { kind: "topic", name: topic.name } : null;
  }
  if (route.name === "knowledge") return { kind: "knowledge" };
  return null;
}
