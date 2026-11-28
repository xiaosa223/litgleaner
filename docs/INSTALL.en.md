# Installing the Desktop App

> Language: [简体中文](INSTALL.md) | English

The LitGleaner desktop app bundles the local FastAPI service, standalone Python 3.12 runtime, and prebuilt reader UI so you can launch it directly without installing Python or Node.js ([ADR 0030](adr/0030-electron-desktop-app.md)). Releases currently skip Apple notarization and Windows code signing (`CSC_IDENTITY_AUTO_DISCOVERY=false` in `.github/workflows/package.yml`).

## macOS

1. Download the package matching your chip: `LitGleaner-<version>-arm64.dmg` (Apple Silicon) or `LitGleaner-<version>-x64.dmg` (Intel).
2. Open the DMG and drag **LitGleaner** into **Applications**.
3. On first launch, if macOS shows an unverified developer warning, click **Done**, open **System Settings -> Privacy & Security**, scroll down to LitGleaner, and click **Open Anyway**.

The window displays *"Starting local service..."* while preparing the data directory and database on first run (typically a few seconds).

## Windows

1. Download `LitGleaner Setup <version>.exe` (x64) and run the installer.
2. On first launch, Windows SmartScreen may prompt because pre-release builds are unsigned; click **More info -> Run anyway**.

## Data Directory Locations

| Data | macOS | Windows |
|---|---|---|
| Config & overrides | `~/Library/Application Support/litgleaner/config/` | `%APPDATA%\litgleaner\config\` |
| Database, PDFs & backups | `~/Library/Application Support/litgleaner/data/` | `%APPDATA%\litgleaner\data\` |
| Service logs | `~/Library/Application Support/litgleaner/logs/service.log` | `%APPDATA%\litgleaner\logs\service.log` |
| Window shell cache | `~/Library/Application Support/litgleaner/shell/` | `%APPDATA%\litgleaner\shell\` |

Editable user configuration is copied once to `config/` on first launch; base `llm.yaml`, `sources.yaml`, and prompts always load read-only from the app bundle, while UI settings persist to `*.local.yaml` overlays ([ADR 0036](adr/0036-installed-config-base-from-bundle.md)). API keys and OAuth tokens are stored in macOS Keychain / Windows Credential Manager—never written to YAML or logs.

## Closing & Quitting

Closing the window hides it while keeping the background service running (macOS Dock/tray icon reopens it). Quit completely via **Quit LitGleaner** in the tray menu or `Cmd+Q` / `Alt+F4`. The shell closes the service stdin pipe (`--exit-on-stdin-close`) first so Python shuts down cleanly on both macOS and Windows; `taskkill /T /F` is used only as a timeout fallback on Windows.

## Autostart & Log Rotation

- **Launch at login**: Toggle in Settings (`GET/PUT /api/settings/autostart`), managed via macOS LaunchAgents (`~/Library/LaunchAgents/com.litgleaner.app.plist`), Windows Registry `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, or Linux `~/.config/autostart/litgleaner.desktop`.
- **Log rotation**: `service.log` rotates automatically at 10 MB with up to 5 archives (both in Electron desktop startup and CLI `litgleaner serve --log-file ...`); API keys and session tokens are never logged.

## Upgrading, Update Checks & Data Directory Switcher

- **Update Checks**: Opt-in in Settings (`GET/PUT /api/settings/version`, off by default). Checks GitHub Releases metadata only; never downloads or runs installers automatically.
- **Data Directory Switcher**: Configure a custom data root in Settings (`GET/PUT /api/settings/data-dir`), optionally copying configs, database (`VACUUM INTO` snapshot), and blobs, then restart LitGleaner to switch while keeping Electron's `shell/` profile isolated.
- **Unsigned Packaging CI**: `.github/workflows/package.yml` builds unsigned macOS `.dmg` and Windows NSIS `.exe` packages (`CSC_IDENTITY_AUTO_DISCOVERY: "false"`).

## Building from Source

Requires `uv`, Node.js 22+, and `pnpm`. From the repository root:

```bash
uv sync
(cd web && pnpm install)
(cd desktop && pnpm install && pnpm dist)
```

`pnpm dist` runs shell unit tests, compiles TypeScript, generates the multi-resolution Windows `.ico` icon (`node scripts/icons.mjs`), stages the bundled CPython runtime (`scripts/stage.mjs`), and builds the macOS `.dmg` or Windows NSIS installer.

For cross-architecture macOS builds, run `node desktop/scripts/stage.mjs --arch x64` (or `arm64`) followed by `electron-builder --mac --x64` (or `--arm64`) and verify the staged runtime on the target architecture.
