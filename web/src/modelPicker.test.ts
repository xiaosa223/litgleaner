import assert from "node:assert/strict";
import { test } from "node:test";
import {
  adjacentTab, chipText, choose, FAVORITES, initialTab, jumpIndex, pickerCommand, searchRows, tabRows, tabs,
  toggleFavorite, visibleRows, type AnswererSource, type AnswerersView,
} from "./modelPicker.ts";

const api: AnswererSource = {
  id: "api:custom", kind: "api", name: "custom", protocol: "openai_chat", default_model: null, custom_model: true,
  models: [
    { id: "auto/gpt-6-luna", label: "auto/gpt-6-luna", efforts: ["low", "medium", "high"] },
    { id: "deepseek-v4", label: "deepseek-v4", efforts: [] },
  ],
};
const claude: AnswererSource = {
  id: "agent:claude", kind: "agent", name: "Claude", protocol: null, default_model: null, custom_model: true,
  models: [{ id: "opus", label: "opus", efforts: ["low", "medium", "high", "xhigh"] }],
};
const view = (patch: Partial<AnswerersView> = {}): AnswerersView => ({
  sources: [api, claude],
  current: { source: "api:custom", model: "auto/gpt-6-luna", effort: "high" },
  favorites: [],
  ...patch,
});
const key = (k: string, mods: Partial<{ metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean }> = {}) =>
  ({ key: k, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...mods });

test("没有收藏时从当前提供方打开，有收藏时先显示收藏", () => {
  assert.equal(initialTab(view()), "api:custom");
  assert.equal(initialTab(view({ favorites: [{ source: "agent:claude", model: "opus" }] })), FAVORITES);
  assert.deepEqual(tabs(view()), ["api:custom", "agent:claude"]);
  assert.deepEqual(tabs(view({ favorites: [{ source: "agent:claude", model: "opus" }] })), [FAVORITES, "api:custom", "agent:claude"]);
});

test("提供方标签里收藏的模型排在前面，当前模型打勾", () => {
  const rows = tabRows(view({ favorites: [{ source: "api:custom", model: "deepseek-v4" }] }), "api:custom");
  assert.deepEqual(rows.map((row) => row.model.id), ["deepseek-v4", "auto/gpt-6-luna"]);
  assert.equal(rows.find((row) => row.current)?.model.id, "auto/gpt-6-luna");
});

test("没有默认模型的本机 agent 有一行“默认模型”，选中时发送 null", () => {
  const rows = tabRows(view(), "agent:claude");
  assert.equal(rows[0].model.label, "默认模型");
  assert.deepEqual(rows[0].model.efforts, ["low", "medium", "high", "xhigh"]);
  assert.deepEqual(choose(view(), rows[0]), { source: "agent:claude", model: null, effort: "high" });
  const onAgent = view({ current: { source: "agent:claude", model: null, effort: null } });
  assert.equal(tabRows(onAgent, "agent:claude").find((row) => row.current)?.model.label, "默认模型");
  assert.equal(chipText(onAgent).model, "Claude");
});

test("当前模型不在列表里时补一行，不丢失当前选择", () => {
  const rows = tabRows(view({ current: { source: "api:custom", model: "manual-model", effort: null } }), "api:custom");
  assert.equal(rows[0].model.id, "manual-model");
  assert.ok(rows[0].current);
});

test("收藏里引用已不可用的提供方时不显示；可自定义模型的提供方保留收藏的模型名", () => {
  const rows = tabRows(view({ favorites: [{ source: "api:gone", model: "x" }, { source: "api:custom", model: "typed" }] }), FAVORITES);
  assert.deepEqual(rows.map((row) => row.model.id), ["typed"]);
});

test("搜索跨全部提供方，按名字开头优先，收藏优先，所有词都要命中", () => {
  const rows = searchRows(view({ favorites: [{ source: "agent:claude", model: "opus" }] }), "o");
  assert.deepEqual(rows.map((row) => row.model.id), ["opus", "auto/gpt-6-luna", "deepseek-v4"]);
  const tied = searchRows(view({ favorites: [{ source: "api:custom", model: "deepseek-v4" }] }), "custom");
  assert.deepEqual(tied.map((row) => row.model.id), ["deepseek-v4", "auto/gpt-6-luna"]);
  assert.deepEqual(searchRows(view(), "claude opus").map((row) => row.model.id), ["opus"]);
  assert.deepEqual(searchRows(view(), "luna").map((row) => row.model.id), ["auto/gpt-6-luna"]);
  assert.deepEqual(visibleRows(view(), "agent:claude", "  ").map((row) => row.model.id), ["", "opus"]);
});

test("搜索词是合法模型名且提供方允许自定义时，末尾提供“使用该模型”", () => {
  const rows = visibleRows(view(), "api:custom", "glm-5");
  assert.equal(rows.at(-1)?.model.id, "glm-5");
  assert.equal(rows.at(-1)?.source.id, "api:custom");
  assert.equal(visibleRows(view(), "api:custom", "deepseek-v4").filter((row) => row.model.id === "deepseek-v4").length, 1);
  assert.equal(visibleRows(view(), "api:custom", "有空格 的名字").length, 0);
  assert.equal(visibleRows(view(), FAVORITES, "glm-5").length, 0);
});

test("换模型时保留它支持的思考强度，不支持就回到默认", () => {
  const rows = tabRows(view(), "api:custom");
  const deepseek = rows.find((row) => row.model.id === "deepseek-v4")!;
  assert.deepEqual(choose(view(), deepseek), { source: "api:custom", model: "deepseek-v4", effort: null });
  const luna = rows.find((row) => row.model.id === "auto/gpt-6-luna")!;
  assert.deepEqual(choose(view(), luna, "low"), { source: "api:custom", model: "auto/gpt-6-luna", effort: "low" });
  assert.deepEqual(choose(view(), luna, null).effort, null);
});

test("收藏切换返回新数组，不修改原数组", () => {
  const before = [{ source: "a", model: "1" }];
  const added = toggleFavorite(before, { source: "b", model: "2" });
  assert.equal(before.length, 1);
  assert.equal(added.length, 2);
  assert.deepEqual(toggleFavorite(added, { source: "a", model: "1" }), [{ source: "b", model: "2" }]);
});

test("⌘1–9（Windows 为 Ctrl）直接选中，⌘⇧M 打开，⌘⇧↑↓ 切换提供方", () => {
  assert.equal(jumpIndex(key("3", { metaKey: true }), true), 2);
  assert.equal(jumpIndex(key("3", { ctrlKey: true }), true), null);
  assert.equal(jumpIndex(key("3", { ctrlKey: true }), false), 2);
  assert.equal(jumpIndex(key("0", { metaKey: true }), true), null);
  assert.equal(pickerCommand(key("M", { metaKey: true, shiftKey: true }), true), "toggle");
  assert.equal(pickerCommand(key("e", { ctrlKey: true, shiftKey: true }), false), "effort");
  assert.equal(pickerCommand(key("ArrowDown", { metaKey: true, shiftKey: true }), true), "next");
  assert.equal(pickerCommand(key("m", { metaKey: true }), true), null);
});

test("提供方循环切换", () => {
  const v = view({ favorites: [{ source: "agent:claude", model: "opus" }] });
  assert.equal(adjacentTab(v, FAVORITES, 1), "api:custom");
  assert.equal(adjacentTab(v, FAVORITES, -1), "agent:claude");
});

test("输入框标签显示短模型名和思考强度", () => {
  assert.deepEqual(chipText(view()), { model: "gpt-6-luna", effort: "高", source: "custom" });
  assert.deepEqual(chipText(null), { model: "选择模型", effort: null, source: null });
});
