// 入口：阅读页全屏显示，其余页面放在带导航的骨架里；添加论文和全局检索在任何页面都能用。
import { useEffect, useState } from "react";
import { GoalProfiles } from "./GoalLabel";
import { AddPaper } from "./AddPaper";
import { api } from "./api";
import { LibraryChatProvider } from "./chat/LibraryAssistant";
import { Knowledge } from "./pages/Knowledge";
import { Library } from "./pages/Library";
import { ReviewSession } from "./pages/ReviewSession";
import { Settings } from "./pages/Settings";
import { Today } from "./pages/Today";
import { TopicPage, Topics } from "./pages/Topics";
import { onPrefsWriteFailure, useMedia, usePref } from "./prefs";
import { Reader } from "./Reader";
import { CanvasPage } from "./canvas/CanvasPage";
import { useRoute, useQueryField, updateQuery } from "./router";
import { SearchPalette } from "./SearchPalette";
import { Shell } from "./Shell";
import { resolveTheme, type Theme } from "./theme";
import { ErrorBoundary } from "./ErrorBoundary";
import { ModelSetupProvider } from "./ModelSetup";
import { I18nProvider, useI18n } from "./i18n";
import { ToastProvider, useToast } from "./ui";
import { useAsync } from "./useAsync";

function PrefsWriteNotice() {
  const toast = useToast();
  const { msg, t } = useI18n();
  useEffect(() => {
    const stop = onPrefsWriteFailure((message) => toast(t(msg.common.prefsSaveFailed, { message })));
    return () => { stop(); };
  }, [msg.common.prefsSaveFailed, t, toast]);
  return null;
}

export function App() {
  const route = useRoute();
  const inReader = route.name === "paper";
  // 从阅读页回来时重新取一次：阅读状态可能变了
  const [inbox, reload] = useAsync(() => api.inbox(), [inReader]);
  const [adding, setAdding] = useState(false);
  const [searching] = useQueryField("search", "", ["", "open"]);
  const setSearching = (open: boolean) => updateQuery(open ? { search: "open" } : { search: null, term: null, hit: null });
  const [theme] = usePref<Theme>("theme", "system");

  const systemDark = useMedia("(prefers-color-scheme: dark)");

  useEffect(() => {
    document.documentElement.dataset.theme = resolveTheme(theme, systemDark);
  }, [theme, systemDark]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching(true);
      }
    };
    const onDrag = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes("Files") && !document.querySelector(".modal")) setAdding(true);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("dragenter", onDrag);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("dragenter", onDrag);
    };
  }, []);

  const add = () => setAdding(true);
  return (
    <ErrorBoundary>
    <I18nProvider>
    <ToastProvider>
    <PrefsWriteNotice />
    <ModelSetupProvider>
    <LibraryChatProvider>
    <GoalProfiles.Provider value={inbox.state === "ready" ? inbox.data.topics : []}>
      {route.name === "paper" && <Reader key={route.paperId} paperId={route.paperId} />}
      {route.name === "review" && <ReviewSession />}
      {route.name === "canvas" && <CanvasPage key={route.canvasId} canvasId={route.canvasId} />}
      {route.name !== "paper" && route.name !== "review" && route.name !== "canvas" && (
        <Shell route={route} onAdd={add} onSearch={() => setSearching(true)}>
          {route.name === "today" && <Today inbox={inbox} reload={reload} onAdd={add} />}
          {route.name === "topics" && <Topics inbox={inbox} />}
          {route.name === "topic" && <TopicPage key={route.topicId} topicId={route.topicId} inbox={inbox} reload={reload} />}
          {route.name === "library" && <Library onAdd={add} />}
          {route.name === "knowledge" && <Knowledge />}
          {route.name === "settings" && <Settings />}
        </Shell>
      )}
      {adding && <AddPaper onClose={() => setAdding(false)} />}
      {searching === "open" && <SearchPalette onClose={() => setSearching(false)} />}
    </GoalProfiles.Provider>
    </LibraryChatProvider>
    </ModelSetupProvider>
    </ToastProvider>
    </I18nProvider>
    </ErrorBoundary>
  );
}
