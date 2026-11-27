import { Compass, GraduationCap, Library, PanelLeft, PanelRight, Plus, Search, Settings as SettingsIcon, Sun, X, type LucideIcon } from "lucide-react";
import { useContext, useEffect, useRef, type MouseEvent, type ReactNode } from "react";
import type { AssistantContext } from "./chat/assistantContext";
import { GoalProfiles } from "./GoalLabel";
import { useI18n } from "./i18n";
import { LibraryAssistant } from "./chat/LibraryAssistant";
import { useMedia } from "./prefs";
import { useColumn } from "./useColumn";
import { useScreenPosition } from "./useScreenPosition";
import mark from "./assets/mark.svg";
import { MOD } from "./platform";
import { navigate, paths, type Route } from "./router";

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
  const { msg, t } = useI18n();
  const navItems: { name: Route["name"]; also?: Route["name"]; label: string; path: string; icon: LucideIcon }[] = [
    { name: "today", label: msg.nav.today, path: paths.today, icon: Sun },
    { name: "topics", also: "topic", label: msg.nav.topics, path: paths.topics, icon: Compass },
    { name: "library", label: msg.nav.library, path: paths.library, icon: Library },
    { name: "knowledge", label: msg.nav.knowledge, path: paths.knowledge, icon: GraduationCap },
  ];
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
        <button className="ghost iconbtn" aria-label={msg.nav.mainNav} aria-controls="workspace-nav" aria-expanded={nav.open} onClick={nav.toggle}><PanelLeft size={16} aria-hidden /></button>
        <button ref={openButton} className="ghost iconbtn" aria-label={msg.nav.assistant} aria-controls="workspace-assistant" aria-expanded={assistant} onClick={right.toggle}>
          <PanelRight size={16} aria-hidden /><span>{msg.nav.assistantShort}</span>
        </button>
      </header>
      <nav id="workspace-nav" className="side-nav" aria-label={msg.nav.mainNav} hidden={!nav.open}>
        <div className="brand"><img src={mark} alt="" width={22} height={22} /><span className="brand-name">{msg.common.brand}</span><small>{msg.common.brandSub}</small></div>
        <button className="nav-btn add" onClick={onAdd} title={msg.nav.addPaper} aria-label={msg.nav.addPaper}>
          <Plus size={16} aria-hidden /><span className="nav-lbl">{msg.nav.addPaper}</span>
        </button>
        <button className="nav-btn find" onClick={onSearch} title={t(msg.nav.searchShortcut, { mod: MOD })} aria-label={msg.nav.search}>
          <Search size={16} aria-hidden /><span className="nav-lbl grow">{msg.nav.search}</span><kbd>{MOD} K</kbd>
        </button>
        <div className="nav-list">
          {navItems.map((item) => (
            <NavLink key={item.name} path={item.path} label={item.label} icon={item.icon}
              active={route.name === item.name || route.name === item.also} />
          ))}
        </div>
        <div className="nav-foot">
          <NavLink path={paths.settings} label={msg.nav.settings} icon={SettingsIcon} active={route.name === "settings"} />
        </div>
      </nav>
      <main className={`screen screen-${route.name}`} ref={screen}>{children}</main>
      <aside id="workspace-assistant" className="panel workspace-assistant" aria-label={msg.nav.assistant} hidden={!assistant}>
        {assistant && <>
          <div className="workspace-assistant-head">
            <b>{msg.nav.assistant}</b>
            <button className="iconx" aria-label={msg.nav.collapseAssistant} onClick={() => { right.toggle(); openButton.current?.focus(); }}><X size={16} aria-hidden /></button>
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
