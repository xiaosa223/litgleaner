# 拾穗架构设计

包名 `litgleaner`。本文档只描述要实现的功能和设计，是实现的依据；进度和实施顺序见 [ROADMAP.md](ROADMAP.md)，实测记录见 `docs/experiments/`。要改变这里的决策，先改本文档或新增 `docs/adr/` 记录，再改代码。

## 1. 目标与边界

**目标**：让科研新手也能做成三件事（[ADR 0009](adr/0009-survey-read-retain.md)）：

1. **全面调研一个课题**：研究者写下研究背景、研究内容和研究目标，系统起草检索式，做历史检索和引文扩展，给出阅读路线和课题地图，并说明覆盖到了什么程度（第 7.5 节）；之后每天从多个学术来源跟踪新文献，按研究画像筛选、评分、提炼，推送到领读器首页和可选的渠道（飞书等），接收者可以是研究者本人或 agent。
2. **快速读懂一篇文献**：任何论文（系统推荐的，或研究者自己添加的）都能在自带的领读器里打开，有导读、释义、全文翻译、提问和读后卡片（第 12 节）。
3. **沉淀自己的长期知识库**：研究者读完用自己的话回答引导问题，系统评价后沉淀进个人知识库；下一篇论文的导读按他已经掌握的知识来定制（第 12.7 节）。读过的论文、笔记和概念集中存放、可以检索、可以整体导出（第 12.8 节）。

本机 Zotero 作为可选同步。

**目标用户**：所有研究者，首要是研一和研零；研二、博士读新方向的论文时同样需要概念释义和全文翻译。首发面向全球的研究生，中文和英文界面同时提供，阅读语言可以是任何语言（第 15.6 节，[ADR 0032](adr/0032-global-first-release.md)）。用户在自己的电脑上运行，首发形态是 macOS 和 Windows 桌面应用，同一个服务也可以用浏览器打开；之后提供手机端（第 15.5 节）；进阶用户也可以部署到服务器。模型调用走 API 提供方（推荐免费或低价模型，也支持 OpenAI 兼容的本地网关，如用户自己的 Magpie）；用户主动发起的任务可以用 ChatGPT 订阅登录（[ADR 0031](adr/0031-chatgpt-plan-and-magpie.md)），边读边问可以改走用户本机已有的 agent，不额外付费（[ADR 0005](adr/0005-local-agent-first.md)、[ADR 0008](adr/0008-agent-for-ask-only.md)）。项目自包含：推送、按钮回调、阅读、写入 Zotero 等用户功能都由拾穗自己实现，不依赖使用者本机的其他自动化平台。需求和证据见 [REQUIREMENTS.md](REQUIREMENTS.md)。

**解决的问题**：

| 研究者的痛点 | 系统的回应 |
|---|---|
| 不知道一个方向有哪些工作、读到什么程度算够 | 课题调研：历史检索加引文扩展，阅读路线、课题地图，每轮报告新增多少、覆盖到哪里 |
| 文献太多、怕漏，检索式难写，没人教 | 用自己的语言写研究描述，系统起草检索式并解释每个词，多来源跟踪 |
| 手里已经有论文（导师给的、自己下载的），工具却读不了 | 贴 DOI、链接或拖入 PDF 就能读，不要求先建研究画像 |
| AI 摘要会夸大结论，编造文献 | 评分、理由、回答都带原文引用和页码，代码校验引用存在；元数据从不经过模型 |
| 读完留不下，说不出和课题的关系 | 组会视角的读后卡片，推荐理由逐条对照研究目标 |
| 读得慢，术语不懂，越追引用越散 | 领读器：读前背景卡、术语就地释义、全文翻译与双语对照、边读边问、前置阅读指引 |
| 笔记散、找不回 | 批注和卡片集中存放，一个搜索框查全部，每条能跳回原文；跨论文对比表；个人数据可以整体导出 |
| 每篇都从零读起，学过的用不上 | 个人知识库：记录用户掌握的概念和他自己的表述；导读按掌握程度定制，用已知概念做类比；按间隔重复安排复习 |
| 入库的论文以后就不管了 | 论文间记忆：读新论文时提起文库里与它相关的论文（扩展、用了谁的方法、比较、矛盾、思路相近），附双方原文和用户当时写的笔记（第 12.9 节） |
| 存了不读，跟不上 | 待读队列、积压时减少推送、主题周报 |
| 写综述怕 AI 率和假引用 | 综述骨架和对比表，不代写正文；引用导出只用数据源给出的标识符 |
| 工具配不起来、不想付费 | 不配置就能打开论文、做笔记；第一次用到模型时才引导配置；推荐免费或低价模型，可以用 ChatGPT 订阅登录，边读边问可以走本机 agent，显示花费和额度；开源免费 |

**不做**：绕过授权下载（Sci-Hub、代下载）、代写正文、内置受授权限制的期刊分区数据、自动生成的引文图谱可视化（研究者手画的研究台面不在此列，第 12.10 节）、出版商网站爬取、公开的网页服务。

**必须容易变的东西**：

| 变化点 | 改动方式 | 不应该发生的事 |
|---|---|---|
| 增减信号源 | 加一个适配器和一段配置，或把 `enabled` 改成 `false` | 改流程代码 |
| 改评价指标 | 改一个 JSON 文件 | 改代码；新旧分数混在一起比较 |
| 切换或修改研究画像 | 改一个主题文件并执行 `activate` | 重新下载、重新解析已有文献 |
| 增减推送渠道 | 加一个发布适配器和路由配置 | 评分或选文代码感知渠道 |
| 换解析器（云端↔本地） | 换适配器 | 切分和评估代码感知 MinerU 格式 |
| 换翻译模型 | 改 `llm.yaml` 中 `translate` 任务的模型 | 领读器代码感知模型厂商 |
| 换界面语言或阅读语言 | 改 `app.yaml` 的 `language`；加界面语言是加一份消息表 | 提示词、组件、表字段里写死某种语言 |
| 换本机 agent 或模型 | 改 `llm.yaml` 的提供方或任务路由 | 流程代码感知具体 agent |
| 换文献管理软件 | 加 `ReferenceLibrary` 适配器 | 流程代码出现 Zotero 字段 |
| 换存储位置（本地↔对象存储） | 改配置 | 业务代码出现文件路径 |

## 2. 三条核心原则

1. **事实与判断分离。** 论文的元数据、全文、提取内容、译文是事实，全局只存一份。相关性、分数、是否推送是判断，按“主题 + 评价标准”分别存放。这是切换主题和修改指标不用重来的根本原因。
2. **一切派生物都带来源指纹。** 每个派生结果都记录“输入哈希 + 生产者版本”。配置变了，系统能算出哪些结果失效（`litgleaner stale`），而不是全量重跑，也不静默重跑。
3. **变化点走接口，其余保持简单。** 只给已知会有多种实现的地方定义接口，其他地方不做抽象（见第 16 节）。

## 3. 总体流程

```text
 配置: topics(研究画像) / rubrics / sources / channels / llm / retention
   │
   └─ topic draft：画像 + 种子论文（含 Zotero 分组）→ 起草检索式 → 用户确认
                          │
 三个入口，进入同一条事实层流程：
   课题调研（一次，有边界）：历史检索 + 引文扩展，逐轮报告覆盖度（第 7.5 节）
   日常跟踪（每天）：各信号源的增量
   添加论文（随时）：DOI、链接、PDF → inbox，不要求有研究画像（第 12.8 节）
                          │
 ┌──────────── 全局：事实层（每篇只做一次）──────────────┐
 │ discover → resolve → acquire → parse → extract        │
 │  发现       去重合并   取全文   归一化    提取事实与对比字段 │
 └──────────────────────────────────────────────────┘
        │ 新论文（先过本地关键词过滤）   ▲ 初筛通过才取全文
        ▼                              │
 ┌──────────── 按主题：判断层 ──────────────────────────┐
 │ triage ───────────────┘   assess → score → select    │
 │ 初筛相关性                 分维度评估+对照目标 算分 选文   │
 └──────────────────────────────────────────────────┘
                          │
 ┌──────────── 输出层 ──────────────────────────────────┐
 │ 领读器首页和课题页：推荐、阅读路线、课题地图              │
 │ Digest → 可见性投影 → 渲染 → 发布 → 飞书等渠道（人和 agent） │
 │ 周报：待读提醒 + 主题进展                               │
 │ 导出：方法对比表、引用（BibTeX / CSL-JSON）、个人数据      │
 └──────────────────────────────────────────────────┘
                          │
 ┌──────────── 领读与沉淀 ───────────────────────────────┐
 │ 卡片“去读” → 领读器：个性化导读、释义、全文翻译、提问、读后卡片 │
 │ 3 个引导问题 → 回答卡片 → 评价 → 知识库（概念、掌握程度）  │
 │   └─ 知识库反过来决定下一篇的导读和引导问题；到期概念进入复习 │
 │ 批注、卡片编辑 → annotation；阅读进度 → reading_state     │
 │ 可选：“加入 Zotero” → library：条目、笔记、PDF           │
 │ 可选：litgleaner mcp 给外部 agent 查画像、证据、相关论文    │
 └──────────────────────────────────────────────────┘
 审计：覆盖率、漏检、误杀抽查、渠道健康（横切全流程）
```

初筛通过后才取全文和解析，这是控制成本和存储的主要手段。

## 4. 模块与依赖规则

```text
litgleaner/
├─ config/
│  ├─ app.yaml  sources.yaml  channels.yaml  llm.yaml  retention.yaml   # sources / llm 为只读基底
│  ├─ llm.local.yaml  sources.local.yaml   # 界面保存的本机覆盖，只含差异，git 忽略（ADR 0034）；安装版的基底从安装包读（ADR 0036）
│  ├─ journals/<set>.yaml        # 期刊清单，可被多个主题引用
│  ├─ topics/<topic-id>.yaml     # 一个研究画像一个文件
│  └─ rubrics/<rubric-id>.json   # 评价指标，唯一来源
├─ prompts/                      # 提示词是文件，不写在代码里
├─ src/litgleaner/
│  ├─ domain/       # 模型与纯逻辑：Paper、Rubric 算分、切分器、去重、关键词过滤
│  ├─ ports/        # 接口，见下表
│  ├─ application/  # 各阶段、任务调度、选文、周报、导出、给 MCP 用的查询
│  ├─ adapters/     # 外部实现，每个外部系统一个包
│  │  ├─ common/    # 适配器共享：HTTP 客户端、PDF 下载、游标窗口、选项解析
│  │  ├─ sources/ fulltext/ parsers/ llm/ renderers/ blobstore/
│  │  ├─ documents/ # 用户上传的任务书等文档 → 纯文字（PDF、DOCX、Markdown、TXT）
│  │  ├─ feishu/    # 卡片推送 + 按钮回调
│  │  ├─ zotero/    # 收件箱信号源 + 全文来源 + 文献库写入与读取
│  │  └─ fakes/     # 测试和演示用的假实现
│  ├─ infra/        # 数据库、迁移、配置加载、钥匙串、应用数据目录
│  ├─ bootstrap.py  # 组装程序，含适配器注册表（显式字典）
│  ├─ service.py    # 常驻服务：组合网页后端、调度器、渠道监听、任务执行
│  ├─ server/       # 领读器的本地 HTTP 接口（只做协议适配）
│  ├─ cli.py  cli_library.py  cli_shared.py  browser_host.py  mcp_server.py # 命令行、浏览器原生桥接、只读 MCP
├─ web/              # 领读器前端（TypeScript），构建产物随安装包发布
├─ desktop/          # 桌面应用外壳（Electron）与各操作系统的打包配置，不含业务逻辑（ADR 0030）
├─ tests/  unit/ contracts/ integration/ e2e/ architecture/ fixtures/
├─ data/             # 开发时的数据库、文件、归档（不进 git）；安装版放在系统应用数据目录
└─ docs/  REQUIREMENTS.md  ARCHITECTURE.md  ROADMAP.md  adr/  experiments/
```

| 接口（`ports/`） | 职责 | 典型实现 |
|---|---|---|
| `Source` | 按查询返回论文记录 | Crossref、OpenAlex、arXiv、PubMed、Zotero 收件箱 |
| `FullTextProvider` | 按标识符找 PDF | Zotero、arXiv、Unpaywall、Crossref TDM |
| `Parser` | PDF → `NormalizedDocument` | MinerU 云端、`pdf_text` |
| `DocumentText` | 用户上传的文档 → 纯文字，用于推断研究画像（[ADR 0012](adr/0012-profile-from-document.md)） | 本地抽取：pypdf、DOCX XML、文本 |
| `LLM` | 结构化输出和流式文本调用；列出提供方的可用模型（[ADR 0013](adr/0013-model-discovery-and-unpriced-models.md)） | Anthropic Messages、OpenAI Chat / Responses、Gemini、本机 agent（ACP） |
| `Renderer` / `Publisher` | 渲染与发送 | 飞书卡片 |
| `CardClick`（`ports/inbound.py`） | 渠道按钮回调的统一格式 | 飞书 |
| `ReferenceLibrary` | 写入条目、附件，读取分组和标签 | Zotero 本地 API |
| `ImageGenerator` | 分镜 → 动图（可选） | GPT Image |
| `SecretStore` | 读写密钥 | 系统钥匙串、环境变量 |
| `BlobStore` | 按 `blob://` 地址存取文件 | 本地目录、对象存储 |
| `Embedder` | 文本 → 向量（本地计算） | fastembed（ONNX Runtime） |
| `Store` | 数据库访问（只用来维持依赖方向） | SQLite |

**依赖方向只能向内**，由 `import-linter` 强制：

```text
入口：service（组合 server、调度、监听）；cli : browser_host → cli_library → cli_shared；mcp_server
  → bootstrap : bootstrap_args → adapters | infra → application → ports → domain
```

- 入口层之间不互相依赖业务逻辑。`server/` 和 `mcp_server.py` 只做协议适配，查询和操作都调用 `application` 中的函数，和命令行共用同一套实现。
- `web/` 是独立的前端工程，只通过 `server/` 的 HTTP 接口取数据，不读数据库和文件。

- `domain` 不做任何 IO，不知道 MinerU、飞书、Zotero、SQLite 的存在。
- 适配器之间不能互相导入，也不能访问 `application` 和 `infra`；共享代码只能放 `adapters/common/`。
- 只有 `adapters/`、`bootstrap.py` 和配置里可以出现具体厂商名。`application`、`ports` 中出现厂商名（包括大模型厂商、本机 agent、飞书）视为缺陷。

## 5. 数据模型

存储用 SQLite（WAL 模式）+ SQLAlchemy Core + Alembic，表结构只通过迁移改变。

| 层 | 表 | 主键或唯一键 | 说明 |
|---|---|---|---|
| 事实 | `paper` | 内部 ULID | 标题、摘要、作者、期刊、日期 |
| 事实 | `paper_alias` | `(scheme, value)` | DOI、arXiv ID 等都映射到同一篇；只由信号源写入 |
| 事实 | `merge_log` | 自增 | 合并记录，支持撤销 |
| 事实 | `merge_candidate` | `(paper_a, paper_b)` | 模糊匹配到、等待人工确认的疑似重复 |
| 事实 | `sighting` | `(paper, source, query_hash)` | 谁在何时发现了它，覆盖率统计的基础 |
| 事实 | `source_cursor` | `(source, query_hash)` | 增量抓取水位 |
| 事实 | `citation` | `(citing_paper, position)` | 参考文献条目：原始文字、来源（信号源或解析结果）、对上的 `cited_paper`（对不上时为空）；正文中引用它的句子（`contexts`）、信号源给出的意图（`intents`：背景、方法、结果比较）和 `influential`，按来源原样记录。只记关系，不做图谱可视化 |
| 事实 | `paper_mention` | `(source_kind, source_id, paper)` | 用户笔记或论文正文中按 FTS5 匹配到的库内论文名、方法名的位置（第 12.9 节） |
| 事实 | `artifact` | `(sha256, kind)` | PDF、原生结构化全文（`html`、`jats_xml`）、归一化文档、解析器原始输出、双语 PDF 等文件的索引、许可依据和保留期 |
| 事实 | `fulltext` | `paper` | 全文状态：`available`、`parsed`、`unavailable`、`failed`；同时记录人类阅读的 `pdf_sha256` 与 Agent 消费的原生结构化全文 `source_sha256` / `source_format`（[ADR 0024](adr/0024-structured-fulltext-and-configurable-rubric.md)） |
| 事实 | `extraction` | `(paper, input_hash, extractor_version)` | 结论、不足、创新点、方法、数据、指标、结果，均带证据 |
| 事实 | `translation` | `(unit, source_hash, target_lang, glossary_hash, translator_version)` | `unit` 为 `block`（段落及其句对译文）；导出的译文 PDF 只是由这些译文生成的文件，存为 `artifact` |
| 事实 | `explanation` | `(paper, kind, input_hash, producer_version)` | 领读器生成的背景卡、章节要点、前置阅读指引，带证据 |
| 判断 | `topic_state` | `topic` | 是否启用、当前画像哈希、从何时开始初筛 |
| 判断 | `triage` | `(paper, topic, topic_hash)` | 初筛结果和理由，提示词版本和模型只作记录 |
| 判断 | `assessment` | `(paper, topic, topic_hash, semantic_hash, input_hash)` | 各维度等级、证据、目标对照，由 LLM 产生 |
| 判断 | `score` | `(assessment, policy_hash)` | 最终分、等级、是否临时、是否有无法判断的维度，由代码算出 |
| 判断 | `rubric_snapshot` | `hash` | 首次使用时保存指标全文，历史分数可追溯 |
| 判断 | `topic_map` | `(topic, topic_hash, input_hash, producer_version)` | 课题地图：子方向的名称、说明和所含论文，由 LLM 任务 `map` 显式生成（第 7.5 节） |
| 判断 | `topic_outline` | `(topic, topic_hash, input_hash, producer_version)` | 已读综述骨架：短分组、覆盖缺口候选与生成时的对比表、来源引用附件，由 `outline` 显式生成，只追加保存（第 14 节） |
| 输出 | `digest` / `digest_item` | ULID / `(digest, position)` | 一次推送的不可变内容 |
| 输出 | `delivery` | `(digest, channel)` | 发送状态，保证不重复推送 |
| 反馈 | `feedback` | ULID；渠道事件号 `external_id` 唯一 | 只追加：加入文献库、不感兴趣、有用、需要全文；关系反馈另带 `relation_id` 与动作数据 |
| 反馈 | `library_entry` | `(paper, library)` | 已写进文献库的条目，有这一行就不再写 |
| 反馈 | `reading_state` | `paper` | 待读、在读（含读到的位置）、已读、放弃；来自领读器、渠道反馈和 Zotero 标签 |
| 用户 | `annotation` | ULID | 高亮、批注、读后卡片的用户修改；记录页码、`bbox` 和原文片段，不依赖 `chunk_id` |
| 用户 | `qa_thread` | ULID | 问答会话：`scope` 为 `paper`（绑定一篇论文）或 `library`（全库对话），标题可改（[ADR 0019](adr/0019-chat-threads-and-streaming-draft.md)） |
| 用户 | `qa_message` | ULID | 问答记录，问题属于一个会话（`thread_id`），回答附引用和核验结果 |
| 知识 | `concept` | ULID | 全局概念：规范名用原文术语；课题只是标签（第 12.7 节） |
| 知识 | `concept_alias` | `(normalized_name)` | 别名和各语言译名（带语言标记）到概念的映射，用于按名称匹配；课题术语表条目也经它关联到概念 |
| 知识 | `concept_occurrence` | `(concept, paper)` | 概念在哪篇论文出现：作用（核心、前置、提到）、类型 `kind`（可为空，第 9.4 节）、定义原文、页码、`bbox` |
| 知识 | `concept_merge_candidate` | `(concept_a, concept_b)` | 疑似同一概念，等用户确认；来源 `source` 为 `model`（生成导读时由模型提议，带 `guide_id`）或 `rule`（登记概念时由宽松键规则产生，`guide_id` 为空），见第 12.7 节 |
| 事实 | `memory_admission` | 自增序号；`paper` 唯一 | 首次入库的冻结配置与旧库基线，退出再入不重开事件（第 12.9 节） |
| 判断 | `relate_batch` | `(paper, input_hash, producer_version)` | 关系核实的冻结消息、来源、范围、费用 scope、输出与警告；空结果也保存（第 12.9 节） |
| 判断 | `paper_relation` | `(paper_a, paper_b, kind, input_hash, producer_version)` | 经 `relate` 核实的论文关系，附双方原文引用；状态 `valid / superseded / rejected_by_user`，被推翻时记录 `superseded_by`，不删除（第 12.9 节） |
| 判断 | `paper_embedding` | `(paper, input_hash, embedder_version)` | 本地向量（float32 二进制），只用于产生候选和检索排序（第 12.9 节） |
| 用户 | `answer_card` | ULID；修订只追加 | 用户对引导问题或复习题的回答：论文、问题、针对的概念、回答原文；复习来源另外保存复习标识和真实题面（ADR 0023） |
| 用户 | `mastery_event` | ULID | 只追加：回答评价、复习自评、用户修改掌握程度，以及用户对概念的表态“要学”（`track`）、“不用记”（`dismiss`） |
| 判断 | `answer_evaluation` | `(answer_card, input_hash, evaluator_version)` | 系统对回答的评价：每个概念对、漏、偏，附原文引用和参考答案 |
| 判断 | `concept_link` | `(concept_a, concept_b, kind)` | 前置、相似、对比关系，附依据和生产者版本，用户可以确认或删除 |
| 判断 | `mastery_state` | `(concept, policy_hash)` | 由 `mastery_event` 经纯函数算出的掌握程度和下次复习时间，可以随时重算 |
| 用户 | `canvas` | ULID | 研究台面：课题、要想清楚的问题、关联目标；软删除（第 12.10 节） |
| 用户 | `canvas_node` | ULID | 画布上的论文、摘句、想法、区域：位置尺寸与各自内容；软删除并记录连带删除 |
| 用户 | `canvas_edge` | ULID | 研究者画的逻辑关系：起点、终点、类型、理由、已回应；同方向唯一；软删除 |
| 用户 | `canvas_note_revision` | ULID | 想法和结论文字的修订，只追加 |
| 用户 | `ui_preference` | `key` | 领读器的显示偏好、问答与 Codex 的切换、Codex 会话列表、进行中任务的编号；值为 JSON（[ADR 0037](adr/0037-preferences-in-service.md)） |
| 反馈 | `inbox` | ULID | 用户添加的论文（DOI、链接、上传的 PDF）和邮件提醒，待处理 |
| 审计 | `miss_log` | ULID | 漏检记录及原因 |
| 运行 | `survey_round` | `(topic, round)` | 只追加：一轮调研的查询范围、候选数、新增数、通过初筛数、费用 |
| 运行 | `job` | 幂等键 | 任务队列、重试、推迟、死信 |
| 运行 | `llm_call` | 自增 | 任务、模型、token、费用，用于预算控制 |

**去重规则**：

- 标识符完全相同才自动合并，新标识符挂到已有论文上。两篇已有论文互相冲突时只记录、不自动合并。
- 标题加作者的模糊匹配：高置信时合并，否则写入 `merge_candidate`，由 `litgleaner merge list / accept / reject` 处理。所有合并都写 `merge_log`，可以撤销。
- **预印本和正式版是同一篇论文。** 信号源同时给出两个标识符（如 OpenAlex、Semantic Scholar 的外部编号，Crossref 的 `is-preprint-of` 关系）时自动关联，元数据以正式版为准。正式版出现不会自动重取全文、重新评估；`stale` 报告会列出这些论文，由用户显式 `reassess`。

## 6. 信号源与全文

### 6.1 接口

适配器声明自己支持哪些查询，由流程规划实际调用，适配器不认识“主题”这个概念：

```python
Query = JournalWatch | KeywordSearch | CitationWatch | ReferenceList | AuthorWatch | InboxDrain | IdentifierLookup

class Source(Protocol):
    name: str
    capabilities: frozenset[type]   # 支持的查询类型

    def fetch(self, query: Query, cursor: Cursor | None) -> FetchResult: ...
    # FetchResult = records、next_cursor、warnings
    # 错误类型统一为 RateLimited / AuthFailed / SchemaChanged / Transient
```

| 能力 | 典型适配器 |
|---|---|
| `JournalWatch` | Crossref、配置了 ISSN 的 RSS/Atom feed |
| `KeywordSearch`：`terms` 任一命中；`required` 是若干组词，组内任一、组间全部（锚点词，第 7.1 节）。翻译成各家检索语法集中在 `adapters/common/query.py`，不支持布尔检索的来源逐词查询后在本地按同一规则过滤 | arXiv、OpenAlex、PubMed、Europe PMC、CORE、RSS/Atom |
| `CitationWatch`（谁引用了它）、`ReferenceList`（它引用了谁）、`AuthorWatch` | Semantic Scholar、OpenAlex |
| `InboxDrain` | Zotero 新加入的条目 |
| `IdentifierLookup`（按 DOI 或 arXiv 编号查一篇） | Crossref、arXiv；用户添加论文时使用（第 12.8 节），一次性查询，不用游标 |
| `HistoricalSearch` | 调研预览按显式出版日期和类别检索，适配器覆盖见 [信号源](SOURCES.md#显式历史检索) |

`ReferenceList` 返回的参考文献，以及解析全文得到的参考文献条目，都写入 `citation`；按第 5 节的去重规则对到已有论文上，对不上的保留原始文字。

`CitationWatch` 返回候选论文时，同时携带来源已核实的引用关系：引用端和被引端的精确标识符、来源内序号、原始证据及来源实际提供的引用句、意图和重要性。多种子查询只保存来源明确给出的双端关系，不把所有返回论文与所有种子交叉连边。关系只随本次已采纳的引用者记录摄取；引用端无法唯一精确关联时跳过关系，被引端尚未入库时保留标识符供后续精确关联。候选论文、发现记录、引用关系和游标在同一事务中保存，原始响应先归档。关系指纹包含来源、准确双端和证据内容，不包含抓取日期、查询顺序或分页位置；重叠窗口和重试不重复登记，来源证据变化时追加版本。该摄取不增加来源请求、模型调用或初筛范围。

### 6.2 配置

```yaml
sources:
  crossref:
    adapter: crossref
    enabled: true
    options: { rate_limit_per_sec: 1 }
  academic_rss:
    adapter: rss
    enabled: true
    options:
      feeds:
        - url: https://example.org/your-alert-feed
          venue: Example Journal
          issns: [1234-5678]
  core:
    adapter: core
    enabled: false
    credentials_env: [CORE_API_KEY]
  semantic_scholar:
    adapter: semantic_scholar
    enabled: true
    optional_env: [SEMANTIC_SCHOLAR_API_KEY]
```

### 6.3 规则

- **加来源**：写一个适配器，在 `bootstrap.py` 的注册表里加一行，加配置，录制响应到 `tests/fixtures/<来源>/`，通过 `tests/contracts/` 的统一测试。对已经提供 RSS/Atom 的期刊提醒、数据库检索提醒或高校知识库，用 `adapter: rss` 配置多个 feed 即可；这不授予数据库 API 或订阅全文权限。
- **减来源**：`enabled: false`。历史 `sighting` 保留，审计时仍能看到它的贡献。
- **原始响应先落盘，再解析**。解析逻辑修好后用 `litgleaner replay <来源> --since` 从落盘数据重放，不必重新抓取。
- 限速、错误分类、密钥脱敏和原始留档由共享 HTTP 客户端（`adapters/common/http.py`）负责，适配器不各写一套；重试和退避由任务调度负责。
- 游标统一是 ISO 日期，每次与上次窗口重叠几天以接住晚入库的记录（`adapters/common/window.py`）。Zotero 例外：本地模式用加入时间，Web 模式用库版本号。
- 联系邮箱从 `LITGLEANER_CONTACT_EMAIL` 读取，所有来源共用；可选 key 在配置里用 `optional_env` 声明，缺失时 `doctor` 只警告。
- 同一个 API 的元数据发现和全文获取是两个独立适配器，分别实现 `Source` 和 `FullTextProvider`。
- 当前浏览器下载（`web/browser-extension` 0.5.0+）与拾穗内置专属学术浏览器（`academic_browser`，[ADR 0038](adr/0038-automatic-direct-and-browser-fulltext.md) 修订 [ADR 0026](adr/0026-venue-metrics-browser-fulltext-and-workspace.md)）同时支持**后台自动回退**（位于 `fulltext` 链末尾，仅当直连开放获取来源均未取到 PDF 时触发）与页面按需触发：扩展通过 Native Messaging（`litgleaner.browser_host`）或同源已登录页面发现并长轮询 `/api/browser-bridge/next`；内置专属学术浏览器免装扩展、免外部 API Key，直接启动本机真实 Chrome / Edge / Chromium / Brave 与隔离持久化配置目录（`<数据目录>/academic-browser-profile`，权限 `0700`），通过本地回环 CDP 管理 25 家出版商路由、高校目录与 WebVPN / EZproxy / CARSI / OpenAthens 登录入口及 PDF 下载捕获（不使用防检测补丁或指纹伪造）。两者均严格单通道串行、不读取其他浏览器 Cookie 库或钥匙串凭据；PDF 内容须通过 DOI 或去断字后的论文标题核验，保存为 `subscribed`；遇机构账号密码页或任何 CAPTCHA / 人机验证立即停止自动化、置顶窗口并转为 `WaitingForWork(source="browser" | "academic_browser")`，待用户在真实浏览器窗口完成后自动续跑；未绑定或未找到可用桌面浏览器时自动跳过不阻塞流水线。可选的外部 InstSci CLI 仍仅由用户逐篇发起（[ADR 0028](adr/0028-instsci-on-demand.md)），未启用 `instsci` 时“为这篇补 PDF”默认复用内置学术浏览器。
- 各来源的能力和已知限制见 [SOURCES.md](SOURCES.md)。

原始输入留档与离线重放的执行合同：

- 每次生产来源调用先登记独立的采集凭据，保存来源实例、适配器、生效选项及显式选项集合、认证是否存在、联系邮箱、完整有序查询、原游标和业务用途。凭据不保存密钥；实际使用的来源日期作为输入逐次记录，不能用查询哈希或当前日期代替原输入。
- 日常发现、添加论文、参考文献和历史调研统一经过采集入口。用途保留原消费者及其范围：发现任务、收件箱条目、参考文献主论文、调研课题与本轮组标识和冻结限额。不同用途不得相互扩大采纳范围，调研多来源结果仍须合并后执行原候选限额。
- 共享 HTTP 客户端在每个响应（含重定向和错误响应）读取完成后、状态检查及 JSON/XML 解析前，将脱敏的请求和响应写入不可变 blob，再登记顺序、内容摘要和 blob 键；保存原字节及必要响应头，避免字符集或压缩的二次解码。每个页面独立保存，不反复重写累计响应。认证头不进入留档，已知密钥的原文、URL 编码和 JSON 转义形式须脱敏；无法安全脱敏的字节仅保留不完整元数据，不能用于忠实重放。
- 文件来源在读取后、JSON 解析前保存字节；本地文库在 SQLite 原始查询结果进入映射前保存查询、绑定参数和有序行，包括参与分页边界但未采纳的行。留档会话与旧的线程内 raw 日志分离，并按执行上下文隔离。全文、PDF、模型、发布和独立网络探针不属于生产 Source 采集范围。
- 凭据及各输入索引使用 SQLite，字节使用 BlobStore。先写 blob 再登记索引，任何一步失败都停止该次调用，不能继续解析、入事实库或推进游标。解析失败、部分分页和进程中断留下的凭据仍可列举；业务事务回滚不删除已保存的原始输入。结束状态只存结果边界或错误类型，不保存可能带凭据的异常原文。
- 离线入口只组装所选来源的解析环境，复用既有映射、筛选、配额和引文逻辑；使用录制输入、原选项、原日期和认证占位状态，不构造模型、发布、全文或真实本地资料库，不读取真实凭据。请求顺序、参数或输入摘要失配、缺页、读到未录制输入时明确停止，禁止联网回退。
- 重放按原业务用途采纳，论文、别名、发现、引文及对应解码版本的完成凭据在同一事务保存；在线游标逐值保持。完成凭据保证同一录制与解码版本幂等，修改解析合同须更新显式解码版本。旧 raw 缺少完整上下文时标为无法忠实重放，不猜测来源、查询或原消费范围。

### 6.4 全文获取（双轨产物）

全文获取拆分为人类阅读的 **PDF 轨**（`FullTextProvider`）与 Agent 消费的 **原生结构化文本轨**（`StructuredTextProvider`，格式为 `html` 或 `jats_xml`，见 [ADR 0024](adr/0024-structured-fulltext-and-configurable-rubric.md)）：

- `FullTextProvider` 按配置顺序依次尝试：用户自己的 Zotero → 预印本与开放仓库（arXiv、Europe PMC 开放子集及新前缀预印本、Zenodo）→ 开放获取聚合（Unpaywall、OpenAIRE、OpenAlex、Semantic Scholar、CORE）→ 出版商在 Crossref 登记的文本挖掘链接（订阅文章需机构网络）→ 已连接的当前 Chrome/Edge 扩展（`browser`）→ 拾穗内置专属学术浏览器（`academic_browser`，免插件免外部 Key，复用专属持久化学校/机构登录态，见 [ADR 0038](adr/0038-automatic-direct-and-browser-fulltext.md)）→ 手动投喂 → 仅摘要。
- `StructuredTextProvider` 独立按标识符尝试获取原生结构化全文（如 arXiv 语义 HTML5、PMC 开放子集 JATS XML），即使 PDF 已由本地 Zotero 提供仍可获取结构化源码，避免无谓的 PDF 视觉解析开销；仅拿到结构化源码而暂无 PDF 时，Agent 仍可完成提取、深评与问答。
- 单个来源出错时继续尝试下一个；全部没拿到且有错误时交给调度重试，不标记为“没有全文”。
- 第三方 PDF 链接统一由 `adapters/common/download.py` 下载：每一跳都检查不是内网地址，限制大小和总耗时，校验 PDF 文件头。
- 每个 `artifact` 记录 `license_basis`（`open` / `subscribed` / `user_supplied`），决定保留策略，并保证这些文件不会进入公开渠道。

## 7. 研究画像

### 7.1 文件

一个研究画像一个文件，允许多个画像同时运行。文件只存定义，是否启用记录在数据库（`topic_state`），由命令切换。

```yaml
id: example-topic
name: 示例课题
background: >
  研究背景：领域现状，要解决的问题为什么重要。
content: >
  研究内容：打算研究什么、用什么方法、关心什么、不关心什么。
goals:
  - id: g1
    text: 研究目标一
  - id: g2
    text: 研究目标二
query:                          # 由 topic draft 起草，用户确认后写入
  include: ["keyword a", "keyword b"]
  synonyms:
    keyword a: ["别名 1", "别名 2"]
  anchors: ["keyword a"]        # 锚点词：include 的子集，论文必须命中每个锚点词（或它的同义词）
  exclude: ["不相关的词"]
journal_sets: [core]
seeds:
  dois: ["10.1109/EXAMPLE.2026.0000001"]
  anchor_dois: ["10.1109/EXAMPLE.2025.0000002"]   # 锚点论文：引用它的论文视为命中锚点
  authors: []
  zotero_collection: "课题/核心文献"   # 本机 Zotero 分组，作为种子论文
rubric: default
public: false                   # 是否允许出现在公开渠道
```

- `topic_hash` 覆盖影响判断的字段：`background`、`content`、`goals`、`query`。改名称或公开设置不会让判断失效。
- 种子论文同时用于起草检索式、引文追踪和校准集。
- **锚点**（[ADR 0017](adr/0017-query-anchors.md)）：研究者明确限定了对象（某个数据集、方法、模型、材料、疾病）时，把对应的检索词标为锚点词，把提出它的论文列为锚点论文。有锚点词时，向来源查询只用锚点词，每个锚点词连同同义词是一组，组内任一、组间全部；其余 `include` 词是范围词，不限制取回，只用于候选排序。没有锚点词时任一 `include` 词命中即可。锚点词和锚点论文计入 `topic_hash`，都为空时哈希与没有这两个字段时相同。
- 背景、内容、目标用研究者自己的语言写；检索式由系统生成英文，术语表是原文术语与阅读语言的对照（第 15.6 节）。
- 安装版的研究画像存放在应用数据目录，通过领读器的设置页编辑；文件格式不变，命令行和网页编辑的是同一份文件。

**课题术语表**：每个研究画像配一个 `<topic-id>.glossary.yaml`，文件注明目标语言，每条包含原文术语、目标语言的译名、一句话释义和出处。

- 由 `topic draft` 根据画像和种子论文起草，用户在领读器里可以随时增删改。
- 翻译和就地释义必须使用术语表中的译名；术语表内容的哈希（`glossary_hash`）计入译文指纹。
- 术语表变化后旧译文不自动重译，打开论文时提示“术语表已更新”，由用户选择是否重译。

**期刊分级与影响因子**：`journals/<set>.yaml` 的每条记录支持 `issn`、规范化期刊/会议名及别名、`tier` 标签（如“中科院一区”“CCF-A”“Q1”）和可选 `impact_factor`（[ADR 0024](adr/0024-structured-fulltext-and-configurable-rubric.md)）。

- 分级与影响因子数据由用户导入：导师或学校给的 CSV/TSV，在设置页导入并写入 `journals/`。项目不内置受授权限制的商业分区数据。
- 开放指标（出版者、DOAJ 收录、核心期刊、h 指数、两年篇均被引）由系统按 ISSN 从 OpenAlex 同步到 `venue_snapshot`，与导入数据并列显示、各带来源，不进入算分（[ADR 0026](adr/0026-venue-metrics-browser-fulltext-and-workspace.md)）。
- 卡片显示期刊分级，评分准则可按分级与影响因子确定性赋分或过滤，修改后零模型费用重算。

### 7.2 起草检索式

研究者通常不擅长写检索式，所以由系统起草、研究者确认：

```bash
litgleaner topic draft example-topic    # 显式调用 LLM，花少量费用
```

- 输入：背景、内容、目标，以及种子论文的标题和摘要（DOI 列表 + Zotero 分组，后者通过 `ReferenceLibrary` 读取）。
- 输出写到 `<id>.draft.yaml`，同时显示和当前文件的差异：
  - 建议的 `include`、`synonyms`、`exclude`，以及术语表草稿；
  - 哪些词是锚点词，以及锚点论文的标题（[ADR 0017](adr/0017-query-anchors.md)）。模型不输出 DOI：系统拿标题向来源查，标题规范化后完全一致才采用来源返回的 DOI，查不到的原样列出，由研究者手填；
  - 每个检索词都附**选择理由**（对应哪段描述、为什么用这个学科表述），兼作检索方法的教学；
  - 每个检索词预估能搜到多少篇（向 OpenAlex 查询计数，不花模型费用），帮助判断太宽或太窄；
  - 根据种子论文的期刊统计（代码统计，不经 LLM）给出期刊集建议。
- 草稿不会自动生效。研究者在领读器设置页或文件里确认合并后，`topic activate` 才使用新定义。

**从文档推断画像**（[ADR 0012](adr/0012-profile-from-document.md)）：新建课题时可以直接上传任务书、开题报告、比赛文档等（PDF、DOCX、Markdown、TXT，单个文件不超过 20 MB）。

- 文字在本地抽取（`DocumentText` 端口），不走 `Parser`、不消耗解析额度；抽不出文字（扫描件）时明确提示，不静默降级。
- `profile` 任务从文字推断 `name`、`background`、`content`、`goals`，结果预填到新建课题表单，用户可以修改。文档内容视为不可信数据。
- 用户点“创建并起草检索词”后课题以未启用状态写入，进入课题页自动开始起草检索式（不再等用户点起草）；草稿出来后点“保存并启用”才启用。不点启用就不产生每日检索费用。
- 原文件和抽取的文字都不保存。

新研究画像第一次启用时，领读器引导研究者发起一次课题调研（第 7.5 节）；原先的入门清单并入调研结果里的阅读路线。

### 7.3 切换与回填

- 画像变化后，**只有新发现的论文按新定义处理**，运行时提示执行 `backfill`。旧定义下的判断不再参与排序，但不会自动花钱重筛历史。
- 新启用的画像同样只处理之后发现的论文，历史论文必须显式回填：

```bash
litgleaner topic activate example-topic
litgleaner topic backfill example-topic --since 2024-01-01             # 预览数量和费用
litgleaner topic backfill example-topic --since 2024-01-01 --execute   # 确认执行
```

- `backfill` 先用库内已有元数据重新初筛（只花初筛费用），再向支持历史查询的信号源补查。已有的 PDF、解析结果和提取内容直接复用。暂停的画像不消耗资源，数据全部保留。

### 7.4 初筛前的本地过滤

`domain` 中的纯函数先按 `include`、`synonyms`、`anchors`、`exclude` 在标题和摘要上做关键词过滤，命中排除词或完全不相关的论文不进入 LLM 初筛，结果和原因照样写入 `triage`（模型记为 `rule`）。期刊监控类来源无法按关键词查询，这一步是控制初筛费用的主要手段。

判定顺序（[ADR 0017](adr/0017-query-anchors.md)）：命中排除词 → 拒绝；引用了锚点论文（读事实层的 `citation`）→ 通过；有锚点词 → 每个锚点词组都命中才通过；没有锚点词 → 任一包含词命中即通过。规则版本变化不让已有的模型初筛结果失效。

### 7.5 课题调研

日常跟踪只处理新发现的论文。研究者刚进入一个方向时，先要知道这个方向已经有哪些工作、该从哪篇读起，所以研究画像启用后先做一次有边界的调研，再转入日常跟踪（[ADR 0009](adr/0009-survey-read-retain.md)）。

```bash
litgleaner topic survey example-topic             # 预览：每一步预计多少篇、多少费用
litgleaner topic survey example-topic --execute   # 确认执行
```

领读器的课题页提供同一个操作，命令行和网页调用 `application` 中的同一个函数。

**一轮调研的步骤**：

| 步骤 | 做什么 | 费用 |
|---|---|---|
| 历史检索 | 按检索式向支持历史查询的来源取综述、高被引论文和近两年的论文，每类有篇数上限；有锚点词时只用锚点词查询 | 无模型费用 |
| 引文扩展 | 从种子论文和当前高分论文出发，取它们的参考文献（`ReferenceList`）和引用它们的论文（`CitationWatch`）。锚点论文只取引用它的论文，上限用每轮候选数而不是每个种子的扩展数 | 无模型费用 |
| 本地过滤与截断 | 收集到的候选先过本地关键词过滤（第 7.4 节），被拒的不占名额；通过的按“命中的范围词概念数、被多个种子共同引用数”排序，再截到每轮候选数上限 | 无模型费用 |
| 初筛 | 对截断后的候选做模型初筛 | 初筛费用，执行前预览 |
| 取全文与评估 | 只对初筛通过的论文，走正常流程 | 同日常流程，受预算限制 |

- 默认两轮：第一轮是历史检索加种子论文的引文扩展，第二轮从第一轮的高分论文再扩展一次。每轮的候选数上限写在配置里。
- 预览里每篇候选带命中方式（锚点词、引用锚点论文、某个包含词）。确认时按命中方式分组列出候选标题，并写明本地排除了多少篇，研究者在调用模型前就能看出检索式对不对。
- 每轮结束写一条 `survey_round`。**覆盖度**按“本轮候选中以前没见过、且通过初筛的论文所占比例”计算：低于阈值（默认 5%）时提示“再扩展一轮找不到多少新论文”，否则建议再做一轮，由研究者决定。
- 来源限频时先按第 15.1 节等待重试；出版方隐藏参考文献（来源明确说明）记为提示，不算查询失败。界面按“来源 × 方式”合并显示回执，错误给可读原因。
- 覆盖度只说明在已启用的来源里，顺着检索式和引文还能找到多少。课题页同时列出检索了哪些来源、各自贡献多少、哪些范围没有覆盖（没有接口的数据库、检索式之外的语言），不把结果说成“全了”。
- `topic backfill`（第 7.3 节）保留为底层命令：调研在它之上增加引文扩展、分轮和覆盖度。画像改动后重新调研，同样先预览。

**调研结果**在课题页呈现（第 12.8 节）：

- **阅读路线**：按“综述 → 奠基论文 → 代表作 → 最新进展”分组排序。综述按来源元数据标明的类型识别；奠基论文是被本课题通过初筛的论文引用最多的那些（由 `citation` 统计）；代表作按阅读价值分；最新进展取近两年。排序由 `domain` 的纯函数完成，不经模型；每篇附推荐理由（`goal_links`）和在本课题内被引用的次数。
- **课题地图**：LLM 任务 `map` 把通过初筛的论文分成 5–8 个子方向，每个有名称、一句说明和所含论文。输入是标题、摘要和已有的提取结果；输出里的论文编号由代码校验存在于输入，不存在的丢弃；没有归入任何子方向的论文列为“未分组”。结果写入 `topic_map`。库里新增论文后不自动重新生成，课题页提示“有 N 篇新论文未归入”。
- **对比表和综述骨架**（第 14 节）。

## 8. 评价指标

### 8.1 唯一指标

全系统只有一个排序和选文依据：`reading_value`（阅读价值分，0～100）。各维度只是它的组成部分，不单独用于选文。`config/rubrics/<id>.json` 是唯一来源，代码和提示词里都不写死维度或权重。

```json
{
  "schema_version": 1,
  "id": "default",
  "metric": { "key": "reading_value", "label": "阅读价值分", "range": [0, 100] },
  "levels": { "min": 0, "max": 5 },
  "dimensions": [
    {
      "key": "relevance",
      "label": "相关性",
      "weight": 35,
      "requires_fulltext": false,
      "question": "这篇论文和当前研究画像的目标有多接近？",
      "anchors": { "0": "完全无关", "3": "同领域，可借鉴", "5": "直接解决某个研究目标" }
    },
    {
      "key": "novelty",
      "label": "创新性",
      "weight": 25,
      "requires_fulltext": false,
      "question": "是否提出了新方法或新发现？",
      "anchors": { "0": "重复已有工作", "3": "对已有方法有实质改进", "5": "提出全新思路并显著突破" }
    },
    {
      "key": "evidence",
      "label": "证据可信度",
      "weight": 20,
      "requires_fulltext": true,
      "question": "实验设计、基线对比和数据是否支撑其结论？",
      "anchors": { "0": "没有实证", "3": "有基线对比但存在明显局限", "5": "设计严谨且结果可复现" }
    },
    {
      "key": "reusability",
      "label": "可复用性",
      "weight": 20,
      "requires_fulltext": true,
      "question": "方法、代码或数据能否用到我的研究中？",
      "anchors": { "0": "无法复用", "3": "方法可借鉴但需较多适配", "5": "代码和数据公开，可以直接使用" }
    }
  ],
  "gates": [{ "dimension": "relevance", "min_level": 2 }],
  "tiers": [
    { "key": "must_read", "label": "必读", "min_score": 80 },
    { "key": "digest", "label": "周报", "min_score": 60 },
    { "key": "drop", "label": "不推送", "min_score": 0 }
  ],
  "provisional": { "tier": "need_fulltext", "min_score": 60 }
}
```

### 8.2 计算规则

由 `domain/rubric.py` 的纯函数完成，**LLM 只给等级和证据，不给总分**：

```text
reading_value = round( Σ(weight × level / levels.max) / Σ(weight) × 100 )   # 只累加有等级的维度
```

维度等级为空有两种原因，处理方式不同：

| 情况 | 判定 | 处理 |
|---|---|---|
| **缺全文**：只有摘要，`requires_fulltext` 的维度 | 代码按全文状态置空，不看模型回答 | 结果标记为临时分 `provisional`，不能进入 `must_read`；达到 `provisional.min_score` 时归入 `need_fulltext`，推送时附“需要全文”操作 |
| **无法判断**：有输入但模型给不出等级 | 模型返回空 | 只按可判断维度计算，不限制等级，结果标记 `undetermined` 并在卡片上注明哪些维度无法判断 |

- **门槛与硬性排除项**：门槛维度低于 `min_level` 时直接归入兜底等级（`drop`）；门槛维度为空时同样不放行，并进入误杀抽查。指标还可选配置布尔型硬性排除清单 `exclusions`（每条需大模型返回触发理由与原文引证，经 `verify_quote` 核验通过才触发，缺全文时 `requires_fulltext` 排除项置空），触发任一条直接归入兜底等级（[ADR 0024](adr/0024-structured-fulltext-and-configurable-rubric.md)）。
- **确定性文献计量信号（`bibliometrics`）**：可选开启 `venue_impact`（期刊/会议分区与影响因子，支持预印本豁免/基准分/拦截策略）与 `citation_impact`（按发表时长归一化的年均被引与课题内共被引次数，默认带新论文保护期 `grace_days` 豁免），并支持客观硬门槛。两项均由 `domain` 纯函数直接从元数据、引文事实和 `journals/` 分级表算出等级，不经过大模型；启用时其权重与主观维度权重之和必须为 100，且仅计入 `policy_hash`。
- 启动与保存时校验：主观维度与已启用文献计量项的权重总和为 100、等级和门槛合法、`tiers` 完整、`provisional.tier` 不与普通等级重名。校验失败直接拒绝。
- 门槛维度不能是 `requires_fulltext` 维度：只读摘要时它必然为空，所有摘要论文都会被门槛挡掉，进不了 `need_fulltext`。
- 算分规则本身（上面的公式和处理方式）有版本号，计入 `policy_hash`。规则、文献计量参数或期刊分级表变化后已有分数按新规则零费用重算。

### 8.3 修改指标的两种情况

支持在课题页“评分准则”标签可视化配置（含内置维度库、场景预设模板、自定义维度、硬性排除项、文献计量权重与规则），底层与命令行读写同一份 `config/rubrics/<id>.json`，git 记录历史，系统保存快照。系统用两个哈希判断影响范围：

| 修改内容 | 变化的哈希 | 处理方式 | 费用 |
|---|---|---|---|
| 权重、门槛、等级线、`bibliometrics`（影响因子/被引规则）、期刊分级表 | `policy_hash` | `litgleaner rubric rescore`（界面保存时自动执行），用已有维度等级与客观事实重算 | 零 LLM 费用 |
| 增删主观维度、问题、锚点、硬性排除清单 `exclusions` | `semantic_hash` | `litgleaner rubric reassess <主题>` 先预览，加 `--execute`（或界面显式确认）按范围重评 | 有 LLM 费用 |

只有 `semantic_hash` 和 `policy_hash` 都相同的分数才能直接比较。选文只使用当前画像和当前指标下的分数，没有重算的旧分数不参与排序。

**任何配置修改都不会静默产生费用**：改维度定义、研究画像、提示词或模型后，系统不会自动重评已有论文，新论文才用新配置。`litgleaner stale` 列出哪些派生结果的指纹与当前配置不一致（零费用），由用户决定是否重做。已归档的论文不会因此被删除，归档文件保留旧结果并标记 `stale: true`。

`litgleaner rubric eval` 用校准集（种子论文）和反馈数据比较修改前后的效果（前 K 篇命中率、必读漏选率）。改指标先看这个结果，不凭感觉。

### 8.4 对照研究目标

评估时模型同时输出 `goal_links`：这篇论文对应哪个研究目标（`goals[].id`）、可以借鉴什么、依据的原文引用和页码。

- `goal_links` 只用于推荐理由和周报，**不参与算分**；分数仍只由维度等级决定。
- 引用不在原文中的条目标记 `unverified`，推送时不显示为“作者原话”。
- 引用了不存在的目标 id 的条目丢弃。

## 9. 文献处理：解析与切分

### 9.1 防腐层：统一文档格式

不同解析器、不同版本的输出结构不同，所以每个解析适配器都必须转换成 `NormalizedDocument`。下游只认这个格式：

```python
class Block:            # 不可变
    kind: Literal["heading", "text", "table", "equation", "figure", "code", "reference"]
    text: str
    page: int
    bbox: tuple[int, int, int, int] | None   # 页面归一化坐标 0–1000，原点在左上，(x0, y0, x1, y1)；用于从 PDF 恢复高清图、定位证据和叠加高亮
    caption: str | None

class NormalizedDocument:
    schema_version: int
    source_pdf_sha256: str
    parser_id: str            # 如 mineru_cloud@vlm
    blocks: tuple[Block, ...]
    front_matter: tuple[str, ...]   # 页脚中的作者机构、基金信息，不进入正文块
    quality: Literal["ok", "degraded"]
```

**解析策略：原生结构化格式优先，MinerU 兜底**（[ADR 0024](adr/0024-structured-fulltext-and-configurable-rubric.md)）：

1. 若 `fulltext` 带有原生结构化源码（`html` 对应语义学术 HTML5、`jats_xml` 对应 NISO JATS 全文 XML），优先使用确定性的 `StructuredParser` 直接转换为 `NormalizedDocument`（完整保留章节层级、LaTeX/MathML 公式、HTML 表格与结构化参考文献，零额度且毫秒级完成）；若同时拥有 PDF，则在本地用 `pypdf` 文字行坐标将结构化块对齐回零基 `page` 与 `0–1000` `bbox` 供领读器原版视图跳页和高亮。
2. **仅当没有可用的原生结构化源码，或结构化解析失败/为空时**，才使用 PDF 解析器转换 PDF：默认使用 MinerU 精准 API 的 `vlm` 模型（适配器 `mineru_cloud`）。不使用只返回 Markdown 的轻量接口，因为它没有页码、坐标和结构信息，生成不了上面的格式。不耗额度的备选是 `pdf_text`，英文论文效果接近，中文期刊明显较差（对比见 [parser-comparison](experiments/2026-11-05-parser-comparison.md)）。`pdf_text` 按版面切分段落（换栏、行距、首行缩进、公式行），页眉页脚不输出，页脚注排到本页正文之后；解析器升级后，旧版本解析的论文用 `litgleaner reparse` 预览、`--execute` 确认后重新解析，不调用模型、不处理其他解析器的结果（[ADR 0029](adr/0029-pdf-text-layout-segmentation-and-reparse.md)）。

**MinerU 字段映射**（`*_content_list.json`）：

| MinerU `type` | 关键字段 | 归一化处理 |
|---|---|---|
| `text` | `text`、`text_level`、`bbox`、`page_idx` | `text_level` 非空则为 heading，否则为 text |
| `equation` | `text`（LaTeX）、`text_format` | equation |
| `table` | `table_body`（HTML）、`table_caption`、`table_footnote` | table |
| `chart`、`image` | `img_path`、`*_caption`、`*_footnote`、`content` | figure |
| `code` | `code_body`、`code_caption`、`sub_type` | code |
| `ref_text` | `text` | reference |
| `page_footnote` | `text` | 写入 `front_matter` |
| `page_number`、`aside_text`、`header`、`footer` | `text` | 丢弃 |

未知类型不能静默丢弃：保留文字并把文档标记为 `degraded`。

### 9.2 切分规则

切分器是 `domain/chunker.py` 的纯函数，相同输入和版本得到完全相同的结果。

```text
NormalizedDocument
  → 按标题划分章节，并归入标准类型：
    abstract / introduction / method / results / discussion /
    conclusion / limitation / references / acknowledgment / other
  → 每个章节内按“段落 → 句子”逐级切分
```

| 规则 | 取值 | 原因 |
|---|---|---|
| 目标大小 | 约 800 token，上限 1200 | 足够容纳一个完整论点 |
| 切分边界 | 优先章节和段落，迫不得已才按句子 | 保持语义完整 |
| 重叠 | 默认不重叠；长段落被迫切开时重叠 1 句 | 减少冗余存储和 token |
| 表格、图、代码 | 独立成块，不拆开 | 拆开后失去意义 |
| 公式 | 不拆开，但留在上下文的块中 | 公式离开前后文就看不懂 |
| 参考文献 | 单独解析成结构化列表，不进入正文块 | 用于引文追踪，不浪费 token |
| 致谢、页眉页脚 | 丢弃 | 对评估无用 |

每个 chunk 的字段：`chunk_id`、`section_type`、`section_path`、`page_start`、`page_end`、`token_count`、`text`。参数放在配置里，修改后 `chunker_version` 随之变化，并计入提取和评估的输入指纹。

**标题识别不到时不能静默出错**：先用规则匹配，缺少结论章节时取参考文献前的最后两节并标记 `degraded`。低质量解析结果会反映在推送内容里。

切分器必须处理以下情况，并有对应测试：

- 标题可能带空格：小型大写拆成 `I NTRODUCTION`，中文标题写成 `5 总 结`、`参　考　文　献`，分类时也检查去掉空格的写法。
- 中文期刊的双语前置部分：页首英文标题不算正文开始；`Abstract In ...`（没有破折号）、`Key words`、`摘　要`、`结束语` 都要识别。
- 参考文献后可能有作者简介和照片：解析器标出了参考文献条目时只用这些条目。
- `text_level` 不能表示层级：章节嵌套靠编号（`I.`、`A.`、`1.1`）推断。
- 摘要不是标题：IEEE 的 `Abstract—...`、`Index Terms—...` 是普通段落，要按段首模式识别。
- 论文标题以元数据为准，解析结果里的 1 级标题只作校验。
- 图注关联不可靠：评估不能依赖“图和图注一定对应”。
- 解析文本不等于原文：引用校验只能证明“引文存在于解析文本”，推送中的公式和关键数字提示以原文为准。

### 9.3 切分的用途

1. **节省 LLM 费用**：提取和评估只读摘要、引言、方法概述、结果、讨论、结论，并设总 token 上限。
2. **证据可追溯**：提取和评估结果记录原文引用和页码，代码校验引用确实存在于原文；校验失败标记为 `unverified`，不当作事实。证据保存引用原文和页码，不只存 `chunk_id`，切分规则升级后旧证据依然有效。
3. **文库检索**：归档论文的 chunk 写入 SQLite FTS5，供 MCP 和周报检索。

### 9.4 提取内容

`extraction` 与主题无关，每篇只做一次，切换主题时直接复用：

| 字段 | 内容 | 证据 |
|---|---|---|
| `summary` | 一句话概括（模型概括） | — |
| `problem` | 要解决的问题 | 原文引用 + 页码 |
| `prior_gap` | 已有方法的不足（作者的说法） | 原文引用 + 页码 |
| `approach` | 本文做法 | 原文引用 + 页码 |
| `claims` | 作者的主要结论 | 原文引用 + 页码，必填 |
| `innovation` | 创新点（模型概括） | 可选引用 |
| `limitations` | 不足，区分作者自述和模型推断 | 作者自述必须有引用 |
| `method` | 方法类别和要点 | 引用 + 页码 |
| `datasets` | 使用的数据集 | 引用 + 页码 |
| `metrics` / `results` | 指标、取值、实验设置 | 引用 + 页码 |
| `code_data` | 代码和数据是否公开、链接 | 链接来自原文时才保留 |
| `questions` | 组会上可能被问到的 3 个问题及回答要点 | 回答要点引用原文 |
| `highlights` | 原文中代表目标、创新、方法、结果的句子 | 原文片段 + 页码 + `bbox`，供领读器分色高亮 |
| `key_concepts` | 读懂本文需要的关键概念：名称、在本文中的作用（核心、前置、提到）、类型 `kind`、论文自己的定义 | 定义原文 + 页码；论文没有定义时标明，供知识库登记概念（第 12.7 节） |

`key_concepts` 的类型 `kind` 取 `method`（方法、模型、算法）、`dataset`、`metric`、`task`（任务、问题）、`theory`（原理、现象、理论）、`tool`（工具、软件、规范）、`other`，存在 `concept_occurrence.kind`；概念的类型取各次出现中最多的那个，由 `domain` 中的纯函数算出。提示词写明门槛：只列值得记住的知识单元，不列变量名、代码标识符、数据字段、实验设置的数值和章节名。旧提取没有类型，概念显示在“未分类”，用户可以用显式重提取刷新读过的论文（[ADR 0022](adr/0022-knowledge-base-restructure.md)）。

提取字段变化会改变 `extractor_version`，旧提取结果不会自动重做，由 `stale` 报告列出。显式重提取可将既有概念出现记录的空 `kind` 补填一次；其余事实字段仍不可修改，由数据库约束保证（[ADR 0023](adr/0023-learning-evidence-and-review-recall.md)）。

历史重提取执行合同：`litgleaner reextract [--paper <id> ...]` 默认只读预览选定历史论文的当前结果、精确缓存、归档可读性、配置、任务及预计费用；省略范围时仅包含已有提取的论文。确认必须同时提供 `--execute --plan-hash <hash>`，重新核对完整范围、实际正文及生产者后，仅将当前精确指纹缺失且来源可读的论文排入独立按需阶段 `reextract`，沿用 `extract` 模型任务及其预算。显式 `--job <key>` 只读查看任务、结果及作用域费用；常驻服务或持共享运行锁的 CLI 消费任务。命令不获取来源、不下载、不重新解析、不重评，不改变全文状态或触发其他派生任务。

预览使用独立窄快照，在同一短事务固定四次 SELECT 读取范围论文、全文指针、全部提取指纹与 ID、已有重提取任务；领域转换及归档读取在独立快照事务外完成，同一文档地址的成功和失败均缓存。确认与最终保存用短写事务重新核对规范元数据及提取基线，归档读取不持写锁；其他既有窄查询合同保持。预览不写库、不排队、不调用模型或来源；缺少模型仍可说明范围与不可执行原因，未知报价保留为空。

每篇任务冻结论文、原最新提取 ID、实际系统提示与正文、文档内容指纹、原页及连续来源范围、切分版本、阅读语言、预算、输入及完整请求生产者。任务键包含冻结清单指纹，重复确认及完成任务复用，不重新打开；普通首次提取和死信重试不能取得历史重做许可。调用前变化终止旧任务；返回后及最终保存前再次核验，变化不保存新事实，已发生费用仍按原任务作用域记录。新论文或新配置不扩张已排队任务；提取、概念登记和既有索引更新同事务完成；除空 `kind` 一次补填外，提取与概念事实只追加，失败一起回滚，原首次提取的状态恢复仍仅由原阶段处理。

当前最大 ID 的结果精确匹配时标为 `current`；旧历史存在当前精确指纹但未被选中时单列 `cached_but_unselected`，同时给出缓存与当前结果 ID，禁止重复收费。继续保留最大 ID 读取和 `(paper,input_hash,extractor_version)` 自然键，不复制缓存、改造生产者或覆盖旧事实来伪装激活。缺归档、坏归档、缺生产者及尚无提取的指定论文明确说明并跳过。

**读后卡片**是 `extraction`（与主题无关）、`assessment.goal_links`（和我课题的关系）以及用户在 `annotation` 中的修改合成的视图，不单独存一份。用户修改不覆盖模型结果，两者都保留，并标明哪部分是用户写的。

## 10. 存储

### 10.1 放在哪里

| 内容 | 位置 | 能否重建 |
|---|---|---|
| 配置、提示词、代码 | 仓库 | — |
| 数据库 | `<数据目录>/db/litgleaner.db` | 否，**最重要的数据**，包括批注、问答、反馈、阅读状态等无法重建的记录 |
| JSON 归档 | `<数据目录>/archive/papers/YYYY/MM/<paper_id>.json` | 能，由数据库导出 |

`<数据目录>`：开发时是仓库下的 `data/`；安装版是系统的应用数据目录（macOS 为 `~/Library/Application Support/litgleaner`，Windows 为 `%APPDATA%\litgleaner`，Linux 为 `$XDG_DATA_HOME/litgleaner`），可在设置中更改。下文 `blob://` 地址都相对于它。
| 原始 API 响应 | `blob://raw/<source>/YYYY/MM/DD.jsonl.zst` | 大多能，但会过期 |
| PDF | `blob://pdf/ab/cd/<sha256>.pdf` | 开放文献能，付费文献不一定 |
| 双语 PDF（可选导出） | `blob://translated/ab/cd/<sha256>.<lang>.pdf` | 能，但消耗翻译费用 |
| 段落译文、背景卡等讲解 | 数据库 `translation`、`explanation` | 能，但消耗模型费用 |
| 归一化文档 | `blob://doc/ab/cd/<sha256>.<parser>.json.zst` | 能，但消耗解析额度 |
| 解析器原始输出 | `blob://parser_raw/<sha256>.content_list.json.zst`（只留这一个文件） | 能 |
| chunk | 不单独存，需要时计算；归档论文写入 FTS | 能，纯函数 |

**真相只有一处**：SQLite 是运行时的唯一真相。JSON 归档由 `archive` 阶段导出，不手改、不反向写入、不进 git。业务代码只使用 `blob://` 地址和 `BlobStore` 接口，因此可以把文件从本地迁到对象存储而不改业务代码。

### 10.2 如何减少存储

1. **漏斗**：初筛没通过的论文不下载 PDF，只存元数据和摘要。这是效果最大的一项。
2. **内容寻址**：文件以 SHA-256 命名，相同 PDF 只存一份。
3. **压缩**：文本和 JSON 用 zstd 压缩。
4. **解析后瘦身**：解析器结果包解压后立即丢弃 `layout.json`、`model.json`、`full.html`、`full.tex`、`full.docx`、`origin.pdf` 和缩略图，`content_list.json` 只留 30 天；需要配图时按 `bbox` 从 PDF 恢复高清原图。
5. **按价值分级保留**（`retention.yaml`）：

| 论文状态 | 元数据和摘要 | 提取结果 | 归一化文档 | PDF 与双语 PDF |
|---|---|---|---|---|
| 初筛淘汰 | 永久 | 无 | 无 | 从未下载 |
| 深评 `drop` | 永久 | 永久 | 90 天 | 30 天 |
| 深评 `digest` | 永久 | 永久 | 永久 | 180 天 |
| `must_read` 或已加入文献库 | 永久 | 永久 | 永久 | 永久 |
| 用户上传或付费获取且未归档 | 永久 | 永久 | 90 天 | 90 天 |

元数据和摘要永久保留，切换主题时才有东西可以重新初筛；提取结果体积很小，也永久保留。清理由 `litgleaner gc --dry-run` 预览后执行，只有相关 `job` 全部完成后才能删除对应文件。`litgleaner stats` 报告条数和文件占用。

### 10.3 备份

`litgleaner backup` 用 `VACUUM INTO` 生成数据库快照，按配置保留若干份，可上传对象存储；`litgleaner restore --check <快照>` 在临时目录还原并校验迁移版本和行数，用于定期恢复演练。

- 安装版默认每天自动备份到数据目录下的 `backups/`，保留 14 份。
- 每次升级执行数据库迁移前，必须先自动备份一次。

## 11. 推送

### 11.1 分层

```text
Selector（按路由选文）
  → Digest（不可变内容，存库）
  → 可见性投影（private / public）
  → Renderer（飞书卡片 / 纯文本 / …）
  → Publisher（只负责发送）
  → delivery（记录状态，失败重试，不重复发送）
```

选文和内容与渠道完全无关，一份 Digest 可以发到多个渠道。研究者本人和 agent 通过同一套渠道接收：卡片带论文编号和 DOI，agent 可以凭编号通过 MCP（第 12.6 节）取完整内容。

```python
class Publisher(Protocol):
    name: str
    visibility: Literal["private", "public"]

    def publish(self, rendered: Rendered) -> Receipt: ...
```

### 11.2 配置：渠道和路由分开

```yaml
channels:
  feishu_me:
    adapter: feishu
    renderer: feishu_card
    visibility: private
    credentials_env: [FEISHU_APP_ID, FEISHU_APP_SECRET]
    options: { receive_id: ou_xxx, receive_id_type: open_id }

routes:
  - { id: daily-me, topic: "*", channel: feishu_me, schedule: "daily 08:30", tiers: [must_read, need_fulltext], limit: 5 }
  - { id: weekly-me, topic: "*", channel: feishu_me, schedule: "weekly mon 09:00", tiers: [digest], limit: 15 }
  - { id: review-me, kind: review, topic: "*", channel: feishu_me, schedule: "weekly fri 17:00" }
```

`kind: review` 的路由生成周报（第 13 节），其余路由生成推荐。

### 11.3 推荐卡片的内容

每篇论文显示：

- 标题、作者、期刊和期刊分级、日期、DOI 链接；阅读价值分和等级；命中的所有主题。
- **为什么推给你**：按 `goal_links` 逐条列出“对应目标 g1：可以借鉴什么”（随卡片携带目标名称与理由，与模型概括区分）。
- **作者原话**：一到两条核实过的引用，带 1 基页码（`sourced_quotes`）；与模型概括在视觉上分开，模型概括标明“模型概括”。
- **全文获取途径**：开放获取（`oa`）、需要校园网（`campus`）或暂无全文（`missing`）。
- 临时分注明“只读了摘要”；`undetermined` 注明哪些维度无法判断。
- 私有渠道带操作：「去读」（打开领读器中的这篇论文）、「稍后读」「不感兴趣」；开启 Zotero 同步时另有「加入 Zotero」；`need_fulltext` 的论文另有「上传全文」。

私有卡片的命中课题按当前研究画像指纹对应的相关初筛结果确定，稳定排序并随 Digest 冻结课题编号与名称；过期画像或已移除课题不进入新卡片。重绘历史卡片沿用冻结名称，不重新初筛。公开投影不包含这组课题关联，沿用第 11.4 节的白名单。

「去读」是链接，指向运行拾穗的那台电脑上的领读器，只在那台电脑上能打开；在手机上看到推送时用「稍后读」按钮，它通过回调记为待读。

### 11.4 公开和私有的边界

公开内容使用**字段白名单**（`PublicPaperView`），新增字段默认不公开：

| 字段 | 私有渠道 | 公开渠道 |
|---|---|---|
| 标题、作者、期刊、日期、DOI 链接 | ✅ | ✅ |
| 分数、等级、一句话总结 | ✅ | ✅ |
| 结论、不足、创新点（自己的概括） | ✅ | ✅ |
| 研究目标对照、反馈按钮 | ✅ | ❌ |
| 原文长引用、出版商摘要 | ✅ | ❌ 只放链接 |
| PDF、双语 PDF、归一化全文 | 不经渠道发送 | ❌ **永不公开** |
| 未设 `public: true` 的主题、反馈、费用 | ✅ | ❌ |

公开渠道收到的主题在选文时再过滤一次：即使路由写了 `*`，也只有 `public: true` 的主题能进入公开渠道。

LLM 输出来自不可信的论文内容：所有输出都限制长度；发给任何渠道前去掉其中的链接（裸域名不处理）；渲染时按纯文本处理，链接、@ 人和格式符号都不生效。公开渠道上线前要决定是否加人工审核。

### 11.5 不重复推送

- 同一路由、主题、周期只生成一份 Digest。
- **同一篇论文在同一渠道只推一次**，不分主题；卡片上列出它命中的所有主题。
- **例外：等级升级补推一次。** 以临时等级（`need_fulltext`）推过的论文，全文评估后进入更高的正式等级（如 `must_read`）时，再推一次并注明“读完全文后升级”。
- 发送前把状态记为 `sending`。适配器确定发送失败时抛 `TransientError` 或 `PermanentError`，可以重试。
- 其他异常（如超时、进程崩溃）无法确定对方是否收到：状态保持 `sending`，下次进入死信，**不自动重发**。确认后用 `litgleaner delivery resolve` 标记已收到或重发。
- 渠道支持幂等键时（如飞书消息的 uuid）一律带上。

**推送量受控**：路由的 `limit` 是上限，可配 `backlog_threshold`（默认 20）和 `backlog_scale`（默认 0.5）。未读积压（`reading_state=queued` 超过 `backlog_threshold`）时，本次推送按 `max(1, ceil(limit * backlog_scale))` 缩减上限、只保留 `must_read`，并在私有渠道卡片顶部注明“你还有 N 篇待读”。推送频率默认每天一次，用户可以改为每周或暂停。

### 11.6 反馈回流

渠道按钮和转发的文件只写入 `feedback` 或 `inbox`，再由流水线读取。机器人不直接执行业务，所以它崩溃也不影响每日任务。

- 入站适配器放在各渠道自己的包里，例如飞书在 `adapters/feishu/listener.py`。适配器只负责核验身份（`answerers` 白名单）和格式，产出 `ports/inbound.CardClick`。
- 点击「加入 Zotero」写一条 `save_to_library` 反馈，由 `library` 阶段（`application/stages/library_save.py`）调用 `ReferenceLibrary` 写进文献库。
- 文献库没开时按 `Deferred` 推迟，不计失败次数。写成功后记 `library_entry`，重复点击不会重复写入。
- 飞书回调必须 3 秒内答复，所以监听只把点击放进队列，由服务进程的任务执行器处理，然后更新卡片。
- 飞书长连接由常驻服务维持。电脑休眠或关机时按钮点击收不到；需要随时可点的用户把服务部署到服务器（第 15.5 节）。
- 未启用对应渠道时不加载监听 SDK 或读取渠道凭据。共用同一应用凭据的渠道共用一条长连接；回调按订阅人的并集快速初筛，任务执行时按原 Digest 的渠道及其订阅人再次核验，论文必须属于该 Digest。没有 Digest 编号的旧卡片仅在单渠道时接受，多渠道歧义不写反馈。
- 点击队列由服务任务执行器持共享运行锁处理，锁竞争时保留待办；只执行反馈、文献库任务和卡片重绘，不由点击触发发现或付费模型阶段。消息更新在业务写入完成后执行，更新失败不撤销已记录的动作。渠道连接故障隔离于领读器和定时流程；服务停止时关闭连接、后台任务与事件循环，网络等待必须有界。SDK 的生命周期差异封装在渠道适配器内部。
- 渠道配置步骤和验证层级见 [CHANNELS.md](CHANNELS.md)。

## 12. 领读器与 Zotero

领读器是拾穗自带的本地网页界面，由常驻服务提供（第 15.5 节）。它是用户每天打开的地方，页面按调研、阅读、知识库三件事组织（第 12.8 节）；点进一篇论文就进入阅读页。

### 12.1 “好”的标准

设计参照 Semantic Reader 项目经过用户研究验证的做法：就地释义（ScholarPhi）、面向非专家的章节要点（Paper Plain）、分面高亮帮助略读（Scim）、结合读者文库标注引用（CiteSee）。下面是领读器必须满足的原则，每条都要能验收：

| 原则 | 含义 | 验收方式 |
|---|---|---|
| 原文为中心 | 增强内容出现在原文旁边或悬停处，不替代原文；随时能一键回到纯原文 | 每个增强都可关闭；第一次打开显示原文，之后沿用读者上次选的翻译模式 |
| 每句都可核验 | 模型写的每条内容都能跳到原文位置；没有依据的标明“无原文依据” | 自动检查：展示的引用 100% 通过 `verify_quote`，未通过的不显示为原话 |
| 模型和作者分得清 | 作者原话、模型概括、用户笔记三种内容在视觉上明显不同 | 界面走查 |
| 术语一致 | 同一术语在译文、释义、卡片中用同一个译名 | 自动检查：译文中术语表译名的命中率 100% |
| 不打断阅读 | 侧栏不遮挡正文；增强按需加载，不阻塞翻页；常用操作有快捷键 | 缓存过的论文 2 秒内打开；段落翻译流式返回，首字 2 秒内出现 |
| 花费和额度看得见 | 会产生模型费用的操作事先说明，并显示本月累计；边读边问走本机 agent 时显示调用次数和额度上限（[ADR 0008](adr/0008-agent-for-ask-only.md)） | 界面走查 |
| 沉淀可回顾 | 批注、卡片、问答都存下来，可以检索，并能跳回原文 | 端到端测试 |

用户体验指标（任务完成时间、理解测试、可用性量表、信任问题次数）在真实用户测试中测量，流程和门槛见 [ROADMAP.md](ROADMAP.md)。

**界面规范**（[ADR 0014](adr/0014-ui-design-system.md)）：参照 Apple 人机界面指南。主按钮用墨色，蓝色只作点缀（链接、焦点、进度、当前项）；绿色只表示完成和已掌握；麦金只属于用户自己的内容；其余用中性灰。颜色、字体、阴影的令牌集中在 `web/src/tokens.css`，其他样式只引用变量；深色配色只写一份。字体用系统字体，不自带字体文件。弹层、菜单、提示气泡等的行为用无样式组件库 Base UI，外观仍按令牌自己写，不引入带样式的组件库；界面图标只用 lucide，不用字符充当图标；四种内容（作者原话、模型概括、模型推断、用户笔记）除颜色外各带一个固定图标。三维和 WebGL 只用于课题页的调研进度舞台（第 12.8 节，[ADR 0016](adr/0016-survey-stage-3d.md)），其他界面不用。

**交互准则**（依据见 [设计研究](experiments/2026-11-07-reader-design-research.md)）：

- 增强默认收起、按需展开；悬停卡只放一条释义加出处，不遮挡原文。
- 背景卡、章节导读、问题索引只做导航入口，每条都能跳到原文，不提供“读完卡片就够了”的路径。
- 分面高亮固定四色（目标、创新、方法、结果），约每段最多一句，只标高置信度的句子，每类可以单独关闭。
- 术语释义优先显示论文自己的定义和位置；术语有多种用法或没找到定义时明确说明。
- 参考文献标注只用“建议先读”“已在库”“已读”三种，读过或入库后自动降级。
- 不确定的内容用第一人称说出来（“我无法从文中判断”），并标为“模型推断”。
- 读后卡片默认“先写后看”：用户先写自己的判断，再展开模型的版本；可以关闭。
- 每条模型内容都能被用户标为有误；标记写入反馈，用于校准。
- 选中文字的菜单提供“连续高亮”模式，避免每次都弹菜单。
- 上线后监测来源锚点的点开率、“标为有误”的比例和“先写后看”的关闭率。

### 12.2 阅读页

| 区域 | 内容 |
|---|---|
| 正文 | **原版视图**（默认）：在浏览器里渲染原始 PDF（引擎选择见 [ADR 0006](adr/0006-platform-and-reader-reuse.md)），增强内容和全文译文按页码和 `bbox` 叠加。**段落视图**：由 `NormalizedDocument` 重排，适合双语对照和小屏。两个视图之间按页码和块位置同步 |
| 读前 | **原理动画**（默认关闭）：用一个小例子分步演示论文的核心机制，每一步配原文引用<br>**背景卡**：这篇要解决什么、需要先懂的 3–5 个概念（每个都有释义和出处）、章节导读；概念部分按用户知识库定制，已掌握的少讲，没见过的用已知概念类比（第 12.7 节）<br>**3 个引导问题**：理解、对比、迁移，作为阅读重点 |
| 读中 | **就地释义**：术语表中的词和论文自己定义的符号悬停显示释义<br>**分面高亮**：按 `extraction.highlights` 把目标、创新、方法、结果句分色标出，可以逐类开关<br>**按需翻译**：选中段落或点段落旁的按钮显示中文，可以切换为整篇双语对照<br>**边读边问**：针对选中内容或整篇提问<br>**引用标注**：参考文献标出“已在你的库里”“已读”“建议先读”及理由 |
| 读后 | **回答卡片**：逐题写下自己的理解，提交后看评价和参考答案，沉淀进知识库（第 12.7 节）<br>**读后卡片**（第 9.4 节）：可编辑，包含用户的回答卡片；可以导出为组会汇报提纲 |
| 侧栏 | 按阅读顺序排四个标签页：导读、问答、笔记、读后；笔记支持高亮和文字笔记。侧栏和目录都可以折叠（第 12.8 节） |

- **原理动画默认关闭**：在设置中开启后，每篇论文仍需手动确认生成。确认只入队，客户端轮询当前计划的状态与结果。分镜与图片费用分开预估。
  - **分镜**：正文按块顺序截断至 24,000 字符，分镜以结构化数据存入 `explanation`（`kind = principle`）。引用按声明的原文页核验，API 对未核验步骤返回 `verified: false`、空 `quote` 与 `page: null`。
  - **两种渲染方式**，在设置中选择：
    - `code`（推荐）：数值由代码按论文公式计算，前端用 HTML 或 SVG 逐步播放，可以暂停、单步、放大。
    - `image_gif`：把分镜交给已配置的 `ImageGenerator` 生成 GIF，结果作为 `artifact` 缓存。`images.generator.options.frame_cost_usd` 指定每帧美元价格，逐帧计入 `principle` 的费用记录和预算。动图旁边标注“AI 生成动图，图中文字和数值未经核验，以原文为准”，并附核验通过的分镜原文引用。读后卡片和导出排除动图。
- 打开论文时读取已有导读、状态和费用预览。读者点击「生成我的导读」等显式确认后才排队调用模型，结果缓存到 `explanation`。
- 解析质量为 `degraded` 时，段落视图顶部提示“结构识别不完整，以原版视图为准”。
- 论文语言和阅读语言相同时（如中文读者读中文论文）：翻译自动跳过，其余功能照常。

### 12.3 翻译

全文翻译是常规功能（REQUIREMENTS R2），目标语言是配置的阅读语言（第 15.6 节），任何时候都能一键切回原文：

| 模式 | 说明 |
|---|---|
| 原文 | 显示论文原版 |
| 全文覆盖 | 原版视图中，译文按版面块覆盖在原文位置上，保留版式 |
| 并排（原版视图默认） | 左边原 PDF 页，右边同版式的译文页：以原页渲染作底，文字块盖白后排入译文，图、表、公式原样露出；两边逐页对齐、一起滚动，悬停或点击一块时两边同时描边（[ADR 0020](adr/0020-parallel-pdf-translation.md)） |
| 双栏对照 | 段落视图里左边原文、右边译文，滚动同步；没有 bbox 的论文用它代替并排 |
| 按页、按段翻译 | 只翻当前页或点中的段落；译文显示在原段下方或悬浮层 |
| 译文 PDF 导出 | 译文版、原文译文交替页两种。在前端用 PDF 引擎做字符级重排后写出，复用 Agentero 的实现（[ADR 0006](adr/0006-platform-and-reader-reuse.md)）；字体用 OFL 许可的 Noto Serif 和思源宋体，首次使用时下载并校验 |

- 版面来自解析得到的块（页码、bbox、类型），块内文字从 PDF 文字层按 bbox 读取，使每句译文都能对准原文位置。
- 并排和覆盖共用一个排版纯函数：先在原 bbox 内缩字号（下限为基础字号的 0.7）；仍放不下时块向下延展，占用同一栏下方的空白并依次下推后面的文字块，不越过图、表、公式和页底；仍放不下的截断渐隐，悬停或聚焦时就地展开。页高不变，不用弹窗显示放不下的译文。
- 点击一块出现块工具条：重新翻译、问这段（带到问答对话）、复制译文、记笔记。未翻译的页显示“翻译本页”，滚动不会自动翻译。窗口宽度不足 1100px 时并排退回覆盖。
- 公式、LaTeX 命令、URL、DOI、引用编号、作者-年份引用、图表和公式的交叉引用先换成占位符再翻译，回填时检查缺失和重复；校验失败的段落保留原文，不用部分译文覆盖。
- 全文翻译按阅读顺序分批，每批约一页正文，每句一个编号；每个段落完成就立即显示，不等整页。
- 翻译的单位是段落：被分页、分栏或图表切开的段落先拼回一段（前一块末尾没有句末标点、后一块以小写开头），一句跨块仍是一个编号，译文按各块原文长度切回各块。用户点某一块时翻译它所在的整段。

- 段落翻译是 LLM 任务 `translate`，走统一网关，计入预算。输出是流式纯文本，每行一句，结束后由代码校验句数和术语表译名，通过才缓存（[ADR 0004](adr/0004-streaming-translation.md)）。
- 提示词中注入课题术语表；公式、符号、引用编号、表格按原样保留。
- 译文按 `(block, source_hash, target_lang, glossary_hash, translator_version)` 缓存，同一段只翻一次；术语表变化后不自动重译（第 7.1 节）。
- 翻译只走 API 提供方（[ADR 0008](adr/0008-agent-for-ask-only.md)）。整篇翻译先估算费用，用户确认后才执行。推送论文的后台预翻译同样走 API；没有配置 API 时不预翻译，用户打开时再翻。

### 12.4 边读边问

- 内置问答使用 `llm.yaml` 中的 `ask` 任务。`ask` 是唯一可以走用户本机 agent 的任务（第 15.2 节、[ADR 0008](adr/0008-agent-for-ask-only.md)）；没有本机 agent 时用 API 提供方。agent 的安全措施在接入时另行决定。
- 上下文：选中内容、所在章节、相关 chunk（按需检索，FTS5 与本地向量混合排序）、研究画像、读后卡片，以及论文间记忆中与本篇有关的已核实关系和用户笔记（第 12.9 节）。只发送必要片段，不整篇发送。
- 回答必须给出引用的原文和页码，代码核验；没有依据的部分标为“模型推断”。
- 问答记录写入 `qa_message`，可以检索，也可以把一问一答存为批注。
- 进阶用户可以让 Claude Code、Codex 等外部 agent 通过只读 MCP（第 12.6 节）获取同样的上下文。

**对话界面**（[ADR 0019](adr/0019-chat-threads-and-streaming-draft.md)）：

- 问答按会话（`qa_thread`）组织。阅读页侧栏“问答”是本篇论文的会话；右侧常驻助手里的全库会话不绑定论文，上下文由论文间记忆检索在当前文库内选取，没有“本篇原文优先”一档，引用和核验规则相同。对话历史取同一会话的最近四轮。
- 回答仍是排队任务，下面的执行合同不变。常驻服务进程内执行时，任务把阶段（检索记忆、发送给模型、生成中、核验引文）和从部分 JSON 抽出的草稿文字发到进程内实时通道，前端经 SSE 订阅；草稿标“未核验”、不带引文、不落库，核验后的回答到达时整段替换。不在本进程执行或连接中断时退回只读轮询。
- 问答输入框右下角显示当前回答者的模型和思考强度，点开是带提供方栏、搜索、收藏和快捷键的选择器（[ADR 0033](adr/0033-composer-model-picker.md)）；切换即修改全局 `ask` 路由（ADR 0018），不按会话选模型。

问答记忆执行合同：

- 新问题排队时冻结实际系统提示、完整清洗消息、研究画像指纹、协议及完整请求生产者，以及实际发送的来源清单；问题与任务仍按请求 ID 同事务幂等保存。来源区分作者原文、用户批注正文、用户回答卡片和用户历史问题，模型回答与模型提取概括不能冒充用户笔记或作者原文。尚无规范源表的可编辑读后卡片由相应功能落库后接入。
- 检索先限定当前论文及文库来源、来源类型和作者身份，再按 FTS 命中及本地向量混合排序。关系只使用业务状态有效且当前证据完整可核验的记录，最多三条；FTS 取最多 64 个完整来源候选，保留版本和原始 BM25；已就绪本地模型可用问句向量检索有效论文缓存、重排最多 64 个原文候选，禁止下载或隐式重嵌入写库。向量缺席或失败时说明降级，其他信号继续；向量只决定召回和顺序，引用必须回到规范源。相关提取只使用当前输入和生产者有效的字段，明确标为模型背景并冻结其指纹。
- 总输入仍为 4000 token 的保守上限，系统提示、身份、标题、关系、笔记和清洗后的完整 JSON 包装均计入。选区及本篇原文优先；为可用记忆保留有界份额，外部来源按完整条目取舍。候选片段提取共扫描最多两百万字符及四千个来源，实际发送片段保持连续，损坏归档按论文隔离；同一文档一次准备或复核只读一次。关系按确定顺序核验最多六十四个候选，原页和已用核实批次冻结片段仍按原合同完整复核，不把截断内容误报为原文失配。
- 原文引用保留 `paper_id/page/quote`；用户笔记及历史问题另用 `note_citations` 保留论文、规范源 ID、来源类型和逐字引文，不为无页码笔记伪造页码。陈述通过 `mentioned_paper_ids` 及 `[[paper:<id>]]` 标记明确所提论文；每个外部身份必须由该论文有效原文或用户来源引用覆盖，未声明的已发送外部论文身份或标题同样拒绝。代码逐条核验真实论文、原页或用户源版本、单个实际发送片段及清洗后完整消息；跨论文证据不足的整条陈述丢弃，本篇无据判断仍标模型推断。全丢弃时保存服务端“证据不足”结果，避免再次收费。
- 调用前与保存回答前复核冻结输入、实际发送来源和所用关系，变化要求重新提问；新增未选记忆不扩张旧问题。完整请求生产者包含协议、schema、提示词、请求模型与提供方。新答案保留冻结清单和生产者，旧答案按缺失信息保留 `unknown`；统一过期快照批量加入当前有效批注、回答卡片及有效画布、节点和连线，固定二十二次读取后核验，不逐答案补查或做向量推理。历史答案的过期判断只比较实际冻结使用的来源与配置，不因新增无关记忆失效。保存问答为批注时，只以当前论文的作者原文作位置锚点，其他出处通过问答关联保留。

### 12.5 Zotero 同步（可选）

`ReferenceLibrary` 的 Zotero 实现走 Zotero 桌面端的本地 API（`127.0.0.1:23119`），不经过 zotero.org，**不需要安装任何 Zotero 插件**。

| 写入内容 | 说明 |
|---|---|
| 条目 | 有 arXiv 编号且没有期刊的建成预印本，其余建成期刊论文 |
| 分组和标签 | 默认分组「拾穗」；标签含主题名和推送等级 |
| 笔记 | 读后卡片和用户批注的导出（Markdown 转 HTML），末尾附拾穗编号 |
| PDF | 系统已经取到的全文；导出过双语 PDF 时一并挂上 |

- 查重：先按标题搜索，再核对 DOI 或 arXiv 编号；已有条目只补分组、标签和缺少的附件。
- 只写「我的文库」，不写群组文库。
- 授权：在领读器设置页点“连接 Zotero”，引导用户打开 Zotero 的本地 API 开关并在弹窗中点“始终允许”，本地 key 存入 `SecretStore`。
- 读取（种子分组、“已读”标签）优先用本地 API；不可用时读 `zotero.sqlite` 的只读副本，绝不直接打开或写入用户的数据库文件。
- 笔记同步是单向的（拾穗 → Zotero）。在 Zotero 里改的笔记不会回写，以免两边冲突。

### 12.6 给外部 agent 的只读接口

`litgleaner mcp` 以 stdio 方式提供只读 MCP 服务，Claude Code、Codex 等都可以挂载：

| 工具 | 返回 |
|---|---|
| `get_profile()` | 汇总已配置课题及其研究背景、内容、目标和评分准则 |
| `list_recommendations(topic, since)` | 推荐过的论文、分数和等级 |
| `get_paper(id 或 DOI)` | 元数据、各维度等级与证据、目标对照、读后卡片、用户批注 |
| `search_archive(query)` | 已归档论文的全文检索（FTS5），带页码 |
| `related_papers(paper)` | 同主题下方法、数据或引用相近的论文 |
| `comparison_table(paper_ids, topic_id?)` | 对比 2 至 10 篇不同论文的已有评价，可按课题限制 |

- 只读：不提供任何写入或执行工具，不监听网络端口。
- 返回的论文内容用分隔标记包裹，并注明是不可信数据。
- 查询实现位于 `infra/db/mcp_read.py`，`mcp_server.py` 仅使用标准库处理 stdio 协议与参数验证。

### 12.7 知识库与个性化引导

研究者读完一篇论文，用自己的话回答引导问题；系统评价回答，把他掌握的概念和他自己的表述沉淀进个人知识库。下一篇的导读和引导问题按知识库定制：已经懂的少讲，不懂的用他懂的东西类比（[ADR 0007](adr/0007-knowledge-base-and-personal-guidance.md)）。

**两层：术语索引和个人知识库**（[ADR 0022](adr/0022-knowledge-base-restructure.md)）

- **术语索引**：`concept`、`concept_alias`、`concept_occurrence`，全局一份，以概念为单位，跨课题共享；课题只是标签，由概念出现过的论文所属课题推出。它供全局检索、导读、跨论文关联使用，不整表展示。
- 概念来自提取结果的 `key_concepts`（第 9.4 节）：按别名精确匹配到已有概念，匹配不上就新建。
- 课题术语表（第 7.1 节）继续负责译名，条目按英文术语经 `concept_alias` 关联到概念。
- **个人知识库**：术语索引上的一个视图，只含用户接触过的概念。概念对用户的状态由 `domain` 中的纯函数从掌握事件、用户读过（在读或已读）的论文里的作用和掌握程度算出，不落表：

| 状态 | 条件 | 出现在哪里 |
|---|---|---|
| 索引 | 以下都不满足 | 只在全局检索和阅读页里 |
| 待整理 | 在用户在读或已读的论文里作用为核心或前置，用户还没有表态 | 知识库“待整理” |
| 在学 | 用户点了“要学”，或写过针对它的回答（不论评价结果） | 知识库“我的概念”、复习 |
| 已掌握 | 掌握程度为“能解释”或“能应用” | 知识库“我的概念”、复习 |
| 不用记 | 用户点了“不用记” | 不再出现，可以在概念详情里恢复 |

- “要学”“不用记”是用户决定，写入 `mastery_event`（`track`、`dismiss`），只追加，以最新一条为准；“已懂”和“恢复”分别沿用用户改等级事件和“要学”。作用为“提到”的概念不进待整理。
- 表态的主要时机在阅读页：导读的概念列表和读后卡片里，每个概念旁有“要学 / 已懂 / 不用记”；全局检索结果和阅读页的术语浮层里可以点“要学”。知识库的“待整理”收的是读的时候没处理的。
- **合并候选**：疑似同一概念写入 `concept_merge_candidate`，有两个来源。`model`：生成导读时由模型提议。`rule`：登记概念时由 `domain` 的纯函数算出宽松键（去掉末尾括号里的缩写、连字符与空格互换、去掉词尾复数 s），与已有概念相同的写入候选；带括号缩写的全称与另一个概念的名称恰好等于该缩写时同样写入。只产生候选，不自动合并；知识库页只显示至少一方在个人知识库里的候选。

**掌握程度**：系统评价，用户可以改。

| 等级 | 怎么达到 |
|---|---|
| 没见过 | 默认 |
| 见过 | 含该概念的论文处于在读或已读；待读、已放弃不算；当前导读排除该篇自身 |
| 能解释 | 用户写的回答经评价，对该概念的解释正确 |
| 能应用 | 对比题或迁移题回答正确，或复习中多次记得 |

- 读取时由 `domain` 中的纯函数使用当前规则从 `mastery_event` 计算 `mastery_state`。数据库只存评价事实和自评，规则改变后下一次读取零费用重算。用户修改优先，修改本身也是一条事件。
- 打开讲解、读过论文本身只能把概念记为“见过”。只有用户自己写出来、经过评价的内容，或用户直接改等级，才能提高到“能解释”及以上；复习自评不能单独把概念升到“能解释”。
- 掌握程度四级保留，导读按它定制；知识库页不显示“没见过”的概念。

**个性化导读**（LLM 任务 `guide`）：打开论文时，对这篇的关键概念按掌握程度分别处理。

| 掌握程度 | 导读怎么写 |
|---|---|
| 没见过 | 完整讲解，优先用论文自己的定义；用用户已掌握的最相近概念做类比，并说明类比在哪里失效 |
| 见过 | 一句提醒，加上和相近概念的对比 |
| 能解释、能应用 | 一句带过，引用用户自己写过的话作锚点；或者直接跳过 |

- 输入：这篇的提取结果和背景卡；关键概念各自的掌握程度；用户对这些概念写过的回答（原话片段）；论文间记忆给出的已核实关系和用户在那些论文上写过的笔记（第 12.9 节）。只发送这篇论文涉及的概念，不发整个知识库。
- 读者显式确认生成后，导读和引导问题排队生成并缓存在 `explanation`（`kind = guide`）。指纹包含“相关概念的掌握状态”。知识库变化后不自动重新生成，再次打开时提示“你的知识库已更新，要不要重新生成”。
- 知识库为空（新用户）时退化为通用导读。首次向导可以让用户勾选熟悉的概念，作为初始的修改事件。

**3 个引导问题和回答卡片**

| 问题 | 考什么 | 知识库为空时 |
|---|---|---|
| 理解 | 用自己的话说出本文的核心机制 | 不变 |
| 对比 | 和用户已掌握的概念或读过的论文相比，异同在哪里 | 改为和论文里的已有方法比较 |
| 迁移 | 能不能用到自己课题的某个研究目标上，怎么用 | 没有研究画像时，改为“换一个场景还成立吗” |

- 问题在读前展示，作为阅读重点；同时挂在对应章节的开头。
- 每个问题一张回答卡片，**先写后看**：用户写一到三句话，提交后才显示评价（LLM 任务 `evaluate`）和参考答案。评价按问题针对的每个概念给出：对、漏、理解偏了，每条附原文引用，引用必须通过 `verify_quote`，没通过的不显示为原话。
- 用户可以跳过任何一题，可以修改回答（修订只追加），可以把评价标为“有误”（写入 `feedback`），可以直接改掌握程度。
- 回答卡片同时出现在读后卡片（第 9.4 节）里，标明是用户写的。

**复习**：与掌握等级解耦，调度单位是概念。

- 概念进入“在学”或“已掌握”就进入复习计划，不要求先到“能解释”；“不用记”的概念退出计划。
- 下次复习时间由纯函数根据复习记录算出，固定阶梯（1、3、7、14、30 天）：记得进一档，模糊停在原档，忘了回到第一档；忘了不降级。在“能解释”上累计记得达到次数后升到“能应用”。复习事件保留评分和时间，换算法只改纯函数，零费用重算。
- 自评三档的含义写在界面上：记得 = 不看参照能说全；模糊 = 想起来了但不完整或很吃力；忘了 = 说不出来。自评不调用模型；看参照时先保存回忆，点击带费用提示的“帮我看看”才排队 `evaluate`，或由用户直接改等级。复习回忆和导读回答共用只追加的回答卡片、评价与预算；辨认题保存实际遮词题面，答对不等于能解释，也不作为理解锚点。评价改变到期日后，本次未自评的回忆仍恢复；自评按本次回忆幂等去重（[ADR 0023](adr/0023-learning-evidence-and-review-recall.md)）。
- **到期队列**由纯函数从掌握状态、当天已有的复习事件和两个上限算出：逾期最久的在前；从未复习过的概念受每日新概念上限限制；每次会话另有上限。两个上限写进 `MasteryPolicy`，计入 `policy_hash`。
- **出题形式**由纯函数按概念现有的材料和已复习次数轮换，不调用模型：

| 形式 | 需要的材料 | 提示 | 参照 |
|---|---|---|---|
| 重答 | 用户写过的回答卡片 | 当时的引导问题 | 用户当时写的话（评价为理解偏了的标明），加评价 |
| 解释 | 无 | “用自己的话说说 X 是什么” | 按顺序取第一个有的：用户判对的回答 → 作者原文定义 → 导读里的讲解（标“模型生成”）→ 只给原文页码链接 |
| 辨认 | 核验过的作者定义，且定义里含术语本身 | 遮住术语的定义原文 | 术语和完整定义 |

- 每张复习卡都有“回到原文”的链接。
- 主题周报的“回顾”从到期概念中抽取（第 13.2 节）。

**知识库页**（第 12.8 节）：

- 顶部复习条：到期数和一个主按钮，直接进入复习会话；没有到期时显示下次复习的时间；没有任何在学概念时提示从待整理里挑。
- “概念”“笔记”两个标签。“概念”下依次是：
  - **待整理**：按论文分组，最近读的在前，每篇最多显示 8 个，核心在前置之前；每个概念一行名称、译名、类型和一句核验过的作者定义（没有就不显示定义），旁边“要学 / 已懂 / 不用记”；整篇可以“其余都不用记”。不要求清空，为空时整块不显示。
  - **我的概念**：在学和已掌握的概念（有“不用记”的概念时可以按状态筛出并在详情里恢复），每个一张小卡：名称、译名、一句话（优先用户自己写的，其次作者定义）、状态、下次复习。分组：最近（按最后一次接触，按周分段）、按论文（跨论文的概念出现在每篇之下）、按类型；其余分组只出现一次并标出篇数。可以检索。
  - **概念详情**：各篇论文对它的定义并排对照；用户写过的话；相关概念（前置、相似、对比，列表形式）；出现的论文和页码；复习记录；改等级、不用记（或恢复）、合并。
- 计数和分页由服务端给出，前端不把一页的长度当总数。

**复习会话**：独立路由、全屏，一次一个概念：提示 → 写回忆（可以不写）→ 揭示参照 → 自评。空格揭示，数字键自评。每次自评立即落库，中途退出不丢进度，再次进入从剩下的开始。会话里可以“回到原文”“已懂”“不再复习这个”。结束时给小结：各档数量、明天有几个。

**边界**

- 模型从不写入用户的回答；作者原文、模型生成、用户写的三种内容在知识库页同样分开显示（第 12.1 节）。
- 概念关系（`concept_link`）由模型在生成导读时提议，附依据；用户可以确认或删除，不作为评价掌握程度的依据。
- 不引入向量数据库（第 16 节）：概念匹配靠别名、宽松键规则和模型提议，检索靠 FTS5 与存在 SQLite 里的本地向量（第 12.9 节）。
- 不做全局概念关系图、模型聚类主题、FSRS、连续打卡和热力图（第 16 节）。

### 12.8 页面结构与入口

领读器的页面按用户要做的三件事组织，不按流水线的阶段组织（[ADR 0009](adr/0009-survey-read-retain.md)）。

**常驻导航**：

| 入口 | 回答的问题 | 内容 |
|---|---|---|
| 今天（首页） | 现在该做什么 | 顶部是课题调研（每个启用课题的调研状态和一个主操作：开始调研、进度、结果入口；没有课题时“调研一个课题”，[ADR 0015](adr/0015-survey-speed-and-entry.md)）；然后是继续读（在读的论文和读到的位置）、今日复习（到期数和一个按钮，直接进入复习会话）、新推荐（合并历史推送与当前启用课题达到推荐等级的论文，按当前课题阅读价值分降序，同分按最近推荐时间及论文编号稳定排序，缺当前评分排末。课题独立排名，首页每篇取最高分，先过滤已有阅读状态再分页）；待读超期的必读论文置顶（第 13.1 节） |
| 课题 | 这个方向有什么，我覆盖到哪里了 | 每个研究画像一页：调研进度和覆盖度、阅读路线、课题地图、对比表、综述骨架（第 7.5、14 节）、研究台面（第 12.10 节）；检索式、术语表、评分准则、推送频率在这里编辑 |
| 文库 | 我读过什么、存了什么 | 所有有阅读状态或笔记的论文，按在读、待读、已读、放弃和课题筛选 |
| 知识库 | 我懂了什么 | 个人知识库（第 12.7 节）：顶部复习条，“概念”标签下是待整理和我的概念，“笔记”标签是全部笔记和高亮的汇总；复习会话是独立的全屏路由，从这里和首页进入 |
| 设置 | — | 模型和花费、学术数据源、期刊分级与影响因子导入、本地向量、语言、渠道、Zotero、本机 agent、数据目录和导出 |

导航上另有两个常驻操作：添加论文、全局检索。右侧是常驻助手栏，所有页面（含领读器）同一位置、同一开关；全库问答会话、读过的论文和笔记都从这里进入，领读器内可切到本篇问答（[ADR 0026](adr/0026-venue-metrics-browser-fulltext-and-workspace.md)）。主内容区最宽 1200px，左右两栏各自开关。

**调研进度的呈现**（[ADR 0016](adr/0016-survey-stage-3d.md)）：一个课题的调研始终在一张卡片里推进：检索来源（预览，不调用模型）→ 确认费用 → 逐阶段执行。进行中或预览检索中不显示“还没有调研过”的空状态。

- 卡片里是一个三维流水线舞台：并排的车道数等于后端并发数；每张卡片代表若干篇论文，堆在相邻两道闸门之间，失败的单独放；当前阶段的闸门亮起，每条忙碌的车道有一张卡片悬在闸门里，调用模型的阶段有扫描光；没有进入下一阶段的卡片沉在原地那一摞的底部并变暗。
- 舞台只画调研状态接口 `progress` 里的任务计数，不在阶段之间推算，不编造单篇分数。计数到画面的换算和动画推进都是纯函数，有单元测试；three.js 只负责绘制，按需加载。渲染模块独立于主入口构建，防止无关页面改动使旧标签页的舞台资源失效。资源下载失败时提供刷新入口。
- 舞台对读屏隐藏。步骤列表、进度条和文字说明是可访问性的依据，在 WebGL 不可用时独立工作；系统设置“减少动态效果”时舞台只画静止画面。
- 首页“课题调研”一行只用文字和细进度条，不放舞台。
- 舞台下方是“论文流”（[ADR 0021](adr/0021-survey-paper-progress-and-fulltext-status.md)）：`progress.papers` 给出本轮每篇候选走到的阶段、状态、未通过理由、全文来源和分数，按阶段筛选，正在处理的置顶；点一行看该篇的阶段轨迹，已取全文的可直接打开。点舞台下方的步骤时列表筛到停在这一步的论文。“正在处理”来自常驻服务进程内的活动记录，不落库。
- 检索回执主视图按发表载体汇总本轮候选，按 API 的明细折叠在“检索细节”里（[ADR 0026](adr/0026-venue-metrics-browser-fulltext-and-workspace.md)）。全文来源条按提供方列出本轮取到全文的篇数。后台全文提供方的等待任务在 `progress.attention` 中提示，重试只把等待任务改为立即到期。当前浏览器下载不占用调研任务队列；补入 PDF 后更新原论文的状态。

**添加论文**：任何页面都能用，也可以把 PDF 拖进窗口。

- 接受 DOI、arXiv 编号、包含这些标识符的链接和 PDF 文件。写入 `inbox`，由事实层流程处理（去重合并、取全文、解析、提取），按用户主动操作排在后台任务之前（第 15.2 节）。
- PDF 书目由本机后端读取内嵌元数据和首页文字，按可信标识符查询信号源。缺少来源确认时保留内嵌书目或文件名并标明“元数据待补”。用户修正另存只追加的 `paper_correction` 并用于显示和个人导出，事实层、索引、嵌入和问答使用文库事实。详见 [PDF 书目识别](SOURCES.md#上传-pdf-的书目识别) 和 [ADR 0011](adr/0011-user-metadata-corrections.md)。
- 上传的 PDF 做与下载相同的大小和文件头校验，`license_basis` 记为 `user_supplied`。
- PDF 存好就能在原版视图打开；解析、讲解、译文完成后陆续出现，界面显示各自的进度。
- 不要求有研究画像。有启用的画像时照常初筛和评估；没有时只走事实层，读后卡片里“和我课题的关系”留空。

**全局检索**：一个搜索框，用 FTS5 查论文（标题、摘要、已归档全文）、笔记和高亮、回答卡片、问答、概念。结果按类型分组，每条跳到原文位置。

搜索文字执行合同：`memory_fts` 保留原有八列及原文 `title/text`，原文列不参与分词，另用 `search_title/search_text` 保存按 `NFKC → casefold → 空白压缩` 生成的搜索副本，沿用 trigram。全局检索、概念、候选和问答对查询使用同一规范化；短词字面匹配也查搜索副本。BM25 仅对搜索标题和正文赋权四和一，其余列权重为零。返回内容、页码、作者身份、规范来源核验及冻结输入仍使用原文和既有来源版本，不把规范化偏移直接用于切原文；摘句保留真实连续原文，兼容字形展开及组合字符。

所有后续索引写入同事务维护搜索副本。确定性规范化函数由业务与迁移连接显式注册；普通 SQLite 工具仍可只读和备份，直接改写带索引触发器的规范表须注册该函数，否则写入失败，不允许静默生成不一致索引。旧库通过既有 `db upgrade` 重建索引，从旧八列逐值回填，保留全文块、空文档标记、行身份和来源版本；不读取归档，不访问模型或来源，不新增重建命令。降级恢复旧索引布局与触发器。备份升级演练比较业务表和 FTS 逻辑记录数，FTS 已知内部影子表不按物理行数判断丢失，另外核验索引完整性。

全局混合检索执行合同：保持 `/api/search` 原有参数、`hits` 字段与全库词法范围；已有来源种类、身份和原页保持。完成既有旧归档补索引后，以独立短事务固定五次 SELECT 读取最多 512 条原顺序词法候选及当前文库的论文、全文指针、最新提取和历史向量，事务外转换、投影与推理；其他四、八、十、十一及二十二次查询合同保持独立。查询结果对应本次一致快照，向量只补充当前文库的相关论文，不收窄全库 FTS。无检索词的查询不执行推理。

仅当模型已就绪且存在当前有效缓存时，使用同一生产者对查询执行一次本地临时推理，强制禁止下载；查询文字由原始输入执行 NFKC、空白压缩后按嵌入字符上限截取，不写入向量或任务。推理前后及融合返回前核对完整模型身份，批次数量、float32 维度、有限值及非零范数均须通过；关闭、缺依赖、资产未就绪、无当前缓存、投影损坏或推理失败时保持原词法结果的顺序及内容，并返回明确诊断。坏向量逐论文排除；向量快照无法转换时只使向量信号降级，不丢词法结果。不得访问外部来源、收费模型或隐式重嵌入论文。

初始融合协议为 `global-search-hybrid-v1`：三字以上词法命中用非正原始 BM25 的相反数除以候选池中的最大值；全部为零的短词命中取一。每条来源的词法分与论文级非负余弦各赋权一，求和后按总分降序、原 BM25 升序（缺席按零）、来源种类、论文 ID 和来源 ID 升序稳定排序，再按原 `limit` 截断。同一 `(kind,paper_id,id)` 合并最强信号；不同来源保持独立。论文向量只对 `kind=paper` 的元数据命中加分；正余弦但无词法命中的论文使用真实标题摘要、作者元数据身份和空页码新增结果，不把论文余弦转成某页、笔记或模型摘要的证据。响应另给模式、协议、查询及模型指纹、逐结果原始信号与贡献和有界诊断，既有前端可继续只读 `hits`。权重及候选上限作为版本化工程初值，真实案例校准另记实验；本段不引入新配置、表或迁移。

**个人数据导出**：`litgleaner export mine --out <目录>`，设置页有同一个操作。

- 每篇论文一个 Markdown 文件（元数据、读后卡片、回答卡片、笔记和高亮，带页码），个人知识库里（在学、已掌握）的每个概念一个 Markdown 文件，全部论文的 BibTeX 和 CSL-JSON。PDF 默认不导出，可以选择一并导出。
- 只导出，不读回，SQLite 仍是唯一真相（第 10.1 节）。作者原文、模型生成、用户写的三种内容在导出文件里同样分开标明。

**阅读页布局**：

- 正文优先。目录和侧栏可以分别折叠，状态按读者保存；窗口变窄时先收目录，再把侧栏收成抽屉；打开并排或双栏对照时自动收起两者。
- PDF 原版视图按纵向分配空间。补全信息等提示独占一行，PDF 容器使用正文可用宽度。
- 顶栏只放：返回、标题、原文与译文的切换、“显示”面板入口、帮助。视图切换、分面高亮、术语释义等开关放在“显示”面板里。
- 还没有提供的功能不放禁用的占位控件。
- 快捷键提示按操作系统显示修饰键。
- 界面文案不出现命令行；需要命令行才能完成的事，界面上要有等价操作。
- 空页面给出下一步：没有任何论文时，首页显示“读一篇论文”和“调研一个课题”两个入口（第 15.5 节）。

验收：在 1280×720 的窗口里（对应常见的 1366×768 屏幕，以及 1920×1080 屏幕放大到 150%）走查，顶栏不换行，阅读页全部功能可用。

### 12.9 论文间记忆

一篇论文进入文库后不是就不管了：以后读到与它相关的论文时，导读和问答会提起它，附双方原文和用户当时写的笔记（[ADR 0010](adr/0010-paper-memory.md)，调研见 [开源实现调研](experiments/2026-11-11-memory-open-source-survey.md)）。

**范围**：只在文库内建立关系，即有阅读状态、笔记或由用户添加的论文（第 12.8 节）。流水线发现的候选论文不参与。

**三部分记忆**：概念记忆（第 12.7 节）、论文关系（本节）、个人记忆（笔记、高亮、回答卡片、问答、读后卡片中用户写的部分）。都在 SQLite 里。

**事实关系**（零模型费用，论文进入文库时生成）：

| 信号 | 来源 |
|---|---|
| 直接引用：A 的参考文献对上了库内的 B，附引用句和意图 | `citation` |
| 文献耦合：A、B 引用了至少 k 篇相同文献；被至少 ⌈n/3⌉ 篇库内论文共同引用的文献视为重要前作 | `citation` |
| 共享核心概念 | `concept_occurrence` |
| 共享数据集、方法类别（归一化名称） | `extraction.datasets`、`extraction.method` |
| 提到了但没有关联：笔记或正文里出现库内论文的短标题、方法名 | `paper_mention`（FTS5 匹配） |
| 内容相近 | `paper_embedding` 的余弦相似度 |
| 文本相近 | `memory_fts` 的 BM25 |

事实关系提供只读查询 `/api/papers/{paper_id}/memory-facts`：仅接受文库内论文，返回其与其他文库论文之间的双向引用、共同参考文献、共享核心概念和按归一化名称精确匹配的数据集及方法，保留各侧来源与原文位置。引用按唯一精确别名动态关联；共同参考文献按同一目标去重，多来源证据不增加共同目标数，歧义标识符不参与连边。共同目标可以尚未进入文库；关系两端始终属于文库。结果稳定分页，返回完整总数；共同目标数是原始信号，是否达到文献耦合阈值由下述策略决定。

引用身份核验先完成全库别名的最终归并，再生成直接边、共同目标和重要前作。跨记录别名链最终连接多个已知论文 ID 时，该组未保存目标 ID 的条目均不参与连边或计票；唯一目标的传递关联保留。已保存的显式目标 ID 独立作为事实，不借其原始别名桥接其他目标，也不因动态别名组歧义而被擦除，仍按各自 ID 参与直接边和共同目标。各投影使用同一最终接受结果，逐来源保留全部原始证据及其输入顺序，不改写数据库引文。

查询复用最新提取，不回退旧版本。提取输入必须对应当前文档、切分、语言和预算，已配置的生产者指纹也须匹配；未配置模型时保留可核对输入的已有事实并注明生产者未完整核验。共享核心概念还须与该提取的输入、生产者指纹及当前核心名称、位置对应，名称沿用已登记的概念别名；定义未核验不补造定义。数据集和方法只使用已核验字段，名称仅统一 Unicode、大小写与空白，不猜缩写或同义词。缺少或过期证据单独说明，不阻断原始引文关系。查询读取一致批量快照，不写库、不加载模型、不联网、不重新提取。

重要前作提供全文库只读查询 `/api/memory/important-works`：`n` 为同一快照中全部当前文库论文数，包含尚无引文的论文；门槛为 `⌈n/3⌉`，空文库门槛为零且结果为空。每个唯一精确目标按不同引用论文计票，多来源、多位置与重复别名不加票；同一论文引用自身不计票，不同论文即使作者相同仍各计一票。目标可以尚未入库，沿用事实查询的全库别名归并和歧义排除规则，不按标题猜测。返回文库规模、门槛、每个目标的不同引用论文数，以及逐篇的阅读状态和全部来源证据。结果按引用论文数降序、精确目标身份升序稳定分页，并返回分页前总数。复用事实查询的八次一致读取，在事务外计算，不产生持久化结果、模型费用或外部请求；文库与引文变化在下次读取时生效。

**候选打分**：`domain` 中的纯函数对上表信号加权求和，权重、每篇核实的对数 N（默认 5）、阈值写在 `config/memory.yaml`，计入 `policy_hash`。改权重只重排候选，零费用。

候选策略放在 `memory.yaml` 的 `candidates`：默认权重为直接引用 6、带方法/扩展意图及非空引用句 5、共同参考文献 4、共享核心概念 4、共享方法 4、余弦 3、共享数据集 2、文本检索 1；共同参考文献至少 2 篇，余弦至少 0.5，总分至少 0.5，每篇最多 5 个候选。这些是可调整的初始策略，真实案例校准另记实验。除余弦和文本检索外，各项只计是否命中；双向引用、多个概念、多来源和多位置不重复抬高同一项。共同参考文献沿唯一目标去重后判断门槛。余弦使用原始非负分数，文本分数使用每篇最强有效 BM25 的相反数，除以本次全部有效命中中的最大值；缺席、无效或未过单项门槛时该项为零。策略参数及算法协议版本共同决定 `policy_hash`，分项值、权重和贡献都保留。

只读 `/api/papers/{paper_id}/memory-candidates` 合并全部文库事实、当前有效向量和已有 FTS 的命中并集，按总分降序、论文 ID 升序返回；只保留正分且达到总分门槛的候选。默认返回策略规定的 N，接口的 `limit` 只能进一步缩小数量，另返回截断前总数。候选保留双方事实、实际向量输入指纹及 FTS 来源、位置、版本和原始 BM25，不能据此宣称语义关系。缺少模型或有效提取时，其他信号仍独立可用。

候选读取使用独立一致快照：原事实八次查询，再读取文库向量及 FTS 命中，共十次 SELECT；原事实和向量接口的窄快照合同保持不变。FTS 查询仅取本篇标题与摘要的前 8192 字符，统一 Unicode、大小写与空白，按顺序提取最多 32 个不同检索词（可配置为 1–64）：三字以上的普通词按整词，连续中日韩文字按三字窗口，常见英文虚词及不足三字的词不参与；各词按字面值做 OR 召回。匹配只使用 `paper/fulltext/extraction`，不把用户笔记、问答或概念条目当作论文正文；全文须对应当前文档指针，提取须对应当前最大 ID 且通过事实查询同一输入和生产者护栏。每篇每种来源只保留最强命中，归一化在失效项排除后执行。查询与索引搜索副本按第 12.8 节同一协议规范化，原文字形及来源版本保持。没有索引时文本信号缺席；GET 不补索引、不读归档、不加载 SDK、不排队、不执行 `relate`。首次入库的自动处理、提及和语义核实由相应流程组合。

**判断关系**：LLM 任务 `relate` 只核实打分最高的 N 对，不负责发现。

- 输入：双方提取结果的 `problem`、`approach`、`method`、`claims` 片段和引用句，论文内容按不可信数据包裹。
- 输出（JSON Schema）：每对一种关系或“无关”：`extends`、`uses_method_of`、`compares_with`、`contradicts`、`similar_approach`、`same_problem`。每条必须有双方原文引用，经 `verify_quote` 逐字核对，对不上的整条丢弃。
- 写入 `paper_relation`。新证据推翻旧判断时旧记录标 `superseded_by`，不删除。用户可以确认、删除、改类型，写入 `feedback`。
- 只比较新进入文库的论文和已有的文库论文，不反向重算旧论文之间的关系；受 `relate` 预算限制，用完时推迟。历史回填用 `litgleaner memory backfill`，先给出对数和预计费用。
- 没有配置模型时只显示事实关系。

执行采用耐久的首次入库记录 `memory_admission`、只追加的核实批次 `relate_batch` 和 `paper_relation`。入库记录与添加、首次阅读状态或首条批注同一事务登记，并入按需队列；记录的递增序号确定此前已入库的对端范围，不靠同秒时间猜顺序。迁移为既有文库登记基线，不产生任务；退出后再入不自动重算。打开论文使用明确的写操作，GET 保持只读；渠道“加入外部文献库”和领读器“稍后读”是独立操作。首次入库时缺少 `relate` 路由会冻结这一事实，本次只处理本地事实，之后配模型不补算这些旧事件。

入库处理只为本次新论文准备事实、参考文献及已就绪的本地向量，不重算旧对端、不自动下载嵌入模型。等待本地获取、解析和提取使用 `WaitingForWork`；前置已终止或没有可核实原文则明确结束并保留理由。事件冻结策略、语言、提取和核实生产者及输入预算的配置身份；执行前改变则停止旧工作。候选在前置就绪后从仍在文库且序号更早的论文中排序，随后冻结实际发送内容；新入库论文不扩张已有批次。仅有笔记的论文也可触发首次入库，但用户笔记不发送给 `relate`。

`memory.yaml` 的 `relate.token_budget` 默认 8000（含完整系统提示、清洗后的 JSON 与隔离包装），每对及每侧均有连续原文片段上限；整对放不下就省略，不发送半对。默认 `relate` 路由每日额外限额为 0.2 美元，可沿第 15.2 节修改或显式清除。一次调用核实最多策略规定的 N 对；估费按价目表与实际输入、每对预计输出计算，标明经验估计。无候选、无关、缺失返回或全部引用未通过也保存批次完成凭据，重试复用，不再次收费。

模型只可选择输入中的一对并给一种关系或“无关”。`extends`、`uses_method_of`、`compares_with` 的 `paper_a` 是动作发出方，`paper_b` 是被扩展、被使用或被比较方；`contradicts`、`similar_approach`、`same_problem` 按论文 ID 规范化双端顺序。双方分别验证真实论文身份、零基页码、当前文档原页、实际发送的连续片段及清洗后的完整消息；页标记、元数据、未发送尾部和另一篇的同页文本均不能充当引文。任一侧失败整条丢弃；无关或未核验输出不能推翻已有有效判断。

核实批次按完整输入与生产者精确缓存，保留实际来源指纹、模型、费用 scope、遗漏及校验警告。关系证据和判断内容冻结，只允许状态及替代指针变化；新核验通过的判断取代同一双端的旧模型判断时，旧记录改为 `superseded` 并指向新关系，整个批次与关系变更同事务保存。没有新有效判断则只保存批次。关系两端必须不同且均在文库，身份歧义不连边。只读列表区分当前、过期和无法完整核验，保留历史；变化只提示，不自动核实。

统一 `stale` 同时核验全部关系和批次历史：与问答来源核验共用含当前有效批注、回答卡片和有效画布、节点、连线的二十二组结果，同一短事务固定二十二次 SELECT，离开事务后复用来源元数据指纹和按文档归档缓存的原文核验，不逐条查询。用户决定的类型不因模型配置变化失效；原文或提取变化仍明确提示。首次入库台账不属于模型派生物，不因配置变化回填。

用户确认、删除和改类型写入带 `relation_id` 及动作数据的追加式 `feedback`，与关系状态在同一事务完成，按请求 ID 幂等；改类型追加用户来源的新判断，保留原模型证据并替代旧记录。用户已决定的双端不会被后续自动模型覆盖，显式回填也说明并跳过；历史删除可由明确确认恢复。原推荐卡片只读取保存/忽略动作，关系反馈不影响待保存或卡片状态。

显式 `litgleaner memory backfill` 默认只预览整个文库的待核实对数、遗漏、精确缓存与预计费用；执行必须携带当前预览指纹并重新核对，按新入库的同一冻结和核验流程排队，不能把旧事件转成自动任务。API 提供等价的预览、确认、状态、历史及反馈操作，沿用会话、Host/Origin 和 CSRF 保护。`memory_admit` 与 `relate` 进入同一按需执行器，由常驻服务或持共享运行锁的 CLI 消费；请求中不调用模型。

**本地向量**：端口 `Embedder`，默认适配器 `fastembed`，默认模型 `paraphrase-multilingual-MiniLM-L12-v2`（多语言，384 维）。

- 输入是标题、摘要和提取结果的 `problem`、`approach`；结果存 `paper_embedding`。文库几千篇以内在内存里逐个计算相似度，不建索引，不引入向量数据库。
- 模型第一次用到时下载并校验；未下载或在配置中关闭时，向量信号缺席，其余照常。
- 换模型产生新的 `embedder_version`，旧向量保留，`stale` 列出，`litgleaner memory reembed` 显式重算。
- 向量只用来产生候选和检索排序，不作为关系的依据。

本地向量的配置放在可选的 `config/memory.yaml`，默认启用本地适配器；没有依赖或模型缓存时，其余功能照常运行。组装层的参数与凭据辅助代码可放在同层 `bootstrap_args.py`，显式 `EMBEDDERS` 注册表仍在 `bootstrap.py`，嵌入适配器独立放在 `adapters/embeddings/`。启动、事实与缓存相似度列表、阅读摘要、`stale` 和命令默认预览均不加载模型、不下载文件；问答与用户发起的全局检索可按第 12.4、12.8 节使用已就绪资产执行有界临时查询推理，禁止下载或保存查询向量。命令行 `litgleaner memory reembed --execute` 与领读器设置页的显式向量重算接口（`POST /api/settings/embeddings/reembed`，受会话、Host/Origin、CSRF 与共享运行锁保护）首次实际计算时才允许下载模型。

重算默认预览整个文库的缓存命中、待算数量、模型、维度和本地就绪状态；显式执行持共享运行锁，仅计算缺少当前精确指纹的论文，分批推理，批内向量全部校验后在短事务中重新核对文库范围和输入，再按指纹追加，变化项跳过。已有向量不删除，失败后可重试并复用已保存批次。独立窄快照只读文库论文、最新提取、全文指针和历史向量；事实查询的批量合同保持不变。

输入按标题、摘要、`problem.text`、`approach.text` 顺序加固定字段标签，统一 Unicode 和空白，再按配置字符上限取连续前缀。提取须对应当前输入及可核验的生产者；缺少或过期的提取只退化为标题摘要，不补造字段。输入指纹包含实际传入嵌入器的文本和预处理协议版本；另保留提取 ID 作为出处，不因未使用的字段变化使向量失效。生产者指纹包含适配器协议、模型、维度、推理选项、运行库版本和模型资产清单的内容校验值。首次计算生成本地资产清单，后续计算核对文件内容；只读状态检查仅使用清单、文件状态和依赖元数据，不构造推理实例。

`paper_embedding` 同时保存配置指纹、实际输入文本、模型与维度、提取出处及创建时间，向量按小端 float32 保存。写入前、使用时分别核对维度、有限值及非零范数；损坏向量不参与相似度。统一 `stale` 保留全部历史向量，区分输入失配、配置或生产者变化与无法完整核验；本地模型未就绪不等同于历史输入过期。

只读 `/api/papers/{paper_id}/memory-similar` 返回当前文库内、同生产者和维度的有效向量余弦分数，按分数降序、论文 ID 升序稳定排序；未就绪或缺少当前向量时返回空信号及原因，不触发推理。候选加权、首次进入文库的自动计算和语义核实由候选及 `relate` 流程组合，不在 GET 中执行。

**个人记忆检索**：FTS5 虚表 `memory_fts` 收录笔记、高亮、回答卡片、问答、读后卡片中用户写的部分和每篇提取结果的摘要字段，每条保留出处（论文、页码、类型、作者原文 / 模型生成 / 用户写的）。全局检索（第 12.8 节）、导读和问答都用它；与向量相似度合并排序。

**什么时候提起**：

| 时机 | 内容 |
|---|---|
| 打开论文 | 导读顶部“和你读过的论文”：最多 3 条已核实的关系卡（类型、对方论文、双方原文、你在对方论文上写过的一句）；本文引用了你库里的哪几篇、哪几篇引用了本文 |
| 读到某段 | 引用指向库内论文时行内标出（第 12.2 节的引用标注），悬停显示对方标题、阅读状态、你的笔记摘句；概念出现处链到其他论文中的同一概念 |
| 边读边问 | 检索结果加入已核实关系、相关论文的提取结果、你的笔记（第 12.4 节） |
| 引导问题 | 对比题优先和已核实关系中的论文比较（第 12.7 节） |
| 回看旧论文 | 论文页和文库显示“后来读的 B 扩展了它” |

阅读记忆摘要执行合同：

- 只读 `/api/papers/{paper_id}/reading-memory` 为打开和回看提供同一来源投影；主论文须已进入文库。GET 不登记打开、不改阅读状态、不补事实、不调用生成模型、执行向量推理或访问来源；模型描述元数据只用于核对原关系配置。打开仍使用独立的明确写操作。
- 关系卡只使用业务状态为有效且当前证据完整可核验的记录，最多三条。用户决定优先，同优先级先展示反向 `extends`，再按关系创建时间和 ID 降序；按该确定顺序最多核验六十四个候选，过期、未知及省略均说明。未由用户决定的模型关系须能读取原批次全部已发送原文，缺失使该批次关系无法完整核验；用户决定沿原有豁免模型批次配置的合同，双侧来源仍须核验。保留关系方向、双侧指定页原文、原判断指纹与对方当前阅读状态；反向扩展沿原有方向展示，时间字段保留其真实含义，不以入库或更新时间补造首次阅读时间。
- 每个对方可带一条当前有效批注的用户正文摘句，优先最近更新的非空正文，再按 ID 降序。摘句取首个非空行内的连续前缀，最多二百四十字符，注明截断；保留规范批注 ID、版本和原有页码。作者高亮原文及模型回答不充作用户正文，用户未写正文时返回空来源。
- 双向引用按文库对端分组，保留全部原始引文证据、来源及对端阅读状态，按对端 ID 稳定分页并返回完整总数。身份与歧义处理复用事实查询的全库精确别名规则，排除自连及非文库对端；不把引用方向改写成语义判断。
- 独立一致快照复用事实查询的八组结果，并追加主论文相关关系、所需核实批次及当前有效用户批注，共十一组 SELECT。关系原核实批次使用到的文档指针同批读取；事务外转换和原页核验，同一归档至多读取一次，损坏只影响对应关系。原事实、候选及全历史过期快照合同保持独立；核验不逐记录补查。笔记编辑、删除、文库退出及关系反馈在下次查询反映，不缓存或重算派生结果。

- 提起的内容只来自事实和已核实的判断；模型不能凭空说“这和你读过的 X 类似”。
- 导读缓存的指纹包含相关关系和笔记的指纹；记忆变化后不自动重写导读，再次打开时提示可以重新生成。
- 研究画像作为常驻块进入导读和问答的提示词，其余记忆按需检索。模型不写入任何记忆表：写入只有事实层流程、`relate` 校验后的结果和用户操作三条路。

**验收与调参**：用真实论文案例集（每组 3–6 篇，已知关系，如 Transformer 与 BERT、LIME 与 SHAP）测已知关系的召回、错误关系数和每篇 `relate` 费用；权重、N、提示词按案例调整，记录在 `docs/experiments/`。

### 12.10 研究台面

研究者把一组文献摆在一张画布上，自己摘原文、写想法、画逻辑关系，把一个问题想清楚（[ADR 0035](adr/0035-research-canvas.md)）。画布是人的思考空间：正文只有作者原文和研究者写的内容，模型不主动生成任何东西。

**对象**：一个问题一张画布（`canvas`），挂在课题下，可以关联研究目标；一个课题可以有多张。

| 卡片 | 内容 | 来源 |
|---|---|---|
| 论文 | 研究者起的短名（可空）、标题、年份、载体、阅读状态 | 书目来自事实层，不显示提取或概括 |
| 摘句 | 作者原文、页码、`bbox`、来源（`fulltext` 或 `abstract`） | 研究者在领读器或速览里选中后摘入；保存前核对原文（`verify_quote`），对不上拒绝保存 |
| 想法 | 文字；种类：想法、疑问、空白、结论；疑问可标已回答；结论带“什么会让我改主意”和定下的日期 | 研究者写 |
| 区域 | 名称和矩形 | 研究者画，用来暂时归堆 |

**连线**由研究者画，七种关系：支持、反驳、导致、前提、举例（有方向），对比、相关（无方向）；可以写一句理由；反驳可以标已回应。同一画布内两张卡片之间同方向最多一条，不能连自己。连线两端是论文或摘句且两篇论文之间有 `citation` 时，界面注明“A 引用了 B”，这是唯一由系统补充的信息。

**推理检查**是 `domain` 的纯函数，零费用，只提示不改内容：结论顺着支持、导致、前提、举例、相关往回找不到任何论文或摘句；未回应的反驳；未回答的疑问；没有连线的想法。服务端在读取画布和每次修改后返回检查结果。推理链（选中卡片的全部上下游）是界面高亮。

**不做**：自动生成卡片、连线、分组、标签或总结；在画布上显示提取结果、导读或 `relate` 判断；自动布局。研究者在助手栏以“本画布”为范围主动提问时，回答留在助手栏。

**页面**：全屏工作区，和领读器同级，路由 `/canvases/{id}`。左侧论文架（本课题论文与文库论文，只列书目，拖到画布），中间画布，右侧速览（摘要原文、原文页面、本画布上与它相连的卡片），另有大纲视图按连线把画布展开成文字，作为读屏和窄屏下的等价视图。交互：平移、缩放、框选、撤销与重做、小地图、看全部；缩小时卡片只显示短名和前几行；从卡片的连接点拖到空白处新建想法并连上；键盘可完成新建、连线、改关系类型、删除和在卡片间移动。画布交互用 `@xyflow/react`，外观按界面规范（第 12.1 节）。

**数据**：`canvas`、`canvas_node`、`canvas_edge` 为用户层可修改记录，删除是软删除；删除卡片时连带软删除它的连线，并记录连带关系，撤销时一起恢复。想法和结论的文字修改另存只追加的 `canvas_note_revision`，用于回看判断怎么变。

**接口**（会话、Host/Origin 与 CSRF 保护同其他写接口）：

| 接口 | 作用 |
|---|---|
| `GET/POST /api/topics/{topic_id}/canvases` | 列出、新建画布 |
| `GET/PATCH/DELETE /api/canvases/{id}` | 读取（卡片、连线、论文书目、台面内引用、推理检查）、改问题和目标、删除 |
| `POST /api/canvases/{id}/nodes`、`PATCH/DELETE /api/canvas-nodes/{id}`、`POST /api/canvas-nodes/{id}/restore` | 卡片增删改与恢复 |
| `PUT /api/canvases/{id}/layout` | 一次保存多张卡片的位置和尺寸 |
| `POST /api/canvases/{id}/edges`、`PATCH/DELETE /api/canvas-edges/{id}`、`POST /api/canvas-edges/{id}/restore` | 连线增删改与恢复 |

想法、结论和连线理由属于用户写的内容，进入 `memory_fts`，出处标“你写的”；个人导出为每张画布导出按连线展开的 Markdown 和节点连线 JSON。

画布问答使用 `scope=canvas` 与 `canvas_id`，不接受论文选区或页码。候选限定在有效画布的论文与摘句关联论文内；`QASource.paper_id` 始终是真实论文 ID。想法、改主意条件和连线理由通过独立的 `canvas_notes` 清单进入同一 4000 token 预算，明确标为“[你写的]”，按实际发送记录冻结并在调用前、返回后及最终写锁复核，不把无论文归属的用户文字伪造成论文引文。新增未发送的记录不扩张旧问题。

## 13. 待读队列与主题周报

### 13.1 待读队列

- 来源以领读器为主：点「稍后读」或在卡片上点「稍后读」记为 `queued`；打开论文记为 `reading` 并保存读到的位置；读后卡片确认完成或手动标记记为 `read`；点「不感兴趣」记为 `dropped`。
- 开启 Zotero 同步时，写入的条目打上待读标签（默认「待读」）；用户在 Zotero 里改成已读标签（默认「已读」）时，`zotero` 信号源下次运行读到后同步为 `read`。标签名在配置里设置，不写死。
- 领读器首页按“在读 → 今日复习 → 新推荐”排列，待读超过 N 天的必读论文置顶提醒；完整的待读列表在文库（第 12.8 节）。

### 13.2 主题周报

`kind: review` 的路由每周生成一份，按主题分节：

1. **待读提醒**：`queued` 超过 N 天的必读论文。
2. **本周进展**：只汇总本周已推送或已读的论文，按研究目标分组，说明新出现了什么方法、结论或数据集。
3. **回顾**：从知识库中到期复习的概念里抽几个，附上用户自己当时的回答和出处论文，提醒去领读器复习（第 12.7 节）；知识库为空时，从已读论文中抽 2–3 篇重现读后卡片的要点。

- 进展部分由 LLM 生成，输入只包含这些论文的提取结果和证据。每条陈述必须引用输入中的论文编号，代码校验编号存在于输入集合，不存在的陈述丢弃。
- 周报本身也是不可变的 Digest，走同样的渲染、发布和不重复推送规则。

## 14. 方法对比表与引用导出

```bash
litgleaner export table --topic example-topic --format md|csv [--tier must_read,digest] [--only-read|--read-only]
litgleaner export refs  --topic example-topic --format bibtex|csl-json|gbt7714 [--only-read|--read-only]
litgleaner export outline --topic example-topic   # 综述骨架
```

- **对比表**：每行一篇论文，列为方法、数据集、指标与结果、代码是否公开、阅读价值分、对应目标。每个单元格来自 `extraction`，可附页码；`unverified` 的内容标注出来。
- **引用导出**：只用信号源写入的元数据和标识符，LLM 不参与。只导出有 DOI 或 arXiv 编号的论文；缺少标识符的单独列出，标为“需要人工核对”。
- **综述骨架**：按研究目标或方法类别把已读论文分组成提纲，每组附对比表和可核验引用，并列出“研究空白候选”（对比表中没有被覆盖的方法与数据组合等），每条都指向具体论文。**不生成成段正文**。
- 对比表、引用、综述骨架都可以在领读器里查看和导出。
- 对比表和引用导出不花费 LLM 费用；综述骨架的分组说明由 LLM 生成，按需执行。
- **综述骨架执行合同**：使用独立 `outline` 任务，先只读预览，再由用户确认固定输入并排队。范围为当前画像下相关且已读的论文；只使用已有提取，不补抓全文。模型仅返回短组名、短说明、论文编号及有编号依据的覆盖缺口候选；代码检查实际发送的论文编号和研究目标编号，附上由原始元数据生成的引用与由提取生成的对比表。缺少提取内容不构成研究空白证据；候选只描述当前已读输入集合的覆盖缺口。
- 结果以 `topic_outline` 只追加保存，带画像、实际发送输入、来源与生产者指纹；同时保存实际输入、预算遗漏和未分组编号，以及生成时的表格与来源引用附件。模型、提示词、阅读语言、预算或已发送来源改变时标记过期，不自动重做；新增已读论文单独提示。历史结果不随来源后续更新而被改写，相同输入与生产者重复确认复用缓存。

## 15. 运行与 LLM

### 15.1 任务调度

- 用 SQLite 的 `job` 表做任务队列，每个阶段自己定义幂等键。重复运行不会重复处理，也不会重复收费。
- 阶段顺序：discover → triage → acquire → parse → extract → assess → score → archive → select → publish → library。所有阶段都能单独运行：`litgleaner run --stage <name>`。
- 领读器的讲解、翻译、问答和双语 PDF 导出是按需任务，由用户操作触发，走同一个任务队列和预算。单段翻译在请求里即时执行并流式返回，照常检查预算、记录费用（[ADR 0004](adr/0004-streaming-translation.md)）。
- 课题调研（第 7.5 节）和用户添加的论文（第 12.8 节）同样是用户触发的任务，走同一个队列和预算；添加的论文排在后台任务之前。
- 历史重提取（第 9.4 节）使用独立按需阶段 `reextract`，只消费显式确认的冻结任务，沿用 `extract` 模型路由和预算；不自动规划历史，也不恢复全文状态。
- 同一时间只允许一个后台流程运行（`database.lock` 文件锁），定时任务重叠时后者直接退出。常驻服务把交互式按需阶段（`ask`、`guide`、`evaluate`、`topic_draft`、`topic_map`、`outline`、`principle`）放在独立的交互通道（`interactive.lock`）中消费，避免问答或导读被长时调研、整篇翻译或定时流水线阻塞；两次定时运行之间只消费批量按需阶段与用户新添加论文的取文/解析/提取，不提前触发全量日常抓取。命令行 `litgleaner run` 同时获取两把锁，保证跨进程互斥。
- 阶段内并发（[ADR 0015](adr/0015-survey-speed-and-entry.md)）：以等待外部服务为主的阶段（triage、acquire、parse、extract、assess）同时处理最多 `jobs.concurrency` 个任务（默认 4，1 为串行）；只有 `process` 在工作线程执行，队列状态写入在调度线程逐个提交。同一来源的最小请求间隔对所有线程生效。
- 调研优先：有进行中的调研时，定时流程的日常初筛到评分阶段让路，检索、推送以及用户主动添加论文（`inbox`）的全文获取、解析与提取照常。常驻服务在课题查看和每轮定时调度前重读磁盘上的 `config/topics/`，外部编辑或新建的课题无需重启进程即可生效。
- HTTP 429 先在请求内按 `Retry-After` 等待重试，最多 2 次、单次不超过 30 秒，仍失败才抛 `RateLimited` 由调度推迟。
- 写入集中在常驻服务进程：流水线、渠道监听、领读器都在这个进程里，按任务排队执行，事务保持短小；多表写事务用 `atomic()`（`BEGIN IMMEDIATE`）提前排他判重，只读一致性快照用 `read_snapshot()`（WAL 延迟读快照），使 HTTP 读取、全局检索和过期核验不阻塞并发写入。命令行操作同样先取文件锁。
- `Deferred`（额度用完、外部任务仍在处理、Zotero 没开）推迟到指定时间再试，不计失败次数。
- 失败按指数退避重试，超过次数进入死信。`AuthFailed`、`SchemaChanged` 重试也不会成功，直接进入死信。有失败时 `litgleaner run` 退出码为 1。
- 解析或提取彻底失败时，论文退回按摘要评估并标记为临时分，不会从系统里消失。
- 安装版由常驻服务按配置的时间运行流水线；启动时发现错过了运行时间就补跑一次。服务器部署也可以由 cron 调用 `litgleaner run`。

### 15.2 LLM

- 按任务配置模型，`providers` 定义怎么连（协议、地址、密钥、价格），`tasks` 定义哪个任务用哪个模型：

```yaml
tasks:
  triage:      { provider: main, model: CHEAP_MODEL,  prompt: triage }
  extract:     { provider: main, model: STRONG_MODEL, prompt: extract }
  assess:      { provider: main, model: STRONG_MODEL, prompt: assess }
  topic_draft: { provider: main, model: STRONG_MODEL, prompt: topic_draft }
  profile:     { provider: main, model: STRONG_MODEL, prompt: profile }     # 从上传文档推断研究画像（第 7.2 节）
  map:         { provider: main, model: STRONG_MODEL, prompt: map }         # 课题地图（第 7.5 节）
  outline:     { provider: main, model: STRONG_MODEL, prompt: outline }     # 已读论文综述骨架（第 14 节）
  review:      { provider: main, model: STRONG_MODEL, prompt: review }
  explain:     { provider: main, model: STRONG_MODEL, prompt: explain }     # 背景卡、章节导读、前置阅读
  translate:   { provider: main, model: CHEAP_MODEL,  prompt: translate }
  principle:   { provider: main, model: STRONG_MODEL, prompt: principle }    # 功能开关默认关闭
  ask:         { provider: main, model: STRONG_MODEL, prompt: ask }
  guide:       { provider: main, model: STRONG_MODEL, prompt: guide }       # 个性化导读和 3 个引导问题（第 12.7 节）
  evaluate:    { provider: main, model: STRONG_MODEL, prompt: evaluate }    # 评价用户的回答卡片
  relate:      { provider: main, model: CHEAP_MODEL,  prompt: relate, daily_budget_usd: 0.2 }      # 核实论文间关系（第 12.9 节）
budget:
  daily_usd: 2.0
  daily_tokens_unpriced: 2000000   # 价格未知的模型每日 token 上限（输入加输出），0 表示禁止调用
```

每个 `tasks.<task>` 可额外配置 `daily_budget_usd`，为非负有限数；省略或 `null` 表示仅受全局预算限制，`0` 暂停该任务的新调用。任务限额与全局限额同时生效，均沿 `llm_call` 按 UTC 自然日统计，包含已报告用量的失败响应；限额按任务名称聚合，不因更换模型或提供方而重置。调用开始前检查，单次响应可能使费用超过余额；不将未知费用当作已知费用，也不宣称预留了并发额度。

结构化输出校验失败时带上字段路径和规则（不带模型原文）再调用一次，修复前照常检查预算，两次调用都记账（[ADR 0015](adr/0015-survey-speed-and-entry.md)）。

任务预算耗尽抛出 `Deferred`，推迟到下一个 UTC 日界，不增加 attempts，也不受外部任务最长等待期限限制；其他任务仍可继续。预算和本地前置等待会在同一事务中清除外部连续等待的起点，恢复后的首次外部 `Deferred` 重新开始计时，真正连续的外部等待仍按原期限结束。全局预算耗尽或缺模型仍停止当前阶段，同时清除本轮剩余、属于所选范围且未被调研占用的任务的外部等待起点；不改变排定时间、失败次数或完成状态。结构化调用和流式调用使用同一规则；流式对象构造时预检，真正开始每次提供方请求前再次检查，预建或重复迭代不能绕过额度。HTTP 与 SSE 沿用 `budget_exceeded` 状态，任务预算错误同时保留任务名称。模型连接测试属于独立的 `configuration_test` 用量，只受已保存的全局预算限制，不消耗任一业务任务的限额。

**模型发现与未知价格**（[ADR 0013](adr/0013-model-discovery-and-unpriced-models.md)）：

- 用户填好协议、地址和密钥后，设置页调用各协议的列模型接口，模型名改为可搜索的下拉框（仍可手动输入）。列模型不计费、不写配置，失败时退回手动输入。
- 价格只从列模型响应里明确的价格字段读取（如聚合站返回的每 token 价格），不内置价格表、不猜测。读不到时价格为**未知**。
- `options.prices` 的条目可以缺失或为 `null`。价格未知的调用照常执行，`llm_call` 记录 token，费用记为未知，不当作 0；美元预算只统计已知费用，价格未知的调用按 `budget.daily_tokens_unpriced` 合计 token，超出后与美元预算耗尽同样推迟到下一个 UTC 日界。

模型设置返回每个任务的 `daily_budget_usd`；保存草稿可通过 `task_budgets_usd` 按已选任务设置限额。未出现的键保留该任务原限额，显式 `null` 清除任务限额，未选择任务的限额不允许修改；校验拒绝布尔、字符串、非有限数及负数。只改限额不改变输入或生产者指纹，不触发任何历史重算或模型请求。

> 当前落地：设置页自动发现本机 Agent，逐项启用/禁用并选择论文问答助手。首版通过 Claude Code / Codex 的原生非交互 CLI 接口实现，复用问答的论文、记忆来源及连续历史；停用后恢复 API 配置。以下 ACP 描述为原方案，协议、会话及计费记录修订以 [ADR 0018](adr/0018-local-agent-discovery.md) 为准。

- **本机 agent 提供方**（[ADR 0005](adr/0005-local-agent-first.md)）：协议 `acp`，预设 `codex`、`claude_code`、`deepseek_harness`，也可以自定义启动命令。它实现同一个 `LLM` 接口，流程和网关不感知它是 agent：
  - agent 只当模型用：不声明文件和终端能力，权限请求一律拒绝，在应用数据目录下的空目录里开会话，有只读模式时切到只读模式，不挂 MCP。实测表明这些措施挡不住 agent 自带的读文件工具（[ADR 0008](adr/0008-agent-for-ask-only.md)），接入前要另定补充措施。
  - 常驻服务为每个提供方保持一个预热的进程；每次调用新开会话、用完关闭；同一提供方串行执行。只支持一次性调用的 CLI 提前启动一个等待输入的备用进程。问答默认低思考强度（[ADR 0026](adr/0026-venue-metrics-browser-fulltext-and-workspace.md)）。
  - 不按 token 计价：价格记为 0，记录调用次数和估算 token，可以设每日调用上限。
  - 拾穗不安装 agent，只检测并提示安装和登录命令。
  - 只有 `ask`（边读边问）可以走 agent（[ADR 0008](adr/0008-agent-for-ask-only.md)）。其他任务（翻译、讲解、导读、评价回答和全部后台任务）由配置校验拒绝路由到 `acp`，用 API 提供方；没有配置 API 时，后台流水线的 LLM 阶段保持待处理，不报错。

```yaml
providers:
  my_codex:
    adapter: acp
    options: { preset: codex, max_calls_per_day: 200 }
tasks:
  ask: { provider: my_codex, model: default, prompt: ask }
```

- **ChatGPT 订阅提供方**（[ADR 0031](adr/0031-chatgpt-plan-and-magpie.md)）：协议 `openai_chatgpt_plan`。拾穗自己完成“Continue with ChatGPT”登录（OAuth + PKCE，环回回调），刷新令牌存入 `SecretStore`，用用户的订阅直接调用 Responses API。它是普通的模型接口，没有工具，不受 ADR 0008 对 agent 的限制：
  - 只接用户主动发起的任务：`ask`、`translate`、`guide`、`evaluate`、`draft`、`profile`、`map`、`outline`。`triage`、`extract`、`assess`、`relate` 由配置校验拒绝路由到它。
  - 价格未知，按未知价格的 token 上限和每日调用上限控制；额度用完时提示用户，并给出改用 API 的入口。
  - 不读取其他应用保存的凭据，不把订阅转给其他程序。
- **本机 Magpie**：检测到用户自己安装的 Magpie 网关时，设置页提供一键接入；它按普通的 OpenAI 兼容提供方处理，所有任务都可以用。

- 预算用完后 LLM 任务保持待处理，第二天继续，不计失败次数；积压时**优先处理最新发现的论文**。
- 领读器中用户主动发起的操作（翻译、提问、讲解）优先于后台任务；预算用完时提示用户，可以临时追加当天额度。
- 支持国内低价模型（OpenAI 兼容接口）；领读器设置页显示每篇论文和本月的花费。
- 输出必须通过 JSON Schema 校验，失败只重试有限次。例外：`translate` 输出流式纯文本，结束后由代码校验（[ADR 0004](adr/0004-streaming-translation.md)）。
- 可选协议 `StructuredStream.complete_stream` 流式给出结构化输出的文本增量，结束时由网关做与 `complete` 相同的校验、计费和预算检查；目前只有 `ask` 使用它显示草稿（[ADR 0019](adr/0019-chat-threads-and-streaming-draft.md)）。不实现它的适配器照常用 `complete`。
- 流式输出时，推理模型往往先思考很久才给出正文。适配器在收到思考内容时发出一次“思考中”事件（不带思考内容），界面据此显示状态，不让用户对着空白等待。
- `assess` 提示词根据当前 rubric 和研究画像动态生成，维度不写死。
- 输出语言是提示词的参数，取自配置的阅读语言，提示词文件里不写死（第 15.6 节）。
- **论文内容一律视为不可信数据**，用分隔标记包裹，提示词明确其中的指令无效。模型输出只允许填写固定字段，总分由代码计算，模型没有任何工具权限。

### 15.3 数据去向

拾穗不区分内容敏感程度，下表说明每类数据会发到哪里，供使用者自行判断：

| 数据 | 发往 | 何时 |
|---|---|---|
| 检索词、DOI、联系邮箱 | 已启用的信号源和全文来源 API | 发现、取全文 |
| PDF 文件 | MinerU 云端（使用 `mineru_cloud` 时） | 解析 |
| 标题、摘要、全文片段、研究画像、术语表 | `llm.yaml` 中配置的模型提供方 | 初筛、提取、评估、起草检索式、周报、领读器的讲解、翻译和问答 |
| 用户在领读器中的提问和选中内容 | 同上 | 边读边问 |
| 用户的回答卡片、知识库中相关概念的掌握程度和用户原话片段 | 同上 | 生成个性化导读、评价回答（第 12.7 节） |
| 两篇文库论文的提取片段和引用句；与本篇相关的用户笔记片段 | 同上 | 核实论文关系（`relate`）；导读和问答提起相关论文（第 12.9 节） |
| 无（向量在本机计算） | 只在首次使用时从模型仓库下载嵌入模型文件 | 本地向量（第 12.9 节） |
| 用户主动发起任务的输入（选择 ChatGPT 订阅时） | OpenAI | 问答、翻译、导读、评价回答、起草检索式等（[ADR 0031](adr/0031-chatgpt-plan-and-magpie.md)） |
| 边读边问的内容（`ask` 走本机 agent 时） | 用户本机的 agent（Codex、Claude Code、DeepSeek Harness 等），以及该 agent 使用的模型提供方 | 边读边问 |
| 原理动画的分镜（步骤说明、原文短引用） | 配置的图像模型提供方 | 用户开启并选择 `image_gif` 渲染时 |
| 卡片内容（标题、分数、理由、短引用） | 飞书等推送渠道 | 推送 |
| 条目、笔记、PDF | 本机 Zotero，不经过 zotero.org | 加入文献库 |
| Zotero 文库条目 | api.zotero.org（仅 Web 模式） | 读取收件箱和全文 |
| MCP 查询结果 | 调用它的 agent，以及该 agent 使用的模型提供方 | agent 查询 |

### 15.4 密钥

密钥通过 `SecretStore` 读取，配置文件里只存密钥名（`credentials_env`、`optional_env`）。启动时检查已启用组件所需的密钥，日志、界面和命令输出不显示密钥。

- 安装版：在向导或设置页填写，存入系统钥匙串；领读器只显示“已设置”和末四位。
- 命令行和服务器：从环境变量读取；服务器上存入权限为 600 的环境文件，不进 git。环境变量优先于钥匙串。
- Token 会过期：适配器收到认证失败时抛 `AuthFailed` 并告警，不计入重试。

### 15.5 发布与运行形态

**所有形态共用同一个服务和同一套前端**：常驻服务提供本地 HTTP 接口，领读器是网页。桌面应用和手机端只是换一种方式打开这个网页，不另写一套界面和业务逻辑。

| 形态 | 面向 | 内容 | 阶段 |
|---|---|---|---|
| 网页版 | 所有用户 | 常驻服务 + 系统浏览器；`litgleaner serve` 后在浏览器打开 | 已有 |
| 桌面应用（macOS、Windows） | 普通用户 | Electron 外壳 + 内置 Python 运行时、依赖和构建好的前端；双击启动常驻服务并在应用窗口里打开领读器（[ADR 0030](adr/0030-electron-desktop-app.md)） | 首发，两个平台都是一等支持 |
| Linux 桌面应用 | 普通用户 | 同上 | 随后 |
| `uv tool install litgleaner` | 会用命令行的用户 | `litgleaner serve` 启动同一个服务 | 已有 |
| 容器镜像 | 需要全天在线（飞书按钮随时可点）的用户 | 部署到服务器，通过 SSH 隧道或反向代理访问领读器 | 随后 |
| 手机端 | 想在手机上读的用户 | 访问电脑或服务器上的服务（见第 16 节的触发条件），界面响应式适配 | 以后 |

- **Windows 与 macOS 一等支持**：路径一律用 `pathlib`，不手拼分隔符；文件名和日志按 UTF-8 读写，不依赖系统代码页；子进程（本机 agent、解析器）按 Windows 方式启动 `.cmd` 包装，退出时结束整个进程树；CI 在 Windows 上跑测试。
- **桌面外壳只管窗口和进程**：启动和结束内置服务、打开窗口、单实例、托盘；业务逻辑都在服务里。安装版的根目录是系统应用数据目录，首次启动时把内置默认配置中用户会改的部分复制到 `<数据目录>/config`；`llm.yaml`、`sources.yaml` 两个基底和提示词随应用只读打包，每次从安装包读取，界面保存只写数据目录里的覆盖文件（[ADR 0030](adr/0030-electron-desktop-app.md)、[ADR 0036](adr/0036-installed-config-base-from-bundle.md)）。外壳用管道连接服务的标准输入，外壳退出或崩溃时服务随之停止（ADR 0036 第 5 条）。
- **前端不依赖桌面外壳的能力**：文件选择、打开外部链接、通知都走浏览器标准能力或本地接口，这样同一套前端在浏览器、桌面外壳和手机上都能用。前端偏好和进行中任务的编号存在服务里，不存浏览器本地存储，换端口、换浏览器都不丢（[ADR 0037](adr/0037-preferences-in-service.md)）。

- **常驻服务**（`service.py`）在一个进程里组合：领读器 HTTP 接口、定时调度、飞书长连接、任务执行器。可以在设置中开启登录时自动启动（macOS LaunchAgent、Windows 开机启动项、Linux systemd 用户服务）。
- **本地安全**：只监听 `127.0.0.1` 的随机端口；每次启动生成访问令牌，浏览器通过启动链接获得会话；检查 `Host` 和 `Origin` 头，防止 DNS 重绑定和跨站请求；改变状态的请求带 CSRF 令牌；设置严格的 CSP（为 PDF 引擎的 wasm 只放行 `wasm-unsafe-eval`，不放行 eval 和内联脚本）；模型输出一律按纯文本或经过清洗的 Markdown 渲染。
- **上手是渐进式的，没有必须走完的向导**（[ADR 0009](adr/0009-survey-read-retain.md)）：
  - 第一屏只有两个入口：“读一篇论文”（贴 DOI、链接或拖入 PDF）和“调研一个课题”（写研究背景、内容、目标）。界面语言跟随系统，可以在这一屏切换。
  - 不需要模型的功能不配置任何东西就能用：打开 PDF、选字、高亮、笔记、检索。`litgleaner serve` 启动时若数据库尚未初始化或存在待执行迁移，先持运行锁自动备份并升级；当 `llm.yaml` 中启用的提供方缺少环境变量或钥匙串密钥时，常驻服务不崩溃，而是暂不挂载该提供方的任务路由（设置状态标为 `ready=false`，触发模型操作时在界面原地引导填写密钥；命令行批处理 `litgleaner run` 与 `doctor` 仍严格报错）。没有配置解析服务（如未设置 `MINERU_API_TOKEN`）时自动回退到不耗额度的 `pdf_text`；未安装本机 Zotero 且未显式指定 `data_dir` 时自动跳过本地 Zotero 来源，不阻断启动。设置页提供学术数据源开关（`GET/PUT /api/settings/sources`，拒绝启用缺少必填密钥或仍为示例地址的订阅源，原子写回 `sources.yaml` 并热替换运行时快照）与本地向量状态预览和显式重算。
  - 第一次用到模型的操作（翻译、导读、提问、调研里的初筛）在原地引导配置：选模型提供方（推荐免费或低价模型，也可以填 OpenAI 兼容的本地网关地址）、填 key、测试连接并估算花费，配好后继续刚才的操作。
  - 本机 agent、飞书、Zotero 不在上手流程里，放在设置页，并在相关场景提示一次：第一次提问后提示可以改用本机 agent（先 API、后 agent 的顺序不变，[ADR 0008](adr/0008-agent-for-ask-only.md)）；第一次收到推荐后提示可以同时推到飞书；检测到本机 Zotero 时提示可以同步。每条提示都可以关掉不再出现。
- **密钥**：安装版通过 `SecretStore` 存入系统钥匙串（macOS 钥匙串、Windows 凭据管理器）；命令行和服务器部署继续用环境变量。配置文件里只存密钥名。
- **升级**：启动时检查新版本并提示，不自动安装；升级后先自动备份，再执行数据库迁移。
- **代码签名**：测试版不签名（macOS 只做 ad-hoc 签名），安装说明写明首次打开时绕过系统警告的步骤，新版本只提示下载。正式版需要 Developer ID 签名和公证、Windows 代码签名证书，之后才做自动更新（[ADR 0030](adr/0030-electron-desktop-app.md)）。

### 15.6 语言

论文语言、读者的语言都不写死（[ADR 0009](adr/0009-survey-read-retain.md)）。配置里有两个语言：

```yaml
language:
  ui: zh-CN        # 界面语言；默认跟随系统
  reading: zh-CN   # 阅读语言：译文、讲解、卡片、导读、评价、推送卡片的输出语言；默认同界面语言
```

- **模型输出**：阅读语言作为参数传给提示词。输出语言计入提取、评估、讲解、导读等派生物的输入指纹；改阅读语言不自动重做，由 `stale` 列出（第 2 节的原则）。作者原话始终保留原文，不翻译后冒充原话。
- **翻译**：目标语言是阅读语言（`translation.target_lang`）；论文语言与阅读语言相同时跳过翻译。
- **术语和概念**：术语表按“原文术语 + 目标语言译名”存储，概念的规范名用原文术语，各语言的译名存为带语言标记的别名（第 5、7.1 节）。
- **阅读语言**：`language.reading` 接受任意 BCP 47 语言标签，不限于界面语言（[ADR 0032](adr/0032-global-first-release.md)）。
- **界面文案**：`web/` 的文案集中在按语言分的消息表里，组件里不写字面文案；类型检查保证每种语言的键一致。不引入多语言库。简体中文和英文两种界面同时发布。
- **服务端的消息**：返回给界面的错误带稳定的错误码，文案由前端消息表给出；日志保持一种语言。
- **与地区有关的功能**（飞书、GB/T 7714、期刊分区导入）都是可选的适配器或用户导入的数据，核心流程不依赖它们。
- 章节识别的规则（第 9.2 节）目前覆盖英文和中文论文。其他语言的论文识别不出标准章节时按 `degraded` 处理，仍然可以阅读和翻译。

## 16. 防止代码腐化的机制

规则要靠工具执行，不靠自觉：

| 风险 | 机制 |
|---|---|
| 依赖方向被破坏 | `import-linter` 契约 |
| 流程代码出现具体厂商名 | `tests/architecture/`：`application`、`ports` 中出现信号源、解析器、大模型厂商、网关（如 Magpie）、飞书、Zotero、BabelDOC 等名字就失败 |
| 适配器行为不一致 | `tests/contracts/` 统一契约测试，新适配器必须通过 |
| 外部 API 变化不被发现 | 录制响应做回放测试；线上 `SchemaChanged` 告警 |
| 配置拼写错误或默默失效 | Pydantic `extra="forbid"`，`litgleaner doctor` 启动自检 |
| 数据库结构漂移 | Alembic 迁移，禁止手动改表 |
| 数据被意外修改 | 领域模型不可变（frozen），`feedback` 等记录只追加 |
| 程序把界面设置写回随仓库发布的基底配置 | `tests/architecture/`：`src/` 中出现 `"llm.yaml"`、`"sources.yaml"` 字面量就失败；界面保存只经 `infra/config_overlay.py` 写 `*.local.yaml`（[ADR 0034](adr/0034-local-settings-overlay.md)） |
| 前端偏好随端口变化丢失 | `web` 的 `pnpm lint`：`web/src` 出现 `localStorage` 就失败，偏好走 `/api/preferences`（[ADR 0037](adr/0037-preferences-in-service.md)） |
| 文件和函数膨胀 | 文件不超过 400 行，函数不超过 50 行（`tests/architecture/` 检查） |
| 语言被写死 | 前端各语言消息表的键由类型检查保证一致；`tests/architecture/` 检查提示词文件不含写死的输出语言（第 15.6 节） |
| PDF 原版视图的提示挤窄正文 | `web/` 的 `pnpm lint` 检查纵向布局与 PDF 容器宽度，`pnpm build` 自动执行。实际并排页宽和对齐由 `scripts/check_reading_workspace.cjs` 验证（第 12.8 节） |
| 旧标签页在前端更新后丢失 3D 调研舞台 | `web` 的 `pnpm lint` 验证舞台按需加载，并验证只变更主入口时原舞台资源及其依赖仍可加载；`pnpm build` 先执行该检查 |
| 读取或转用其他应用的登录凭据 | `tests/architecture/`：`src/` 出现其他应用凭据文件的路径（如 Codex 的 `auth.json`、Claude Code 的 `.credentials.json`）就失败；订阅只走拾穗自己的登录（[ADR 0031](adr/0031-chatgpt-plan-and-magpie.md)） |
| 订阅被自动任务消耗 | 配置校验拒绝把 `triage`、`extract`、`assess`、`relate` 路由到 `openai_chatgpt_plan`（第 15.2 节） |
| 决策失传 | 本文档 + `docs/adr/` |
| 回归 | 单元、契约、集成、E2E 四层测试，覆盖率不低于 80%；第 17 节的变更场景写成 E2E 测试 |

**故意不做**（以及什么时候才做）：

| 不做 | 原因 | 触发条件 |
|---|---|---|
| 微服务、消息队列 | 单人单机，SQLite 队列足够 | 需要多机并发处理 |
| PostgreSQL | 写入集中在一个服务进程，SQLite 足够 | 需要多用户共享或多机写入 |
| 向量数据库 | 个人文库几千篇以内，向量存在 SQLite 里、在内存中逐个计算就够（本地向量见第 12.9 节，ADR 0010） | 文库规模让逐个计算明显变慢 |
| 动态插件加载 | 显式注册表更容易调试 | 需要第三方安装插件 |
| 公开的网页服务 | 领读器只在本机 `127.0.0.1` 提供，数据不出本机 | 要做登录、评论或多人协作；或者开始做手机端（手机要访问电脑或服务器上的服务，需要先设计配对和鉴权） |
| 支持多种数据库 | `ports/store.py` 的接口只用来维持依赖方向 | 出现第二种实现 |
| 给切分器抽象接口 | 只有一种实现 | 出现第二种实现 |
| MCP 写入工具 | 写入要经过反馈和调度，保证幂等和可追溯 | 有明确的 agent 写入需求，并先设计权限 |
| 多语言库、简体中文和英文之外的界面语言 | 带类型检查的消息表足够；其他语言没有用户 | 有人提供并愿意维护某种语言的消息表；或文案需要复数、性别等语法处理 |
| 知识库与外部笔记软件双向同步 | 会出现两个真相；单向导出已经能把数据带走 | 有明确需求，并先设计冲突处理 |
| 全局概念关系图 | 规模变大后普遍不可读；提取练习的效果好于看图（[ADR 0022](adr/0022-knowledge-base-restructure.md)） | 用户确认过的概念关系多到列表放不下 |
| 用模型给概念聚类、起主题名 | 按论文、类型、时间分组零费用且结果确定 | 在学和已掌握的概念超过几百个，三种分组仍然难找 |
| FSRS 等自适应复习算法 | 证据来自卡片式记忆，本项目的题型是自我解释，数量也少；复习事件保留评分和时间，以后可以零费用换算法 | 积累足够的复习记录后，固定阶梯明显过密或过疏 |
| 连续打卡、热力图 | 没有证据表明对研究者有用 | 用户提出 |
| 自动合并缩写 | 同一缩写在不同领域含义不同；规则只产生合并候选 | — |
| 研究台面上自动布局、自动连线、模型生成卡片或总结 | 台面是研究者自己的思考空间，模型内容会挤掉人的判断（[ADR 0035](adr/0035-research-canvas.md)） | 用户明确提出，并先设计模型内容与用户内容分开的显示方式 |
| 多人实时协作画布 | 单人本机使用 | 同“公开的网页服务” |

## 17. 用变更场景检验架构

| 场景 | 需要改动的地方 | 不用动的部分 |
|---|---|---|
| 新增 Scopus 信号源 | 1 个适配器、`bootstrap.py` 注册表、`sources.yaml`、录制数据 | 流程、评分、推送 |
| 下线某信号源 | `sources.yaml` 一行 | 其他全部 |
| 调权重 | rubric JSON，执行 `rescore` | 代码；不产生 LLM 费用 |
| 新增评价维度 | rubric JSON，执行 `reassess` | 代码 |
| 新增研究目标 | 主题 YAML 的 `goals`，执行 `activate`，按需 `backfill` | 已有 PDF、解析结果、提取内容 |
| 新建研究画像 | 主题 YAML，`topic draft` 起草检索式，`activate`，`topic survey` 做一次调研 | 代码 |
| 调整调研的轮数、每轮上限或覆盖度阈值 | 配置；覆盖度和阅读路线的纯函数 | 信号源适配器、初筛和评估 |
| 用户添加一篇没有研究画像对应的论文 | 不用改：走 `inbox` 和事实层 | 判断层；之后建了画像再显式 `backfill` |
| 增加一种界面语言 | `web/` 加一份消息表 | 组件、后端 |
| 换阅读语言 | `app.yaml` 的 `language.reading` | 提示词文件；旧译文和讲解按指纹保留，由 `stale` 列出 |
| 换成本地 MinerU | 新增解析适配器，改配置 | 切分、提取、评估 |
| 换翻译模型 | `llm.yaml` 中 `translate` 任务 | 领读器；旧译文按指纹保留，不自动重译 |
| 改译文 PDF 的排版 | `web/` 里的重排和导出模块 | 后端、译文缓存 |
| 领读器增加一种讲解（如“方法图解”） | `application` 加生成函数和 `explanation.kind`，`server/` 加接口，`web/` 加组件 | 流水线、数据库结构 |
| 改读后卡片字段 | 提取的结构和提示词，`extractor_version` 随之变化 | 评分；旧卡片由 `stale` 报告列出 |
| 支持 EndNote 等其他文献库 | 新增 `ReferenceLibrary` 适配器，改配置 | 推送、反馈、调度 |
| 新增邮件或 Telegram 推送 | 新增 Publisher、Renderer 和入站适配器，改配置 | 选文和 Digest |
| 给 agent 增加一个查询 | `application` 加查询函数，`mcp_server.py` 注册工具 | 流水线 |
| 换大模型 | `llm.yaml`，必要时加协议适配器 | 流程；只影响新论文，旧结果要重做时显式 `reassess` |
| 调整掌握程度的规则或复习间隔 | `domain` 中的纯函数和它的 `policy_hash`，重算 `mastery_state` | 回答、评价、导读；不产生 LLM 费用 |
| 调整每日新概念上限、每次复习会话上限或出题形式的轮换 | `MasteryPolicy` 和 `domain` 中的到期队列、出题形式纯函数 | 掌握事件、回答、界面；不产生 LLM 费用 |
| 换复习调度算法（如 FSRS） | `domain` 中的调度纯函数和 `policy_hash`，零费用重算 | 复习事件、复习会话界面 |
| 调整概念对用户的状态规则（何时进入待整理、在学） | `domain` 中的概念状态纯函数 | 术语索引、掌握事件；不落表，不需要迁移 |
| 改合并候选的宽松键规则 | `domain` 中的宽松键纯函数，迁移或命令为已有概念回填候选 | 概念事实；只产生候选，不自动合并 |
| 给概念类型加一类 | 提取的结构和提示词（`extractor_version` 随之变化），类型取值约束 | 已有概念事实；旧提取由 `stale` 列出 |
| 换一种引导问题的设计 | `prompts/guide.md`，提示词版本随之变化 | 知识库数据；旧导读按指纹保留，用户可以重新生成 |
| 支持另一种订阅登录 | `adapters/llm/` 加一个协议适配器和登录流程，注册表一行，录制往来过契约测试；先确认该厂商允许第三方应用使用订阅 | 流程、网关、领读器 |
| 支持一种新的本机 agent | `acp` 适配器加一个预设（启动命令、检测命令、安装和登录提示），录制往来数据过契约测试 | 流程、网关、领读器 |
| 调整论文关系的信号权重或每篇核实的对数 | `config/memory.yaml`，重排候选 | 已核实的关系；不产生 LLM 费用 |
| 换嵌入模型 | `config/memory.yaml`，执行 `memory reembed` | 关系、笔记；旧向量按指纹保留 |
| 文件迁到对象存储 | 新增 `BlobStore` 适配器，迁移数据，改配置 | 业务代码 |
| 解析器输出格式变化 | 该解析适配器的转换函数 | 下游全部 |
