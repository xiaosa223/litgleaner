// 所有请求同源发出；改变状态的请求带 CSRF 令牌（第 15.5 节）。
import type { ProfileGuess } from "./topicProfile";
import type {
  Canvas, CanvasChange, CanvasSummary, CanvasView, EdgeCreate, EdgePatch, LayoutItem, NodeCreate, NodePatch,
} from "./canvas/types";
import type { GuidePage, MasteryState, MergeView, MetadataField, MetadataView, Rating } from "./guidance";
import type {
  ConceptNoteView, ConceptState, Grouping, MyConceptsPage, PaperConceptState, PendingPage, PersonalDetail, RecallView, ReviewSession, ReviewSummary, Stance, StatusFilter,
} from "./knowledgeBase";
import type { Identified } from "./identify";
import type { InstitutionalPdf } from "./institutionalPdf";
import type { CatalogBody, CatalogResult, ModelBody, ModelSettingsView, ProbeResult } from "./modelForm";
import type { AgentProbeResult, AgentSettingsBody, AgentSettingsView } from "./localAgents";
import type { AnswerersView, Choice, FavoriteRef } from "./modelPicker";
import type { CodexModel, CodexSnapshot, CodexTurnBody } from "./chat/codexTypes";
import type { QaScope, QaSubmission, QaThread, QaView } from "./qa";
import type { DraftPreview, DraftStatus, DraftView, QueryBody } from "./topicQuery";
import type { BackfillPlan, ProfileBody, TopicDetail } from "./topicSettings";
import type { CountBody, TermCounts } from "./termCounts";
import type {
  ImportantWorksView, OutlinePreview, OutlineStatus, OutlineView, PaperCitationList, PaperRelation, ReadingMemory, RelationKind, TopicComparison, TopicReferences,
} from "./topicExport";
import type { MapPreview, MapStatus, MapView, ReadingRoute, SurveyPreview, SurveyRound, SurveyStatus, TopicSummary } from "./topicView";
import type {
  RankingPreview,
  RubricCatalogView,
  RubricUpdateBody,
  SavedTopicRubric,
  TopicRubricView,
  VenueCatalogView,
  VenueImportResult,
} from "./rubricForm";
import type {
  Annotation,
  BlockTranslation,
  DocumentView,
  Inbox,
  RecommendationPage,
  LibraryFilters,
  LibraryPage,
  NewAnnotation,
  NoteView,
  PaperView,
  ReadingStatus,
  SearchHit,
  TranslationPlan,
  AddedPaper,
  VenueSummaryView,
  VenueSyncRun,
  VenueSyncStatus,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null; // 服务端的稳定错误码，例如 model_configuration_required
  readonly task: string | null; // 与模型任务有关的错误带任务名
  constructor(status: number, message: string, code: string | null = null, task: string | null = null) {
    super(message);
    this.status = status;
    this.code = code;
    this.task = task;
  }
}

/** 第一次用到模型、还没有配置时返回任务名，调用方据此在原地引导配置。 */
export const missingModel = (error: unknown): string | null =>
  error instanceof ApiError && error.code === "model_configuration_required" ? error.task ?? "" : null;

let csrf: Promise<string> | null = null;

function csrfToken(): Promise<string> {
  csrf ??= get<{ csrf_token: string | null }>("/api/session").then((data) => {
    if (!data.csrf_token) throw new ApiError(401, "会话已失效，请重新用启动链接打开");
    return data.csrf_token;
  });
  return csrf;
}

async function parse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `请求失败（${response.status}）`;
    let code: string | null = null;
    let task: string | null = null;
    try {
      const body = (await response.json()) as { detail?: unknown; code?: unknown; task?: unknown };
      if (typeof body.detail === "string") message = body.detail;
      if (typeof body.code === "string") code = body.code;
      if (typeof body.task === "string") task = body.task;
    } catch {
      // 响应不是 JSON 时用通用提示
    }
    throw new ApiError(response.status, message, code, task);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return parse<T>(await fetch(path, { credentials: "same-origin", signal }));
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "X-CSRF-Token": await csrfToken() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return parse<T>(response);
}

const paperPath = (id: string) => `/api/papers/${encodeURIComponent(id)}`;

/** 界面先于后端做好的功能：接口还不存在时服务返回 404 或 405。 */
export const isNotConnected = (error: unknown): boolean =>
  error instanceof ApiError && [404, 405, 501].includes(error.status);

export const NOT_CONNECTED = "这项功能的服务还没有接上，现在只能看界面。";

/** 下载服务端生成的文件（POST + CSRF），返回文件内容，由页面触发保存。 */
async function download(path: string, body: unknown): Promise<Blob> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "X-CSRF-Token": await csrfToken(), "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(body),
  });
  if (!response.ok) await parse<never>(response);
  return response.blob();
}

async function downloadGet(path: string): Promise<Blob> {
  const response = await fetch(path, { credentials: "same-origin" });
  if (!response.ok) await parse<never>(response);
  return response.blob();
}

async function upload<T>(path: string, file: File, contentType = "application/pdf"): Promise<T> {
  const headers: Record<string, string> = {
    "X-CSRF-Token": await csrfToken(),
    "Content-Type": contentType,
    "X-File-Name": encodeURIComponent(file.name),
  };
  const response = await fetch(path, { method: "POST", headers, credentials: "same-origin", body: file });
  return parse<T>(response);
}

export interface TranslationHandlers {
  onDelta: (index: number, text: string) => void; // 一句完整的译文
  onThinking: () => void; // 模型在思考，还没有正文
  onBlock: (result: BlockTranslation) => void; // 一块的最终结果（校验后）
}

/** 读取翻译的 SSE 流：delta、status、block 逐个回调，end 结束，error 抛出。 */
async function streamTranslation(path: string, body: unknown, handlers: TranslationHandlers): Promise<void> {
  const headers: Record<string, string> = { "X-CSRF-Token": await csrfToken() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method: "POST",
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok || !response.body) await parse<never>(response);
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const events = buffer.split("\n\n");
    buffer = events.pop() ?? "";
    for (const raw of events) {
      const name = /^event: (.+)$/m.exec(raw)?.[1];
      const data = /^data: (.+)$/m.exec(raw)?.[1];
      if (!name || !data) continue;
      const payload = JSON.parse(data) as { index?: number; text?: string; message?: string; code?: string; task?: string };
      if (name === "delta" && payload.index !== undefined) handlers.onDelta(payload.index, payload.text ?? "");
      if (name === "status") handlers.onThinking();
      if (name === "block") handlers.onBlock(payload as unknown as BlockTranslation);
      if (name === "end") return;
      if (name === "error") {
        const code = payload.code ?? null;
        const task = payload.task ?? (code === "model_configuration_required" ? "translate" : null);
        throw new ApiError(code === "model_configuration_required" ? 409 : 400, payload.message ?? "翻译失败", code, task);
      }
    }
    if (done) throw new ApiError(500, "翻译中断，请重试");
  }
}

function qaScopeParams(scope: QaScope): Record<string, string> {
  if (scope.scope === "paper") return { scope: "paper", paper_id: scope.paperId };
  if (scope.scope === "canvas") return { scope: "canvas", canvas_id: scope.canvasId };
  return { scope: "library" };
}

export const api = {
  preferences: () => get<Record<string, unknown>>("/api/preferences"),
  setPreference: (key: string, value: unknown) => send<void>("PUT", `/api/preferences/${encodeURIComponent(key)}`, { value }),
  deletePreference: (key: string) => send<void>("DELETE", `/api/preferences/${encodeURIComponent(key)}`),
  inbox: () => get<Inbox>("/api/inbox?fresh_only=true&limit=5"),
  recommendations: (topicId: string | undefined, offset: number, limit: number) => {
    const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (topicId) params.set("topic_id", topicId);
    else params.set("fresh_only", "true");
    return get<RecommendationPage>(`/api/recommendations?${params}`);
  },
  library: (filters: LibraryFilters = {}, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value !== undefined && value !== "") query.set(key, String(value));
    }
    return get<LibraryPage>(`/api/library?${query}`, signal);
  },
  search: (query: string, signal?: AbortSignal) =>
    get<{ hits: SearchHit[] }>(`/api/search?${new URLSearchParams({ q: query, limit: "30" })}`, signal),
  costs: (paperId?: string) =>
    get<{ month_usd: number; paper_usd: number | null }>(
      paperId ? `/api/costs?paper_id=${encodeURIComponent(paperId)}` : "/api/costs",
    ),
  translations: (id: string) => get<BlockTranslation[]>(`${paperPath(id)}/translations`),
  translationPlan: (id: string) => get<TranslationPlan>(`${paperPath(id)}/translation-plan`),
  confirmTranslationPlan: (id: string) => send<TranslationPlan>("POST", `${paperPath(id)}/translation-plan`),
  generateTranslatedPdf: (id: string, mode: "translated" | "bilingual") =>
    send<{ blob_key: string; mode: string; page_count: number; block_count: number }>(
      "POST", `${paperPath(id)}/translated-pdf`, { mode },
    ),
  downloadTranslatedPdf: (id: string, mode: "translated" | "bilingual") =>
    downloadGet(`${paperPath(id)}/translated-pdf?${new URLSearchParams({ mode })}`),
  /** 翻译这一块所在的整段；同段的其他块也会收到结果。 */
  translate: (id: string, index: number, handlers: TranslationHandlers) =>
    streamTranslation(`${paperPath(id)}/blocks/${index}/translate`, undefined, handlers),
  /** 按页或整篇：按段落分批翻译，一段完成就回调。 */
  translateMany: (id: string, indices: number[], handlers: TranslationHandlers) =>
    streamTranslation(`${paperPath(id)}/translate`, { indices }, handlers),
  paper: (id: string) => get<PaperView>(paperPath(id)),
  institutionalPdf: (id: string) => get<InstitutionalPdf>(`${paperPath(id)}/institutional-pdf`),
  requestInstitutionalPdf: (id: string) => send<InstitutionalPdf>("POST", `${paperPath(id)}/institutional-pdf`),
  openPaper: (id: string) => send<NonNullable<PaperView["reading"]>>("POST", `${paperPath(id)}/open`),
  reparsePaper: (id: string) => send<{ paper_id: string; queued: boolean; already_queued?: boolean }>("POST", `${paperPath(id)}/reparse`),
  relationFeedback: (relationId: string, body: { request_id: string; action: "confirm" | "reject" | "change"; kind?: RelationKind }) =>
    send<PaperRelation>("POST", `/api/relations/${encodeURIComponent(relationId)}/feedback`, body),
  importantWorks: (limit = 50, offset = 0, signal?: AbortSignal) =>
    get<ImportantWorksView>(`/api/memory/important-works?${new URLSearchParams({ limit: String(limit), offset: String(offset) })}`, signal),
  paperCitations: (id: string, signal?: AbortSignal) => get<PaperCitationList>(`${paperPath(id)}/citations`, signal),
  document: (id: string) => get<DocumentView>(`${paperPath(id)}/document`),
  pdfUrl: (id: string) => `${paperPath(id)}/pdf`,
  setReading: (id: string, status: ReadingStatus, position?: Record<string, number | string>) =>
    send<void>("PUT", `${paperPath(id)}/reading`, { status, position: position ?? null }),
  addAnnotation: (id: string, item: NewAnnotation) =>
    send<Annotation>("POST", `${paperPath(id)}/annotations`, item),
  editAnnotation: (annotationId: string, body: string | null) =>
    send<void>("PATCH", `/api/annotations/${encodeURIComponent(annotationId)}`, { body }),
  removeAnnotation: (annotationId: string) =>
    send<void>("DELETE", `/api/annotations/${encodeURIComponent(annotationId)}`),
  /** 按 DOI、arXiv 编号或链接添加论文，返回论文编号。 */
  addPaper: (item: Identified) => send<AddedPaper>("POST", "/api/inbox/papers", { text: item.value }),
  uploadPaper: (file: File, paperId?: string) =>
    upload<AddedPaper>(paperId ? `/api/inbox/files?${new URLSearchParams({ paper_id: paperId })}` : "/api/inbox/files", file),
  qaThreads: (scope: QaScope) =>
    get<QaThread[]>(`/api/qa/threads?${new URLSearchParams(qaScopeParams(scope))}`),
  createQaThread: (scope: QaScope) =>
    send<QaThread>("POST", "/api/qa/threads", qaScopeParams(scope)),
  renameQaThread: (threadId: string, title: string) =>
    send<QaThread>("PATCH", `/api/qa/threads/${encodeURIComponent(threadId)}`, { title }),
  qaMessages: (threadId: string, signal?: AbortSignal) =>
    get<QaView[]>(`/api/qa/threads/${encodeURIComponent(threadId)}/messages?limit=100`, signal),
  ask: (threadId: string, question: QaSubmission) =>
    send<QaView>("POST", `/api/qa/threads/${encodeURIComponent(threadId)}/messages`, question),
  saveQa: (questionId: string) =>
    send<Annotation>("POST", `/api/qa/questions/${encodeURIComponent(questionId)}/annotation`),
  qaEventsUrl: (questionId: string) => `/api/qa/questions/${encodeURIComponent(questionId)}/events`,
  guide: (id: string, signal?: AbortSignal) => get<GuidePage>(`${paperPath(id)}/guide`, signal),
  readingMemory: (id: string, signal?: AbortSignal) =>
    get<ReadingMemory>(`${paperPath(id)}/reading-memory?limit=20`, signal),
  /** 用户确认后才生成导读：plan_hash 对应确认时看到的输入和费用。 */
  generateGuide: (id: string, planHash: string) => send<GuidePage>("POST", `${paperPath(id)}/guide`, { plan_hash: planHash }),
  submitAnswer: (id: string, guideId: string, questionIndex: number, text: string, evaluate: boolean) =>
    send<GuidePage>("POST", `${paperPath(id)}/guide/${encodeURIComponent(guideId)}/answers`, { question_index: questionIndex, text, evaluate }),
  evaluateAnswer: (id: string, cardId: string) =>
    send<GuidePage>("POST", `${paperPath(id)}/answers/${encodeURIComponent(cardId)}/evaluate`),
  markEvaluationWrong: (id: string, cardId: string, reason: string) =>
    send<void>("POST", `${paperPath(id)}/answers/${encodeURIComponent(cardId)}/wrong`, { reason }),
  knowledgeSummary: (signal?: AbortSignal) => get<ReviewSummary>("/api/knowledge/summary", signal),
  myConcepts: (filter: { status: StatusFilter; group: Grouping; q: string; offset: number; limit: number }, signal?: AbortSignal) =>
    get<MyConceptsPage>(`/api/knowledge/mine?${new URLSearchParams({ ...filter, offset: String(filter.offset), limit: String(filter.limit) })}`, signal),
  pendingConcepts: (offset: number, limit: number, signal?: AbortSignal) =>
    get<PendingPage>(`/api/knowledge/pending?${new URLSearchParams({ offset: String(offset), limit: String(limit) })}`, signal),
  personalConcept: (conceptId: string, signal?: AbortSignal) =>
    get<PersonalDetail>(`/api/knowledge/concepts/${encodeURIComponent(conceptId)}/personal`, signal),
  paperConceptStates: (paperId: string, signal?: AbortSignal) =>
    get<PaperConceptState[]>(`${paperPath(paperId)}/concept-states`, signal),
  setStance: (conceptId: string, stance: Stance) =>
    send<ConceptState>("POST", `/api/knowledge/concepts/${encodeURIComponent(conceptId)}/stance`, { stance }),
  dismissPending: (paperId: string) =>
    send<{ dismissed: number }>("POST", `/api/knowledge/papers/${encodeURIComponent(paperId)}/dismiss-pending`),
  dismissAllPending: () =>
    send<{ dismissed: number }>("POST", "/api/knowledge/pending/dismiss-all", {}),
  conceptNote: (conceptId: string, signal?: AbortSignal) =>
    get<ConceptNoteView>(`/api/knowledge/concepts/${encodeURIComponent(conceptId)}/note`, signal),
  saveConceptNote: (conceptId: string, body: string) =>
    send<ConceptNoteView>("PUT", `/api/knowledge/concepts/${encodeURIComponent(conceptId)}/note`, { body }),
  setMastery: (conceptId: string, level: number) =>
    send<MasteryState>("POST", `/api/knowledge/concepts/${encodeURIComponent(conceptId)}/level`, { level }),
  /** 个人数据导出：论文、笔记、回答卡片、概念和引用文件打成一个 zip。 */
  exportMine: (includePdfs: boolean) => download("/api/exports/mine", { include_pdfs: includePdfs }),
  metadata: (id: string) => get<MetadataView>(`${paperPath(id)}/metadata`),
  /** 用户修正元数据：只在显示处覆盖来源元数据（ADR 0011）；空串撤销该字段的修正。 */
  saveMetadata: (id: string, fields: Partial<Record<MetadataField, string>>) =>
    send<MetadataView>("PUT", `${paperPath(id)}/metadata`, fields),
  notes: (signal?: AbortSignal, limit = 200) => get<NoteView[]>(`/api/notes?limit=${limit}`, signal),
  pendingMerges: () => get<MergeView[]>("/api/knowledge/merges"),
  /** 确认或删除模型提议的概念关系、疑似重复；只记一条决定，可以改主意。 */
  decideConcept: (target: string, decision: "confirmed" | "rejected") =>
    send<void>("POST", "/api/knowledge/decisions", { target, decision }),
  reviewSession: (signal?: AbortSignal) => get<ReviewSession>("/api/knowledge/review", signal),
  rateReview: (conceptId: string, rating: Rating, cardId?: string) =>
    send<MasteryState>("POST", `/api/knowledge/concepts/${encodeURIComponent(conceptId)}/review`, { rating, card_id: cardId }),
  saveRecall: (conceptId: string, reviewKey: string, text: string) =>
    send<RecallView>("POST", `/api/knowledge/concepts/${encodeURIComponent(conceptId)}/recall`, { review_key: reviewKey, text }),
  recall: (cardId: string, signal?: AbortSignal) =>
    get<RecallView>(`/api/knowledge/recalls/${encodeURIComponent(cardId)}`, signal),
  evaluateRecall: (cardId: string) =>
    send<RecallView>("POST", `/api/knowledge/recalls/${encodeURIComponent(cardId)}/evaluate`),
  models: () => get<ModelSettingsView>("/api/settings/models"),
  codexModels: () => get<CodexModel[]>("/api/agent/models"),
  createCodexSession: () => send<{ id: string }>("POST", "/api/agent/sessions"),
  codexSession: (id: string, signal?: AbortSignal) => get<CodexSnapshot>(`/api/agent/sessions/${encodeURIComponent(id)}`, signal),
  startCodexTurn: (body: CodexTurnBody) => send<CodexSnapshot>("POST", "/api/agent/turn", body),
  stopCodexTurn: (id: string) => send<void>("POST", `/api/agent/sessions/${encodeURIComponent(id)}/stop`),
  steerCodexTurn: (id: string, text: string) => send<void>("POST", `/api/agent/sessions/${encodeURIComponent(id)}/steer`, { text }),
  decideCodexApproval: (id: string, key: string, accept: boolean) =>
    send<void>("POST", `/api/agent/sessions/${encodeURIComponent(id)}/approvals/${encodeURIComponent(key)}`, { accept }),
  agents: (refresh = false) => get<AgentSettingsView>(`/api/settings/agents${refresh ? "?refresh=true" : ""}`),
  saveAgents: (body: AgentSettingsBody) => send<AgentSettingsView>("PUT", "/api/settings/agents", body),
  testAgent: (agent: string) => send<AgentProbeResult>("POST", "/api/settings/agents/test", { agent }),
  answerers: (refresh = false) => get<AnswerersView>(`/api/answerers${refresh ? "?refresh=true" : ""}`),
  selectAnswerer: (choice: Choice) => send<AnswerersView>("PUT", "/api/answerers/current", choice),
  saveAnswererFavorites: (favorites: FavoriteRef[]) => send<AnswerersView>("PUT", "/api/answerers/favorites", { favorites }),
  /** 用草稿参数实际调用一次模型：会产生很少的费用，不保存任何东西。 */
  testModel: (body: ModelBody) => send<ProbeResult>("POST", "/api/settings/models/test", body),
  saveModel: (body: ModelBody) => send<ModelSettingsView>("PUT", "/api/settings/models", body),
  /** 按连接信息列出可用模型：只读列表接口，不计费、不保存（ADR 0013）。 */
  listModels: (body: CatalogBody) => send<CatalogResult>("POST", "/api/settings/models/list", body),
  language: () => get<{ ui: "zh-CN" | "en"; reading: string }>("/api/settings/language"),
  saveLanguage: (body: { ui: "zh-CN" | "en"; reading: string }) =>
    send<{ ui: "zh-CN" | "en"; reading: string }>("PUT", "/api/settings/language", body),
  chatgptLogin: () => send<{ auth_url: string; state: string }>("POST", "/api/settings/models/chatgpt/login", {}),
  chatgptStatus: () => get<{ provider_id: string; logged_in: boolean; login_in_progress: boolean; error: string | null; allowed_tasks: string[] }>("/api/settings/models/chatgpt/status"),
  chatgptLogout: () => send<{ provider_id: string; logged_in: boolean; login_in_progress: boolean; error: string | null; allowed_tasks: string[] }>("POST", "/api/settings/models/chatgpt/logout", {}),
  sources: () => get<{
    sources: { name: string; adapter: string; enabled: boolean; active: boolean; missing_credentials: string[]; can_enable: boolean; reason: string | null }[];
    contact_email_set: boolean;
  }>("/api/settings/sources"),
  saveSources: (enabled: Record<string, boolean>) => send<{
    sources: { name: string; adapter: string; enabled: boolean; active: boolean; missing_credentials: string[]; can_enable: boolean; reason: string | null }[];
    contact_email_set: boolean;
  }>("PUT", "/api/settings/sources", { enabled }),
  embeddings: () => get<{
    enabled: boolean; model: string | null; dimensions: number | null; available: boolean;
    total_papers: number; cached: number; pending: number; reason: string | null;
    runtime_installed?: boolean; bundled?: boolean;
  }>("/api/settings/embeddings"),
  autostart: () => get<{ enabled: boolean; supported: boolean; platform: string; reason: string | null }>("/api/settings/autostart"),
  saveAutostart: (enabled: boolean) => send<{ enabled: boolean; supported: boolean; platform: string; reason: string | null }>("PUT", "/api/settings/autostart", { enabled }),
  versionInfo: (refresh = false) => get<VersionSettingsView>(`/api/settings/version${refresh ? "?refresh=true" : ""}`),
  saveVersionCheck: (checkEnabled: boolean) =>
    send<VersionSettingsView>("PUT", "/api/settings/version", { check_enabled: checkEnabled }),
  dataDir: () => get<DataDirView>("/api/settings/data-dir"),
  saveDataDir: (body: { path: string; copy_existing: boolean }) =>
    send<DataDirView>("PUT", "/api/settings/data-dir", body),
  principle: (paperId: string) => get<PrinciplePageView>(`${paperPath(paperId)}/principle`),
  generatePrinciple: (paperId: string, body: { plan_hash: string; mode: "code" | "image_gif" }) =>
    send<PrinciplePageView>("POST", `${paperPath(paperId)}/principle`, body),
  savePrincipleSetting: (enabled: boolean) => send<{ enabled: boolean }>("PUT", "/api/settings/principle", { enabled }),
  zoteroStatus: () => get<ZoteroStatusView>("/api/settings/zotero"),
  saveZotero: (body: { enabled: boolean; collection?: string | null }) =>
    send<ZoteroStatusView>("PUT", "/api/settings/zotero", body),
  authorizeZotero: () => send<ZoteroStatusView>("POST", "/api/settings/zotero/authorize", {}),
  publicReviews: (status: "pending" | "all" = "pending") =>
    get<PublicReviewItem[]>(`/api/public-reviews?${new URLSearchParams({ status })}`),
  approvePublicReview: (id: string) =>
    send<PublicReviewItem>("POST", `/api/public-reviews/${encodeURIComponent(id)}/approve`, {}),
  rejectPublicReview: (id: string) =>
    send<PublicReviewItem>("POST", `/api/public-reviews/${encodeURIComponent(id)}/reject`, {}),
  reembed: () => send<{ created: number; reused: number; skipped: number }>("POST", "/api/settings/embeddings/reembed", {}),
  venues: () => get<VenueCatalogView>("/api/settings/venues"),
  venueSync: () => get<VenueSyncStatus>("/api/venues/sync"),
  syncVenues: () => send<VenueSyncRun>("POST", "/api/venues/sync"),
  importVenues: (csvText: string, mode: "merge" | "replace") =>
    send<VenueImportResult>("POST", "/api/settings/venues/import", { csv_text: csvText, mode }),
  rubricCatalog: () => get<RubricCatalogView>("/api/rubrics/catalog"),
  browserBridgeStatus: () => get<BrowserBridgeStatus>("/api/browser-bridge/status"),
  saveBrowserBridgeSettings: (body: { proxy_url_template?: string | null; wait_when_disconnected?: boolean }) =>
    send<Omit<BrowserBridgeStatus, "missing_count">>("PUT", "/api/browser-bridge/settings", body),
  focusBrowserBridge: () => send<{ ok: boolean }>("POST", "/api/browser-bridge/focus", {}),
  retryMissingFulltext: (topicId?: string) =>
    send<{ queued: number }>("POST", "/api/browser-bridge/retry-missing", topicId ? { topic_id: topicId } : {}),
  academicBrowserStatus: () => get<AcademicBrowserStatus>("/api/academic-browser/status"),
  searchAcademicSchools: (q: string, limit = 20) =>
    get<AcademicSchoolEntry[]>(`/api/academic-browser/schools?q=${encodeURIComponent(q)}&limit=${limit}`),
  saveAcademicBrowserSettings: (body: {
    institution?: string | null;
    school?: string | null;
    webvpn_host?: string | null;
    ezproxy_prefix?: string | null;
    carsi_enabled?: boolean;
    auto_launch?: boolean;
  }) => send<AcademicBrowserStatus>("PUT", "/api/academic-browser/settings", body),
  openAcademicBrowser: (target: AcademicPortal = "portal") =>
    send<{ ok: boolean }>("POST", "/api/academic-browser/open", { target }),
};

export interface BrowserBridgeStatus {
  paired: boolean;
  connected: boolean;
  client_label: string | null;
  last_seen_at: string | null;
  active_paper_id: string | null;
  attention_reason: string | null;
  proxy_url_template: string | null;
  wait_when_disconnected: boolean;
  missing_count: number;
}

export interface VersionSettingsView {
  current_version: string;
  check_enabled: boolean;
  latest_version: string | null;
  update_available: boolean;
  release_url: string | null;
  checked_at: string | null;
  error: string | null;
}

export interface DataDirView {
  current_path: string;
  configured_path: string | null;
  default_path: string;
  restart_required: boolean;
}

export interface PrincipleStepView {
  step_index: number;
  title: string;
  caption: string;
  formula: string | null;
  values: { label: string; value: string }[];
  quote: string;
  verified: boolean;
  page: number | null;
}

export interface PrincipleStoryboardView {
  id: string;
  title: string;
  summary: string;
  mode: "code" | "image_gif";
  steps: PrincipleStepView[];
  gif_url: string | null;
}

export interface PrinciplePageView {
  enabled: boolean;
  plan_hash: string;
  estimated_cost_usd: number | null;
  cached: PrincipleStoryboardView | null;
}

export interface ZoteroStatusView {
  configured: boolean;
  enabled: boolean;
  running: boolean;
  authorized: boolean;
  collection: string;
  attach_pdf: boolean;
  detail: string | null;
}

export interface PublicReviewItem {
  id: string;
  digest_id: string;
  channel: string;
  topic_id: string;
  rendered_title: string;
  rendered_body: string;
  status: string;
  created_at: string;
  decided_at: string | null;
}

export interface TopicAuditView {
  topic_id: string;
  coverage: {
    surveyed: number;
    discovered: number;
    triaged_in: number;
    extracted: number;
    assessed: number;
    recommended: number;
    seed_total: number;
    seed_hits: number;
    missed_seeds: string[];
  };
  gate_drops: {
    paper_id: string;
    title: string;
    doi: string | null;
    score: number | null;
    undetermined: string[];
  }[];
  miss_logs: {
    id: string;
    identifier: string;
    reason: string;
    detail: string;
    created_at: string;
  }[];
}

export interface AcademicSchoolEntry {
  name: string;
  province: string;
  host: string;
  school_type: string;
}

export type AcademicPortal = "portal" | "carsi" | "webvpn" | "focus";

export interface AcademicBrowserStatus {
  available: boolean;
  browser_name: string | null;
  running: boolean;
  profile_dir: string;
  institution: string | null;
  school: string | null;
  webvpn_host: string | null;
  ezproxy_prefix: string | null;
  carsi_enabled: boolean;
  auto_launch: boolean;
  active_paper_id: string | null;
  attention_reason: string | null;
}

const topicPath = (id: string) => `/api/topics/${encodeURIComponent(id)}`;

/** 课题调研、阅读路线和课题地图（docs/SURVEY.md、READING-ROUTE.md、TOPIC-MAP.md）。 */
export const topicApi = {
  list: () => get<TopicSummary[]>("/api/topics"),
  detail: (id: string) => get<TopicDetail>(topicPath(id)),
  /** 只改名称、背景、内容、目标；返回保存后的定义（新目标有了编号），changed 表示之后的论文会按新描述筛选 */
  saveProfile: (id: string, body: ProfileBody) => send<{ topic: TopicDetail; changed: boolean }>("PUT", `${topicPath(id)}/profile`, body),
  activate: (id: string) => send<{ id: string; status: TopicSummary["status"] }>("POST", `${topicPath(id)}/activate`, {}),
  pause: (id: string) => send<{ id: string; status: TopicSummary["status"] }>("POST", `${topicPath(id)}/pause`, {}),
  /** 不调用模型，只数篇数、估初筛费用 */
  previewBackfill: (id: string) => send<BackfillPlan>("POST", `${topicPath(id)}/backfill/preview`, {}),
  startBackfill: (id: string, plan: string) => send<{ queued: number }>("POST", `${topicPath(id)}/backfill`, { plan }),
  draft: (id: string) => get<DraftView>(`${topicPath(id)}/draft`),
  /** 不调用模型，只算费用 */
  previewDraft: (id: string) => send<DraftPreview>("POST", `${topicPath(id)}/draft/preview`, {}),
  startDraft: (id: string, planHash: string) => send<DraftStatus>("POST", `${topicPath(id)}/draft`, { plan_hash: planHash }),
  draftJob: (id: string, key: string) => get<DraftStatus>(`${topicPath(id)}/draft/jobs/${encodeURIComponent(key)}`),
  /** 每个检索词近一年的篇数：不调用模型，每行一次来源检索 */
  termCounts: (id: string, body: CountBody) => send<TermCounts>("POST", `${topicPath(id)}/term-counts`, body),
  /** 写入检索词和术语表，并启用课题 */
  saveQuery: (id: string, body: QueryBody) => send<{ id: string; terms: number; status: TopicSummary["status"] }>("PUT", `${topicPath(id)}/query`, body),
  /** 上传任务书等文档，调用一次模型推断名称、背景、内容、目标；不写文件、不启用（ADR 0012） */
  profileFromDocument: (file: File) =>
    upload<ProfileGuess>("/api/topics/profile-from-document", file, "application/octet-stream"),
  /** 只写课题定义，不启用、不调用模型 */
  create: (topic: { name: string; background: string; content: string; goals: string[] }) =>
    send<{ id: string }>("POST", "/api/topics", topic),
  route: (id: string) => get<ReadingRoute>(`${topicPath(id)}/reading-route?limit_per_group=20`),
  rounds: (id: string) => get<SurveyRound[]>(`${topicPath(id)}/survey/rounds`),
  /** 会请求各来源（可能要一两分钟），不调用模型 */
  previewSurvey: (id: string) => send<SurveyPreview>("POST", `${topicPath(id)}/survey/preview`, {}),
  startSurvey: (id: string, planId: string) => send<SurveyStatus>("POST", `${topicPath(id)}/survey`, { plan_id: planId }),
  survey: (id: string, runId: string) => get<SurveyStatus>(`${topicPath(id)}/survey/runs/${encodeURIComponent(runId)}`),
  retryWaiting: (id: string, runId: string) =>
    send<{ retried: number }>("POST", `${topicPath(id)}/survey/runs/${encodeURIComponent(runId)}/retry-waiting`),
  /** 首页用：哪些课题有进行中的调研（ADR 0015 决定 7），只读 */
  activeSurveys: () => get<{ topic_id: string; run_id: string }[]>("/api/surveys/active"),
  map: (id: string) => get<MapView>(`${topicPath(id)}/map`),
  previewMap: (id: string) => send<MapPreview>("POST", `${topicPath(id)}/map/preview`, {}),
  startMap: (id: string, planHash: string) => send<MapStatus>("POST", `${topicPath(id)}/map`, { plan_hash: planHash }),
  mapJob: (id: string, jobKey: string) => get<MapStatus>(`${topicPath(id)}/map/jobs/${encodeURIComponent(jobKey)}`),
  comparison: (id: string, tier?: string, onlyRead = false) => {
    const q = new URLSearchParams();
    if (tier) q.set("tier", tier);
    if (onlyRead) q.set("only_read", "true");
    const suffix = q.toString();
    return get<TopicComparison>(`${topicPath(id)}/comparison-table${suffix ? `?${suffix}` : ""}`);
  },
  downloadTable: (id: string, format: "md" | "csv", tier?: string, onlyRead = false) => {
    const q = new URLSearchParams({ format, ...(tier ? { tier } : {}), ...(onlyRead ? { only_read: "true" } : {}) });
    return downloadGet(`${topicPath(id)}/exports/table?${q}`);
  },
  references: (id: string, onlyRead = false) =>
    get<TopicReferences>(`${topicPath(id)}/references?only_read=${onlyRead}`),
  downloadRefs: (id: string, format: "bibtex" | "csl-json" | "gbt7714", onlyRead = false) =>
    downloadGet(`${topicPath(id)}/exports/refs?${new URLSearchParams({ format, only_read: String(onlyRead) })}`),
  outline: (id: string) => get<OutlineView>(`${topicPath(id)}/outline`),
  previewOutline: (id: string) => send<OutlinePreview>("POST", `${topicPath(id)}/outline/preview`, {}),
  startOutline: (id: string, planHash: string) => send<OutlineStatus>("POST", `${topicPath(id)}/outline`, { plan_hash: planHash }),
  outlineJob: (id: string, jobKey: string) => get<OutlineStatus>(`${topicPath(id)}/outline/jobs/${encodeURIComponent(jobKey)}`),
  downloadOutline: (id: string, resultId: string) =>
    downloadGet(`${topicPath(id)}/exports/outline?result_id=${encodeURIComponent(resultId)}`),
  rubric: (id: string) => get<TopicRubricView>(`${topicPath(id)}/rubric`),
  surveyGoals: (id: string) => get<Record<string, number>>(`${topicPath(id)}/survey/goals`),
  surveyVenues: (id: string) => get<VenueSummaryView>(`${topicPath(id)}/survey/venues`),
  previewRubric: (id: string, body: RubricUpdateBody) => send<RankingPreview>("POST", `${topicPath(id)}/rubric/preview`, body),
  saveRubric: (id: string, body: RubricUpdateBody) => send<SavedTopicRubric>("PUT", `${topicPath(id)}/rubric`, body),
  reassessRubric: (id: string) => send<{ queued: number }>("POST", `${topicPath(id)}/rubric/reassess`, {}),
  audit: (id: string) => get<TopicAuditView>(`${topicPath(id)}/audit`),
  diagnoseMiss: (id: string, identifier: string) =>
    send<TopicAuditView["miss_logs"][number]>("POST", `${topicPath(id)}/audit/miss`, { identifier }),
};

const canvasPath = (id: string) => `/api/canvases/${encodeURIComponent(id)}`;
const canvasNodePath = (id: string) => `/api/canvas-nodes/${encodeURIComponent(id)}`;
const canvasEdgePath = (id: string) => `/api/canvas-edges/${encodeURIComponent(id)}`;

/** 研究台面（第 12.10 节）：画布、卡片、连线；每次修改返回最新的推理检查。 */
export const canvasApi = {
  list: (topicId: string) => get<CanvasSummary[]>(`${topicPath(topicId)}/canvases`),
  create: (topicId: string, question: string, goalIds: string[]) =>
    send<Canvas>("POST", `${topicPath(topicId)}/canvases`, { question, goal_ids: goalIds }),
  view: (id: string, signal?: AbortSignal) => get<CanvasView>(canvasPath(id), signal),
  update: (id: string, body: { question?: string; goal_ids?: string[] }) => send<Canvas>("PATCH", canvasPath(id), body),
  remove: (id: string) => send<void>("DELETE", canvasPath(id)),
  layout: (id: string, items: LayoutItem[]) => send<void>("PUT", `${canvasPath(id)}/layout`, { items }),
  addNode: (id: string, body: NodeCreate) => send<CanvasChange>("POST", `${canvasPath(id)}/nodes`, body),
  patchNode: (nodeId: string, body: NodePatch) => send<CanvasChange>("PATCH", canvasNodePath(nodeId), body),
  removeNode: (nodeId: string) => send<CanvasChange>("DELETE", canvasNodePath(nodeId)),
  restoreNode: (nodeId: string) => send<CanvasChange>("POST", `${canvasNodePath(nodeId)}/restore`),
  addEdge: (id: string, body: EdgeCreate) => send<CanvasChange>("POST", `${canvasPath(id)}/edges`, body),
  patchEdge: (edgeId: string, body: EdgePatch) => send<CanvasChange>("PATCH", canvasEdgePath(edgeId), body),
  removeEdge: (edgeId: string) => send<CanvasChange>("DELETE", canvasEdgePath(edgeId)),
  restoreEdge: (edgeId: string) => send<CanvasChange>("POST", `${canvasEdgePath(edgeId)}/restore`),
};
