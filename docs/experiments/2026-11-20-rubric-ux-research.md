# 评分准则界面的竞品与设计调研

调研日期：2026-11-20。触发原因：用户反馈“评分标准那里太过笼统，一看上去不知道应该调什么，到底是增大还是变小”。

调研方式：只读公开网页（官方文档、帮助中心、论文页面、开源仓库 README），未登录、未提交任何内容。多数条目来自网页检索摘要与官方文档片段，没有逐页截图；“界面描述”一栏据文档文字整理，标“二手”的条目来自第三方指南，界面细节可能已经变化。

## 1. 现状：用户到底在调什么

当前“评分准则”标签（\`web/src/pages/TopicRubric.tsx\`、\`web/src/pages/RankingPreview.tsx\`、\`web/src/rubricForm.ts\`，默认配置 \`config/rubrics/default.json\`）由下列控件组成：

| 控件 | 现在的形态 | 用户看不懂的地方 |
|---|---|---|
| 场景预设模板 | 卡片按钮，点一下整套替换草稿 | 不知道换上后与当前有什么不同、会让哪些论文升降 |
| 维度权重（相关性 35、创新性 25、证据可信度 20、可复用性 20） | 每个维度一条 1–100 的滑块，显示百分比；合计必须等于 100，否则提示“一键凑齐 100%” | 调高一个维度其实等于调低其他维度，界面没有表达这种此消彼长；滑块数值没有对应到“哪些论文会因此上来” |
| 最低门槛 | “≥ 1–4 分”下拉，只对不需全文的维度出现 | 不知道会挡掉几篇、挡掉的是哪些 |
| 评判问题与 0/3/5 分锚点 | 自由文本 | 改了它会导致旧论文不可比、需要付费重评，但编辑时没有就地提示 |
| 期刊影响力、被引影响力 | 开关 + 0–50 滑块 + 预印本策略下拉 + 最低影响因子 + 允许分区 | “豁免/基准/一票否决”三档对排序的后果没有写出来 |
| 新论文保护期（天） | 数字输入框 | 调大、调小各意味着什么没有说明 |
| 低引旧文硬过滤 | “满 N 年且被引少于 M 次时直接不推送” | 不知道会过滤掉多少篇 |
| 分档分数线（必读 ≥80、周报 ≥60） | 数字输入框 | 不知道每档会有多少篇，调高后“必读”会不会空了 |
| 缺全文临时关注线 | 数字输入框 | 术语本身就难懂 |
| 排名预览 | 右侧面板，草稿下前 5 篇的“第 a 名 → 第 b 名、分数、等级变化” | 只显示新前 5，看不到被挤出去的论文、看不到各档人数变化；分数线和门槛改动的效果基本看不出来 |

后端 \`src/litgleaner/application/rubric_preview.py\` 已经能用已有评估零费用重算整份排名（\`baseline\` 与 \`adjusted\` 两份完整字典），只是截了前 5 篇返回。也就是说，“给出更多后果信息”在架构上不需要新的模型调用。

## 2. 参考对象

### 2.1 学术推荐与提醒

**Semantic Scholar Research Feeds**
- 做法：不让用户调权重。用户把论文存进库（正反馈）、在推送里点“Not relevant / Less like this”（负反馈），以此训练个人推荐模型；推送每天刷新，只取近 3 个月的新论文。帮助页建议起步时“存约 5 篇相关、标约 3 篇不相关”，邮件提醒在评满 5 正 3 负后自动开启。
- 关键交互：评价按钮就挂在每条推荐卡片上；界面直接告诉用户“评得越多越准”，并给出起步的数量目标。
- 出处：https://www.semanticscholar.org/faq/research-feed-recommendations ，https://www.semanticscholar.org/faq/manage-alerts
- 研究延伸：FeedLens（UIST 2022，Semantic Scholar 团队）把用户已经建好的 Feed 当作“镜头”复用到作者、机构、刊物的搜索排序上，15 人被试内实验显示参与度升高、认知负担降低。https://arxiv.org/abs/2208.07531

**Scholar Inbox（图宾根大学）**
- 做法：每天按预测相关度排序推送；每篇有赞/踩按钮，每次评价后立刻重训模型。冷启动时用主动学习：挑选处在模型决策边界附近和略高于边界的论文请用户评，并配一张“科学地图”帮用户找方向。
- 关键交互：系统主动挑“最拿不准的论文”来问，而不是让用户自己想该调什么。
- 出处：https://arxiv.org/abs/2504.08385 （ACL 2025 Demo）

**arxiv-sanity-lite（Karpathy）**
- 做法：用户给论文打标签，系统对每个标签用 TF-IDF 上的线性 SVM 给新论文打分排序，每日邮件按标签推送。Semantic Scholar 的推荐器自述是它的扩展。
- 关键交互：偏好表达等于“把例子论文放进一个桶”。
- 出处：https://github.com/karpathy/arxiv-sanity-lite

**Google Scholar 提醒 / 推荐文章**
- 做法：推荐以用户个人档案里的论文为基础，没有任何可调参数；可关注作者的新文、新引用、相关文章。第三方图书馆指南指出“相关”如何判定并不透明。
- 启示（反例）：零控制、零解释，研究者只能接受或退订。
- 出处：https://libguides.msoe.edu/google-scholar/alerts-profiles （二手）

**Feedly Leo（AI 优先级）**
- 做法：用户在“Train Leo”里按主题、按“Like Board”（一组喜欢的文章）、按商业事件建立优先级；被优先的文章带绿色标记，标记写着命中了哪条优先级，点开能看到“为什么被优先”的简短解释和就地修正训练的控件。还有“Less like this”/静音过滤：反馈弹窗问“你不喜欢这篇的什么？”，选项是“重复”“静音某网站”“静音某主题（列出该文被打上的标签）”。
- 关键交互：解释和修正放在同一处；负反馈让用户选“原因”，而不是只点踩。
- 出处：https://feedly.com/new-features/posts/feedly-ai-and-mute-filters ，https://docs.feedly.com/article/854-how-ask-ai-and-research-select-articles （部分为二手）

**Elicit 系统综述筛选**
- 做法：根据研究问题自动建议纳入/排除标准，用户可接受、修改或新增；标准分“严格”和普通，任何一条严格标准不满足即排除，其余按“满足全部标准的可能性”排序。每篇给筛选分数和“满足了哪几条”的汇总列，每个决定附排除理由、逐条得分和原文引用。
- 关键交互：门槛（严格标准）和排序（可能性）分开表达；每条判断都能下钻到原文证据。
- 出处：https://elicit.com/solutions/literature-review ，https://support.elicit.com/en/articles/14758171-filtering-in-elicit

**ResearchRabbit / Connected Papers**
- 做法：都从“种子论文”出发。ResearchRabbit 给出 Similar / Earlier / Later Work 三个方向；Connected Papers 用共被引与文献耦合算相似度画图，并明确声明“图上靠近只代表引用模式相似，不代表结论一致”。
- 关键交互：用户不调任何权重，用例子论文表达兴趣；系统说明“相似”是怎么定义的。
- 出处：https://www.connectedpapers.com/about ，https://www.researchrabbit.ai/articles/guide-to-using-researchrabbit

**scite**
- 做法：把每条引用标成“支持 / 反对 / 提及”，显示引用所在句子；Zotero 插件把三种计数直接显示在文献库里。
- 启示：把一个抽象分数（被引数）拆成用户能读懂的成分，并给出原句。本项目的“被引影响力”可以借鉴“拆成分”。
- 出处：https://scite.ai/features ，https://github.com/scitedotai/scite-zotero-plugin

**zotero-arxiv-daily 等开源每日推送**
- 做法：用 Zotero 库里论文的摘要向量与新论文求加权平均相似度，新加入库的论文权重更高；有的 fork 在配置里写“主题 80% / Zotero 20%”。
- 启示：权重如果存在，通常是二选一的“配比”，而不是四五个独立滑块。
- 出处：https://github.com/TideDra/zotero-arxiv-daily

### 2.2 通用排序调参界面

**Algolia：自定义排序与可视化编辑器**
- 做法：自定义排序是“平局决胜”规则，按列出的顺序依次比较；文档专门提醒“属性精度太细会让后面的属性永远用不上，应先取整或分桶”。结果列表每条有一个小徽章，悬停显示“这一条是被哪一个决胜条件排到这里的”。Visual Editor 在规则上线前用与正式页面相同的卡片布局预览效果，可存草稿再发布。
- 关键交互：每条结果能回答“我为什么在这个位置”；改动先看预览、再发布。
- 出处：https://www.algolia.com/doc/guides/managing-results/must-do/custom-ranking ，https://www.algolia.com/products/visual-editor/ ，https://support.algolia.com/hc/en-us/articles/13998838034321

**Elastic App Search：Relevance Tuning（已在 9.0 停用）**
- 做法：左侧调字段权重（1–10，0 表示不参与）和加权规则，右侧有一个预览搜索框，实时显示调整后的结果，不需要重建索引。
- 关键交互：控件和结果并排、即时联动。
- 出处：https://www.elastic.co/blog/a-walk-in-the-park-with-elastic-app-search-sample-engines ，https://www.elastic.co/guide/en/app-search/current/result-settings-guide.html

**Elasticsearch \`_explain\` 与 \`rank_eval\`**
- 做法：\`_explain\` 把一篇文档的分数拆成树状的各项贡献；\`rank_eval\` 让人先给一组样例打“相关/很相关/不相关”，再用 NDCG、MRR 等指标量化排序好坏。
- 启示：用“一组人工标过的例子”来评价配置好不好，而不是凭直觉看权重数字。
- 出处：https://www.elastic.co/docs/reference/elasticsearch/rest-apis/search-rank-eval

**Coveo Debug Panel / Bloomreach 算法权重**
- 做法：Coveo 的 rankingInfo 把每条结果的总分拆成文档权重和词项权重，并指出“所有结果都相同的分项不影响排序”；Bloomreach 调整营收、加购等指标的权重时，可预览规则产生的确切商品顺序。
- 出处：https://docs.coveo.com/en/434/ ，https://documentation.bloomreach.com/discovery/docs/algo-weight-customization

**招聘打分卡（Greenhouse 等）**
- 做法：招聘团队为岗位定义考察项，面试官按“强烈否定 … 强烈肯定”的语义量表打分再汇总；多篇来源称 Greenhouse 刻意不按分数自动排序或拒绝。
- 启示：量表每一档用语义词描述，而不是裸数字。证据较弱（多为第三方博客）。
- 出处：https://enhancv.com/blog/how-does-greenhouse-work/ （二手）

### 2.3 多准则决策工具

**1000minds（PAPRIKA 方法）**
- 做法：不让用户直接填权重。每次给出两个只在两条准则上不同的假想选项，用户选更喜欢的一个；系统按传递性跳过冗余问题，用线性规划从回答中反推出各准则权重，再给所有备选打分排序。官方把它与 AHP 对比：AHP 要用户评“A 比 B 重要几倍（1–9 级）”，PAPRIKA 只问“选哪个”。
- 关键交互：问题是具体的取舍，回答是二选一。
- 出处：https://www.1000minds.com/decision-making/pairwise-comparison ，https://www.1000minds.com/decision-making/what-is-mcdm-mcda

**层次分析法（AHP）**
- 做法：两两比较准则的相对重要性，计算一致性比率 CR，CR 超过 0.1 时要求修正判断；较新的交互工具在矩阵里高亮不一致的格子。
- 启示：两两比较本身会出现前后矛盾，界面要能指出矛盾在哪里；9 级量表会放大不一致。
- 出处：https://www.1000minds.com/decision-making/analytic-hierarchy-process-ahp ，https://pmc.ncbi.nlm.nih.gov/articles/PMC12144522/ ，开源示例 https://github.com/gbrlpzz/pairwise

**ValueCharts（UBC）**
- 做法：加权总分画成表格里的堆叠条，每段宽度等于“该准则得分 × 权重”；拖动列宽就是调权重，所有备选的排序即时重排，用来做敏感度分析。
- 出处：https://www.cs.ubc.ca/group/iui/VALUECHARTS/ ，https://www.cs.ubc.ca/~carenini/PAPERS/avi04published.pdf

**LineUp（InfoVis 2013）**
- 做法：多属性排序表，组合分画成堆叠条，拖动列头宽度调权重；在两次排序之间画斜线图（slope graph），一眼看出谁升谁降。作者评估发现最受认可的是“交互式细调权重”。
- 出处：https://vdl.sci.utah.edu/publications/2013_infovis_lineup/

**WeightLifter（InfoVis 2016）**
- 做法：论文开篇就指出“权重对决策者很抽象，只能凭模糊直觉设定”。它不只看单个权重点，而是画出整片“权重空间”：在哪些权重区间内某个选项始终排第一，当前设定离改变结论还有多远。
- 启示：直接回答用户的“调大还是调小、调多少才有用”。
- 出处：https://jku-vds-lab.at/publications/2016_infovis_weightlifter/

**Podium（IEEE TVCG 2018）**
- 做法：用户在表格里把几行拖到自认为正确的位置，系统用 Ranking SVM 反推属性权重并重排全表；循环往复，同时把推出的权重展示给用户，帮助用户发现自己的隐含偏好。
- 启示：“把这篇拖到那篇前面”比“把创新性从 25 调到 30”自然得多。
- 出处：https://gvu.gatech.edu/research/projects/podium-ranking-data-using-mixed-initiative-visual-analytics

### 2.4 HCI 研究：可控与可解释推荐

**TasteWeights（RecSys 2012）与 SmallWorlds（EuroVis 2010）**
- 做法：把“用户偏好 → 中间来源 → 推荐结果”画成分层图，每个节点旁有滑块，拖动后连线粗细和推荐列表实时变化。
- 证据：同组的 Knijnenburg 等人（RecSys 2012，N=267）分别操纵“可检视（完整图 vs 仅列表）”和“可控制（不可调 / 调条目 / 调好友）”，两者都通过提高“可理解性”改善主观体验，可控组的检视时间还更短。
- 出处：https://www.semanticscholar.org/paper/8da89a2ec51db1cb11fd8805046d445a1a701a6d ，https://ics.uci.edu/~kobsa/papers/RecSys2012.pdf ，https://diglib.eg.org/items/a0820d7e-1cb2-444c-849d-7c8900473686

**SetFusion（IUI 2014 / IJHCS 2015）与 Conference Navigator**
- 做法：学术会议论文推荐。用滑块调节几种推荐方法的占比，旁边的韦恩图显示每篇论文是被哪几种方法同时推荐的，点击区域即可筛选。Tsai 与 Brusilovsky 后续在同一系统上加了散点图和多个相关性滑块，并研究“可控 + 可解释”的组合效果。
- 启示：滑块旁边必须有一个能看到“滑块在影响谁”的视图。
- 出处：https://d-scholarship.pitt.edu/25928/1/IJHCS-SetFusion-after-rev-AcceptedCHanges.pdf ，https://link.springer.com/article/10.1007/s11257-020-09281-5

**Spotify 推荐控制实验（Jin、Tintarev、Verbert，UMAP 2018 及后续）**
- 发现：雷达图比一排滑块让用户发现更多新歌；高层级控制效果最好但认知负担最高；多种控制组合时，“调用户画像 + 调算法参数”收益最大。
- 出处：https://dl.acm.org/doi/10.1145/3209219.3209223

**Jannach 等：推荐系统中的用户控制综述（EC-Web 2016）**
- 内容：把控制分为“偏好获取阶段的控制”和“结果呈现阶段的控制”，并调研了 Amazon 已有控制功能的实际使用，指出许多控制入口难找、后果不清楚。
- 出处：https://www.semanticscholar.org/paper/525c1f5c570cf7c70f88ada8d8ad8c9d53e6c6b6

**Tintarev 与 Masthoff 的解释目标框架**
- 内容：推荐解释的七个目标——透明、可修正（scrutability，“让用户能告诉系统它错了”）、信任、有效、说服、效率、满意；目标之间可能冲突，透明不一定带来信任，前提是解释要看得懂。
- 出处：https://www.researchgate.net/publication/294285834_Explaining_Recommendations_Design_and_Evaluation

**Kulesza 等：解释式调试（IUI 2015）**
- 内容：系统先说明每个预测的理由，用户再把修正“讲回”给系统；原则包括解释要忠实、不过度简化、不压垮用户、可迭代。实验中用户对系统的理解提升 52%，纠错效率最高翻倍。
- 出处：https://openaccess.city.ac.uk/id/eprint/13819/

## 3. 归纳：可直接落地的设计原则

1. **每个控件写清“往哪边调会怎样”**。权重、门槛、分数线、保护期都在控件旁给两行后果：“调高 → … / 调低 → …”。WeightLifter 指出权重本身对人是抽象的；招聘打分卡用语义词代替裸数字。
2. **调整即时显示后果，而且显示的是“变化”而不是“新结果”**。像 Elastic、Algolia、LineUp 那样控件与结果并排联动，并像 LineUp 的斜线图那样标出谁升、谁降、谁被挤出、谁新进来；分数线和门槛的后果用“各档人数 前→后”表达。
3. **用例子论文代替抽象维度**。Semantic Scholar、Scholar Inbox、arxiv-sanity、ResearchRabbit 都不让用户调权重，而是让用户指认“这篇要、那篇不要”。用户能评价论文，未必能评价“创新性该占几成”。
4. **成对比较或拖动排序代替直接填权重**。PAPRIKA 用“两篇里你先读哪篇”，Podium 用“把这篇拖到那篇前面”，再由系统反推权重；推出的权重仍展示出来供用户确认，并像 AHP 那样指出前后矛盾的回答。
5. **每篇论文能回答“我为什么排在这里”**。参考 Algolia 的排序徽章、Coveo 的分项拆解、Feedly 的“为什么被优先”：用堆叠条展示“分项等级 × 权重”的贡献，并指出决定它进入或落出某一档的那一项。
6. **门槛与排序分开讲，过滤要报数**。Elicit 把“严格标准一票排除”和“按可能性排序”分开；本项目的最低门槛、影响因子门槛、低引旧文过滤、预印本一票否决都属于“过滤”，界面要说“会挡掉 N 篇”，并能展开看是哪几篇。
7. **区分零费用改动和要花钱的改动，在编辑当下就提示**。改权重和分数线是即时、免费、可撤销的；改评判问题和锚点会让旧论文不可比、需要付费重评。参考 Algolia 的“草稿 / 发布”分离，在控件层面就标出这两类。
8. **解释与修正放在同一处，修正要问原因**。Feedly 在“为什么被优先”旁边就放修正控件，“不感兴趣”会追问是哪个主题或来源；Kulesza 的解释式调试也是“先解释，后让用户把修正讲回来”。

## 4. 对本项目现有界面的逐项改法建议

优先级：P0 = 直接回应“不知道该调大还是调小”；P1 = 显著降低理解成本；P2 = 较大的交互改造或新能力，需先讨论架构。

| 优先级 | 位置 | 改法 | 依据原则 |
|---|---|---|---|
| P0 | 维度权重滑块 | 每个维度卡片加两行后果说明，由维度锚点生成，例如相关性：“调高 → 更多‘直接解决主题核心问题’的论文靠前，边缘相关的综述会下沉 / 调低 → 方法新颖但离题稍远的论文更容易进前列”。自定义维度用其 0/5 分锚点套同一模板。 | 1 |
| P0 | 排名预览 | 预览从“新前 5”改成“变化清单”：新进前 N、被挤出前 N、升降幅度最大的若干篇，每行带“↑3 / ↓5”。后端 \`rubric_preview.py\` 已持有完整的 baseline 与 adjusted，只需多返回进出名单，不增加模型费用。 | 2 |
| P0 | 排名预览顶部 | 加一行各档人数对比：“必读 4 → 7 · 周报 12 → 10 · 不推送 30 → 29”，让分数线、门槛、预印本策略的改动也有可见后果（目前这些改动在前 5 名里几乎看不出来）。 | 2、6 |
| P0 | 权重“合计必须 100”的交互 | 改成拖动一个维度时其余维度按比例自动让出（或直接用“相对重要性”1–5 档，后台归一化），并在滑块旁显示“相当于其余维度合计 −x%”。去掉“一键凑齐 100%”这一步，让此消彼长成为显式行为。 | 1 |
| P0 | 分档分数线与临时关注线 | 输入框旁直接显示“按当前评估，必读将有 N 篇”；“缺全文临时关注线”改名并补一句后果，例如“全文还没拿到的论文，摘要阶段分数到达这条线就先放进待关注，调低 → 更多论文先进入待关注，取全文花费可能上升”。 | 1、6 |
| P1 | 最低门槛、影响因子门槛、允许分区、低引旧文过滤 | 每个过滤条件旁实时显示“将挡掉 N 篇”，可展开看标题；其中有被挡下的“当前必读”论文时高亮提醒。 | 6 |
| P1 | 新论文保护期 | 加后果说明：“调长 → 刚发表、还没被引的新论文不会因被引少而吃亏 / 调短 → 新论文更快按真实被引参与比较”，并显示当前处于保护期的论文数。 | 1、6 |
| P1 | 预印本策略 | 三个选项各附一句后果和受影响篇数：“豁免：预印本只按其余维度比较（当前 N 篇）/ 基准：预印本在期刊分上固定 2/5，通常略低于正式发表 / 一票否决：N 篇预印本将不再推送”。 | 1、6 |
| P1 | 预设模板 | 点模板时先进入“对比预览”：列出与当前草稿的差异（哪些权重变了、哪些门槛变了）和对应的排名变化，用户确认后才替换草稿。 | 2、7 |
| P1 | 预览行的“为什么在这里” | 每篇论文用一条堆叠条显示各维度贡献（等级 × 权重），标出把它推上或拉下的主要维度；替换现在只列出“改权重的分项等级”的文字行。 | 5 |
| P1 | 评判问题与锚点 | 在输入框获得焦点时就提示“修改这里会让已有 N 篇论文需要重评，预计费用 …”，而不是等保存后才说明；与权重区在视觉上分成“免费微调”和“改变评判标准”两块。 | 7 |
| P2 | 新增“用例子校准” | 从本课题已评论文中挑出处在档位边界附近的若干对，问“这两篇你会先读哪一篇”；用回答反推权重建议，展示“建议把证据可信度从 20 调到 28”并允许一键采用；回答前后矛盾时指出。属于新交互能力，涉及新的后端计算，按 CLAUDE.md 需先对照 ARCHITECTURE.md 第 8 节（评价指标，含 8.3 修改指标的两种情况）讨论落点。 | 3、4 |
| P2 | 新增“拖动排序反推权重” | 在排名预览里允许把一篇拖到另一篇之前，系统给出满足这一顺序所需的最小权重调整（Podium 思路）；若任何权重组合都做不到，说明是哪一项等级决定的，并引导去修正该论文的评估。 | 4、5、8 |
| P2 | 推荐卡片上的反馈 | 在每日推送和阅读路线的论文上加“为什么推荐”和“不该排这么高 / 该更高”，追问原因（离题、不够新、证据弱），汇总成对评分准则的调整建议。需要新的反馈记录与展示位置，先讨论架构。 | 3、8 |

### 建议的实施顺序

先做 P0 中的“后果说明 + 变化清单 + 各档人数”，它们只改前端展示和 \`rubric_preview.py\` 的返回内容，不引入新概念，直接回答“该调大还是调小”。之后做 P1 的过滤报数与模板对比预览。P2 的成对比较校准是最贴近“学习精华”的改造，但涉及新的后端能力和交互入口，需要先按 ARCHITECTURE.md 确认落点。

## 5. 证据等级说明

- 已核实为官方来源：Semantic Scholar FAQ、Elicit 帮助文档、Algolia 文档、Elastic 文档与博客、Coveo 文档、Bloomreach 文档、1000minds 官网、arxiv-sanity-lite 与 zotero-arxiv-daily 的 README，以及各篇论文的出版信息与摘要。
- 第三方或较旧来源：Feedly Leo 的界面细节（部分来自 Feedly 博客镜像，界面可能已更新）、ResearchRabbit 的算法说明、招聘系统的打分方式、Google Scholar 推荐依据。
- 本文没有逐个产品实际登录操作和截图，所以“界面描述”只到文档能确认的程度；落地前如需对照真实界面，可再做一次浏览器走查。
