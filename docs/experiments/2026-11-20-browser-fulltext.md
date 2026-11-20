# 2026-11-20 用当前浏览器补原文：扩展 0.4.0 实测

依据 [ADR 0026](../adr/0026-venue-metrics-browser-fulltext-and-workspace.md) 第 2 条。验证扩展 `web/browser-extension` 0.4.0 在真实 Chromium 中的绑定恢复、取 PDF 路径，以及下载到的真实 PDF 能否通过后端入库核对。

## 环境

- Chrome for Testing（Playwright chromium-1248），`launchPersistentContext` 加 `--load-extension` 加载扩展副本；有头窗口（无头模式下 MDPI、eLife、ScienceDirect 返回反爬页面）。
- 扩展副本与仓库代码相同，只做两处测试用改动：清单 `host_permissions` 预加 `https://*/*`（等同用户在弹窗里点“授权全部 HTTPS 站点”），worker 记录调用轨迹。
- 拾穗页面由一个本机假应用代替（`127.0.0.1` 随机端口），提供 `/api/instance`、`/api/papers/p1`、`/api/session`、`/api/inbox/files`，页面脚本按领读器的消息协议发 `probe`、`prepare`、`commit-pdf`。绑定直接写入扩展 `storage.local`，未经弹窗。
- 没有学校登录态，没有 WebVPN 账号。

## 绑定恢复

扩展存储绑定身份 A 后：

| 页面 | 端口 | `available.automatic` |
|---|---|---|
| 身份 A | 59108 | true |
| 身份 A，换端口 | 59114 | true |
| 身份 B | 59122 | false |

## 开放获取论文（真实站点）

| DOI | 出版社 | 取文路径 | 用时 | 结果 | PDF 内 DOI | 首页含标题 |
|---|---|---|---|---|---|---|
| 10.1371/journal.pone.0343733 | PLOS | 同站 | 46 秒 | 入库，1.6 MB | 一致 | 是 |
| 10.3389/fpsyg.2026.1722695 | Frontiers | 同站 | 10 秒 | 入库，2.0 MB | 一致 | 是 |
| 10.1038/s41598-026-41410-9 | Springer Nature（Scientific Reports） | 同站 | 10 秒 | 入库，8.1 MB | 未识别到 | 是 |
| 10.3390/s26061838 | MDPI | 同站 | 22 秒 | 入库，5.1 MB | 一致 | 是 |

用时含 doi.org 跳转和整页加载，PLOS 页面较重。后两列用 `LocalDocumentText.paper_metadata` 与 `title_key` 对下载到的文件离线检查：Scientific Reports 的 PDF 用 pypdf 读不出 DOI，旧规则（必须有相同 DOI）会拒收，新规则按首页标题通过。

未成功的两例，均与扩展无关：

- Heliyon（10.1016/j.heliyon.2026.e44551）：doi.org 跳到 `linkinghub.elsevier.com` 后停在 `cell.com/heliyon/retrieve` 中转页，没有进入 ScienceDirect 论文页；扩展按“当前页面不是所选论文”提示用户打开标签页。
- eLife（10.7554/elife.103690）：自动化浏览器停在站点的 Client Challenge 页面。

## 跨站、重定向与 WebVPN（本机模拟站点）

真实订阅站点需要学校登录，改用本机 HTTPS 模拟站点验证三种路径：`--host-resolver-rules` 把 `doi.org` 和 `*.test` 指向本机 8443 端口，自签证书，PDF 内容取上面下载的真实文件。

| 场景 | 站点行为 | 扩展行为 | 结果 |
|---|---|---|---|
| 跨站 CDN | 论文页 `citation_pdf_url` 指向 `cdn.test` | 后台标签页导航到 PDF，在 PDF 落地页内同站读取 | 入库 |
| `pdfft` 式跳转 | 同站 PDF 地址返回 HTML，再由脚本跳到 `cdn.test/…pdf?token=` | 同站读取得到 HTML，改为导航；中转页不报错，落地 PDF 后读取 | 入库 |
| WebVPN | 论文页在 `vpn.test/https/<编码>/…`，`citation_pdf_url` 指向原站；页内有两条已改写链接，只有一条路径和参数一致 | 选中路径一致的那条同站链接，页内读取 | 入库 |

调试中发现并修复两处误报：后台标签页 `about:blank` 加载完成时会提示“需要授权”；页面导航中途注入脚本得到的“不是所选论文”被当作需要登录。修复后三种路径和四篇真实论文的事件序列均为 `prepared → ready-to-attach → attached`，没有多余提示。

## 未验证

- 有学校登录态的订阅站点：ScienceDirect（`pdfft` → `pdf.sciencedirectassets.com`）、Wiley、Springer 订阅刊、ACM、Taylor & Francis，以及真实学校 WebVPN 的链接改写格式。
- 服务器以附件形式返回 PDF 时浏览器会直接下载到下载目录，扩展取不到；本次没有遇到此类站点。
- 扩展弹窗中的“绑定当前拾穗”和“授权全部 HTTPS 站点”按钮未在浏览器中点击。
- Edge、Windows。
- 前端批量组件只有纯函数单元测试，未接入页面，没有在浏览器里走查。
