# 信号源与全文来源

信号源和全文提供方分别由 `config/sources.yaml` 和 `config/app.yaml` 的 `enabled` 控制。
启用前先设置联系邮箱，所有来源共用：

```bash
export LITGLEANER_CONTACT_EMAIL="you@example.org"
litgleaner doctor                                # 检查必需和可选的环境变量
uv run python scripts/probe_sources.py           # 真实网络联调，不写数据库
```

## 信号源

| 名称 | 覆盖 | 期刊 | 关键词 | 引文 | 作者 | 收件箱 | 环境变量 |
|---|---|:-:|:-:|:-:|:-:|:-:|---|
| `crossref` | 所有登记 DOI 的出版物 | ✓ | ✓ | | | | — |
| `openalex` | 全学科，约 2.5 亿篇 | ✓ | ✓ | ✓ | ✓ | | `OPENALEX_API_KEY`（可选） |
| `semantic_scholar` | 全学科，偏计算机和生物医学 | | ✓ | ✓ | ✓ | | `SEMANTIC_SCHOLAR_API_KEY`（可选） |
| `core` | 全球机构知识库的开放论文 | | ✓ | | | | `CORE_API_KEY`（必需，免费注册） |
| `arxiv` | 物理、数学、计算机等预印本 | | ✓ | | ✓ | | — |
| `openreview` | 机器学习会议投稿 | | ✓ | | | | — |
| `pubmed` | 生物医学 | ✓ | ✓ | | ✓ | | `NCBI_API_KEY`（可选） |
| `europe_pmc` | PubMed 加 bioRxiv、medRxiv 等预印本 | ✓ | ✓ | | ✓ | | — |
| `rss` | 用户提供的 RSS/Atom 订阅：期刊提醒、数据库检索提醒、高校机构知识库 | ✓ | ✓ | | | | — |
| `zotero` | 你自己的 Zotero 文献库 | | | | | ✓ | `ZOTERO_API_KEY`（仅 web 模式） |

各列对应主题文件里的配置：期刊 = `journal_sets`，关键词 = `query`，引文 = `seeds.dois`，作者 = `seeds.authors`。收件箱每次运行都会查。

OpenAlex 和 Semantic Scholar 另外支持 `ReferenceList`：查论文引用的参考文献，按单次条目上限取历史结果，不使用日常日期窗口或游标；原条目、引用句和来源标记保存为引文事实。显式刷新与本地归档登记接口见 [CITATIONS.md](CITATIONS.md)。它尚未并入课题调研流程。

### RSS/Atom 订阅

在 `config/sources.yaml` 中增加 `adapter: rss` 来源，给每个 feed 配置 `url`，可选填 `venue` 和 `issns`。例如：

```yaml
ieee_alerts:
  adapter: rss
  enabled: true
  options:
    feeds:
      - url: https://example.org/your-ieee-alert-feed
        venue: IEEE Transactions on Example Systems
        issns: [1234-5678]
```

一个 RSS 来源可挂多个 feed；关键词提醒由 feed 服务端先检索，适配器再按主题词、排除词和日期窗口过滤。`JournalWatch` 只读取 ISSN 与查询有交集的 feed。XML 条目需提供标题与可解析发布日期；摘要、作者、DOI、arXiv 编号和文章链接按可用字段采集。适用于 SCI/SCIE、IEEE Xplore、Engineering Village/EI 或高校机构知识库提供的 RSS/Atom 提醒地址。RSS 通常提供书目和摘要，不代表数据库 API 或订阅全文权限；机构全文仍由 `crossref_tdm` 在校园网/学校 VPN 的有效授权下尝试获取，拒绝访问时不会绕过。

### 通用选项

每个信号源都支持下面这些选项（写在 `options` 下）：

| 选项 | 默认值 | 说明 |
|---|---|---|
| `lookback_days` | 7 | 第一次运行回看多少天 |
| `overlap_days` | 3 | 之后每次和上次窗口重叠多少天，用来接住晚入库的记录（OpenAlex 默认 60） |
| `max_records` | 500 | 单次最多取多少条。超过时结果被截断、游标不前进，下次重新抓取同一窗口 |
| `min_interval_seconds` | 各来源不同 | 两次请求的最小间隔 |
| `timeout_seconds` | 30 | 单次请求超时 |

游标是上次抓取的日期（Zotero 例外，见下）。重叠窗口带来的重复记录由去重阶段合并。

## 全文来源

每次新获取按 `config/app.yaml` 的 `fulltext` 顺序分别尝试两轨：PDF 供人阅读，每轨采用首个成功的来源；arXiv 的学术 HTML 和 Europe PMC 开放获取的 JATS XML 供 Agent 解析。任一轨成功即有全文；两轨均失败且有临时错误才稍后重试。已有 PDF 或结构化源码的记录不自动补抓。

解析优先使用原生结构化全文；有 PDF 时尝试在本地对齐页码和块坐标。没有原生源码或结构化解析失败时，才使用配置的 PDF 解析器（通常是 MinerU）。只有结构化源码时仍能解析和阅读段落，但没有原版 PDF 视图。

| 名称 | 依据 | 记为 | 环境变量 |
|---|---|---|---|
| `zotero` | 你 Zotero 里已有的 PDF | `user_supplied` | `ZOTERO_API_KEY`（仅 web 模式） |
| `arxiv` | arXiv 编号，或 `10.48550/arXiv.*` 形式的 DOI | `open` | — |
| `europe_pmc` | PubMed Central 开放获取子集，以及尚未同步索引时的 bioRxiv/medRxiv 官方开放预印本 PDF | `open` | — |
| `zenodo` | `10.5281/zenodo.*` 记录附件中的开放 PDF | `open` | — |
| `unpaywall` | DOI 的开放获取 PDF（`serve` 缺邮箱时自动跳过） | `open` | `LITGLEANER_CONTACT_EMAIL`（必需） |
| `openaire` | OpenAIRE Graph API v3 的实例级开放获取 PDF（最多核对 5 个候选，零密钥） | `open` | — |
| `openalex` | OpenAlex 记录的开放获取位置 | `open` | `OPENALEX_API_KEY`（可选） |
| `semantic_scholar` | `openAccessPdf` | `open` | `SEMANTIC_SCHOLAR_API_KEY`（可选） |
| `core` | CORE 收录的全文 | `open` | `CORE_API_KEY`（必需） |
| `crossref_tdm` | 出版商在 Crossref 登记的文本挖掘链接 | 知识共享许可为 `open`，否则 `subscribed` | — |
| `browser` | 已连接的当前 Chrome 或 Edge 扩展，直连来源无果时自动复用浏览器与学校登录态下载，也可由用户主动补全 | `subscribed` | 本机拾穗扩展（0.5.0） |
| `academic_browser` | 拾穗内置专属学术浏览器（免插件、免外部 Key），使用隔离持久化配置目录。提供 25 家出版商路由、147 条高校接入记录与 WebVPN/CARSI/OpenAthens 登录支持 | `subscribed` | 本机已安装 Chrome/Edge/Chromium/Brave |
| `instsci` | 用户逐篇选择，由独立浏览器用学校订阅下载，不复用日常浏览器登录态 | `subscribed` | 本机从固定的上游提交安装 CLI |

`subscribed` 和 `user_supplied` 的文件不会出现在公开渠道。

**用当前 Chrome 或 Edge 下载（自动回退与手动补全）**：不需要安装 InstSci、激活 CloakBrowser 或申请出版社 API。`crossref_tdm` 则是独立的后台来源，其授权取决于拾穗运行时的网络，不复用浏览器状态。

1. 打开 `chrome://extensions` 或 `edge://extensions`，开启开发人员模式，在有学校登录态的浏览器里加载或重新加载 `web/browser-extension`（`0.5.0` 或更新）。常驻服务启动时会自动在本机用户目录下注册 Native Messaging 清单（`org.litgleaner.browser_bridge`），扩展可零点击自动发现本机拾穗并在后台保持长轮询；也可打开一次拾穗页面完成同源配对。
2. 站点授权：`0.5.0` 默认声明 `https://*/*` 主机权限（可随时在扩展管理中收回）；扩展只在拾穗发起下载时打开的后台标签页或抓取目标中读取论文页和 PDF，不读取其他标签页、密码或 Cookie 库。
3. 自动与单篇下载：在调研或日常 `acquire` 阶段中，当直连开放获取来源均未取到 PDF 时，`browser` 提供方自动串行（间隔至少 5 秒）派发任务给已连接的扩展；同时仍可在拾穗里手动点击单篇或批量入口。扩展匹配论文 DOI 后提取 PDF 链接，支持直接在 Service Worker 内抓取附件式/跨站 PDF，或在必要时导航后台标签页等待落地。
4. 历史缺失原文补抓：可在设置页点击「重新下载缺失原文」，或运行 `litgleaner acquire retry --execute`，重新将已有 `unavailable` / `failed` 论文送入直连 + 浏览器自动下载流程。
5. 需要学校登录或人机验证时：扩展检测到机构登录页或 CAPTCHA/人机验证会**立即停止自动化并暂停该任务**，在调研页/设置页提示用户点击「切到浏览器标签页处理」完成登录或验证，完成后点「我已完成登录，立即继续」（或等待自动重试）续跑。不导出 Cookie，不绕过验证，不自动购买。

入库核对：拾穗只把 PDF 补到目标论文 DOI 上。PDF 内识别出标识符时必须等于该 DOI；PDF 内没有任何标识符时，首页文字（消除跨行断词连字符后）须包含论文标题（大小写、标点、空白不计），否则拒收。已知限制：极端扫描版无文字层 PDF 且无 DOI 元数据时仍需手动补入。

解析沿用当前配置。订阅条款不允许向第三方传输论文时，用本地 `pdf_text` 和本地模型。

**可选：安装独立 InstSci CLI**（macOS / Linux，从拾穗仓库根目录运行）：

```bash
uv venv --python 3.12 data/instsci/venv
uv pip install --python data/instsci/venv/bin/python 'git+https://github.com/Rimagination/instsci.git@7a233a4df767c7fe64f03491ef1b6abe84d08c34'
data/instsci/venv/bin/instsci papers --help
```

若当前 CloakBrowser 要求激活，用运行拾穗的系统账户完成上游要求的初始化：

```bash
data/instsci/venv/bin/cloakbrowser login
data/instsci/venv/bin/cloakbrowser install
```

在 `config/app.yaml` 的 `fulltext` 中启用 `adapter: instsci`，填 `options.institution` 为本人所属订阅机构。`command` 可填 PATH 中的命令名，或可执行文件路径（相对路径按拾穗仓库根目录解析，默认 `data/instsci/venv/bin/instsci`；Windows 使用 `Scripts/instsci.exe`）。启用后它不参加后台全文回退：在拾穗点「为这篇补 PDF」→「用学校订阅下载（InstSci）」才会运行，一次只处理这一篇。需要时在 InstSci 弹出的浏览器中登录；失败时对话框显示原因，可重试。成功后 PDF 进入现有解析流程。常驻服务（`litgleaner serve`）运行时才会执行下载。只想使用日常浏览器扩展时无需启用。InstSci 子进程只继承路径、临时目录、语言、代理和证书相关的环境变量，`HOME` 指向 `runs_dir/session`，拾穗的密钥不会传给它（[ADR 0028](adr/0028-instsci-on-demand.md)）。

采纳合同：仅接收 `complete/manifest.json` 中 DOI 精确匹配、`status=success`、`verified_match=true` 且位于本次 `complete/pdfs/` 下的文件，再检查 PDF 文件头和字节上限。错误 DOI、未核验文件和附件不入库。回执留在 `runs_dir`（默认 `data/instsci/runs`，不入 Git）；浏览器会话由上游独立管理。超时不删除 broker 仍可能使用的目录。

**HTTP 下载安全**：下列规则适用于内置 HTTP PDF 和结构化全文下载器；InstSci 浏览器网络由上游管理，采用上述清单与文件验收规则。
- 只访问 http(s)，每一跳重定向都检查目标不是内网或本机。
- 单个文件不超过 80 MB，单个链接总耗时不超过 180 秒。
- PDF 必须以 `%PDF-` 开头；结构化全文须匹配预期的学术 HTML 或 JATS XML。
- 不访问内网主机名（`localhost`、`.local`、`.lan`、`.internal`、不带点的主机名等），不允许从 https 重定向到 http，不带联系邮箱，带密钥的请求头不随重定向发往其他主机。
- 使用 Clash、Surge、Shadowrocket 等代理的 fake-IP 模式时，域名会被解析到 `198.18.0.0/15`。下载器默认放行这种解析结果，否则无法下载；URL 里直接写的 IP 不享受这个例外。对安全要求更高的部署，在全文来源的 `options` 里写 `allow_proxy_fake_ip: false` 关闭。

## Zotero

| 选项 | 说明 |
|---|---|
| `mode` | `local`（默认）读本机数据库；`web` 读 Zotero Web API，适合部署在服务器上 |
| `data_dir` | 本机数据目录。不写时按顺序查找：Zotero 配置里的 `dataDir` → `~/Zotero` |
| `collection` | 只读某个分组（名称或 key） |
| `lookback_days` | 第一次运行导入最近多少天加入的条目，默认 30；设为 `null` 导入全部历史 |
| `user_id` / `group_id` | web 模式必填其一 |

- local 模式把数据库复制到临时目录后只读打开，读完删除副本，不会写你的数据库；Zotero 开着也能读。
- local 的游标是已处理条目的最大加入时间，web 的游标是文库版本号。
- 这里只读。把推送的论文写进 Zotero 是另一条路径（本地 API 写入），见 [CHANNELS.md](CHANNELS.md)。

## 显式历史检索

`HistoricalSearch` 是课题调研使用的一次性查询协议，由 OpenAlex、Semantic Scholar、arXiv、Europe PMC 和 Crossref 实现，已接入 [`topic survey`](SURVEY.md)。调用方必须给定 `terms`、`since`、`until`、`category`，可选 `exclude` 和 `limit`（1–1000）。查询不使用日常发现游标或 `lookback_days`，返回 `next_cursor=None`，不加入日常发现计划。

| 类别 | 检索依据 |
|---|---|
| `reviews` | 来源实际类型字段过滤综述，出版日期降序 |
| `highly_cited` | 来源实际引用数降序 |
| `recent` | 显式日期区间内按出版日期降序；调用方负责设置近两年范围 |

每次最多读取 `min(query.limit, options.max_records)` 个原始条目；重复和无效条目也占限额。达到边界会明确报告截断，不能把返回数量作为全部命中数。综述类型漏标不按标题补猜；未知引用数保留为未知并排在末尾。日期只有年份时，Semantic Scholar 按其接口约定换为当年 1 月 1 日，并报告日期精度提示。

arXiv 按首次提交日期支持 `recent`；`reviews` 和 `highly_cited` 无官方数据，返回空结果与提示，不发请求。Europe PMC 按 `FIRST_PDATE` 使用显式出版日期窗口，支持三种类别，并读取来源的 `pubTypeList` 与 `citedByCount`。

Crossref 用出版日期筛选 `recent` 和 `highly_cited`。从同义词最少的必需词组按词分配请求额度，取相关度样本，在本地核对全部必需词组和排除词，再按出版日期或 Crossref 记录的被引数排列。回执标明截断和本地过滤。Crossref 的同行评议类型表示评审报告，因此综述类别返回覆盖提示。字段协议见 [Crossref REST API 仓库](https://github.com/CrossRef/rest-api-doc#works-field-queries)。

OpenAlex、Semantic Scholar、Europe PMC 和 Crossref 保存实际 `publication_types` 和 `citation_count`。库内这些字段只在为空时补全。总被引数来自来源快照，阅读路线使用单独统计的课题内引用数。有效字段会在其他可选字段格式错误时继续采集。

参数依据：[OpenAlex 筛选](https://help.openalex.org/api/filtering.md)、[排序](https://help.openalex.org/api/sorting.md)、[文献类型](https://help.openalex.org/data/work-types.md)及 [Semantic Scholar Graph API](https://api.semanticscholar.org/api-docs/graph)。契约测试使用隔离的模拟响应。

`HistoricalCitations` 由 OpenAlex 和 Semantic Scholar 实现，按明确的 `dois`、`since`、`until`、`limit` 读取历史被引论文，返回 `next_cursor=None`。调研对每个种子单独查询，按实际目标保存“引用方论文 → 种子”关系；读取上限按原始条目计算，坏条目和重复也占额度。日常 `CitationWatch` 不变。参考文献扩展继续使用 `ReferenceList`，其网络上限与采集后限额区别见[调研说明](SURVEY.md)。

`TermCount` 只由 OpenAlex 实现：一个检索词连同同义词（最多 9 个）、排除词和日期闭区间，用与日常关键词检索相同的 `search.title_abstract_keywords`，`per_page=1`、只取 `id`，结果放在 `FetchResult.total`（`meta.count`），不返回论文。领读器“检索词”标签据此显示每个词近一年的篇数（[说明](TOPIC-DRAFT.md)）；每行一次检索请求，计入 OpenAlex 的用量。有多个来源支持时按名称排序取第一个。`fake_source` 只有在选项 `term_counts: true` 时才支持，演示配置里不开，篇数总是来自真实来源。

## 期刊开放指标同步

发表载体的开放指标由独立的载体目录适配器（端口 `VenueDirectory`，注册表 `VENUE_DIRECTORIES`）提供，与信号源、全文来源分开配置，在 `app.yaml` 的 `venues` 一节启用（[ADR 0026](adr/0026-venue-metrics-browser-fulltext-and-workspace.md)）：

```yaml
venues:
  adapter: openalex
  optional_env: [OPENALEX_API_KEY]
```

- `openalex` 调用 `/sources?filter=issn:A|B|…`，每批最多 50 个 ISSN，取 ISSN-L、全部 ISSN、刊名、出版者（`host_organization_name`）、DOAJ 收录、核心期刊标记、h 指数和两年篇均被引（`summary_stats.2yr_mean_citedness`）。数据为 CC0。key 放在 `Authorization` 头里，联系邮箱沿用 `LITGLEANER_CONTACT_EMAIL`。
- 只查文库（有阅读状态、笔记或已完成添加）与推荐（有评分或推送过）论文的 ISSN；30 天内取得过的跳过。结果按 ISSN-L 写入 `venue_snapshot`，同步失败的批次保留旧值。
- 触发：`litgleaner venues sync`、`POST /api/venues/sync`，以及常驻服务（有待同步的 ISSN 且距上次尝试满 1 天时）。状态见 `GET /api/venues/sync`。
- 两年篇均被引是近似量，不是 JCR 影响因子；开放指标只用于展示，不进入评分准则。

## 上传 PDF 的书目识别

添加论文和补 PDF 共用本机后端识别。先读 PDF 的 XMP（Dublin Core、PRISM DOI）和文档信息，再从首页正文范围查找 DOI 或 arXiv 编号。已有文库或已启用的学术来源须返回同一标识符才能确认书目。无法确认时保留 PDF、内嵌标题和作者，并标记“元数据待补”。没有内嵌标题时用文件名。PDF 创建时间不用于推断发表时间。

冲突标识符需要人工核对。为已有论文补 PDF 时，冲突或与已知标识符不符的文件会被拒绝。上传过程中仅把待查询的标识符送至已启用的学术来源。读取依赖现有 [pypdf](https://github.com/py-pdf/pypdf)，识别路径参考 [Zotero PDF 元数据识别](https://github.com/zotero/zotero-docs/blob/main/content/retrieve_pdf_metadata.md) 和 [JabRef XMP 实例](https://devdocs.jabref.org/code-howtos/xmp-parsing.html)。

## 已知限制

| 来源 | 限制 |
|---|---|
| 所有来源 | 单次达到 `max_records` 时游标不前进，下次重新抓取同一窗口，不会丢数据；但如果每天的量都超过上限，会一直截断，日志每次都有告警，需要收窄查询或调大上限 |
| `openalex` | 按入库日期筛选需要付费套餐，只能按出版日期筛选，所以默认重叠 60 天。匿名的关键词检索在服务端繁忙时经常被限流，建议配置 key |
| `openalex`、`semantic_scholar` | 作者追踪只在首个检索结果明确是这个人时才采用；同名档案多的作者会告警并跳过 |
| `semantic_scholar` | 无 key 时经常返回 429，任务会按限流推迟 |
| `core` | 后端不支持按入库日期筛选，只能按出版日期；晚收录的旧论文抓不到 |
| `openreview` | 检索只按相关度排序、不能按日期过滤，新投稿可能排在很后面查不到 |
| `arxiv` | 要求请求间隔至少 3 秒，单次请求常需十几秒 |
| `europe_pmc` | europepmc.org 的 PDF 地址在人机验证后面，全文改从 PMC 开放子集的公开存储和出版商开放链接获取 |
| `zotero` | local 模式下，从其他设备同步过来、加入时间早于游标的条目会漏掉；同一秒批量导入超过 `max_records` 条时，超出的部分会漏掉；每次取全文都会复制一次数据库，库很大时较慢 |
| `crossref_tdm` | 知识共享许可都记为 `open`，包括 NC、ND 等限制性条款 |

不接入的来源：DBLP 的 API 启用了人机验证，自动化访问不可行；Google Scholar 没有 API。这两类可以用邮件提醒的方式接入（计划中）。
