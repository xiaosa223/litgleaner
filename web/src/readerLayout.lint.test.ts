import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g), ([, selector, block]) => ({
  selectors: selector.split(",").map((part) => part.trim()),
  declarations: Array.from(block.matchAll(/(?:^|;)\s*([\w-]+)\s*:\s*([^;]+)/g), ([, property, value]) => ({
    property,
    value: value.trim().replace(/\s*!important$/i, ""),
  })),
}));

function declarations(selector: string, ...properties: string[]) {
  return rules
    .filter((rule) => rule.selectors.includes(selector))
    .flatMap((rule) => rule.declarations)
    .filter((declaration) => properties.includes(declaration.property));
}

test("PDF 原版视图纵向排列提示和正文", () => {
  const selector = "main.doc.pdf-mode";
  const displays = declarations(selector, "display");
  const flows = declarations(selector, "flex-direction", "flex-flow");
  const isVertical = flows.length > 0 && flows.every(({ property, value }) =>
    property === "flex-direction" ? value === "column" : /^(?:column(?:\s+nowrap)?|nowrap\s+column)$/.test(value),
  );
  assert.ok(
    displays.length > 0 && displays.every(({ value }) => value === "flex") && isVertical,
    "styles.css 的 main.doc.pdf-mode 必须使用纵向 flex 布局。设置 display: flex 和 flex-direction: column，让补全信息独占一行。",
  );
});

test("PDF 容器用正文宽度作为适宽基准", () => {
  const widths = declarations(".pdf-host", "width");
  assert.ok(
    widths.length > 0 && widths.every(({ value }) => value === "100%"),
    "styles.css 的 .pdf-host 必须设置 width: 100%，让原文和译文使用阅读区可用宽度。",
  );
});
