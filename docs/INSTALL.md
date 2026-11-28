# 安装桌面应用

> 语言版本：简体中文 | [English](INSTALL.en.md)

拾穗的桌面应用把本机服务、Python 运行时和领读器打包在一起，双击就能用，不需要另外安装 Python 或 Node（[ADR 0030](adr/0030-electron-desktop-app.md)）。测试版与当前正式版暂未接入 Apple 公证或 Windows 代码签名。

## macOS

1. 下载与你的电脑匹配的安装包：Apple 芯片（M 系列）用 `LitGleaner-<版本>-arm64.dmg`，Intel 芯片用 `LitGleaner-<版本>-x64.dmg`。
2. 打开 dmg，把 LitGleaner 拖进“应用程序”。
3. 第一次打开时系统会提示“无法验证开发者”。这时点“完成”，然后打开“系统设置 → 隐私与安全性”，在页面下方找到 LitGleaner，点“仍要打开”，再输入登录密码确认。之后再打开就不会提示了。

打开后窗口先显示“正在启动本机服务”。第一次启动要准备数据目录和数据库，通常几秒钟。

### 数据放在哪里

| 内容 | 位置 |
|---|---|
| 配置 | `~/Library/Application Support/litgleaner/config/` |
| 数据库、PDF 和备份 | `~/Library/Application Support/litgleaner/data/` |
| 服务日志 | `~/Library/Application Support/litgleaner/logs/service.log` |
| 窗口状态（浏览器缓存） | `~/Library/Application Support/litgleaner/shell/` |

第一次启动时会把默认配置复制到 `config/`，之后只读写这一份。升级应用不会覆盖你的配置；提示词随应用更新。密钥存进 macOS 钥匙串，配置文件里只写密钥名。

### 关闭和退出

关掉窗口后拾穗仍在后台运行，定时检索和飞书按钮照常工作；点程序坞图标或菜单栏的麦穗图标可以重新打开。要完全退出，用菜单栏图标里的“退出拾穗”或按 `⌘Q` / `Alt+F4`。外壳先关闭服务标准输入流（`--exit-on-stdin-close`），Windows 上等待服务优雅退出，仅在超时后才强制结束进程树。

### 开机自启动与日志轮转

- **开机自启动**：可在设置页开关（对应 `GET/PUT /api/settings/autostart`），分别写入 macOS LaunchAgents（`~/Library/LaunchAgents/com.litgleaner.app.plist`）、Windows 注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 或 Linux `~/.config/autostart/litgleaner.desktop`。
- **日志轮转**：`service.log` 在桌面外壳启动前与 CLI `--log-file` 模式下按单文件 10 MB、最多保留 5 份历史日志自动轮转，日志内不记录密钥或访问令牌。

### 升级与数据目录切换

- **版本检查**：可在设置页按需启用「检查新版本」（只查询 GitHub Releases 最新版本提示，不自动下载或执行安装程序）。有新版本时下载新的 dmg（macOS）或 NSIS 安装包（Windows）覆盖安装；服务启动时如果发现数据库需要升级，会先自动备份再迁移。
- **切换数据目录**：可在设置页将配置、数据库、本地 PDF 与日志迁移到自定义绝对目录（写入 `data-dir.json` 指针，重启生效）；外壳浏览器状态仍独立保留在应用数据目录下。GitHub Actions 另提供无签名 macOS / Windows 打包工作流（`package.yml`，设置 `CSC_IDENTITY_AUTO_DISCOVERY=false`）。

### 启动失败

窗口会弹出错误信息和日志位置。请把 `service.log` 末尾的内容附在问题报告里；日志里不记录密钥和领读器的访问令牌。

## 从源码打包

需要 `uv`、Node 22 以上和 `pnpm`。在仓库根目录执行：

```bash
uv sync
(cd web && pnpm install)
(cd desktop && pnpm install && pnpm dist)
```

`pnpm dist` 依次跑外壳测试、编译外壳、生成多尺寸 Windows `.ico` 图标（`node scripts/icons.mjs`）、准备运行时（`scripts/stage.mjs`：构建前端和 wheel，复制 uv 管理的独立 CPython，按 `uv.lock` 装依赖，组装默认配置和提示词），再用 electron-builder 生成 macOS `.dmg` 或 Windows NSIS 安装包。只想在开发时用 Electron 窗口打开，执行 `pnpm stage` 一次之后用 `pnpm start`。

为另一种芯片打包时给 stage 加 `--arch x64` 或 `--arch arm64`，再用 `electron-builder --mac --x64` 或 `--arm64`（或 Windows 下 `electron-builder --win --x64`）；跨架构打包的运行时不做启动自检，要在对应的电脑上实测。
