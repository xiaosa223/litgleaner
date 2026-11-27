# 第三方来源登记

从其他项目拷贝或移植的代码，逐项登记来源和许可（[ADR 0006](docs/adr/0006-platform-and-reader-reuse.md) 第 5 条）。

## InstSci

- 上游：[Rimagination/instsci](https://github.com/Rimagination/instsci)，提交 `7a233a4df767c7fe64f03491ef1b6abe84d08c34`。
- MIT License，Copyright (c) 2025 InstSci contributors；见固定提交的 [LICENSE](https://github.com/Rimagination/instsci/blob/7a233a4df767c7fe64f03491ef1b6abe84d08c34/LICENSE)。
- 拾穗不内置上游源码。可选的独立浏览器适配器调用外部安装的 `papers` CLI；Chrome/Edge 扩展不依赖该 CLI 或上游浏览器。
- `web/browser-extension/capture.mjs` 参照上游 [`instsci/publisher_pdf_router.py`](https://github.com/Rimagination/instsci/blob/7a233a4df767c7fe64f03491ef1b6abe84d08c34/instsci/publisher_pdf_router.py) 的 IEEE Xplore PDF 路由，只在当前 DOI 匹配且页面提供对应的 PDF 入口时使用。
- 拾穗内置专属学术浏览器（[ADR 0038](docs/adr/0038-automatic-direct-and-browser-fulltext.md)）参照同提交上游的设计并以零外部密钥重写：
  - `src/litgleaner/infra/data/webvpn_schools.json` 移植自 [`instsci/data/webvpn.json`](https://github.com/Rimagination/instsci/blob/7a233a4df767c7fe64f03491ef1b6abe84d08c34/instsci/data/webvpn.json)（MIT）。随数据分发的许可文本见 `src/litgleaner/infra/data/LICENSE.instsci`。
  - `src/litgleaner/infra/publisher_profiles.py`、`src/litgleaner/infra/publisher_router.py`、`src/litgleaner/infra/campus_gateway.py` 与 `src/litgleaner/infra/academic_browser_dom.py` 参照上游 `publisher_profiles.py`、`publisher_pdf_router.py`、`schools.py`、`auth.py` 与 `publisher_batch.py` 的出版商规则、补充材料排除与高校选校/WebVPN URL 改写逻辑重写；底层仅启动本机真实安装的 Chromium 系浏览器，不移植或依赖 CloakBrowser。

## T3 Code

- 上游：[pingdotgg/t3code](https://github.com/pingdotgg/t3code)，MIT License，提交 `15d945faef4c14099ba3d82bcdb84e91b5a3c3cd`。
- 只参照交互，不拷贝代码（[ADR 0033](docs/adr/0033-composer-model-picker.md)）。

| 本项目文件 | 上游文件 | 方式 |
|---|---|---|
| `web/src/chat/ModelPicker.tsx`、`web/src/chat/ModelPickerParts.tsx`、`web/src/modelPicker.ts` | `apps/web/src/components/chat/ProviderModelPicker.tsx`、`ModelPickerContent.tsx`、`ComposerModelEffort.tsx`，默认快捷键 `packages/shared/src/keybindings.ts` | 参照：提供方栏、收藏、搜索、⌘1–9、⌘⇧M、⌘⇧↑↓、→ 进入思考强度列 |

## Agentero

- 上游：Agentero，MIT License，Copyright (c) 2026 poco-ai
- 参考副本：仓库外的 `../Agentero`，提交 `11219aa5e926b96377861bacf3774c8785612644`

| 本项目文件 | 上游文件 | 方式 |
|---|---|---|
| `src/litgleaner/domain/masking.py` | `src/lib/translate/mask.ts`、`src/lib/translate/preserved-links.ts` | 把占位符保护的匹配规则和还原校验从 TypeScript 移植为 Python |
| `web/patches/@embedpdf__engines@2.14.4.patch` 等 5 个补丁（engines、plugin-document-manager、plugin-scroll、plugin-tiling、plugin-zoom） | `patches/` 下同名文件 | 原样拷贝，经 `web/pnpm-workspace.yaml` 的 `patchedDependencies` 生效；没有带 ai、annotation 两个插件的补丁（未使用） |
| `web/src/pdf/engine.ts` | `src/lib/pdf/engine.ts` | 改写：去掉经 Tauri 读取系统中文字体的后备和日志模块 |
| `web/src/pdf/EngineProvider.tsx` | `src/components/viewer/pdf/engine-provider.tsx` | 改写 |
| `web/src/PdfView.tsx` 的插件配置、`useScroll` 用 ref 持有的做法 | `src/components/viewer/pdf/pdf-viewer.tsx` | 参照 |

### 许可声明

```
MIT License

Copyright (c) 2026 poco-ai

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## cult-ui

- 上游：[nolly-studio/cult-ui](https://github.com/nolly-studio/cult-ui)，MIT License，Copyright (c) 2023 Jordan-Gilliam
- 没有拷贝源码，也没有引入它依赖的 `motion`、`@base-ui/react`、`react-use-measure`；只参照了交互模式，用 CSS 和本项目自己的 hook 重写。

| 本项目文件 | 上游文件 | 方式 |
|---|---|---|
| `web/src/useMotion.ts` 的 `useIndicator`、`web/src/motion.css` 的滑动指示条 | `apps/www/registry/default/ui/direction-aware-tabs.tsx`（共享布局的选中底色）、`halo-tabs.tsx`（按选中项位置过渡的指示条） | 参照 |
| `web/src/motion.ts` 的 `slideDirection`、`web/src/useMotion.ts` 的 `usePaneSlide` | `apps/www/registry/default/ui/direction-aware-tabs.tsx`（按标签前后决定内容滑入方向） | 参照 |
| `web/src/motion.ts` 的 `rollValue`、`web/src/useMotion.ts` 的 `useRolling` | `apps/www/registry/default/ui/rolling-number.tsx` | 参照 |
