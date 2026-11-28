# ADR 0039：个人知识库三层降噪、未链接提及与 ACP 安全开放策略

- 状态：已接受（2026-11-28，用户要求做好低噪音个人知识库并开放 `acp`）
- 关联：[ADR 0007](0007-knowledge-base-and-personal-guidance.md)、[ADR 0008](0008-agent-for-ask-only.md)、[ADR 0010](0010-paper-memory.md)、[ADR 0022](0022-knowledge-base-restructure.md)

## 背景

真实文库实测中（1,241 个概念、`concept_occurrence` 中核心概念 746 条仅 164 条有作者原文定义），旧机制存在两类噪音：
1. 任意一篇刚打开为 `reading` 的论文会把最多 8 个未定义单篇自造缩写或修辞短语（例如评估框架、消融实验等）直接塞入「待整理」。
2. 同一提取批次内的 `Full Name (ACRONYM)` 与裸缩写拆成两条记录，且用户难以在概念本身记录一句自己的理解。

同时，用户要求按既有「仅限 `ask`、无工具执行、严格隔离」前提正式开放本机 Agent 的 `acp` 协议，并在正式发布流程上保持无签名跨平台 CI 打包。

## 决定

### 1. 知识库三层降噪（零额外 LLM 成本即生效）
1. **确定性概念卫生门禁（`domain/concept_hygiene.py`）**：
   - `is_noise_concept_name` 过滤泛化科研套话（`ablation study`、`baseline`、`proposed method`、`evaluation framework`、`消融实验`、`本文方法` 等）、章节标题、纯符号/数字以及超长修辞短语（超过 7 词且非规范缩写格式）。
   - `canonicalize_batch_concepts` 在同篇提取内把 `Full Name (ACRONYM)` 与独立 `ACRONYM` 合并为一条并注册缩写别名。
   - 收紧 `prompts/extract.md` 每篇概念上限（`12 → 6`），要求仅提取可跨论文复用的方法、数据集、指标、任务、理论或工具。
2. **高信号「待整理」准入门槛（`domain/concept_status.py`）**：
   - 取消“点开一篇 `reading` 即入待整理”的宽进规则；未表态且非噪音的概念仅在满足以下任一条件时进入「待整理」：
     - 出现在已读（`read`）论文中，作用为 `core` 且具备经原文核验的作者定义；
     - 在至少 2 篇文库已读/在读论文中以 `core` 或 `prerequisite` 重复出现；
     - 出现在用户在 `reading`/`read` 论文中做过笔记或高亮的同一页。
   - 每篇上限降为 5 条，按跨论文次数与定义完整性排序；提供一键清空 `POST /api/knowledge/pending/dismiss-all`。单篇未入待整理的词保留在术语索引，可随时在全局检索或阅读页侧栏主动点「要学」。
3. **个人概念笔记（`concept_note`，迁移 0040）**：
   - 只追加修订表记录用户在概念上的理解笔记（支持置空清除），优先显示于「我的概念」小卡与概念详情并入 `memory_fts` 索引。

### 2. 未链接提及（`paper_mention`，迁移 0040）与五处提起时机
- 文库入库及笔记/回答保存时通过规范化 FTS5 与词边界匹配扫描短标题或显著缩写，记录零模型费用的 `paper_mention`，并接入 `memory-facts`、`reading-memory`、`memory-candidates`、阅读页内联引用笔记浮层、导读对比题参考与反向「扩展自/后来读」展示。

### 3. 开放 ACP 与保留既有学习阈值
- 在 `adapters/llm/acp.py` 实现同步 JSON-RPC 2.0 over stdio 客户端，严格限制仅用于 `ask`：`<data_dir>/acp-empty`（权限 `0700`）空工作目录、声明零文件系统/终端能力、拒绝所有 `session/request_permission`、`mcpServers: []`、设置只读环境变量、遇到任意 `tool_call`/`tool_call_update` 立即发送 `session/cancel` 终止进程树并丢弃输出；启用时探针自检。
- `MasteryPolicy` 间隔 `(1, 3, 7, 14, 30)` 与 3 次记得升「能应用」保持纯事件溯源；导读保持「点击后显示费用再生成」；发布包暂不接入苹果/Windows 付费签名，采用无签名跨平台 GitHub Actions 构建与验证。
