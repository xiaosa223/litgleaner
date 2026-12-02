# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

拾穗 LitGleaner（包名 `litgleaner`）：研究者写下研究背景、内容和目标，系统每天从多个学术来源检索文献，筛选、评分、提炼后推送到飞书卡片，并在自带的领读器里帮助研究者阅读、翻译、沉淀笔记；本机 Zotero 是可选同步。发布形态是桌面安装包加常驻服务。项目会分发给其他研究者独立运行：用户功能必须由本项目自己实现，不能依赖本机的 agent-autoloop（它只用于本机运维，见 `scripts/autoloop_run.py`）。

## 项目初衷

现在研究者常用 AI agent 做文献调研来提高效率，但有三个痛点没有解决：

1. **调研不充分**：无论让 agent 调研多少轮，它总能再找到新的文献，一次性调研很难覆盖全面。
2. **读不过来、读不懂**：文献一多，研究者没有精力逐篇精读。现有阅读工具要么侧边栏没有 AI agent 辅助（如 Zotero），要么 AI 功能很鸡肋（如小绿鲸）。
3. **读完没有沉淀**：读过的内容缺少一个适合 AI 管理和调用的知识库，结论和笔记散落各处。

拾穗要解决的就是这三点：

- **调研全面**：按研究者的课题持续、每天从多个来源检索，筛选、评分后只把值得读的推到面前，而不是一次性调研。
- **AI 带读**：在领读器里由 AI 用多种可视化方式（结构导图、图表解读、对照翻译、个性化导读、提问与复习等）带研究者读懂重要的论文。
- **沉淀为 AI 管理的知识库**：阅读中的笔记、问答、掌握程度和结论沉淀下来，由 AI 整理、关联和检索，供后续调研与写作复用。

## 两块基石：架构设计与干净的代码库

代码库是 Agent 最大的输入。之后的每一次修改，包括无人值守的自动修改，都会把现有的结构和写法当成范本照着写：边界清楚、代码干净，产出默认就是对的；混进一处补丁，它会被当成规范复制开。所以守住架构和保持代码库干净优先于交付速度，下面两节分别规定怎么做。

## 最高规则：一切增改服从架构设计

`docs/ARCHITECTURE.md` 是实现的唯一依据，`docs/adr/` 记录对它的修订。任何新增或修改（代码、配置结构、数据库表、CLI 命令、提示词、目录）都必须符合其中的决策。

文档分工：
- `ARCHITECTURE.md` 只写目标功能和设计，不写进度、日期、实测经过。
- `docs/ROADMAP.md` 写当前进度、实施顺序、代码与文档的已知差异、待实测项。
- `docs/experiments/` 写实测记录。

规则：
- **动手前**：先读 ARCHITECTURE.md 中与本次改动相关的章节（变化点见第 1 节，变更场景对照见第 17 节），确认改动落在设计规定的位置、只动设计说该动的文件。再查 ROADMAP.md 的“已知差异”，看这块代码是否本来就落后于文档。
- **发现冲突就停下讨论，不擅自偏离**。冲突包括：用户的需求与架构决策矛盾；按架构做法实现不了或代价明显过高；架构文档没有覆盖到这个新概念；现有代码已经和文档不一致。此时向用户说明：冲突点（引用章节号与原文）、可选方案及各自代价、你的推荐。用户拍板前不写偏离设计的代码；与冲突无关、已授权的部分可以继续做。
- **决策变了先改文档**：用户同意调整设计后，先更新 ARCHITECTURE.md 或在 `docs/adr/` 新增一条记录（背景、决策、后果），再改代码。不允许“代码先行、文档以后补”。
- **不绕过机械检查**：`import-linter` 契约、`tests/architecture/` 规则、契约测试、类型检查失败时修实现的根因。不靠新增 `noqa`、`type: ignore`、`skip`，放宽阈值，或只为躲过检查而改名来变绿。认为规则本身该改，同样属于架构冲突，先讨论。
- 文档中标为“故意不做”的东西（第 16 节：消息队列、PostgreSQL、向量数据库（本地向量存 SQLite 是允许的，见 ADR 0010）、动态插件、公开的网页服务、多数据库、切分器接口、MCP 写入工具、其他界面语言与多语言库、知识库与外部笔记软件双向同步）在触发条件出现前不引入；用户要求引入时先指出对应条款。
- 完成一项功能后更新 ROADMAP.md 的进度和已知差异，不往 ARCHITECTURE.md 里写进度。

## 保持代码库干净

- **不留新债**：不合入临时补丁、绕过、未被要求的兼容层、重复实现、死代码和 `TODO`。新实现替换旧实现时，同一次改动里删掉旧代码，以及随之失效的配置、提示词、测试夹具和文档。做不到干净时停下说明原因，“能跑”不是交付标准。
- **存量问题不是范本**：现有的补丁、绕过和遗留写法不是既定规范，不照抄；拿不准时以 ARCHITECTURE.md 和架构测试为准。本次改动范围内的反模式，先加检查挡住新增，再清掉存量；范围外的必须报告，并给出清理建议。
- **不写代码注释**：用命名、类型和结构表达意图。例外只有代码表达不了的外部原因（接口怪癖、协议约束）和工具要求的标记。需要用注释解释补丁、例外或没做完的实现时，该修的是根因，按架构冲突处理。
- **自动化建在检查之上**：批量或无人值守的代码修改，只在契约和架构测试覆盖到的范围内进行；覆盖不到的地方先补检查。

## 约束放在哪一层

一条约束有多可靠，取决于它放在哪一层。能放上层的不放下层：

| 层 | 手段 | 本项目的落点 |
|---|---|---|
| 1 代码与架构 | 让错误写不出来 | `ports/` 接口、`adapters/common/` 的受控封装、`BlobStore`、`SecretStore`、frozen 领域模型、目录分层 |
| 2 静态检查 | 写出来就报错 | `lint-imports`、`tests/architecture/`、`mypy` strict、`ruff`、前端 `tsc` |
| 3 自动验证 | 跑起来看结果 | 四层测试、`tests/contracts/` 录制回放、`litgleaner doctor`、真实浏览器走查 |
| 4 文字规则 | 靠读的人遵守 | 本文件和 `docs/`，只放写不成检查的判断：冲突怎么处理、范围怎么取舍 |

- **纠错落成检查，不落成条款**：被用户纠正、或同类错误再次出现时，先看第 1–3 层能否拦住它：改接口、加架构测试或契约、收紧类型、补回归测试。能就这样做，本文件不为单次纠错追加条款。确实只能靠判断的才写进本文件，提出时说明为什么写不成检查。
- **新增检查先改文档**：同步更新 ARCHITECTURE.md 第 16 节的机制表，再写检查。检查执行的是文档已有的决策时不需要另行讨论；引入新约束时按上一节的冲突流程处理。存量代码过不了新检查时，先报告违反的数量和清理代价，由用户决定一次清完还是分步收紧。
- **失败信息写明根因怎么修**：新写的检查要在报错里指出代码该挪到哪一层、该调用哪个封装，看到报错的人不翻文档也知道正确做法。
- **需要分寸才能用对的能力只走受控封装**：外部 HTTP、第三方文件下载、密钥、文件存取都有指定封装（见“适配器注册”和“变化点的约束”）。封装不够用时补封装，不在业务代码里直接调底层。

## 常用命令

依赖用 `uv` 管理，Python 3.12+。

```bash
uv sync                                    # 安装依赖（含 dev 组）
uv run litgleaner db upgrade               # 跑 Alembic 迁移
uv run litgleaner doctor                   # 配置、密钥、假适配器自检
uv run litgleaner run                      # 跑全部阶段；--stage <name> 只跑一个阶段
uv run python scripts/probe_sources.py     # 真实网络联调信号源，不写数据库
(cd web && pnpm install && pnpm build)     # 构建领读器前端，产物在 src/litgleaner/server/static/
uv run litgleaner serve                    # 常驻服务：领读器 + 定时运行流程
(cd web && pnpm lint)                     # 前端构建架构检查
(cd web && pnpm test)                      # 前端测试（Node 自带测试运行器）
(cd desktop && pnpm test && pnpm typecheck)  # 桌面外壳测试与类型检查
(cd desktop && pnpm dist)                  # 准备内置运行时并打 macOS 安装包，产物在 desktop/release/
```

提交前的四项检查（与 README 一致）：

```bash
uv run pytest --cov=litgleaner             # 覆盖率门槛 80%（pyproject 中 fail_under）
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy                                # strict，只检查 src
uv run lint-imports                        # 依赖方向契约
```

按改动范围验证，交付时说明做到了哪一层：

- 前端改动另跑 `pnpm test` 和 `pnpm build`。构建前自动运行 `pnpm lint` 和类型检查。
- 界面和交互改动要在真实浏览器里把受影响的路径走一遍（`litgleaner serve` 加浏览器工具），交付时附截图或走查记录；类型检查和单元测试通过不等于界面可用。
- 会重复用到的验证步骤写成测试或 `scripts/` 下的脚本，不在每次会话里临时拼。

单个测试与按层运行：

```bash
uv run pytest tests/unit/test_rubric.py::test_name
uv run pytest -m unit          # 标记 unit / contracts / integration / e2e 由 tests/conftest.py 按目录自动打上
uv run pytest tests/architecture
```

## 架构要点

### 分层与强制机制

```text
入口：cli → cli_library → cli_shared → service（组合 server、调度、可选渠道监听）→ server；`mcp_server` 提供只读 stdio 传输
  → bootstrap : bootstrap_args → adapters | infra → application → ports → domain
```

依赖只能向内，由 `pyproject.toml` 中的 import-linter 契约强制：适配器之间互相独立，适配器不能导入 `application` 和 `infra`（共享代码放 `adapters/common/`）。`tests/architecture/test_rules.py` 另外强制：

- `application/`、`ports/` 中不得出现任何具体来源名（正则含 mineru、zotero、arxiv、crossref 等）。流程代码写 `if source == "xxx"` 视为缺陷。
- 单文件 ≤ 400 行、单函数 ≤ 50 行（比全局约定更严，以本项目为准）。
- 库代码不得用 `print`，用 logging；CLI 输出走 typer。

新增 CLI 模块或适配器子包时，要同步更新 import-linter 的 `layers` / `independence` 列表——这本身是架构变更，按上面的规则处理。

### 适配器注册

`bootstrap.py` 是唯一把配置名映射到具体实现的地方，用显式字典（`SOURCES`、`FULLTEXT`、`PARSERS`、`LLMS`、`PUBLISHERS`、`LIBRARIES`、`RENDERERS`、`EMBEDDERS`），不做动态插件加载。加一个适配器 = 适配器文件 + 注册表一行 + `config/*.yaml` 一段 + 通过 `tests/contracts/` 的统一契约测试（外部响应录制到 `tests/fixtures/<vendor>/`）。密钥通过 `SecretStore` 读取，环境变量优先于系统钥匙串；配置只写 `credentials_env` / `optional_env` 密钥名，`BuildArgs.secret()` 会拒绝未声明的名字。设置接口与持久化说明见 `docs/MODEL-SETUP.md`。

同一个 API 的元数据发现（`Source`）和全文获取（`FullTextProvider`）是两个独立适配器。HTTP 限速、错误分类、密钥脱敏、原始响应留档统一由 `adapters/common/http.py` 负责；第三方 PDF 一律走 `adapters/common/download.py`（SSRF、大小、文件头校验）；游标窗口用 `adapters/common/window.py`。适配器只抛 `domain/errors.py` 中的统一错误类型，重试和退避由调度负责。

### 事实与判断分离（核心原则）

- **事实层**全局一份：`paper`、`paper_alias`、`sighting`、`artifact`、`fulltext`、`extraction`。
- **判断层**按“主题 + 评价标准”分开存：`triage`（键含 `topic_hash`）、`assessment`（键含 `semantic_hash`）、`score`（键含 `policy_hash`）。
- 所有派生物带“输入哈希 + 生产者版本”指纹，配置变化时只算出失效范围，**任何配置修改都不能静默产生 LLM 费用**：改主题、维度、提示词只影响新论文，历史要显式 `topic backfill` / `rubric reassess --execute`；改权重和等级线用 `rubric rescore`（零费用）。
- SQLite 是唯一真相；JSON 归档由 `archive` 阶段导出，不手改、不反向写入。表结构只通过 Alembic 迁移（`infra/db/migrations/versions/`）改变。
- 领域模型不可变（frozen），`feedback` 等记录只追加。

### 流水线

`application/pipeline.py` 的 `STAGES` 元组定义阶段顺序：discover → triage → acquire → parse → extract → assess → score → archive → select → publish → library。每个阶段继承 `stages/base.py` 的 `Stage`，`plan()` 产出带幂等键的 `JobSpec`，`process()` 处理单个任务；调度、重试、`Deferred` 推迟、死信、失败隔离全在 pipeline，阶段内不处理。初筛通过才取全文，这是控制成本的主要手段。

### 变化点的约束

- **评价指标**：`config/rubrics/<id>.json` 是维度和权重的唯一来源，代码和提示词不写死维度；总分 `reading_value` 由 `domain/rubric.py` 纯函数算出，LLM 只给各维度等级和证据。
- **解析**：每个解析适配器必须转换成 `NormalizedDocument`（防腐层），下游切分、提取、评估不感知 MinerU 等格式；未知块类型保留文字并标 `degraded`，不静默丢弃。切分器 `domain/chunker.py` 是纯函数。
- **存储**：业务代码只用 `blob://` 地址和 `BlobStore` 接口，不出现文件路径。
- **发布**：Selector → 不可变 Digest → 可见性投影 → Renderer → Publisher → `delivery`。选文不感知渠道；公开内容走字段白名单，新字段默认不公开；结果未知的推送不自动重发。
- **LLM**：按任务在 `config/llm.yaml` 配模型和预算，提示词放 `prompts/`；论文内容视为不可信数据，输出必须过 JSON Schema 校验。

## 相关文档

- `docs/REQUIREMENTS.md`：用户需求与证据等级，架构取舍的依据。
- `docs/ARCHITECTURE.md`：目标设计，实现依据。
- `docs/ROADMAP.md`：进度、实施顺序、代码与文档的已知差异、待实测项。
- `docs/CHANNELS.md`：飞书推送与加入 Zotero 的配置步骤。
- `docs/SOURCES.md`：已接入信号源、全文来源的能力与限制。
- `docs/experiments/`：解析器对比等实测记录，修改解析或切分规则前先看。
- `docs/ops/autoloop-triage.md`：`scripts/autoloop_run.py` 接入 agent-autoloop 后的只读排障手册。
