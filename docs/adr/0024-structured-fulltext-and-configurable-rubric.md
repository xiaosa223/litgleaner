# ADR 0024：双轨全文（人读 PDF、Agent 读原生结构化格式、MinerU 兜底）与可配置评分准则

- 状态：已接受（2026-11-18，用户提出完善文献调研完整性与抓取便利性，“让人来读 PDF，让 Agent 来读适合 Agent 的格式，实在没有再用 MinerU 转换”，并开放包含期刊影响因子与被引数在内的可配置评分准则；方案确认后指示实施）
- 修订：ARCHITECTURE.md 第 5、6.1、6.4、7.1、8.1–8.3、9.1、12.8 节

## 背景

1. **课题历史调研存在最新预印本盲区**：`HistoricalSearch` 此前仅由 `openalex` 和 `semantic_scholar` 实现。OpenAlex 按出版日期入库存在数天至数周延迟，初次调研容易漏掉 `arxiv` 和 `europe_pmc`（含 bioRxiv、medRxiv）上的最新预印本。
2. **所有论文一律走 PDF 视觉解析既慢又耗额度，且不如原生源码准确**：arXiv 已提供 LaTeXML 生成的语义 HTML5（`/html/{id}`），PMC 开放获取子集（`pmc-oa-opendata` 及 Europe PMC `/fullTextXML`）原生提供 NISO JATS XML。这些格式天然具备精确章节层级、LaTeX/MathML 公式、HTML 表格与参考文献结构，无需 OCR，零额度且毫秒级完成；而此前系统强制只取 `%PDF-` 并一律送入 `mineru_cloud`（单篇 20–65 秒并消耗 API 额度）。同时，人类在领读器原版视图阅读仍需 PDF 及块级 `page`/`bbox` 坐标。
3. **评分准则缺少客观文献计量信号与用户配置入口**：`config/rubrics/default.json` 此前只固定 4 个主观维度，没有前端与 HTTP 配置接口，不支持硬性排除清单（Hard Exclusion），也未纳入研究者高度关注的**期刊/会议影响力（分区、影响因子）**与**被引影响力**。若直接将影响因子或被引数交给大模型打分会产生幻觉；若简单按原始数字线性加权，又会误杀刚发布、尚无引用和期刊归属的高质量预印本。

## 决定

### 1. 扩展历史检索覆盖预印本来源

- `ArxivSource` 与 `EuropePmcSource` 实现 `HistoricalSearch`，使用显式 `[since, until]` 窗口，不推进日常游标。arXiv 支持 `recent`；没有官方综述类型或被引数，另两类直接返回不支持提示。Europe PMC 使用来源字段支持 `recent`、`reviews` 和 `highly_cited`。

### 2. 双轨全文获取与“原生结构化优先、MinerU 兜底”解析

- **端口分离且不泄漏厂商名**：`ports/fulltext.py` 保留 `FullTextProvider.fetch` 获取供人类阅读的 PDF（`%PDF-`），新增协议 `StructuredTextProvider.fetch_structured` 返回与厂商无关的 `StructuredText`（`format: Literal["html", "jats_xml"]`、字节内容、`license_basis`、`provider`）。
- **双轨落盘**：`fulltext` 表新增可空列 `source_sha256`、`source_format`、`source_provider`（迁移 `0033`）。`AcquireStage` 同时尝试获取人类阅读的 PDF 与 Agent 阅读的结构化源码：
  - 即使 PDF 来自本地 Zotero，只要论文带有匹配的公开标识符（如 arXiv 编号、PMCID、开放获取 DOI），仍可获取对应的 `html` 或 `jats_xml` 结构化源码。
  - 若仅拿到结构化源码而暂无 PDF（如网页 PDF 链接被反爬拦截但开放 XML 可取），全文状态仍记为 `available`，Agent 可照常完成全文提取、深评与问答，领读器段落视图可读，`has_pdf` 为假。
- **解析优先级与本地坐标对齐**：
  1. `ports/parser.py` 新增 `StructuredParser` 端口，在 `bootstrap.py` 注册 `html`（`HtmlAcademicParser`）与 `jats_xml`（`JatsXmlParser`）两个确定性解析器，输出统一的 `NormalizedDocument`。
  2. 当既有结构化源码又有 PDF 时，解析器在本地用 `pypdf` 文字行坐标（`pdf_align`）为结构化块回填零基 `page` 与 `0–1000` 归一化 `bbox`；未对上的块按前后相邻块单调插值页码、`bbox` 置空，兼顾 Agent 文本精度与领读器跳页高亮。
  3. **仅当没有可用的结构化源码，或结构化解析结果为空/失败时，才调用 `ctx.parser`（`mineru_cloud`，未配密钥时回退 `pdf_text`）解析 PDF。**

### 3. 可配置评分准则（Rubric）：维度库、排除项与确定性文献计量信号

保持 `reading_value`（0–100）作为唯一排序分，兼容既有 `schema_version: 1` 配置文件且在未启用新字段时保持 `semantic_hash` 与 `policy_hash` 不变：

- **内置维度池与场景模板**：`domain/rubric_presets.py` 提供 10 个标准可选维度（`relevance`、`transferability`、`novelty`、`evidence`、`theoretical_depth`、`synthesis_value`、`reusability`、`compute_feasibility`、`benchmark_value`、`clarity`）与 4 套场景模板（均衡科研、开题综述与奠基、工程复现与打榜、跨界找灵感），同时允许用户自定义维度。
- **布尔型硬性排除项（`exclusions`）**：可选列表，每项定义 `key`、`label`、`condition`、`requires_fulltext`。非空时计入 `semantic_hash` 并加入 `assess` 输出结构；**仅当模型返回触发且原文引证通过 `verify_quote` 双重核验时才生效**（缺全文时 `requires_fulltext` 排除项强制置空），触发后直接 `gated = True` 归入兜底等级。
- **确定性文献计量维度（`bibliometrics`，纯代码计算，仅计入 `policy_hash`）**：
  - **总权重守恒**：`dimensions` 权重与已启用的 `venue_impact.weight`、`citation_impact.weight` 之和必须为 100。修改 `bibliometrics` 或导入新的期刊分级数据只改变 `policy_hash`，**零模型费用本地重算**。
  - **期刊/会议影响力（`venue_impact`）**：按 `config/journals/*.yaml` 中的分级条目（支持 `issn`、规范化刊名/会议名及别名、`tier` 如 `CCF-A`/`中科院一区`/`Q1`、`impact_factor`）确定性映射为 `0..levels.max` 等级；支持预印本策略 `exempt`（默认，置空不扣分）、`baseline`（给基准等级）、`reject`（硬门槛拦截），以及最低影响因子或允许分区的硬门槛。
  - **被引影响力（`citation_impact`）**：按参考日期（评估创建日）与发表日期计算年均被引率并结合本课题内共被引次数（`topic_citations`）映射等级；默认开启**新论文保护期（`grace_days = 180`）**，保护期内低被引论文置空豁免，已获高被引的新论文照常加分；可选配置“发表满 N 年且被引低于 M 次（且课题内零共被引）”的客观硬门槛。

### 4. 界面配置与不静默收费保障

- **课题页“评分准则”标签**：支持一键套用预设模板、从维度库增删或自定义维度、调整权重滑块、配置硬性排除项及期刊/被引规则并原子写回 `config/rubrics/<id>.json`（若原课题共用默认指标且发生修改，保存为该课题独立指标文件或更新当前指标并留 `.bak`）：
  - 仅 `policy_hash` 变化时：保存后立即在本地执行零费用 `rescore`。
  - `semantic_hash` 变化时：**绝不自动重评历史论文**；仅对新论文生效，界面展示待重评篇数与预计费用，由用户显式确认后才排队 `reassess`。
- **设置页“期刊分级与影响因子”**：支持粘贴或上传 CSV/TSV（列含刊名/会议名、ISSN、分区、影响因子）写入 `config/journals/venues.yaml`，保存后自动对受影响课题执行本地零费用 `rescore`。

## 后果

- 新增 Alembic 迁移 `0033_structured_fulltext`，为 `fulltext` 表增加 `source_sha256`、`source_format`、`source_provider` 可空列，支持完整升降级。
- arXiv（有 HTML5 版本的论文）与 PMC 开放获取论文不再消耗 MinerU API 额度与排队时间，公式与表格结构保留更完整；无原生源码的 PDF 论文照常走 MinerU。
- 既有 `default.json` 的哈希值与评分行为完全不变，所有存量评估与分数无需迁移即可继续使用。
