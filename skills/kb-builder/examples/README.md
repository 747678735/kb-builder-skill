# 示例代码说明（仅供参考，须按宿主机环境适配）

> **重要声明**：
> 本目录下的所有代码与配置模板**仅为设计参考示例（Reference Examples）**，用于完整展示本知识库体系的命令契约、校验逻辑、BM25 算法、Git 自动提交以及可选语义检索的降级架构。
> **请勿在未检查宿主机环境、未与用户确认路径和目录风格前直接照搬运行。**
> 作为搭建 Agent，你可以：
> 1. 以这些文件为蓝本，按用户选定的目录语言（中文/英文）、工具存放位置、Python 路径与检索后端做适配修改；
> 2. 或在保留相同核心契约（`ask / note / write / check / flag / catalog / lint`、目录结构门禁、失败自动降级）的前提下，用用户宿主机最顺手的语言（Python / Node.js / Go 等）重实现。

---

## 文件清单

| 文件 | 角色 | 核心展示的设计点 |
|---|---|---|
| [`sample-vault/`](./sample-vault/README.md) | 搭好后的完整知识库框架示例 | 含库根 `AGENTS.md`、园丁手册、全类型知识卡（踩坑/做法/复盘/学习/偏好/决定/项目资产卡/收件/原件）、技术区（入口+判断书+P01卡+可运行 `demo.html`）、技能库（入口+备用技能页）及自动生成的 `_系统/目录.md`；已全部脱敏并标明为框架示例 |
| `kb_example.py` | L1 核心存取 CLI 参考实现 | 依赖仅标准库 + PyYAML；中文二元组 + 字段加权 BM25；YAML 精准行号报错；单页与整批原子校验；库内双链校验；Git 自动提交与 `index.lock` 重试；结构门禁防误写；`lint` 体检与相似度查重；支持 `pack` 技术区出包 |
| `semantic_client_example.py` | L2 语义客户端参考骨架 | 纯标准库；跨平台（Win/Mac/Linux）脱离宿主后台拉起；`spawn.lock` 防并发重拉；`fail.json` 失败熔断；`ProxyHandler({})` 本机直连绕过系统代理；任何故障静默降级回 L1 |
| `semantic_server_example.py` | L2 语义常驻服务参考骨架 | `127.0.0.1` 随机端口；摘要卡 + Markdown 分节切块；SHA-1 段落内容指纹缓存（改名零重算）；空闲自动退出 watchdog；预留 Ollama / 本地模型 / API 三种 `embed_texts` 适配接口 |
| `config.example.json` | `_系统/配置.json` 示例 | 外部只读资料池登记 + L2 语义检索逻辑开关（与机器绝对路径解耦） |
| `page-template.example.md` | 正式知识页模板 | 4 个必填字段 + `questions` 检索桥梁 + 结论前置正文骨架 |
| `project-card.example.md` | 项目收尾资产卡模板 | 沉淀项目结论（带依据）、可复用资产表与“下次先读/别重复做”指引 |

---

## 适配宿主机时的必改/必核清单

1. **库根配置**：`kb_example.py` 通过 `--root` 或环境变量 `KB_ROOT` 指定库根，**没有硬编码任何本机盘符**。你可以为用户提供 wrapper 脚本（如 macOS/Linux `~/.local/bin/kb`、Windows `kb.cmd`）或在专属 Skill 中写明带 `--root` 的完整调用命令。
2. **文件改名与模块互引**：如果你将三个示例脚本分别改名为 `kb.py`、`semantic_client.py`、`semantic_server.py`，脚本已内置优先导入适配名并回退示例名的兼容逻辑；若改用其他模块名，请同步更新三处 `import` 与 `SERVER_SCRIPT`。
3. **目录语言映射**：若用户选择英文目录（`experience / learning / profile / projects / inbox / originals / _system`），请同步修改 `kb_example.py` 顶部的 `CORE_DIRS`、`EXTENSION_DIRS`、`INBOX`、`ORIGINALS`、`SYSTEM`、`TYPE_TO_DIR`、`QUERY_LOG / CATALOG / MAINT_LIST / LINT_REPORT / CONFIG` 文件名以及 `cmd_init` 的子目录名；若连同 frontmatter 的 `type` / `status` 也改用英文，请同步调整 `TYPES`、`STATUSES` 及 `kb_example.py` / `semantic_server_example.py` 中对 `"过时"`、`"候选"`、`"技术"` 的状态判断。
4. **语义后端选择**：`semantic_server_example.py` 默认示范了 **Ollama HTTP 接口**（最易在 Win/Mac 跨平台部署，不强制依赖 PyTorch/CUDA），并在注释中标出了替换为本地 `transformers` 或云端 Embedding API 的位置。若用户只启用 L1，**无需部署** `semantic_*` 两个文件。
