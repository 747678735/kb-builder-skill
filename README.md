<div align="right">
  <strong>English</strong> | <a href="./README.zh-CN.md">简体中文</a>
</div>

# kb-builder-skill

**Give any AI coding agent a local-first, Git-versioned, zero-bloat Knowledge Base — collaboratively tailored to your OS and workflow in a single conversation.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Agent Skills Spec](https://img.shields.io/badge/Agent_Skills-SKILL.md-black.svg)](#quick-start)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#compatibility-matrix)
[![L1 Dependencies](https://img.shields.io/badge/L1_Deps-Python_3.9%2B_%2B_PyYAML-green.svg)](#layered-retrieval-l1-vs-l2)

> [!NOTE]
> **This repository is a Meta-Skill (architecture blueprint + reference examples), not a hardcoded installer.**  
> Instead of forcing one machine's paths or heavy vector stacks onto you, `kb-builder` teaches your AI agent to **inspect your host OS first, ask where you want the vault and how you work, propose a tailored setup plan, and adapt the reference tools together with you.**

```mermaid
flowchart LR
    A["1. Host Inspection<br/>(OS / Python / Git / Agents)"] --> B["2. Plan Alignment<br/>(Path / Language / L1 vs L2)"]
    B --> C["3. Progressive Routing<br/>(4-line System Prompt -> Skill -> AGENTS.md)"]
    C --> D["4. Local Vault + CLI<br/>(Inbox / Knowledge / Originals / Git)"]
    D --> E["5. L1 BM25 + Catalog<br/>(Zero Heavy Deps)"]
    E -. "Scale >500 pages?" .-> F["Optional L2 Hybrid<br/>(RRF + Auto-Fallback)"]
    D --> G["Periodic Gardener<br/>(Lint / Dedup / Upgrade Rules)"]
```

---

## Quick Start

> [!IMPORTANT]
> **The skill itself is written in Chinese** (`SKILL.md`, `references/`, `sample-vault/`). Any modern coding agent reads it fine and will talk to you in your own language; English directory names are supported (see `skills/kb-builder/examples/README.md`). English translations are welcome via pull request.

### Option A — Install via Agent Skills CLI (`skills.sh`)

```bash
npx skills add 747678735/kb-builder-skill
```

### Option B — Copy the Skill Manually
Clone this repo and copy `skills/kb-builder/` into your agent's skills directory (e.g. `~/.claude/skills/`, `~/.agents/skills/`, or your workspace skills folder; check your agent's docs for its exact skills path).

### Trigger It in Any New Session
Tell your agent:

> "Read the `kb-builder` skill, inspect my machine environment, and help me design and set up my own local AI knowledge base."

Your agent will run read-only checks first, report any missing dependencies, ask 6 quick alignment questions, and wait for your confirmation before touching any files or global instructions.

---

## Why This Architecture?

Most AI knowledge bases die in one of two ways: **too loose** (an unsearchable dump of duplicate notes) or **too strict** (heavy metadata gates and full-vault checks that make agents stop writing).

| Common Pitfall | How `kb-builder` Solves It |
|---|---|
| **Context bloat** from stuffing rules & notes into System Prompts | **4-layer Progressive Disclosure**: 4-line global trigger → 1-page Skill cheatsheet → 1-page vault `AGENTS.md` → `ask / catalog → page → originals` |
| **Agents refuse to take notes** due to high friction | **Low-friction intake + periodic Gardener**: 1-command `kb note` into `收件/` (`inbox/`), single-page validation on `write/check`, weekly `kb lint` cleanup |
| **Over-engineered RAG on day 1** (GPU, Docker, vector DBs) | **L1 starts with pure Python + PyYAML**: field-weighted BM25 (CJK bigram + alphanumeric) + 1-page catalog fallback; upgrade to L2 only when scale justifies it |
| **Broken links, stale snapshots & noisy history** | **Self-contained vault rules**: wiki links stay inside the vault, live external files use plain-text paths, and Git auto-commits replace manual changelogs |
| **Hardcoded scripts break across Windows / macOS / Linux** | **Adapt-first workflow**: every script in `examples/` is explicitly marked as a cross-platform reference for your agent to customize |

Read the full engineering rationale and benchmark notes in [`skills/kb-builder/references/01-architecture-and-why.md`](./skills/kb-builder/references/01-architecture-and-why.md) or the human-friendly overview in [`docs/article-guide.md`](./docs/article-guide.md).

---

## Layered Retrieval: L1 vs L2

| Layer | When to Use | Core Mechanism | Dependencies | Failure Behavior |
|---|---|---|---|---|
| **L1 (Default, Required)** | Day 1 up to ~300–500 pages | Field-weighted BM25 (`title×4, questions×3, keywords×3, summary×2, body×1`) + `_系统/目录.md` fallback | Python 3.9+, `PyYAML`, `git` | Deterministic local execution (<0.3s cold start) |
| **L2 (Optional Upgrade)** | 500+ pages or frequent semantic paraphrase misses | Keyword + Semantic **RRF fusion**, structured chunking, SHA-1 chunk hash cache, on-demand local daemon with idle auto-exit | Choice of **Ollama** (recommended), local PyTorch/Transformers, or Embedding API + `numpy` | **Fail-open**: silently falls back to L1 + 5 extra candidate titles, never blocks `ask` |

---

## What's Inside

```text
skills/kb-builder/
├── SKILL.md                                     # Main entry & 4-stage onboarding protocol
├── references/
│   ├── 01-architecture-and-why.md               # Design principles, benchmarks & 7 real pitfalls
│   ├── 02-host-check-and-onboarding.md          # Win/Mac/Linux checks & 6 alignment questions
│   ├── 03-routing-and-prompt-exposure.md        # System Prompt exposure & multi-agent mounting
│   ├── 04-structure-and-rules.md                # Vault layout, AGENTS.md & Gardener templates
│   ├── 05-retrieval-and-dependencies.md         # L1 BM25 vs L2 Hybrid (Ollama / Local / API)
│   └── 06-optional-extensions.md                # Opt-in: Tech cards + pack, Skill library, Pools, RAW
└── examples/                                    # Reference-only examples (adapt to your host)
    ├── README.md
    ├── sample-vault/                            # Complete anonymized vault skeleton (core + tech + skills + AGENTS.md)
    ├── kb_example.py                            # Full L1 CLI (init/ask/note/write/check/flag/catalog/lint/pack)
    ├── semantic_client_example.py               # Stdlib-only cross-platform L2 client with fail-open
    ├── semantic_server_example.py               # Incremental SHA-1 cached daemon (Ollama example)
    ├── config.example.json
    ├── page-template.example.md
    └── project-card.example.md

docs/
└── article-guide.md                             # Concise human-readable walkthrough (Chinese)

assets/
└── wechat-qr.jpg                                # Author WeChat QR code
```

### Core vs Optional Extensions
- **Included by default**: Shared memory vault (`经验/学习/个人档案/项目/收件/原件/_系统` or English equivalents), Git-backed CLI, single-page validation, Gardener linting, L1 retrieval, and progressive System Prompt routing.
- **Opt-in later** (documented in `references/06-optional-extensions.md`, never forced during initial setup):
  - **Tech Cards + `kb pack`**: Distilled reusable patterns with specimens and bounded context packing.
  - **Standby Skill Library**: Low-frequency skills stored inside the KB to keep primary routing clean.
  - **External Read-Only Pools (`--pool`)**: Search external Markdown collections without polluting verified notes.
  - **Large Binary Archiving (`原件/RAW/`)**: Hash-addressed local storage kept out of Git with tracked `metadata.json`.

---

## Compatibility Matrix

| Dimension | Supported | Notes |
|---|---|---|
| **Operating Systems** | Windows (PowerShell / Git Bash), macOS (Apple Silicon / Intel), Linux | Reference CLI uses UTF-8, POSIX relative paths, and OS-aware daemon spawning |
| **AI Coding Agents** | Claude Code, Codex, Antigravity, Cursor, Windsurf, Cline, or any agent reading `SKILL.md` | Mounting table in `references/03-routing-and-prompt-exposure.md` |
| **Human Editors** | Obsidian (recommended for `[[wikilinks]]` & YAML properties), VS Code, Typora | Plain local Markdown — zero vendor lock-in |

---

## Contributing

Contributions are welcome — especially OS-specific adaptations (macOS `launchd` helpers, Linux `systemd` gardener timers, Node.js/Go ports of `kb_example.py`, or new L2 embedding backend examples). Please open an issue or pull request describing your host environment and test verification.

---

## Contact

- **Website**: [ainewhub.cn](https://ainewhub.cn)
- **Email**: [xiongmengxue2026@gmail.com](mailto:xiongmengxue2026@gmail.com)
- **WeChat**: `xiong9051`

<img src="./assets/wechat-qr.jpg" alt="WeChat QR Code" width="200" />

---

## License

Licensed under the [MIT License](./LICENSE).
