<p align="center"><img src="docs/assets/logo.svg" width="128" alt="LitGleaner Logo"></p>

<h1 align="center">LitGleaner</h1>

<p align="center">Glean the papers worth reading from the field every day. · <a href="README.md">简体中文</a></p>

LitGleaner discovers new papers across academic sources, filters and scores them against your research profile, fetches open-access or institutionally accessible full text (including via its isolated persistent academic browser), parses PDF/HTML/JATS full text locally, and equips an interactive bilingual reader with grounded Q&A, personalized study guides, mastery review, and research canvases. Architecture specification: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick Start

```bash
uv sync
uv run litgleaner db upgrade
uv run litgleaner topic activate demo-topic
uv run litgleaner run
cat data/demo/outbox.jsonl     # inspect digest outbox
ls -R data/demo/archive        # inspect JSON archive
```

To launch the web reader (requires Node.js 22+ and pnpm):

```bash
(cd web && pnpm install && pnpm build)
uv run litgleaner serve        # binds 127.0.0.1 only, opens browser, runs schedule
```

Desktop application (macOS & Windows with bundled Python runtime and reader UI): see [docs/INSTALL.en.md](docs/INSTALL.en.md).

## Key Features & CLI

| Task | Command / Entry |
|---|---|
| Check config, DB, credentials & topics | `litgleaner doctor` |
| Configure sources & order | Edit `config/sources.yaml` / Settings -> Sources ([SOURCES.md](docs/SOURCES.md)) |
| Manage LLM providers & budgets | Settings -> Model (`openai_chat`, `openai_responses`, `anthropic_messages`, `gemini`, `openai_chatgpt_plan`, or detected local Magpie gateway; [MODEL-SETUP.md](docs/MODEL-SETUP.md)) |
| Switch UI & reading language | Settings -> Language (`zh-CN` / `en` UI; any BCP 47 reading language) |
| Manage topics & draft search queries | `litgleaner topic draft <id>`, `topic activate <id>`, `topic pause <id>`, `topic backfill <id>` |
| Run deep survey with citation expansion | `litgleaner topic survey <id>` or Topic -> Survey |
| Re-score / re-evaluate rubric | `litgleaner rubric rescore`, `rubric reassess <id>` |
| Export comparison table, refs & outline | `litgleaner export table --topic <id>`, `export refs --topic <id>`, `export outline --topic <id>`, `export mine --out <dir>` |
| Fetch missing full text via browser | Academic Browser (extension or built-in persistent academic browser on localhost CDP) |
| Inspect stale derived artifacts | `litgleaner stale` |

## Development Checks

```bash
uv run ruff format --check src tests
uv run ruff check src tests
uv run mypy
uv run lint-imports
uv run pytest -q
(cd web && pnpm lint && pnpm typecheck && pnpm test && pnpm build)
(cd desktop && pnpm typecheck && pnpm compile && pnpm test)
```

## License

[MIT](LICENSE)
