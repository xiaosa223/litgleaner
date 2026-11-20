import assert from "node:assert/strict";
import { test } from "node:test";
import { publicationBadges } from "./publication.ts";

const base = { name: "J", issn: "1", aliases: [], tier: null, impact_factor: null, publisher: null, indexes: [], metrics: [] };

test("卡片上直接显示最近年份的分区、影响因子和收录", () => {
  const badges = publicationBadges({
    ...base,
    indexes: ["SCI"],
    metrics: [
      { system: "中科院", year: 2023, subject: null, source: "导入", tier: "二区", impact_factor: null },
      { system: "中科院", year: 2025, subject: null, source: "导入", tier: "一区", impact_factor: null },
      { system: "JCR", year: 2025, subject: null, source: "导入", tier: "Q1", impact_factor: 7.2 },
    ],
    open: { issn_l: "1", issns: [], display_name: "J", publisher: null, is_in_doaj: true, is_core: true, h_index: 10, two_year_mean_citedness: 3.1, source: "OpenAlex", fetched_at: "2026-11-20" },
  });
  assert.deepEqual(badges, ["中科院 一区", "JCR Q1", "影响因子 7.2", "SCI", "DOAJ"]);
});

test("没有导入数据时只显示开放收录，不把篇均被引当影响因子", () => {
  const badges = publicationBadges({
    ...base,
    open: { issn_l: "1", issns: [], display_name: "J", publisher: null, is_in_doaj: false, is_core: true, h_index: 10, two_year_mean_citedness: 3.1, source: "OpenAlex", fetched_at: "2026-11-20" },
  });
  assert.deepEqual(badges, ["OpenAlex 核心期刊"]);
});

test("没有出版信息时为空", () => {
  assert.deepEqual(publicationBadges(null), []);
  assert.deepEqual(publicationBadges(undefined), []);
});
