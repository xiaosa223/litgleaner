# ADR 0030：Electron 桌面应用，先发不签名测试版

- 状态：已接受（2026-11-22，用户选定 Electron，先发不签名的测试版）
- 修订：第 4 条中“整份复制默认配置”由 [ADR 0036](0036-installed-config-base-from-bundle.md) 修订：两个基底配置每次从安装包读取
- 修订：ARCHITECTURE.md 第 4、15.5 节；REQUIREMENTS.md R25；ROADMAP 实施顺序 F 与“待决策”中的签名两项
- 依据：[桌面应用与订阅调研](../experiments/2026-11-22-desktop-and-subscription-research.md)

## 背景

第 15.5 节原定“网页版优先，桌面外壳可选（Tauri 等）”。首发要同时给 macOS 和 Windows 用户可以双击打开的应用（[ADR 0032](0032-global-first-release.md)）。可选外壳有三种：

| 方案 | 渲染内核 | 主要问题 |
|---|---|---|
| Tauri | macOS 用 WKWebView（Safari 内核），Windows 用 WebView2（Chromium） | 领读器的 PDF 引擎（EmbedPDF、wasm）和全部走查都只在 Chromium 上做过，Safari 内核未验证 |
| Electron | 自带 Chromium | 安装包多约 100MB |
| 不做外壳，安装后打开系统浏览器 | 用户的浏览器 | 不像一个应用；浏览器种类不可控 |

T3 Code（MIT）用 Electron 加内置服务端，它的后端启动、单实例、更新检查可以对照。

## 决定

1. **外壳用 Electron，只做窗口和进程管理。** 主进程启动内置的拾穗服务（`litgleaner serve`，只监听 `127.0.0.1` 随机端口），等待就绪后用带访问令牌的启动链接打开窗口；外部链接交给系统浏览器；单实例；托盘；退出时结束服务的整个进程树。业务逻辑全部留在 Python 服务里，前端不调用外壳提供的接口（第 15.5 节“前端不依赖桌面外壳的能力”不变），浏览器打开同一个服务照常可用。
2. **代码位置**：外壳和打包配置放在仓库根目录 `desktop/`（TypeScript，electron-builder），取代第 4 节原来的 `packaging/`。外壳不导入 `web/` 的代码，`web/` 不感知外壳。
3. **Python 运行时随应用打包**：用可重定位的独立 CPython 发行版（uv 管理的 python-build-standalone）加构建时装好的依赖，不用 PyInstaller 冻结（已知公证时嵌入 Python.framework 有问题，冻结导入也会改变运行方式）。先在 macOS 和 Windows 上做打包原型验证；验证不通过时另记 ADR 再换方案。
4. **数据与配置**：安装版的根目录是系统应用数据目录（第 10.1 节）。首次启动由服务端把内置的默认配置复制到 `<数据目录>/config`，之后只读写这一份；提示词和默认评价指标随应用只读打包。外壳只传入目录位置，不读写配置内容。
5. **可选依赖**：测试版内置核心依赖和飞书监听；本地向量（`memory` 扩展，含 onnxruntime）不打包，设置页显示“此版本未包含”。
6. **先发不签名的测试版**：macOS 包只做 ad-hoc 签名，Windows 包不签名。发布页和 `docs/INSTALL.md` 写清首次打开的步骤（macOS“系统设置 → 隐私与安全性 → 仍要打开”，Windows SmartScreen“更多信息 → 仍要运行”）。不签名的 macOS 应用不能自动替换自身，所以只做“检查到新版本时提示下载”（与第 15.5 节“升级不自动安装”一致）。
7. **构建**：GitHub Actions 在 macOS（arm64、x64）和 Windows（x64）上构建安装包，同一流水线在 Windows 上跑后端测试。上传发布文件属于外部写入，每次发布由维护者明确授权。

## 后果

- 第 15.5 节的形态表改为：桌面应用（macOS、Windows）为首发形态，网页版和 `uv tool install` 保留。Linux 包随后。
- 测试版用户第一次打开会看到系统警告，安装说明要配截图。正式版前另行决定是否购买 Apple Developer Program 和 Windows 代码签名，届时改为自动更新。
- 安装包体积约 200MB 量级（Chromium 加 Python 运行时），需在原型中实测。
- 图形界面启动的应用拿不到登录 shell 的环境变量，本机 agent 的检测与启动要合并登录 shell 的 PATH（ADR 0005 第 3 条），在打包原型中验证。
