# 知识库重构调研（2026-11-16）

问题（用户 2026-11-16）：知识库页把关键词按字母顺序罗列，一眼看上去就不想看；即使弄懂了某个词，一大堆词堆在一起也没法用；这种交互不方便复习。

结论用于 [ADR 0022](../adr/0022-knowledge-base-restructure.md)。

调研方法：现状部分读代码和文档，并对本机真实库 `data/litgleaner.db` 做只读统计（2026-11-16，未写库、未调用模型）。外部部分标注【文档】（读过官方文档或源码）、【二手】（评论或论坛）、【推断】。

## 一、现状：问题出在哪一层

### 真实库的数字

| 项 | 数值 |
|---|---|
| `concept` 总数 | 1036 |
| 有 `concept_occurrence` 的论文 | 208 篇 |
| 用户打开过的论文（`reading_state`） | 8 篇，其中 7 篇有概念 |
| 来自用户打开过的论文的概念 | 45 个（4.3%） |
| 只在一篇论文里出现的概念 | 981 个（94.7%） |
| 出现在 3 篇及以上的概念 | 21 个 |
| 有核验过的作者定义的概念 | 238 个（23%） |
| 各概念的最高作用：core / prerequisite / mentioned | 717 / 179 / 140 |
| `answer_card` | 0 |
| `mastery_event` | 3 条，全是同一个概念上的手动改等级 |
| `concept_link` / `concept_merge_candidate` | 8 / 0 |
| 导读（`explanation.kind=guide`） | 2 篇 |

### 五个根因

1. **事实索引被当成了个人知识库。** 第 12.8 节规定知识库回答“我懂了什么”，但页面列的是 `concept` 全表：流水线提取过的 208 篇论文的全部术语，其中 200 篇用户没打开过。96% 的条目和用户无关，所以 193 / 200 显示“没见过”。
2. **列表被静默截断。** 前端请求 `limit=200`（接口上限），再用 `cards.length` 当总数，页面显示“全部 200”，实际 1036 条；按名称排序，所以只看得到数字和 A 开头的条目。各等级的计数也只统计了这 200 条。
3. **提取单位不是可以学习的知识单元。** `key_concepts` 只要求“从原文复制术语”，没有类型，也没有“值得记住”的门槛。结果里混着：通用概念（attention mechanism）、某篇论文自己起的方法名（ACS-ATCN、AHCNet、GGRNN）、数据集（DEAP、RflyMAD）、指标（F1-score、mIoU）、报告规范（PRISMA、GRADE）、实验设置（10-shot、2 C、3 C）、代码标识符（`fault_id`、`pandas.merge_asof`）。别名只做大小写和空白归一的精确匹配，同一概念的不同写法各占一行：`SHAP` 与 `SHapley Additive exPlanations (SHAP)`、`EEG` 与 `electroencephalogram (EEG)` 与 `Electroencephalography (EEG)`、`linear probe` / `linear probes` / `linear-probe`、`kNN` / `k-NN`。疑似重复只在生成导读时由模型提议，库里一条都没有。
4. **没有组织结构。** 唯一的排序是名称；课题筛选只是过滤；`concept_link` 只在生成导读时产生，全库 8 条，撑不起任何结构。列表行只有名称和三格进度条，77% 的概念没有可显示的定义。
5. **复习的门槛和单位都不对。**
   - 只有“能解释”及以上的概念才进复习计划（`domain/mastery.py`）。要到“能解释”，得先花钱生成导读、写回答、再花钱评价；真实库里没有任何概念走完这条路，唯一到期的一条来自手动改等级。
   - 这条规则把复习对象限定为“已经会的”，正在学、答错过的概念反而不复习，和间隔重复的用途相反。
   - 题型只有一种：“用自己的话说说 X 是什么”。
   - 入口是知识库页的第三个标签；首页的“今日复习”只是跳到这个标签。
   - 掌握程度靠用户在列表里逐条手改，1000 条不可能改完。

### 没有问题、应当保留的部分

- 概念事实与掌握判断分离；掌握程度由事件经纯函数算出，带 `policy_hash`。
- 作者原文、模型生成、用户写的三种内容分开显示。
- 复习自评不调用模型；会话组件“先回忆、再看参照、再自评”的流程。
- 合并只记决定、不改事实。

## 二、外部做法

### 逐项结论

| 问题 | 做法 | 出处 | 借 | 不借 |
|---|---|---|---|---|
| 自动产生的条目太多 | 自动标签与手动标签分开显示，可整体隐藏、一键清空 | Zotero【文档】 | 自动提取的术语默认不进主视图 | — |
| 同上 | 卡片可以停用：留在原处，但不进任何队列 | RemNote【文档】、Anki 的 suspend【文档】 | “不用记”只是不再出现，事实不删 | — |
| 同上 | 导入 → 摘录 → 制卡，逐级提炼；低优先级的可以永远不处理 | SuperMemo incremental reading【文档；优先级队列细节未读到】 | 候选区按重要程度排序，不要求清空 | 百分比优先级，过于复杂 |
| 同上 | 新卡每日限量；文档提示每天 20 张新卡会带来约 200 次复习 | Anki【文档】 | 每天进入复习的新概念设上限。本项目每条要回忆一段解释，成本高于卡片，上限应更低【推断】 | — |
| 怎么组织 | 文档按“备考 / 在学 / 维持 / 暂停”分状态，队列按状态排序 | RemNote【文档】 | 按来源（论文）分组，并带学习状态 | — |
| 同上 | 以前置关系为边的知识图驱动出题顺序；学习者看不到自己在图中的位置，被批评为黑箱 | Math Academy【文档】、Matuschak 的评论【文档】 | 前置关系只用来排序和显示某个概念的近邻 | 靠模型提议的稀疏关系驱动调度 |
| 同上 | 全局关系图在规模变大后拥挤、位置不稳定；用户改用局部图、检索和反链 | Obsidian 论坛【单帖】；另有一项投票称多数用户不用全局图导航【二手】 | 概念详情里列出近邻 | 全局力导向图 |
| 同上 | 自由选择的技能树改为单一路径，理由是用户不知道该点哪里 | Duolingo【二手】 | 首屏只给一个主操作 | — |
| 复习交互 | 首屏是今日目标和一个“练习 N 张”按钮；统计放在单独的标签 | RemNote【文档】；Anki 只显示新卡、学习中、到期三个数【文档】 | 知识库顶部和首页都直接进入复习会话 | 连续打卡、热力图 |
| 同上 | 复习卡嵌在正文里，先回忆再揭示；间隔 5 天起，五次成功后到 4 个月，忘了退一级而不是归零；早期用过 1、3、7、14 天，后来改为 5 天起 | Quantum Country【文档】 | 先回忆再揭示；一键回到原文位置 | — |
| 同上 | 部分答对要从严判为没记住；也可以只用两档 | Anki【文档】 | 给“模糊”写明含义 | — |
| 调度算法 | FSRS：py-fsrs 6.3.3，MIT，纯 Python，优化器才需要 torch【文档】；基准数据约 1 万名 Anki 用户，衡量的是遗忘预测的准确度，不是学习效果【文档】 | open-spaced-repetition | 复习记录保留评分和时间，以后可以零费用换算法 | 现在引入：没有证据表明它适用于“用自己的话解释一个概念”这种题型 |
| 学术场景 | 术语的定义按位置给出；可以只看某个术语在全文的用法；自动生成本篇术语表 | ScholarPhi（CHI 2021）【论文摘要】 | 术语的主场在阅读页正文旁；知识库页做跨论文汇总 | — |
| 同上 | 概念分为方法、数据集、效应、论点等类型 | Elicit【二手】 | 概念带类型，按类型浏览 | — |

### 认知科学依据

| 结论 | 出处 | 对设计的含义 |
|---|---|---|
| 提取练习比画概念图记得牢，而多数学生的预期相反 | Karpicke & Blunt 2011, Science【摘要】 | 把精力放在复习会话，不放在图谱 |
| 自己构建概念图的效果好于只看别人画好的 | Nesbit & Adesope 2006；Schroeder 等 2018【数值来自二手引用】 | 系统自动生成的图谱帮助有限 |
| 标记“懂了”不等于懂了 | Koriat & Bjork 2005【凭记忆引用，未重新核对】 | 自评不能单独把概念升到“能解释”，维持 ADR 0007 第 3 条 |
| 工作记忆约 4 个组块 | Cowan 2001【凭记忆引用，未重新核对】 | 一屏只放少量、成组的条目 |

### 共同点

1. 成熟的间隔重复产品没有一个把“全部条目的列表”当主界面。列表是查阅工具，放在二级；主界面是一个进入复习队列的按钮。
2. 自动产生的条目都有一道闸：单独标记、默认隐藏、限量引入、可以停用。
3. 结构来自来源（文档、论文）和学习状态，不来自全局图。

## 三、未验证

- 各产品首页组件的真实使用率没有公开数据，“哪些是摆设”只能从它们的取舍推断。
- SuperMemo 优先级队列的官方细节；RemNote 的 AI 制卡是否需要确认后入队。
- Recall、Heptabase、NotebookLM、Elicit 只有二手信息；Glasp、Mochi、Brilliant、Khan Academy、Scite 没查。
- FSRS 参数能否用于概念级的自我解释。
- 每日新概念上限、每次会话上限的合适取值，要用真实使用校准。

## 来源

- https://www.zotero.org/support/collections_and_tags
- https://help.remnote.com/en/articles/7950982-setting-priorities-and-disabling-flashcards
- https://help.remnote.com/en/articles/7925835-the-flashcard-home
- https://docs.ankiweb.net/deck-options.html 、https://docs.ankiweb.net/studying.html
- https://supermemo.guru/wiki/Incremental_reading
- https://docs.readwise.io/readwise/docs/faqs/reviewing-highlights
- https://mathacademy.com/how-our-ai-works 、https://notes.andymatuschak.org/Math_Academy
- https://forum.obsidian.md/t/whats-the-point-of-the-graph-view-how-are-you-using-it/71316
- https://blog.duolingo.com/new-duolingo-home-screen-design
- https://numinous.productions/ttft/
- https://github.com/open-spaced-repetition/py-fsrs 、https://github.com/open-spaced-repetition/srs-benchmark
- https://arxiv.org/abs/2009.14237
- https://doi.org/10.1126/science.1199327
- https://www.sfu.ca/~jcnesbit/research/nesbitadesope2006.htm 、https://doi.org/10.1007/s10648-017-9403-9
