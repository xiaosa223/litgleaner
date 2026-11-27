# ADR 0038：直连 OA 扩充与后台自动复用浏览器登录态补全全文

- 状态：已接受（2026-11-27，用户明确要求“调研来的文献，能下载的就直接下载，不能下载的直接复用浏览器登录用户的登录态、学校的登录态去下载下来，不让用户动手”）
- 修订：[ADR 0026](0026-venue-metrics-browser-fulltext-and-workspace.md) 第 2 条；`ARCHITECTURE.md` 第 4、6.3、6.4、12.8、15.5、16 节；`SOURCES.md` 全文来源节

## 背景

ADR 0026 第 2 条将浏览器扩展（`web/browser-extension`）限定为“仅由用户在拾穗页面点击单篇或 20 篇批量按钮触发，不参加后台全文回退”。在实际课题调研中，大量文献同时包含两部分：

1. 可直连的开放获取文献（如 Zenodo 记录、默认配置下未启用的 Unpaywall、Europe PMC 尚未同步的 bioRxiv/medRxiv 新前缀预印本）；
2. 订阅出版商文献（IEEE、ScienceDirect、ACM、Springer/Nature、Wiley、IOP、Taylor & Francis 等），用户日常 Chrome 或 Edge 中往往已登录校园网/WebVPN/机构账号，但流水线和调研在 `acquire` 阶段拿不到 PDF 后就直接标为 `unavailable`，需要用户逐篇或分批手动点补全。

## 决定

1. **扩充直连全文提供方**（全部仍只走 `HttpClient` 与 `PdfDownloader`，记为 `open`）：
   - 新增 `ZenodoFullText`（`zenodo`），支持从 `10.5281/zenodo.<id>` 记录接口提取开放 PDF；
   - 新增 `OpenAireFullText`（`openaire`），免费免 Key 查询 OpenAIRE Graph API v3（`https://api.openaire.eu/graph/v3/research-products`），严格匹配 DOI 与实例级开放获取标记（`c_abf2` / `open`），最多尝试 5 个候选并在下载后核对 PDF 首页 DOI 或标题；
   - `config/app.yaml` 默认启用 `zenodo`、`unpaywall` 与 `openaire`；其中 `unpaywall` 在常驻服务渐进式启动（`allow_missing_llm_keys=True`）缺 `LITGLEANER_CONTACT_EMAIL` 时优雅跳过并告警，在命令行校验仍报错；
   - `EuropePmcFullText` 对尚未被 Europe PMC 索引的 bioRxiv/medRxiv（`10.1101/*`、`10.64898/*`）开放预印本补充官方 PDF 直连检查（403 或非 PDF 直接跳过）。
2. **后台浏览器桥接与内置专属学术浏览器（`browser`、`academic_browser`）**：
   - 新增扩展桥接：`ports/browser_bridge.py`（`BrowserBridge`）、`infra/browser_bridge.py`、`infra/browser_native_host.py` 与 `adapters/fulltext/browser.py`（`BrowserFullText`），扩展通过 Native Messaging（`litgleaner.browser_host`）或同源已登录页面发现并长轮询 `/api/browser-bridge/next`。
   - 新增**零外部 Key、免装插件的内置专属学术浏览器**：`ports/browser_bridge.py` 增加 `AcademicBrowser` 与 `AcademicSchoolEntry` / `AcademicBrowserStatus`，由 `infra/academic_browser.py`、`infra/cdp_client.py`、`infra/publisher_profiles.py`、`infra/publisher_router.py`、`infra/campus_gateway.py` 与 `infra/aes_cfb.py` 实现，适配器为 `adapters/fulltext/academic_browser.py`（`AcademicBrowserFullText`）：
     - 启动用户本机已安装的**真实正版 Chrome / Edge / Chromium / Brave** 与拾穗专属持久化配置目录（`<数据目录>/academic-browser-profile`，权限 `0700`），通过本地回环 CDP（`127.0.0.1` 临时端口 `DevToolsActivePort`）与标准 WebSocket 控制导航与 PDF 捕获；**不安装、不打包也不复刻 CloakBrowser 或任何防检测/指纹伪造补丁**，**不读取**用户个人浏览器 Cookie 库或钥匙串密码；
     - 参照 MIT 许可的 `InstSci` 上游设计并做零密钥重构：内置 25 家学术出版商声明式路由（ACS、ACM、AIP、AMS、Annual Reviews、APS、Copernicus、Elsevier/ScienceDirect、Frontiers、IEEE、IOP、MDPI、Oxford Academic、PLOS、PNAS、Royal Society、RSC、Science/AAAS、Springer Nature、Wiley、World Scientific、Taylor & Francis、SPIE、SAGE、ASME）及通用 DOI 回退，排除补充材料封面（`moesm` / `Supplementary Material`）与付费购买按钮，并在本地核对 PDF 首页 DOI 或标题；
     - 内置 147 条高校接入记录，支持 WebVPN（标准 `wrdvpn` AES-128-CFB 主机加密）、EZproxy、CARSI、OpenAthens 与 Shibboleth 选校路由；支持按校名检索与一键打开预登录；
     - 在自动 `fulltext` 链中排在 `browser` 之后，且在未启用外部 `instsci` CLI 时兼作“为这篇补 PDF → 通过学校订阅下载”的默认零配置机构提供方。
   - **串行调度、安全与人机验证边界**：浏览器与专属学术浏览器均**严格单通道串行**，相邻两篇至少间隔 4–5 秒；遇机构统一身份认证账号密码/短信/2FA 页面或任何 CAPTCHA / Turnstile / 人机挑战，**立即停止自动化**（绝不点击、绕过或等待解锁），将对应标签页前置并抛出 `WaitingForWork(source="browser" | "academic_browser")`，待用户在真实浏览器窗口手动完成后自动续跑。
   - 未绑定扩展或本机未配置机构/未找到可用桌面浏览器时，自动提供方安全返回 `None` 不阻塞流水线；已配置机构但需人工登录/验证时转为等待或按“切到学术浏览器窗口”处理。
3. **历史缺失原文重抓**：
   - 新增 `application/acquire_ops.py`、`litgleaner acquire retry` 与 `POST /api/browser-bridge/retry-missing`，零模型费用将历史 `unavailable` / `failed` 且缺 PDF 的论文重新纳入 `acquire` 队列，自动依次走直连 OA 与浏览器/专属学术浏览器登录态补全。

## 后果

- 调研（`survey`）和日常流水线在直连来源（含 Zenodo、Unpaywall、OpenAIRE）拿不到全文时，自动复用已连接的浏览器或拾穗内置专属学术浏览器的学校登录态补全 PDF，无需外部第三方 Key 或手工逐批点击；同时保留可选 Chrome/Edge 扩展与可选外部 `instsci` CLI。
- 原有的“为这篇补 PDF”与 `BrowserBatch` 手工触发入口保持兼容。
- `pyproject.toml` 依赖层级在 `cli` 同级增加 `browser_host` 入口模块；`tests/architecture/test_rules.py` 厂商词表加入 `zenodo` 与 `openaire`；外部高校列表数据与 25 家出版商路由设计来源按 MIT 许可登记在 `THIRD_PARTY.md`。
