# 02｜宿主机环境勘察清单与用户对齐问卷

> **执行原则**：动手建任何目录、装任何依赖、改任何配置之前，先做**只读勘察**，再带着客观勘察结果向用户问清楚**选型决策**。绝不凭空假设用户的操作系统、Python 路径或偏好。

---

## 一、宿主机环境勘察清单（只读探测）

请根据当前宿主机类型，使用只读命令采集以下信息。**不要在勘察阶段安装软件或修改文件。**

### 1. 操作系统、Shell 与编码环境
| 检查项 | Windows（PowerShell）参考命令 | macOS / Linux（zsh / bash）参考命令 | 关注点 |
|---|---|---|---|
| OS 与架构 | `$PSVersionTable.PSVersion; [System.Environment]::OSVersion; $env:PROCESSOR_ARCHITECTURE` | `uname -a; sw_vers 2>/dev/null \|\| true` | 区分 Win PowerShell 5.1 vs pwsh 7、macOS Intel vs Apple Silicon、Linux |
| 默认 Shell | `$SHELL; $PSVersionTable.PSEdition` | `echo "$SHELL"` | PowerShell 5.1 不支持 `&&`、注意 UTF-8 编码与路径引号 |
| 磁盘与常见目录 | `Get-PSDrive -PSProvider FileSystem` | `df -h ~` | 了解用户盘符/家目录结构，便于给出合理的存放路径建议 |

### 2. 基础必选依赖（L1 核心功能所需）
| 依赖 | 最低要求 | Windows 检查命令 | macOS / Linux 检查命令 | 缺失时影响 |
|---|---|---|---|---|
| **Python** | 3.9+ | `Get-Command python, python3 -ErrorAction SilentlyContinue; python --version`（注意核对路径不含 `WindowsApps\python.exe` 微软商店占位别名） | `which python3; python3 --version` | 无法运行 Python 版 `kb` 工具（也可用 Node/Go 重写，但默认推荐 Python） |
| **PyYAML** | 任意 6.x+ | `python -c "import yaml; print(yaml.__version__)"` | `python3 -c "import yaml; print(yaml.__version__)"` | 无法解析 Markdown YAML Frontmatter（也可在极简环境自写受限解析器，但强烈推荐装 PyYAML） |
| **Git** | 2.20+ | `git --version; git config --global core.quotepath` | `git --version; git config --global core.quotepath` | 无法自动版本化与追踪历史；中文路径建议在工具调用时显式带 `-c core.quotepath=false` |

### 3. 用户工具与多 Agent 宿主环境
探查用户当前电脑上可能使用的 AI Agent 与笔记软件（只检查常见配置目录是否存在，**不读取用户的敏感凭据或私有内容**）：

- **Agent 平台位置（用于规划“自定义指令路由曝光”）**：
  - Claude Code：`~/.claude/CLAUDE.md`、`~/.claude/skills/`（或项目根 `CLAUDE.md`）
  - Codex：`~/.codex/AGENTS.md`、`~/.agents/skills/`（或项目根 `AGENTS.md`）
  - Antigravity：`~/.gemini/config/GEMINI.md`、`~/.gemini/config/skills/`、`~/.agents/skills/`
  - Cursor：工作区 `.cursor/rules/`、全局 User Rules
  - 其他 Agent / IDE（Windsurf / Cline / OpenClaw 等）：询问用户其自定义指令或 Skill 目录位置
- **人类阅读端（可选，强烈推荐）**：
  - 是否安装了 Obsidian（兼容 `[[双链]]`、图谱与 YAML 属性预览），或使用 VS Code / Typora / Logseq。

### 4. 可选 L2 语义检索硬件与工具勘察（仅用户有意向时检查）
| 检查项 | Windows 参考 | macOS 参考 | Linux 参考 | 用途判断 |
|---|---|---|---|---|
| **GPU / 加速** | `nvidia-smi` | Apple Silicon（`sysctl -n machdep.cpu.brand_string`）支持 MPS | `nvidia-smi` | 有 ≥4 GB 显存 NVIDIA GPU 或 Apple Silicon 统一内存，适合本地跑 Embedding 模型 |
| **可用内存** | `(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB` | `sysctl -n hw.memsize` | `free -h` | 本地加载 `bge-m3` 约需 2 GB 内存（GPU 另需 ~1.2 GB 显存） |
| **Ollama** | `Get-Command ollama -ErrorAction SilentlyContinue` | `which ollama` | `which ollama` | 已有 Ollama 时，用 `ollama pull bge-m3` 做本地语义服务比自建 PyTorch 环境轻得多 |
| **Python 生态** | 检查是否已有 conda / uv / venv | 检查 Homebrew / uv / venv | 检查 uv / venv | 优先复用用户已有虚拟环境，避免污染系统 Python |

---

## 二、Win / Mac / Linux 跨平台关键差异（适配必看）

你在基于示例改写 `kb` 工具和说明文档时，必须处理好以下 6 个平台差异：

1. **路径分隔符与规范化**
   - 内部逻辑统一使用 `pathlib.Path` 和 `.as_posix()` 输出相对路径（无论在 Windows 还是 macOS，知识库里的路径记录、链接解析、JSON 日志统一用 `/`）。
   - Windows 路径大小写不敏感，macOS APFS 默认大小写不敏感，Linux 大小写敏感——页名与目录名保持稳定大小写，不做依赖大小写区分的重名设计。
2. **UTF-8 与控制台输出**
   - Windows 终端（尤其 PowerShell 5.1 / cmd）默认代码页可能是 GBK，Python 脚本开头必须处理：
     ```python
     if hasattr(sys.stdout, "reconfigure"):
         sys.stdout.reconfigure(encoding="utf-8", errors="replace")
         sys.stderr.reconfigure(encoding="utf-8", errors="replace")
     ```
   - 读写 Markdown/JSON 全部显式指定 `encoding="utf-8"`，写文件统一 `newline="\n"`，避免 Win/Mac 协作产生无意义 CRLF Git diff。
3. **Git 中文文件名转义与自动提交**
   - Windows/macOS 下 Git 默认会把中文路径转义成 `\347\273\217\351\252\214`；调用 git 时统一附带 `-c core.quotepath=false`。
   - 自动提交时显式传入 `-c user.name=kb -c user.email=kb@local -c commit.gpgsign=false`，防止宿主机未配置全局 git user 或开启 GPG 签名导致自动化卡死。
4. **后台常驻进程脱离宿主（仅 L2 语义服务涉及）**
   - **Windows**：`subprocess.Popen` 需要 `creationflags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`（并可尝试 `CREATE_BREAKAWAY_FROM_JOB`，失败则回退），且不要把当前命令的 stdout/stderr 管道继承给子进程，必须重定向到独立日志文件与 `DEVNULL`。
   - **macOS / Linux**：使用 `start_new_session=True`，`stdin=DEVNULL`，日志重定向到文件，`close_fds=True`。
5. **定时园丁监管（可选）**
   - **Windows**：Task Scheduler（计划任务）或登录后触发脚本。
   - **macOS**：`launchd`（`~/Library/LaunchAgents/*.plist`）或 `cron`。
   - **Linux**：`systemd --user` timer 或 `cron`。
6. **命令调用入口（避免每次写冗长路径）**
   - 如果多个 Agent 共用，优先提供固定绝对路径调用（如 `<PYTHON_EXE> <TOOLS_DIR>/kb.py`），也可按用户习惯封装为可执行脚本（Windows：`kb.cmd` / `kb.ps1`；macOS/Linux：`~/.local/bin/kb` 并 `chmod +x`）。

---

## 三、动手前必须与用户对齐的 6 个问题

完成只读勘察后，把环境现状简洁列出，然后向用户确认以下 6 项（**每一项都给出推荐默认值，方便用户快速拍板**）：

### 问题 1：知识库放在哪里？（`<KB_ROOT>`）
- 询问用户希望把知识库放在哪个目录（如 Windows `D:/Notes/MyKB`，macOS `~/Documents/MyKB` 或现有 Obsidian Vault 路径）。
- **确认边界**：是新建空目录，还是接入已有笔记目录？（若接入已有目录，**严禁直接原地覆盖**，应先评估备份或建旁路目录迁移。）

### 问题 2：使用主体与协作方式
- **单 Agent 个人使用**（例如只用 Claude Code 或 Cursor）
- **多 Agent 共享**（例如 Claude Code + Codex + Antigravity 共同读写同一份库）
  - 若多 Agent 共享：建议工具脚本放在公共目录（如 `~/.agents/skills/knowledgehub/` 或独立工具目录），并通过各自的全局指令都指向同一份 `<KB_ROOT>`。

### 问题 3：目录命名与语言偏好
- **中文目录（推荐中文用户）**：`经验/`、`学习/`、`个人档案/`（或自定义名）、`项目/`、`收件/`、`原件/`、`_系统/`
- **英文目录（推荐英文/国际化团队）**：`experience/`、`learning/`、`profile/`、`projects/`、`inbox/`、`originals/`、`_system/`
- *注意*：目录名一经确定，需要同步体现在 `kb` 工具常量、库根 `AGENTS.md` 和路由 Skill 中。

### 问题 4：检索层选型
- **方案 A（强烈推荐起步）**：仅装 **L1 关键词 BM25 + 目录兜底**（纯 Python + PyYAML，零额外依赖，毫秒级响应）。等页数涨到 300–500 页以上再开启 L2。
- **方案 B（一步到位）**：L1 + **L2 混合检索**（根据勘察到的硬件情况，帮用户三选一：Ollama 本地 Embedding / 本地 HuggingFace+PyTorch 模型 / 在线 Embedding API）。

### 问题 5：是否需要进阶扩展区？
- **默认**：只建核心通用知识库（够用、清爽）。
- **按需勾选**（详见 `references/06-optional-extensions.md`）：
  - `技术/` 技术卡区 + `kb pack`（适合前端/设计/组件库复用）
  - `技能库/` 低频备用技能区（适合技能太多怕污染主线路由的用户）
  - 外部资料池 `--pool`（适合有外部只读 Markdown 研究库/项目归档需要按需搜索的用户）
  - `原件/RAW/` 哈希归档（适合需要本地留存大体积 PDF/源码包但不进 Git 的用户）

### 问题 6：自定义指令（路由曝光）挂载方式
- 确认用户希望把极简路由写入哪几个 Agent 平台的全局规则文件，或者先由你生成片段交由用户审阅后再写入。

---

## 四、给用户的《适配搭建方案》汇报模板

在正式动手前，按以下简洁结构把方案发给用户确认：

```markdown
### 宿主机勘察结果
- OS / Shell：<实际探测结果>
- 基础依赖：Python <版本>（✓/✗）、PyYAML（✓/✗）、Git <版本>（✓/✗）
- 缺失项与补齐方案：<若无则写“无”；若有则给出一行安装命令>
- 已探测到的 Agent 平台：<如 Claude Code / Cursor / ...>

### 拟执行的搭建方案（请确认）
1. 知识库根目录：`<KB_ROOT>`（目录语言：中文 / 英文）
2. 工具脚本位置：`<TOOLS_DIR>/kb.py`（调用方式：`<完整调用命令>`）
3. 检索模式：L1 关键词 BM25 + `_系统/目录.md` 兜底（暂不上 L2 / 同步部署 L2 <后端>）
4. 进阶模块：暂不启用（或已选：<列表>）
5. 自定义指令路由：拟向 `<具体规则文件路径>` 追加 4 行知识库触发路由，并在 `<Skill 路径>` 创建日常使用 Skill
6. 验收方式：创建 1 条收件 + 1 份样例页，跑通 `note / write / check / ask / lint` 后清理测试数据（或保留作模板）

确认没问题的话，我就按这个方案开始搭建。
```
