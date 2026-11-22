# 问答输入框的模型选择器走查（2026-11-22）

验证 [ADR 0033](../adr/0033-composer-model-picker.md)。用仓库配置的隔离副本（关闭全部信号源、删除课题和期刊同步，避免产生模型调用），`litgleaner serve --config <副本>/config --port 8765`，Playwright 驱动的 Chromium。模型列表来自本机 Magpie 网关和本机 Claude、Codex、Qoder，只列模型、没有发送提问。

## 走过的路径（1280×800）

| 操作 | 结果 |
|---|---|
| 打开右侧助手，切到“问答” | 输入框右下角显示“gpt-6.2-sol 中”（当前为 Codex agent） |
| 点击标签 | 弹层在输入框上方打开，焦点在搜索框；左侧提供方 Claude、Codex、Qoder、custom；当前模型打勾；右侧思考强度列显示“默认、低、中、高、超高”，当前档位打勾 |
| ↓↓ → ↓ Enter | 高亮移到 gpt-5.3-codex，→ 进入思考强度列，选“低”；弹层关闭，标签变为“gpt-5.3-codex 低”，提示“已切换为 Codex · gpt-5.3-codex · 思考低”；副本 `llm.yaml` 的 `local_agents` 写入 `model: gpt-5.3-codex`、`reasoning_effort: low` |
| 焦点在输入框时按 ⌘⇧M | 打开选择器 |
| ⌘⇧↓ 两次 | 切到 custom（Magpie 网关），列出网关返回的模型及其思考档位 |
| 给第二行点星标 | 左侧出现“收藏”；副本写入 `favorite_models` |
| ⌘2 | 选中当前列表第二行，思考强度“低”被保留（该模型支持）；`tasks.ask` 改为 `provider: custom`、`reasoning_effort: low`，`local_agents.selected` 清空 |
| 再次打开 | 默认停在“收藏” |
| 输入 fable | 左侧栏隐藏，跨提供方列出 6 个匹配，显示所属提供方 |
| Esc | 关闭，焦点回到标签 |
| 切到 Codex 侧栏并打开标签 | 同一组件，只有一个提供方时不显示左侧栏、没有收藏星标；⌘2 换成第二个模型 |
| 深色主题 | 颜色全部来自令牌，Qoder 没有模型列表时显示“默认模型” |

390×760 窄屏：弹层宽 374px，思考强度列移到列表下方，页面没有横向滚动。浏览器控制台没有错误。

![打开的选择器](assets/2026-11-22-model-picker-open.png)

![窄屏](assets/2026-11-22-model-picker-narrow.png)

## 发现并已修正

- 搜索框获得焦点时叠加了全局的蓝色描边，改为只显示下划线。
- 模型名较长时“思考强度”标题折行，改为不折行。

## 未验证

- 没有在选择后真正提问，选中的档位是否被各家接口接受只有契约测试（`tests/contracts/test_llm_reasoning.py`）。
- 首次打开助手要等约 1–2 秒的问题已修正：瓶颈是本机 agent 发现（串行 3.6 秒，期间还占着全局锁），不是列模型（Magpie 约 0.1 秒）。改为并行发现、单独加锁、服务启动后后台预热；新启动的服务约 10 秒后打开助手，标签 79 毫秒内可点，`/api/answerers` 4 毫秒。读取中显示“读取模型…”，失败时显示可点击的“重新读取模型”。
- Qoder 没有模型列表时“默认模型”一行没有思考强度列，虽然 Qoder CLI 接受这些档位。
- Windows（Ctrl 组合键）和 Safari 未试。
