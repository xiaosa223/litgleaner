# 个性化导读、回答卡片与复习

实现第 12.7 节（[ADR 0007](adr/0007-knowledge-base-and-personal-guidance.md)）的闭环：读前导读 → 读后用自己的话回答 → 评价 → 掌握程度沉淀进知识库 → 按间隔复习 → 下一篇导读按已掌握的内容定制。实测见 [2026-11-14](experiments/2026-11-14-guidance-real-model.md)。

## 用户看到什么

| 位置 | 内容 |
|---|---|
| 阅读页“导读” | “生成我的导读”（附费用估计）；生成后：这篇在做什么、带着读的三个问题、先弄懂的概念（按掌握程度标“新概念 / 见过 / 你已掌握”，新概念给类比并写明失效之处）、先读哪里。知识库变化后提示“可以重新生成”，不自动重做 |
| 阅读页“读后” | 三张回答卡片，先写后看：“提交，看评价”或“先存着”；评价逐个概念给“对 / 漏了 / 理解偏了”，附核验过的原文、参考答案和下一步建议；“评价有误？”写入反馈；修改回答保留旧版本 |
| 阅读页“导读”概念列表、“读后”关键概念 | 每个概念旁“要学 / 已懂 / 不用记”（已表态的显示当前状态和可改的操作）；读后只列核心和前置概念 |
| 知识库（[ADR 0022](adr/0022-knowledge-base-restructure.md)） | 顶部复习条（到期数和“开始复习”；没有到期时显示下次时间；没有在学概念时提示去待整理挑）；“待整理”按读过的论文分组，每篇最多 8 个核心、前置概念（标作用和类型），可“其余都不用记”；“我的概念”只含在学和已掌握，按最近（按周）、按论文或按类型（含“未分类”）分组，小卡显示类型，可筛状态、检索，计数和分页由服务端给出；概念详情：各篇论文定义并排、你写过的话、相关概念、出现位置、复习记录、改等级、不用记或恢复、合并候选 |
| 知识库概念详情、我的概念上方 | 相关概念（先懂 / 是它的前置 / 相似 / 对比，附理由；模型提议的可确认或删除，点名字跳转）；疑似同一概念“合并 / 不是”（只列至少一方在我的概念里的，标明“规则提示”或“模型提议”），合并后按一个概念记录 |
| 知识库“笔记” | 全部论文的笔记和高亮，最近修改的在前，可筛选，点出处跳回原页 |
| 设置“数据”、知识库“导出 Markdown” | 个人导出 zip：每篇论文一个 Markdown，我的概念（在学、已掌握）每个一个 Markdown，含回答的全部修订、模型评价、掌握程度和下次复习时间；不调用模型 |
| 复习会话 `/knowledge/review`（从今天“今日复习”和知识库复习条进入） | 全屏、一次一个概念：提示（重答、解释或辨认）→ 写回忆（可不写）→ 看参照（空格或 ⌘/Ctrl+Enter，保存回忆）→ 自评 1 记得 / 2 模糊 / 3 忘了；可以“回到原文”“已懂”“不再复习这个”；只有显式点击带费用提示的“帮我看看”才调用 `evaluate`。评价后仍可完成原来这次自评；中途退出再进恢复已保存回忆，概念详情也可查看和请求评价。结束显示各档数量和明天有几个 |

## 规则

- 掌握程度（`domain/mastery.py`，纯函数，带 `policy_hash`）：只有在读、已读的其他论文计为“见过”，待读、已放弃不计；当前导读仍排除这篇自身。打开待读论文会保留位置并转为在读，已读、已放弃保持原状。解释回答评价中该概念判“对”到“能解释”；对比、迁移题整题判对才到“能应用”；辨认名称的回忆即使答对也不提升到“能解释”，不作为已理解的原话锚点。在“能解释”上复习累计 3 次“记得”也到“能应用”。评价只升不降；用户改等级优先。
- 概念对用户的状态（`domain/concept_status.py`，不落表）：作用为核心或前置、出现在在读或已读论文里且没表态的是“待整理”；点了“要学”或写过回答的是“在学”；“能解释”以上是“已掌握”；点了“不用记”的不再出现。“要学”“不用记”是 `mastery_event` 的 `track`、`dismiss`，“已懂”是改等级事件，“恢复”是“要学”；三者以最新一条为准（改等级会清除“不用记”）。
- 在学和已掌握的概念都进入复习，不要求先到“能解释”；自评只推进间隔，不会把概念升到“能解释”。
- 复习间隔 1、3、7、14、30 天：记得进一档，模糊停在原档，忘了回到第一档（不降级）。到期队列（`domain/review_queue.py`）逾期最久的在前；从未复习过的概念每天最多 5 个，每次会话最多 20 个，两个上限计入 `policy_hash`（`mastery-v4`）。已保存但未自评的回忆优先恢复，评价改变到期日也不会使它消失。
- 出题形式（`domain/review_prompt.py`）按材料和已复习次数轮换：重答（有回答卡片时，提示当时的问题）、解释、辨认（有核验过且含术语的作者定义时，遮住术语）；解释的参照依次取判对的回答、作者定义、导读讲解（标模型生成）、原文页码。
- 掌握事件只存事实（评价的题型和判断、复习自评、用户定的等级），等级在读取时算出；规则变了零费用重算。
- 导读输入只含这篇论文的关键概念（最多 8 个）及其掌握程度、读者整题判对的旧回答原话、最多 20 个已掌握概念的名称和学到它的论文标题（供判断是否同一领域；只有机制真正相近时才用知识库类比和对比，跨领域时用日常类比），以及研究画像。指纹覆盖全部输入。
- 没有提炼结果时不生成导读（概念来自提炼）。
- 模型任务 `guide`、`evaluate`（`config/llm.yaml`），提示词在 `prompts/`；输出过 JSON Schema，原文引用逐条 `verify_quote`，没通过的不显示，整段标“模型推断”。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/papers/{id}/guide` | 导读、是否过期、生成计划（`plan_hash`、费用估计）、三张卡片 |
| POST | `/api/papers/{id}/guide` | `{plan_hash}`，确认后排队 |
| POST | `/api/papers/{id}/guide/{guide_id}/answers` | `{question_index, text, evaluate}`，追加一次修订 |
| POST | `/api/papers/{id}/answers/{card_id}/evaluate` | 对已存回答请求评价 |
| POST | `/api/papers/{id}/answers/{card_id}/wrong` | 标记评价有误 |
| GET | `/api/knowledge/summary` | 复习条：`due`、`next_due_at`、`tomorrow`，以及在学、已掌握、待整理的数量 |
| GET | `/api/knowledge/mine` | 我的概念：`status=all\|learning\|mastered`、`group=recent\|paper\|kind`、`q`、`limit≤200`、`offset`；返回分组行 `items`、行数 `total`、匹配概念数 `concepts`、各状态计数 `counts` |
| GET | `/api/knowledge/pending` | 待整理：按论文分组（`limit≤50`、`offset`），`papers`、`concepts` 为总数 |
| GET | `/api/knowledge/concepts/{id}/personal` | 概念详情：状态、掌握程度、各论文出现与定义、回答、相关概念、合并、复习记录 |
| GET | `/api/papers/{id}/concept-states` | 这篇论文的概念及其对用户的状态 |
| POST | `/api/knowledge/concepts/{id}/stance` | `{stance: track\|dismiss}` 要学、不用记（恢复也是 `track`） |
| POST | `/api/knowledge/papers/{id}/dismiss-pending` | 这篇论文待整理的概念全部不用记，返回 `{dismissed}` |
| POST | `/api/knowledge/concepts/{id}/level` | `{level}` 用户改等级（“已懂”= 2） |
| GET | `/api/knowledge/review` | 本次复习会话：`items`（含出题形式和参照）、到期总数 `due`、会话上限 `limit` |
| POST | `/api/knowledge/concepts/{id}/recall` | `{text, review_key}` 保存本次到期复习回忆，重复文字复用已有修订 |
| GET | `/api/knowledge/recalls/{card_id}` | 已保存回忆、评价及队列状态，不调用模型 |
| POST | `/api/knowledge/recalls/{card_id}/evaluate` | 对回忆显式请求评价，复用 `evaluate` 与预算 |
| POST | `/api/knowledge/concepts/{id}/review` | `{rating, card_id?}` 自评；无卡片时要求已到期，有卡片时允许完成原来那次复习并幂等去重 |
| GET | `/api/knowledge/merges` | 待确认的疑似同一概念（至少一方在我的概念里），`source` 为 `model`（导读时模型提议）或 `rule`（登记概念时宽松键规则产生），理由文案由代码给出 |
| POST | `/api/knowledge/decisions` | `{target, decision}` 确认或删除关系、合并提议 |
| GET | `/api/notes` | 全部笔记和高亮 |
| POST | `/api/exports/mine` | 个人导出 zip（`{include_pdfs}`） |

表：`explanation`（`kind=guide`）、`answer_card`、`answer_evaluation`、`mastery_event`（迁移 0022；0028 加入 `track`、`dismiss`），`paper_correction`（0023），`concept_link`、`concept_merge_candidate`、`concept_decision`（0024；0029 加入 `source`，`guide_id` 可空并回填规则候选）。0030 加入概念类型，0031 只允许空类型补填一次，其余事实字段不可改。0032 为回答卡片增加复习来源、复习标识和题目；导读与复习来源互斥，回答与评价仍只追加。含复习回忆时拒绝有损降级。决策见 [ADR 0023](adr/0023-learning-evidence-and-review-recall.md)。
