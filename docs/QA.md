# 边读边问

## 会话

问答后端按 ADR 0019 使用会话。`scope=paper` 绑定已解析论文，接受选区和零基页码；`scope=library` 不绑定论文，不接受选区或页码，只在当前文库检索；`scope=canvas`（[ADR 0035](adr/0035-research-canvas.md)）绑定研究台面（`canvas_id`），不接受选区或页码，将候选范围聚焦在画布上的论文、作者原文摘句以及研究者写的想法、结论和连线理由，回答仍留在助手栏。三个入口共用冻结、核验和排队流程。前端对话界面由独立改动接入。

会话标题默认为首问前 30 字，可修改为 1–60 字的非空白标题。会话列表按 `updated_at`、ID 倒序，`last_question` 是最近问题前 200 字。问题与回答只追加，不提供删除接口。

## 模型与接口

问答使用 `ask` 任务，可通过模型设置接口配置，也可在 `llm.yaml` 中显式加入：

```yaml
tasks:
  ask: {provider: main, model: YOUR_MODEL, prompt: ask}
```

目前使用结构化 API 输出。提问后保存用户原文并排队，由常驻服务优先执行按需任务；只查历史、状态或重复提交相同请求不会调用模型。命令行可用 `litgleaner run --stage ask` 处理待答问题。

| 接口 | 用途 |
|---|---|
| `GET /api/qa/threads?scope=paper&paper_id=<id>` | 本篇会话列表 |
| `GET /api/qa/threads?scope=library` | 全库会话列表 |
| `GET /api/qa/threads?scope=canvas&canvas_id=<id>` | 本画布会话列表 |
| `POST /api/qa/threads` | 新建会话，201 |
| `PATCH /api/qa/threads/{id}` | 修改标题 |
| `GET /api/qa/threads/{id}/messages` | 最近 50 个问答视图，时间、ID 正序；`limit` 为 1–100 |
| `POST /api/qa/threads/{id}/messages` | 提问，返回 202 和 QAView |
| `GET /api/qa/questions/{id}` | 只读单题状态和答案 |
| `GET /api/qa/questions/{id}/events` | 按问题订阅 SSE |
| `POST /api/qa/questions/{id}/annotation` | 完成后保存为当前论文批注；全库问题拒绝此操作 |

旧 `/api/papers/{paper_id}/qa` 系列接口已删除。所有写入沿用启动会话、Host/Origin、CSRF 保护。`request_id` 在同一会话内幂等：相同内容返回原问题，不同内容返回 422；不同会话可复用。读取、刷新、重复提交不调用模型。

### JSON 示例

新建论文会话：

```http
POST /api/qa/threads
X-CSRF-Token: <session csrf>
Content-Type: application/json

{"scope":"paper","paper_id":"PAPER_ID"}
```

```json
{"id":"THREAD_ID","scope":"paper","paper_id":"PAPER_ID","title":"","created_at":"2026-11-16T12:00:00+00:00","updated_at":"2026-11-16T12:00:00+00:00","last_question":null}
```

全库会话请求是 `{"scope":"library"}`。改名请求为 `PATCH /api/qa/threads/THREAD_ID`，正文 `{"title":"方法比较"}`，返回更新后的会话。

提问：

```http
POST /api/qa/threads/THREAD_ID/messages
X-CSRF-Token: <session csrf>
Content-Type: application/json

{"text":"这个方法为什么有效？","selection":"We found it works.","page":1,"request_id":"client-001"}
```

```json
{"thread_id":"THREAD_ID","question":{"id":"QUESTION_ID","thread_id":"THREAD_ID","paper_id":"PAPER_ID","request_id":"client-001","text":"这个方法为什么有效？","selection":"We found it works.","page":1,"reading_language":"zh-CN","created_at":"2026-11-16T12:00:01+00:00"},"answer":null,"state":"queued","code":null}
```

会话消息接口返回 QAView 数组。完成后 `state=done`，`answer` 含 `question_id`、`statements`、模型和冻结清单；陈述例如：

```json
{"text":"该方法在这项实验中有效。","citations":[{"paper_id":"PAPER_ID","page":1,"quote":"We found it works."}],"inference":false,"note_citations":[],"mentioned_paper_ids":[]}
```

### 实时事件

通道只属于同一 AppContext 的本进程执行。事件数据是 JSON，草稿是完整文字快照，收到新 `draft` 时替换旧草稿；schema 修复重试会先发送空草稿。草稿不带引文、不入库，不能保存为笔记。

```text
event: phase
data: {"phase":"retrieving"}

event: phase
data: {"phase":"sending"}

event: phase
data: {"phase":"generating"}

event: draft
data: {"text":"该方法在这项实验中有效。"}

event: phase
data: {"phase":"verifying"}

event: final
data: {"question_id":"QUESTION_ID"}
```

`final` 在核验答案写库之后发送；客户端再 GET 单题或会话消息，用核验答案替换草稿。失败发送 `event: error` 与 `{"message":"可读原因"}`。问题未在此进程执行时发送一次 `event: not_live` 与 `{"message":"不在本进程执行"}` 后结束，应退回只读轮询。断开订阅不取消后台任务或计费。

事件缓存默认每订阅 16 条、每问题 64 个订阅、最多 128 个执行中问题；满载时丢弃旧中间事件，终态保留到消费或通道结束。连接关闭会释放订阅。草稿按 200ms 或 400 字符节流，结束刷新。

结构化网关优先使用可选 `StructuredStream`，结束后走与普通调用相同的 schema 校验、一次修复、预算检查和账本记录。未实现协议的适配器退回普通调用，只显示阶段。

## 迁移与回滚

`0027_qa_threads` 接在工作区 `0026` 后：旧记录按论文创建 ULID 会话并回填问题与答案，保留不可变与 FTS 触发器。旧论文数据升级、降级可无损往返。

旧结构没有全库消息，也不允许同篇多个会话复用请求 ID。存在这两种新数据时，降级明确失败并保留当前数据和版本；需先备份并迁移这些数据，不能通过删除问答完成回滚。

## 来源与回答证据

新问题的上下文可包含本篇原文、文库内相关论文、当前有效的已核实关系，以及用户批注和历史问题。来源在完整消息中明确区分：

| 来源 | 内容与版本 | 回答引用 |
|---|---|---|
| `author` | 指定论文、文档和零基页码的连续原文 | `citations`：`paper_id`、`page`、`quote` |
| `note` | 有效批注或回答卡片的用户正文，以完整规范记录的哈希冻结版本；回答卡片的规范源 ID 为 `answer_card:<id>` | `note_citations`：`paper_id`、`source_id`、`kind: "note"`、`quote` |
| `question` | 用户历史问题原文，以完整规范记录的哈希冻结版本 | `note_citations`：`paper_id`、`source_id`、`kind: "question"`、`quote` |
| `model_backgrounds` | 当前有效提取的 `summary`、`problem`、`approach` 片段，冻结提取 ID、输入、生产者及内容指纹 | 仅作模型背景，不接受为作者原文或用户引文 |

批注中的作者原文 `quote` 不作为用户笔记正文；模型回答也不参与用户来源召回。没有页码的笔记保留无页码状态，不伪造 PDF 位置。

回答由 `statements` 组成，每项包含 `text`、`citations`、服务端算出的 `inference`、`note_citations` 和 `mentioned_paper_ids`。每条引文必须同时存在于当前规范源、单个实际发送的连续片段，以及清洗后完整 JSON 的对应来源中。作者引文还须匹配同一论文的原页；相同页码不能借用另一篇的文字，多个独立片段不能拼成一条引文。

提及外部论文时，模型通过 `mentioned_paper_ids` 和 `[[paper:<id>]]` 明确身份；该陈述的每篇外部论文都必须由该论文的有效作者原文或用户引文覆盖，缺少任何一篇时整条丢弃。实际发送的外部论文 ID 或完整标题出现在陈述中但未声明，也会拒绝；这项检查针对明确身份，不能保证识别所有未写身份的自然语言暗示。本篇无有效依据的陈述保留为 `inference=true`。全部陈述被丢弃时，保存对应阅读语言的服务端“证据不足”结果，任务正常完成，重试不再次收费。

引用核验只能证明引文存在于解析文字或规范用户记录，仍需以 PDF 原文核对关键数字和公式。

关联批注保留问答的结构化来源：通过 `qa_question_id` 查询单题接口即可读完整回答。模型回答继续只按模型来源进入检索，不复制进“用户笔记”的索引。用户编辑批注正文不会改写原问题或模型答案。

状态包括 `queued`、`retrying`、`done`、`failed`、`configuration_required` 和 `budget_exceeded`。新问题缺模型时返回稳定的 `model_configuration_required`，不写入问题或任务。预算耗尽时保留 pending，恢复预算后继续。模型费用按论文记录，提供方已报告用量的失败响应也计费。

## 有界混合召回

选区及本篇原文优先，所在章节和页码参与词法排序。FTS 先限定当前论文或仍在文库的论文、来源类型和作者身份，再读取最多 64 个完整来源候选并核对当前版本；模型回答及提取摘要不作为作者原文或用户笔记命中。最多取三条业务状态有效且当前证据完整可核验的关系，携带双方原文；已过期或无法完整核验的关系跳过并说明。

FTS 的查询与搜索副本共用[统一字形协议](SEARCH.md)，支持全角、`ß` 及组合字符。召回后仍使用真实原文核对规范笔记、问题和原页，保留既有来源版本与冻结消息；规范化后相等的伪造索引不能通过逐字核验。

已就绪的[本地向量](LOCAL-EMBEDDINGS.md)可计算临时问句向量，从有效论文缓存召回最多五篇正相似度论文，并重排最多 64 个原文候选；词法、有效 FTS 分数及非负余弦共同影响顺序。没有资产、关闭向量、模型身份变化或推理失败时给出降级说明，词法、FTS 和有效关系继续工作。提问准备不下载模型、不隐式重算或写入论文向量，也不调用收费模型。

全部来源共用两百万字符、四千个来源的扫描上限。完整系统提示、问题、选区、画像、论文身份和标题、关系、笔记、模型背景及清洗后 JSON 与隔离包装合计按保守估算限制为 **4000 token**。为可用记忆保留有界份额，外部来源按完整条目取舍。选区必须存在于指定页且完整放入预算，否则拒绝提交并要求缩小范围。同一文档在一次准备或复核中只读一次；坏归档按论文隔离。

## 冻结、复核与历史

新问题排队时冻结实际系统提示、清洗后的完整消息、研究画像、阅读语言、切分版本、主论文全文内容指纹及实际发送来源。请求生产者指纹包含记忆协议、输出 schema、提示词、请求模型和提供方；问题与任务按会话和 `request_id` 同事务幂等保存。实际发送的来源、论文标题、关系摘要和模型背景必须与冻结清单对应。

当前论文和本轮证据涉及的库内论文可以随上下文附带 `paper_metadata`，包含已有作者、发表日期、载体、ISSN 和学术标识符，计入同一 4000 token 预算。书目用于识别论文和回答书目问题，页级引用仍逐字核对原文。已发送书目发生变化时需重新提问。此处沿用本地书目快照，编排参考 [PaperQA2 的元数据与证据流程](https://github.com/Future-House/paper-qa)。

执行分三轮复核：

1. 调用模型前读取一致快照，检查配置、完整消息及规范来源；发现变化或无法完整核验时要求重新提问。
2. 模型返回后读取新快照，重新读取已发原文并核对笔记、问题、关系和提取版本，再逐条校验回答引文。
3. 保存前在短事务中重读所用规范行与配置指纹，阻止复核后发生的记录变化；文档读取位于写锁之外。

新增未选中的笔记、问题或关系不会扩张旧问题。已使用来源被编辑、软删除、退出文库，或所用关系被拒绝、替代及证据过期时，需要重新提问。已有历史答案继续可读，不自动重做。

新答案保存完整 `context` 和 `request_producer_version`，任务清理后仍可独立核验。统一 [`stale`](STALE.md) 使用固定 **22 次 SELECT** 的批量快照，包括当前有效批注、回答卡片及有效画布、节点和连线；事务外核验，不逐答案补查或进行向量推理。新答案指纹与证据完整且匹配时可为 `current`；旧答案缺少完整请求生产者时保留 `unknown`，已知失配仍优先标为 `stale`。

画布会话只检索有效画布上的论文和摘句所关联的真实论文，包括尚未进入文库的论文。画布想法、结论、改主意条件和连线理由单独冻结为 `canvas_notes`，在完整消息中标明 `[你写的]`，与作者原文来源分开，不伪造论文 ID 或页码。实际发送的用户记录在调用前、返回后和最终写锁内复核；编辑、删除或父画布删除会停止旧任务，新增未发送记录不会扩张旧问题。回答仍留在助手栏，不写回画布。

全文摘句在普通全文候选前按当前规范文档与实际页码核验并优先加入作者来源；摘要摘句单独以 `canvas_excerpts` 冻结，标明 `[作者原文]` 和无 PDF 页码，只提供上下文、不冒充页级引文。两者均复核实际使用的节点和规范原文。FTS 先于普通画布全文扫描消费候选配额，避免无关长文耗尽回答卡片与精确命中的扫描空间。

论文会话问答继续分别按用户和模型身份进入全局 FTS 检索。[全局混合检索](SEARCH.md)仅对论文元数据叠加论文余弦，不把模型回答变成作者证据。同一会话最近四轮已完成对话作为语义历史，最多 600 token；历史不是引用证据，仍计入总输入 4000 token。全库及画布会话没有本篇原文优先档，其所有论文身份都按外部论文规则核验。尚无规范源表的可编辑读后卡片待对应功能接入。

本功能使用隔离数据库及离线适配器验证；另已通过上述单篇真实 API、钥匙串、浏览器、选区及引文验收。跨论文记忆的真实模型质量、真实嵌入效果、Windows 真机仍待实测；当前进度见 [ROADMAP.md](ROADMAP.md)。
