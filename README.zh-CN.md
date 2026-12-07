<div align="right">
  <a href="./README.md">English</a> | <strong>简体中文</strong>
</div>

# kb-builder-skill

**给任意 AI Agent 搭一套本地优先、Git 版本化、不污染上下文的共享知识库——适配 Windows / macOS / Linux，一次对话即可与你的 AI 共同完成定制搭建。**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Agent Skills Spec](https://img.shields.io/badge/Agent_Skills-SKILL.md-black.svg)](#快速开始)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#兼容性矩阵)
[![L1 依赖](https://img.shields.io/badge/L1_依赖-Python_3.9%2B_%2B_PyYAML-green.svg)](#分层检索l1-vs-l2)

> [!NOTE]
> **这是一个“元技能（Meta-Skill）”架构蓝图与参考示例包，不是写死路径的黑盒安装包。**  
> 它不会强迫你接受某台电脑的目录结构或重型向量依赖，而是教会你的 AI Agent：**动手前先只读勘察宿主机环境 → 问清你的存放路径与使用习惯 → 给出定制搭建方案 → 经你确认后一起完成目录、规则、路由与存取工具的适配落地。**

```mermaid
flowchart LR
    A["1. 宿主机只读勘察<br/>(OS / Python / Git / Agent)"] --> B["2. 6 项需求对齐<br/>(路径 / 语言 / L1 或 L2)"]
    B --> C["3. 渐进式路由曝光<br/>(4行全局指令 -> Skill -> AGENTS.md)"]
    C --> D["4. 本地知识库 + CLI<br/>(收件 / 知识层 / 原件 / Git)"]
    D --> E["5. L1 字段加权 BM25<br/>(零重依赖，毫秒启动)"]
    E -. "规模 >500 页按需升级" .-> F["可选 L2 混合检索<br/>(RRF 融合 + 自动降级)"]
    D --> G["定期园丁维护<br/>(体检 / 去重 / 重复坑升级规则)"]
```

---

## 快速开始

### 方式 A：通过 Agent Skills CLI（`skills.sh`）安装

```bash
npx skills add 747678735/kb-builder-skill
```

### 方式 B：手动复制到 Agent 技能目录
克隆本仓库，将 `skills/kb-builder/` 复制到你使用的 Agent 技能目录（如 `~/.claude/skills/`、`~/.agents/skills/` 或工作区 skills 目录；具体路径以你所用 Agent 的官方文档为准）。

### 在新会话中触发
直接对你的 AI 说：

> “请读取 `kb-builder` Skill，帮我检查当前电脑的环境依赖，并和我一起定制搭建一套本地 AI 知识库。”

你的 AI 会先做只读环境勘察、汇报缺失依赖、向你确认 6 个关键选择并给出《适配搭建方案》，**经你确认后才会动手创建文件或修改全局指令**。

---

## 为什么需要这套设计？

大多数 AI 知识库活不过一个月，通常死在两个极端：**太松**（变成重复且充满噪音的文档堆）或**太严**（门禁过多、写入太慢，AI 宁愿不记）。

| 常见痛点 | `kb-builder` 的解法 |
|---|---|
| **上下文爆炸**：把长规则和经验硬塞进 System Prompt | **四层渐进式披露**：4 行全局触发路由 → 一页日常 Skill 速查表 → 一页库根 `AGENTS.md` → 查库三层递进（检索/目录 → 知识页 → 原件） |
| **写入门槛高，AI 不愿沉淀经验** | **宽进、严整、轻门禁**：一句 `kb note` 进 `收件/`，`write/check` 只校验本次改动页，质量交给定期园丁体检（`kb lint`）与升级机制 |
| **第一天就被重型 RAG 劝退**（GPU / Docker / 向量库） | **L1 零重依赖起步**：纯 Python + PyYAML 的中文二元组字段加权 BM25 + 一页目录兜底；规模增长后再按实测信号升级 L2 |
| **双链乱断、外部快照过期、正文充斥流水账** | **库内自包含铁律**：`[[双链]]` 只指库内，外部活文件写纯文本路径，Git 自动提交取代日期流水与手工回执 |
| **换台电脑（Win / Mac）脚本就跑不通** | **先勘察、再适配**：`examples/` 全部明确标注“仅为示例”，要求 Agent 按宿主机真实环境改写或重实现 |

更完整的设计原理、对照实测数据与 7 个真实踩坑记录，见 [`skills/kb-builder/references/01-architecture-and-why.md`](./skills/kb-builder/references/01-architecture-and-why.md) 或精简导读 [`docs/article-guide.md`](./docs/article-guide.md)。

---

## 分层检索：L1 vs L2

| 层级 | 适用阶段 | 核心机制 | 所需依赖 | 故障兜底策略 |
|---|---|---|---|---|
| **L1（默认必选）** | 0 页起步至约 300–500 页 | 字段加权 BM25（`title×4 / questions×3 / keywords×3 / summary×2 / body×1`）+ `_系统/目录.md` 兜底 | Python 3.9+、`PyYAML`、`git` | 本地确定性运行（冷启动 <0.3 秒） |
| **L2（可选增强）** | 500+ 页或高频跨表述语义漏检 | 关键词 + 语义 **RRF 融合**、结构化切块、SHA-1 段落指纹缓存、按需拉起与空闲 30 分钟自动退出 | 可选 **Ollama**（推荐跨平台）、本地 PyTorch/Transformers 或云端 Embedding API + `numpy` | **无感降级（Fail-Open）**：任何异常均静默退回 L1 并多附 5 行候选标题，绝不阻塞查询 |

---

## 仓库结构

```text
skills/kb-builder/
├── SKILL.md                                     # 主控指令与四阶段交互式搭建工作流
├── references/
│   ├── 01-architecture-and-why.md               # 核心架构、为什么这么做、实测数据与 7 个踩坑
│   ├── 02-host-check-and-onboarding.md          # Win/Mac/Linux 只读勘察清单与 6 问对齐模板
│   ├── 03-routing-and-prompt-exposure.md        # 自定义指令路由曝光与多 Agent 平台挂载表
│   ├── 04-structure-and-rules.md                # 目录框架、库根 AGENTS.md 与园丁手册模板
│   ├── 05-retrieval-and-dependencies.md         # 检索分层设计（L1 BM25 vs L2 多后端路线）
│   └── 06-optional-extensions.md                # 可选进阶扩展（技术卡与 pack / 备用技能库 / 资料池 / RAW）
└── examples/                                    # 仅为参考示例（由目标 Agent 按宿主机适配）
    ├── README.md
    ├── sample-vault/                            # 搭好后的完整知识库框架示例（核心库 + 技术区 + 技能库 + 规则文档）
    ├── kb_example.py                            # 完整 L1 CLI 示例（init/ask/note/write/check/flag/catalog/lint/pack）
    ├── semantic_client_example.py               # 纯标准库跨平台 L2 客户端示例（无感降级）
    ├── semantic_server_example.py               # 增量指纹缓存常驻服务示例（Ollama 后端演示）
    ├── config.example.json
    ├── page-template.example.md
    └── project-card.example.md

docs/
└── article-guide.md                             # 面向人类读者的精简设计导读

assets/
└── wechat-qr.jpg                                # 作者微信联系二维码
```

### 核心通用版 vs 可选进阶扩展
- **默认初始化包含**：核心共享记忆库（`经验/学习/个人档案/项目/收件/原件/_系统`，支持英文目录）、Git 自动提交 CLI、单页/整批校验、园丁体检、L1 检索、渐进式路由曝光。
- **后续按需扩展**（见 `references/06-optional-extensions.md`，新库起步不强塞）：
  - **技术卡区 + `kb pack`**：面向前端/组件/设计复用的样张卡与紧凑上下文打包；
  - **低频备用技能库**：重要但低频的技能不挂主线路由，避免上下文污染与误触发；
  - **外部只读资料池（`--pool`）**：按需检索外部研究文档，不混入已验证主库；
  - **大文件哈希归档（`原件/RAW/`）**：本地留存大体积 PDF/源码包（不进 Git），库内仅保留轻量化 `metadata.json`。

---

## 兼容性矩阵

| 维度 | 支持情况 | 说明 |
|---|---|---|
| **操作系统** | Windows（PowerShell / Git Bash）、macOS（Apple Silicon / Intel）、Linux | 参考工具统一 UTF-8、POSIX 相对路径与跨平台后台进程拉起 |
| **AI Agent 平台** | Claude Code、Codex、Antigravity、Cursor、Windsurf、Cline 及任何支持 `SKILL.md` 的 Agent | 平台挂载位置对照见 `references/03-routing-and-prompt-exposure.md` |
| **人类阅读端** | Obsidian（推荐，原生支持 `[[双链]]` 与 YAML 属性）、VS Code、Typora | 纯本地 Markdown，零平台锁定 |

---

## 参与贡献

欢迎提交 Issue 或 PR，尤其欢迎补充不同操作系统的实践适配（如 macOS `launchd` 定时提醒、Linux `systemd` 园丁脚本、`kb_example.py` 的 Node.js / Go 移植版，或新的 L2 Embedding 后端适配示例）。

---

## 联系与交流

- **网站**：[ainewhub.cn](https://ainewhub.cn)
- **邮箱**：[xiongmengxue2026@gmail.com](mailto:xiongmengxue2026@gmail.com)
- **微信号**：`xiong9051`

<img src="./assets/wechat-qr.jpg" alt="微信二维码" width="200" />

---

## 开源协议

基于 [MIT License](./LICENSE) 开源。
