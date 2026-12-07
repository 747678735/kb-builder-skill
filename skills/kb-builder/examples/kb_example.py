#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库命令行工具参考示例（kb_example.py）

【重要声明】
本文件仅为架构与接口契约的参考示例（Reference Example），并非强绑定某台机器的黑盒安装包。
AI Agent 在为具体宿主机搭建知识库时，应结合用户的操作系统、目录语言偏好与检索路线，
适配或重写本工具（例如修改目录常量、接入所选 L2 语义检索后端或封装快捷命令）。

依赖：Python 3.9+ 标准库 + PyYAML（pip install pyyaml）
库根优先级：--root 参数 > 环境变量 KB_ROOT
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.stderr.write("缺少依赖 PyYAML，请先安装：pip install pyyaml\n")
    sys.exit(2)

# Windows 终端防 GBK 编码报错：统一 UTF-8 输出
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ---------------------------------------------------------------- 常量（可按用户语言习惯适配）

# 核心知识层 + 可选扩展区。扩展目录不存在时不影响任何命令；`init --extensions` 才会创建它们。
CORE_DIRS = ("经验", "学习", "个人档案", "项目")
EXTENSION_DIRS = ("技术", "技能库")
KNOWLEDGE_DIRS = CORE_DIRS + EXTENSION_DIRS
INBOX = "收件"
ORIGINALS = "原件"
SYSTEM = "_系统"

TYPES = ("踩坑", "做法", "复盘", "决定", "偏好", "项目", "学习", "技术", "技能")
STATUSES = ("候选", "在用", "过时")
TYPE_TO_DIR = {
    "踩坑": "经验",
    "做法": "经验",
    "复盘": "经验",
    "学习": "学习",
    "偏好": "个人档案",
    "决定": "个人档案",
    "技术": "技术",      # 可选扩展：技术区
    "技能": "技能库",    # 可选扩展：低频备用技能库
}
REQUIRED_FIELDS = ("title", "summary", "type", "status")

# 技术卡（type=技术 且带 id）：「## 引子」必须写全 8 项，骨架代码块不超过 30 行
CUE_KEYS = ("**Recall**", "**Names**", "**Recall from**", "**Mechanism**", "**Params**",
            "**Skeleton**", "**Anti-cues**", "**Verify")
TECH_KINDS = ("效果", "风格", "版式", "工程", "规则")
CUE_SECTION_RE = re.compile(r"^##[ \t]*引子[ \t]*\n(.*?)(?=^##[ \t]|\Z)", re.M | re.S)
# 只匹配独立成行的 HTML 注释标记，既避免命中行内反引号示例，又完整保留块内的行内代码与代码块
CUE_BLOCK_RE = re.compile(r"^[ \t]*<!--\s*cue:([\w-]+)\s*-->[ \t]*\n(.*?)\n[ \t]*<!--\s*/cue\s*-->[ \t]*$", re.M | re.S)

# 字段加权 BM25 参数：title 与 questions 权重最高，把“报错症状”和“解法标题”桥接起来
FIELD_WEIGHTS = {
    "title": 4.0,
    "questions": 3.0,
    "keywords": 3.0,
    "summary": 2.0,
    "body": 1.0,
}
K1 = 1.5
B = 0.75
INBOX_FACTOR = 0.7  # 收件页轻度折扣（只在关键词分数里乘一次，RRF 融合时不重复乘）
RRF_K = 60
BIG_PAGE = 15 * 1024
NAME_MAX = 40  # 文件名最长字符数，超出截断并提示防双链断链

STOPWORDS = {
    "什么", "怎么", "如何", "为什", "可以", "是否", "一个", "我们", "你们",
    "他们", "这个", "那个", "以及", "还是", "就是", "没有", "如果", "因为",
    "所以", "但是", "然后", "现在", "已经", "的是", "了的", "一下", "请问",
    "哪些", "哪个", "多少", "怎样", "是不是", "能不能", "有没有",
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "has", "have", "how", "what", "why", "when", "where", "which", "you",
    "your", "our", "not", "but", "can", "will", "into", "than", "then",
    "them", "its", "it's", "about", "does", "did", "doing", "use", "using",
}

GITIGNORE_LINES = [
    f"{SYSTEM}/查询日志.jsonl",
    f"{SYSTEM}/缓存/",
    f"{SYSTEM}/体检报告.md",
    ".obsidian/workspace*.json",
    f"{ORIGINALS}/RAW/",
    ".env",
    "*.key",
    "*.pem",
    ".DS_Store",
    "Thumbs.db",
]

SKIP_DIRS = (".git", ".obsidian", "node_modules", "缓存", "vendor")

QUERY_LOG = Path(SYSTEM) / "查询日志.jsonl"
CATALOG = Path(SYSTEM) / "目录.md"
MAINT_LIST = Path(SYSTEM) / "维护清单.md"
LINT_REPORT = Path(SYSTEM) / "体检报告.md"
CONFIG = Path(SYSTEM) / "配置.json"


# ---------------------------------------------------------------- 基础工具


def die(msg, code=2):
    sys.stderr.write(f"错误：{msg}\n")
    sys.exit(code)


def rel_posix(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def read_text(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def write_utf8(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def one_line(text, limit=None):
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if limit and len(s) > limit:
        s = s[: limit - 1] + "…"
    return s


def meta_text(meta, key):
    v = meta.get(key) if isinstance(meta, dict) else None
    if v is None:
        return ""
    if isinstance(v, list):
        return "；".join(str(x).strip() for x in v if str(x).strip())
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return str(v).strip()


def meta_list(meta, key):
    v = meta.get(key) if isinstance(meta, dict) else None
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[；,、]", str(v)) if x.strip()]


def iter_md(base):
    base = Path(base)
    if not base.exists():
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if fn.lower().endswith(".md"):
                yield Path(dirpath) / fn


def iter_text(base, max_bytes=1024 * 1024):
    base = Path(base)
    if not base.exists():
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if Path(fn).suffix.lower() not in (".md", ".txt"):
                continue
            p = Path(dirpath) / fn
            try:
                if p.stat().st_size > max_bytes:
                    continue
            except OSError:
                continue
            yield p


def is_exempt(rel):
    rel = rel.replace("\\", "/")
    return rel.startswith(ORIGINALS + "/") or rel.startswith(SYSTEM + "/") or "/vendor/" in "/" + rel


def is_inbox(rel):
    return rel.replace("\\", "/").startswith(INBOX + "/")


def is_knowledge(rel):
    rel = rel.replace("\\", "/")
    return any(rel.startswith(d + "/") for d in KNOWLEDGE_DIRS)


def clean_name(name, fallback="未命名"):
    s = str(name or "").strip()
    s = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', "", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s or fallback


def sanitize_name(name, fallback="未命名"):
    return clean_name(name, fallback)[:NAME_MAX]


# ---------------------------------------------------------------- 页面解析


class Page:
    __slots__ = ("path", "rel", "raw", "meta", "body", "yaml_error", "fm_text")

    def __init__(self, path, root):
        self.path = Path(path)
        self.rel = rel_posix(self.path, root)
        self.raw = read_text(self.path)
        self.meta = None
        self.body = self.raw
        self.yaml_error = None
        self.fm_text = ""
        self._parse()

    def _parse(self):
        text = self.raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        if not text.startswith("---"):
            self.body = text
            return
        m = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, re.S)
        if not m:
            self.yaml_error = "YAML 头没有结束的 ---"
            return
        self.fm_text = m.group(1)
        self.body = text[m.end():]
        try:
            data = yaml.safe_load(self.fm_text)
        except yaml.YAMLError as exc:
            # 精准指出报错行号与原文，提醒给含特殊符号的值加引号
            mark = getattr(exc, "problem_mark", None)
            problem = getattr(exc, "problem", None) or one_line(str(exc), 160)
            if mark is not None:
                fm_lines = self.fm_text.split("\n")
                src = fm_lines[mark.line].strip() if 0 <= mark.line < len(fm_lines) else ""
                self.yaml_error = (
                    f"YAML 解析失败（文件第 {mark.line + 2} 行"
                    + (f"「{one_line(src, 80)}」" if src else "")
                    + f"）：{problem}；值含 [ ] : # 等符号时请加双引号"
                )
            else:
                self.yaml_error = f"YAML 解析失败：{problem}"
            return
        if data is None:
            data = {}
        if not isinstance(data, dict):
            self.yaml_error = "YAML 头不是键值对"
            return
        self.meta = data

    @property
    def title(self):
        t = meta_text(self.meta, "title")
        if t:
            return t
        for line in self.body.splitlines():
            s = line.strip()
            if s.startswith("# "):
                return s[2:].strip()
        return self.path.stem

    @property
    def summary(self):
        return meta_text(self.meta, "summary")

    @property
    def type(self):
        return meta_text(self.meta, "type")

    @property
    def status(self):
        return meta_text(self.meta, "status")

    @property
    def questions(self):
        return meta_text(self.meta, "questions")

    @property
    def keywords(self):
        return meta_text(self.meta, "keywords")


# ---------------------------------------------------------------- 分词与字段加权 BM25

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def tokenize(text):
    """中文切二元组（零外部依赖）、英文/数字保留词元。"""
    toks = []
    for m in re.finditer(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[A-Za-z0-9]+", str(text or "")):
        s = m.group(0)
        if CJK_RE.fullmatch(s):
            if len(s) == 1:
                toks.append(s)
            else:
                toks.extend(s[i : i + 2] for i in range(len(s) - 1))
        else:
            w = s.lower()
            if w.isdigit() or len(w) >= 2:
                toks.append(w)
    return toks


def query_tokens(text):
    return Counter(t for t in tokenize(text) if t not in STOPWORDS)


def field_counters(page):
    return {
        "title": Counter(tokenize(page.title)),
        "questions": Counter(tokenize(page.questions)),
        "keywords": Counter(tokenize(page.keywords)),
        "summary": Counter(tokenize(page.summary)),
        "body": Counter(tokenize(page.body)),
    }


def bm25_scores(page_counters, qtokens):
    n = len(page_counters)
    total = [0.0] * n
    if not n or not qtokens:
        return total
    for field, weight in FIELD_WEIGHTS.items():
        docs = [pc[field] for pc in page_counters]
        lens = [sum(d.values()) for d in docs]
        avgdl = (sum(lens) / n) if n else 0.0
        df = Counter()
        for d in docs:
            df.update(d.keys())
        for tok, qtf in qtokens.items():
            dfi = df.get(tok, 0)
            if not dfi:
                continue
            idf = math.log(1.0 + (n - dfi + 0.5) / (dfi + 0.5))
            for i, d in enumerate(docs):
                tf = d.get(tok, 0)
                if not tf:
                    continue
                dl = lens[i]
                denom = tf + K1 * (1.0 - B + B * (dl / avgdl if avgdl else 0.0))
                total[i] += weight * qtf * idf * tf * (K1 + 1.0) / denom
    return total


def best_snippet(body, qtokens):
    best_line, best_no, best_score = "", 0, -1
    for i, line in enumerate(body.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        c = Counter(tokenize(s))
        score = sum(qtf for tok, qtf in qtokens.items() if tok in c)
        if score > best_score:
            best_score, best_line, best_no = score, s, i
        if best_score > 0 and i > 60:
            break
    if best_line:
        return best_no, one_line(best_line, 100)
    for i, line in enumerate(body.splitlines(), 1):
        if line.strip():
            return i, one_line(line, 100)
    return 0, "（正文为空）"


# ---------------------------------------------------------------- Git 封装


def git(root, *args):
    cmd = ["git", "-C", str(root), "-c", "core.quotepath=false"] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def ensure_git(root):
    root = Path(root)
    repo_ok = (root / ".git").exists() and git(root, "rev-parse", "--git-dir").returncode == 0
    if not repo_ok:
        r = git(root, "init")
        if r.returncode != 0:
            die(f"git init 失败：{one_line(r.stderr, 200)}")
    gi = root / ".gitignore"
    existing = gi.read_text(encoding="utf-8", errors="replace").splitlines() if gi.exists() else []
    missing = [line for line in GITIGNORE_LINES if line not in existing]
    if missing:
        write_utf8(gi, "\n".join(existing + missing).lstrip("\n") + "\n")


def git_retry(root, args):
    last = None
    for attempt in range(4):
        last = git(root, *args)
        if last.returncode == 0:
            return last
        if "index.lock" in (last.stderr or "") and attempt < 3:
            time.sleep(1)
            continue
        break
    return last


def _import_semantic():
    """兼容改名为 semantic_client.py 或保留示例名 semantic_client_example.py。"""
    for mod in ("semantic_client", "semantic_client_example"):
        try:
            return __import__(mod)
        except ImportError:
            continue
    return None


def commit_all(root, command, names):
    root = Path(root)
    ensure_git(root)
    if not git(root, "status", "--porcelain").stdout.strip():
        return None
    add = git_retry(root, ["add", "-A"])
    if add.returncode != 0:
        die(f"git add 失败：{one_line(add.stderr, 300)}")
    if isinstance(names, (list, tuple)) and names:
        subject = names[0] if len(names) == 1 else f"{names[0]} 等{len(names)}页"
    else:
        subject = str(names or "")
    msg = f"{command} {subject}".strip()
    r = git_retry(
        root,
        ["-c", "user.name=kb", "-c", "user.email=kb@local", "-c", "commit.gpgsign=false", "commit", "-m", msg],
    )
    if r.returncode != 0:
        if "nothing to commit" in (r.stdout + r.stderr):
            return None
        die(f"git commit 失败：{one_line(r.stderr, 300)}")
    # 可选：若启用了 L2 语义服务，在此处静默通知刷新（失败不阻断写入）
    try:
        semantic = _import_semantic()
        if semantic:
            semantic.notify(root, load_config(root))
    except Exception:
        pass
    return msg


def changed_knowledge_files(root):
    root = Path(root)
    r = git(root, "status", "--porcelain", "-uall")
    if r.returncode != 0:
        return []
    out = []
    for line in r.stdout.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ")[-1]
        path = path.strip('"')
        if not path.lower().endswith(".md"):
            continue
        p = (root / path).resolve()
        if not p.exists():
            continue
        rel = rel_posix(p, root)
        if is_knowledge(rel) or is_inbox(rel):
            out.append(p)
    return sorted(set(out))


# ---------------------------------------------------------------- 库内链接校验

WIKILINK_RE = re.compile(r"!?\[\[([^\]\n]+?)\]\]")
MDLINK_RE = re.compile(r"!?\[[^\]\n]*\]\(([^)\n]*)\)")
URL_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def strip_code(text):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"~~~.*?~~~", "", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", "", text)
    return text


def page_stem_index(root):
    main, exempt = defaultdict(list), defaultdict(list)
    for p in iter_md(root):
        rel = rel_posix(p, root)
        bucket = exempt if is_exempt(rel) else main
        bucket[p.stem].append(rel)
    return main, exempt


def _exists_md(p):
    p = Path(p)
    return p.exists() or (not p.suffix and p.with_suffix(".md").exists())


def check_links(page, root, indexes, link_base=None):
    """校验规则：所有内部双链和相对链接必须在库内存在；禁止指向库外绝对路径。"""
    root = Path(root)
    main_stems, exempt_stems = indexes
    base = Path(link_base) if link_base else page.path.parent
    text = strip_code(page.raw.replace("\r\n", "\n"))
    problems = []

    def inside(p):
        try:
            Path(p).resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False

    for m in WIKILINK_RE.finditer(text):
        raw = m.group(1).strip()
        target = raw.split("|")[0].split("#")[0].strip().replace("\\", "/")
        if not target or "://" in target:
            continue
        if "/" in target:
            if not _exists_md(root / target):
                problems.append(("断链", f"[[{raw}]]"))
            continue
        stem = target[:-3] if target.lower().endswith(".md") else target
        if stem in main_stems:
            continue
        hits = exempt_stems.get(stem, [])
        if len(hits) > 1:
            problems.append(("链接歧义", f"[[{raw}]]：请改写为带路径形式（{'、'.join(hits)}）"))
        elif not hits:
            problems.append(("断链", f"[[{raw}]]"))

    for m in MDLINK_RE.finditer(text):
        dest = m.group(1).strip().strip("<>").strip()
        if not dest or dest.startswith("#") or dest.startswith("//"):
            continue
        if URL_SCHEME_RE.match(dest) and not re.match(r"^[A-Za-z]:[\\/]", dest):
            continue
        dest = re.sub(r'\s+"[^"]*"$', "", dest.split("#")[0].strip())
        if not dest:
            continue
        # 拦截 Windows 盘符或 POSIX 根路径指向库外
        if re.match(r"^[A-Za-z]:[\\/]", dest) or dest.startswith("/"):
            p = Path(dest)
            if not inside(p):
                problems.append(("库外链接", dest))
            elif not _exists_md(p):
                problems.append(("断链", dest))
            continue
        if _exists_md(base / dest) or (base / dest).is_dir() or _exists_md(root / dest) or (root / dest).is_dir():
            continue
        problems.append(("断链", dest))

    return list(dict.fromkeys(problems))


def duplicate_names(root):
    groups = defaultdict(list)
    for p in iter_md(root):
        rel = rel_posix(p, root)
        if is_exempt(rel) or not (is_knowledge(rel) or is_inbox(rel)):
            continue
        groups[p.stem].append(rel)
    return {k: v for k, v in groups.items() if len(v) > 1}


# ---------------------------------------------------------------- 目录与配置


def write_catalog(root):
    root = Path(root)
    groups = defaultdict(list)
    for p in iter_md(root):
        rel = rel_posix(p, root)
        if not (is_knowledge(rel) or is_inbox(rel)):
            continue
        page = Page(p, root)
        groups[rel.rsplit("/", 1)[0] if "/" in rel else "."].append((page, rel))
    order = {d: i for i, d in enumerate(list(KNOWLEDGE_DIRS) + [INBOX])}
    dirs = sorted(groups, key=lambda d: (order.get(d.split("/")[0], 99), d))
    lines = ["# 目录", "", "> 由 `kb catalog` 自动生成，勿手改；每页一行。", ""]
    for d in dirs:
        lines.extend([f"## {d}", ""])
        for page, _rel in sorted(groups[d], key=lambda x: x[0].title):
            summary = one_line(page.summary, 60) or "（无摘要）"
            q = one_line(page.questions, 120)
            extra = f"｜问法：{q.replace('｜', '/')}" if q else ""
            lines.append(
                f"- [[{page.path.stem}]]｜{page.type or '?'}·{page.status or '?'}｜{summary.replace('｜', '/')}{extra}"
            )
        lines.append("")
    out = root / CATALOG
    write_utf8(out, "\n".join(lines).rstrip() + "\n")
    return out


def load_config(root):
    p = Path(root) / CONFIG
    if not p.exists():
        return {}
    try:
        data = json.loads(read_text(p))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        sys.stderr.write(f"警告：配置.json 解析失败（{one_line(exc, 120)}）\n")
        return {}


def load_pools(root):
    data = load_config(root)
    pools = []
    for item in data.get("pools", []):
        if isinstance(item, dict) and item.get("root"):
            pools.append((str(item.get("name") or item.get("id") or Path(item["root"]).stem), str(item["root"])))
    return pools


def collect_scope(root, originals=False, inbox_only=False):
    root = Path(root)
    pages = []
    if originals:
        for p in iter_text(root / ORIGINALS):
            pages.append((p, rel_posix(p, root), "origin"))
        return pages
    for p in iter_md(root):
        rel = rel_posix(p, root)
        if inbox_only:
            if is_inbox(rel):
                pages.append((p, rel, "inbox"))
        elif is_knowledge(rel) or is_inbox(rel):
            pages.append((p, rel, "inbox" if is_inbox(rel) else "knowledge"))
    return pages


def log_query(root, question, scope, count, paths, extra=None):
    root = Path(root)
    (root / SYSTEM).mkdir(parents=True, exist_ok=True)
    entry = {
        "时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "问题": question,
        "范围": scope,
        "结果数": count,
        "前3路径": paths[:3],
    }
    if extra:
        entry.update(extra)
    with (root / QUERY_LOG).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- 子命令实现


def cmd_init(args, root):
    """初始化标准目录骨架与 Git 仓库（带非空目录/已有仓库防误初始化保护）。"""
    root = Path(root)
    force = getattr(args, "force", False)
    if root.exists() and not force:
        existing = [p.name for p in root.iterdir()]
        if (root / ".git").exists() and not (root / SYSTEM).is_dir():
            die(f"{root.as_posix()} 已是其他 Git 仓库（缺少 {SYSTEM}/），为防误提交已拒绝；确认要在此初始化请加 --force")
        if existing and not (root / SYSTEM).is_dir():
            die(f"{root.as_posix()} 非空（含 {len(existing)} 项），为防误把无关文件纳入 Git 已拒绝；请换空目录或加 --force")
    dirs = list(CORE_DIRS) + (list(EXTENSION_DIRS) if getattr(args, "extensions", False) else [])
    for d in dirs + [INBOX, f"{ORIGINALS}/外部", f"{SYSTEM}/归档/收件", f"{SYSTEM}/维护手册"]:
        (root / d).mkdir(parents=True, exist_ok=True)
    cfg = root / CONFIG
    if not cfg.exists():
        write_utf8(
            cfg,
            json.dumps({"pools": [], "语义检索": {"启用": False, "空闲分钟": 30, "首问等待秒": 0}}, ensure_ascii=False, indent=2) + "\n",
        )
    ml = root / MAINT_LIST
    if not ml.exists():
        write_utf8(ml, "# 维护清单\n\n")
    ensure_git(root)
    write_catalog(root)
    msg = commit_all(root, "init", "初始化知识库骨架")
    print(f"已初始化知识库：{root.as_posix()}")
    if msg:
        print(f"已提交：{msg}")
    return 0


def rrf_fuse(ranked, sem_results, by_rel, label_of):
    """关键词名次与语义名次 RRF 融合；过时页补偿，收件不重复打折。"""
    score, info, heads = {}, {}, {}
    for i, (page, rel, label, _s) in enumerate(ranked[:50]):
        score[rel] = score.get(rel, 0.0) + 1.0 / (RRF_K + i + 1)
        info[rel] = (page, label)
    for i, r in enumerate(sem_results[:50]):
        rel = r.get("rel")
        if rel not in by_rel:
            continue
        score[rel] = score.get(rel, 0.0) + 1.0 / (RRF_K + i + 1)
        if rel not in info:
            page, kind = by_rel[rel]
            info[rel] = (page, label_of(page, kind))
            heads[rel] = r.get("head") or "摘要卡"
    kw_part = {rel: 1.0 / (RRF_K + i + 1) for i, (_p, rel, _l, _s) in enumerate(ranked[:50])}
    out = []
    for rel, sc in score.items():
        page, label = info[rel]
        if page.status == "过时":
            sc = 2.0 * kw_part.get(rel, 0.0)
        out.append((page, rel, label, sc, heads.get(rel)))
    out.sort(key=lambda x: (-x[3], x[1]))
    return out


def cmd_ask(args, root):
    root = Path(root)
    if args.pool:
        pools = load_pools(root)
        chosen = [(n, d) for n, d in pools if n == args.pool] or [(n, d) for n, d in pools if args.pool in n]
        if not chosen:
            die(f"资料池未登记：{args.pool}（已登记：{'、'.join(n for n, _ in pools) or '无'}）")
        items = []
        for name, found in chosen:
            pr = Path(found).expanduser()
            if not pr.is_absolute():
                pr = root / pr
            if not pr.exists():
                die(f"资料池目录不存在：{pr}")
            for p in iter_md(pr):
                rel = rel_posix(p, pr) if len(chosen) == 1 else f"{name}/{rel_posix(p, pr)}"
                items.append((p, rel, "pool"))
        scope = "资料池:" + "+".join(n for n, _ in chosen)
    else:
        items = collect_scope(root, originals=args.originals, inbox_only=args.inbox_only)
        scope = "原件" if args.originals else ("收件" if args.inbox_only else "知识层+收件")

    qtokens = query_tokens(args.question)
    if not qtokens:
        print("（问题里没有可检索的有效词元）")
        log_query(root, args.question, scope, 0, [])
        return 0

    pages, counters = [], []
    for path, rel, kind in items:
        page = Page(path, root)
        if kind != "origin" and page.status == "过时" and not (args.all or args.originals):
            continue
        pages.append((page, rel, kind))
        counters.append(field_counters(page))

    def label_of(page, kind):
        if kind == "inbox":
            return f"{page.type or '?'}·收件·候选"
        if kind == "origin":
            return "原件·-"
        if kind == "pool":
            return f"{page.type or '资料'}·池"
        return f"{page.type or '?'}·{page.status or '?'}"

    scores = bm25_scores(counters, qtokens)
    ranked = []
    for i, (page, rel, kind) in enumerate(pages):
        s = scores[i] * (INBOX_FACTOR if kind == "inbox" else 1.0)
        if s > 0:
            ranked.append((page, rel, label_of(page, kind), s))
    ranked.sort(key=lambda x: (-x[3], x[1]))

    n = max(1, args.n)
    hits = ranked[:n]
    header, extra_titles, log_extra = None, [], None

    # 可选 L2 混合检索：默认关闭；任何失败均无感退回 L1 关键词并多附 5 行候选标题
    if not args.pool and not args.originals:
        try:
            semantic = _import_semantic()
            st = semantic.settings(load_config(root), root) if semantic else {"enabled": False}
        except Exception:
            semantic, st = None, {"enabled": False}
        if semantic and st.get("enabled"):
            sem, note, sem_ms = semantic.search(root, st, args.question, inbox_only=args.inbox_only)
            if sem is None:
                header = f"（{note}）"
                extra_titles = ranked[n : n + 5]
                log_extra = {"方式": "仅关键词", "语义ms": sem_ms}
            else:
                by_rel = {rel: (page, kind) for page, rel, kind in pages}
                hits = rrf_fuse(ranked, sem, by_rel, label_of)[:n]
                header = "（关键词+语义" + (f"；{note}" if note else "") + "）"
                log_extra = {"方式": "混合", "语义ms": sem_ms}

    if header:
        print(header)
    if not hits:
        print("（没有命中）")
    else:
        for i, hit in enumerate(hits, 1):
            page, rel, label = hit[0], hit[1], hit[2]
            sem_head = hit[4] if len(hit) > 4 else None
            print(f"{i}. {page.title} [{label}] {rel}")
            if page.summary:
                print(f"   {one_line(page.summary, 120)}")
            if sem_head:
                print(f"   语义命中段落：{sem_head}")
            else:
                line_no, snippet = best_snippet(page.body, qtokens)
                print(f"   命中（正文第 {line_no} 行）：{snippet}" if line_no else f"   命中：{snippet}")
    for j, (page, rel, label, _s) in enumerate(extra_titles, n + 1):
        print(f"{j}. {page.title} [{label}] {rel}")
    log_query(root, args.question, scope, len(hits), [h[1] for h in hits], log_extra)
    return 0


def cmd_note(args, root):
    root = Path(root)
    ensure_git(root)
    body = args.text.strip()
    if not body:
        die("正文为空")
    title = (args.title or "").strip() or one_line(body.splitlines()[0].lstrip("#").strip(), 30) or "笔记"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    name_part = sanitize_name(args.title or title[:12], "笔记")
    target = root / INBOX / f"{ts}-{name_part}.md"
    idx = 2
    while target.exists():
        target = root / INBOX / f"{ts}-{name_part}-{idx}.md"
        idx += 1
    fm = {"title": title, "type": args.type, "status": "候选", "sources": [args.source] if args.source else []}
    text = "---\n" + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False) + "---\n\n" + body + "\n"
    write_utf8(target, text)
    print(f"已写入 {rel_posix(target, root)}")
    msg = commit_all(root, "note", title)
    print(f"已提交：{msg}" if msg else "没有需要提交的改动")
    return 0


def is_tech_card(page):
    return meta_text(page.meta, "type") == "技术" and bool(meta_text(page.meta, "id"))


def tech_card_errors(page):
    """技术卡额外格式：kind 取值、引子 8 项、骨架 ≤30 行。入口页、判断书（不带 id）不查。"""
    if page.yaml_error or not is_tech_card(page):
        return []
    errors = []
    kind = meta_text(page.meta, "kind")
    if kind and kind not in TECH_KINDS:
        errors.append(f"kind 不合法：{kind}（应为 {' / '.join(TECH_KINDS)}）")
    m = CUE_SECTION_RE.search(page.body)
    if not m:
        return errors + ["技术卡缺少「## 引子」一节"]
    cue = m.group(1)
    missing = [k.strip("*") for k in CUE_KEYS if k not in cue]
    if missing:
        errors.append("引子缺 " + "、".join(missing))
    code = re.search(r"```[^\n]*\n(.*?)```", cue, re.S)
    if not code:
        errors.append("引子缺骨架代码块（Skeleton）")
    elif code.group(1).count("\n") > 30:
        errors.append(f"引子骨架超过 30 行（{code.group(1).count(chr(10))} 行）")
    return errors


def validate_page(page, rel, root, indexes, target=None):
    errors, warnings = [], []
    if is_exempt(rel) or not (is_knowledge(rel) or is_inbox(rel)):
        return errors, warnings
    if page.yaml_error:
        return [page.yaml_error], warnings
    meta = page.meta or {}
    if is_inbox(rel):
        if not meta_text(meta, "title"):
            errors.append("缺少 title")
        return errors, warnings
    for k in REQUIRED_FIELDS:
        if not meta_text(meta, k):
            errors.append(f"缺少 {k}")
    if page.type and page.type not in TYPES:
        errors.append(f"type 不合法：{page.type}（应为 {' / '.join(TYPES)}）")
    if page.status and page.status not in STATUSES:
        errors.append(f"status 不合法：{page.status}（应为 {' / '.join(STATUSES)}）")
    if not page.body.strip():
        errors.append("正文为空")
    errors += tech_card_errors(page)
    size = page.path.stat().st_size
    if size > BIG_PAGE:
        warnings.append(f"超过 15 KB（{size / 1024:.1f} KB）")
    if target is not None:
        main_stems, _ = indexes
        others = [x for x in main_stems.get(target.stem, []) if x != rel_posix(target, root)]
        if others:
            errors.append(f"页名重复：{target.stem} 已存在于 {'、'.join(others)}")
        full_name = clean_name(page.title)
        if len(full_name) > NAME_MAX and target.stem == full_name[:NAME_MAX]:
            warnings.append(f"title 超过 {NAME_MAX} 字，文件名已截断为「{target.stem}」，注意 [[链接]] 写法")
    for kind, detail in check_links(page, root, indexes, link_base=target.parent if target else None):
        errors.append(f"{kind}：{detail}")
    return errors, warnings


def cmd_write(args, root):
    """整批校验多份拟稿（批内互链先登记），全部通过才原子写入并一次提交。"""
    root = Path(root)
    drafts = [Path(d) if Path(d).is_absolute() else (Path.cwd() / d) for d in args.draft]
    for d in drafts:
        if not d.exists():
            die(f"拟稿不存在：{d}")
    many = len(drafts) > 1
    items = []
    for d in drafts:
        page = Page(d, root)
        if args.to:
            t = Path(args.to)
            target = t if t.is_absolute() else (root / t)
            if not str(target).lower().endswith(".md"):
                target = target / f"{sanitize_name(page.title)}.md"
            elif many:
                die("多份拟稿时 --to 只能指定目录")
        else:
            if page.yaml_error:
                die(f"{d.name}：frontmatter 无法解析，{page.yaml_error}")
            if page.type not in TYPE_TO_DIR:
                die(f"{d.name}：type={page.type or '?'} 不能自动推断目录，请用 --to 指定")
            target = root / TYPE_TO_DIR[page.type] / f"{sanitize_name(page.title)}.md"
        target = target.resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            die(f"目标不在知识库内：{target}")
        items.append((d, page, target))

    main, exempt = page_stem_index(root)
    batch_stems = defaultdict(list)
    for d, _page, target in items:
        batch_stems[target.stem].append(d.name)
        rel = rel_posix(target, root)
        if rel not in main[target.stem]:
            main[target.stem].append(rel)

    failed = False
    for stem, names in batch_stems.items():
        if len(names) > 1:
            print(f"拟稿校验不通过：同批页名重复 {stem}（{'、'.join(names)}）")
            failed = True

    all_warnings = []
    for d, page, target in items:
        rel = rel_posix(target, root)
        errs, warns = validate_page(page, rel, root, (main, exempt), target=target)
        if errs:
            print(f"拟稿校验不通过（{d.name}）：")
            for e in errs:
                print(f"- {e}")
            failed = True
        all_warnings.extend(f"{d.name}：{w}" if many else w for w in warns)

    if failed:
        print("未写入任何页面")
        return 1
    for w in all_warnings:
        print(f"警告：{w}")
    for d, _page, target in items:
        write_utf8(target, read_text(d))
        print(f"已写入 {rel_posix(target, root)}")
    write_catalog(root)
    label = items[0][2].stem + (f" 等{len(items)}页" if many else "")
    msg = commit_all(root, "write", label)
    print(f"已提交：{msg}" if msg else "没有需要提交的改动")
    return 0


def cmd_check(args, root):
    root = Path(root)
    ensure_git(root)
    if args.files:
        files = []
        for f in args.files:
            p = Path(f)
            if not p.is_absolute():
                p = (Path.cwd() / p) if (Path.cwd() / p).exists() else (root / p)
            files.append(p.resolve())
    else:
        files = changed_knowledge_files(root)
        if not files:
            print("没有需要检查的改动")
            return 0

    indexes = page_stem_index(root)
    all_errors, all_warnings, checked = [], [], []
    for p in files:
        if not p.exists():
            all_errors.append((p.as_posix(), ["文件不存在"]))
            continue
        rel = rel_posix(p, root)
        if is_exempt(rel) or not (is_knowledge(rel) or is_inbox(rel)):
            continue
        page = Page(p, root)
        errs, warns = validate_page(page, rel, root, indexes)
        checked.append(rel)
        if errs:
            all_errors.append((rel, errs))
        all_warnings.extend((rel, w) for w in warns)

    for stem, rels in sorted(duplicate_names(root).items()):
        for rel in rels:
            others = [r for r in rels if r != rel]
            all_errors.append((rel, [f"页名重复：与 {'、'.join(others)} 同名"]))

    for rel, w in all_warnings:
        print(f"警告 {rel}：{w}")
    if all_errors:
        for rel, errs in all_errors:
            for e in errs:
                print(f"错误 {rel}：{e}")
        print(f"共 {sum(len(e) for _, e in all_errors)} 个错误，未提交")
        return 1
    write_catalog(root)
    msg = commit_all(root, "check", [Path(r).stem for r in checked])
    print(f"检查通过：{len(checked)} 页")
    print(f"已提交：{msg}" if msg else "没有需要提交的改动")
    return 0


def cmd_flag(args, root):
    root = Path(root)
    ensure_git(root)
    path = root / MAINT_LIST
    if not path.exists():
        write_utf8(path, "# 维护清单\n\n")
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"- {datetime.now().strftime('%Y-%m-%d')}｜{args.page}｜{args.issue}\n")
    print(f"已追加到 {rel_posix(path, root)}")
    msg = commit_all(root, "flag", args.page)
    print(f"已提交：{msg}" if msg else "没有需要提交的改动")
    return 0


def cmd_catalog(args, root):
    root = Path(root)
    ensure_git(root)
    p = write_catalog(root)
    print(f"已生成 {rel_posix(p, root)}")
    msg = commit_all(root, "catalog", "目录")
    print(f"已提交：{msg}" if msg else "没有需要提交的改动")
    return 0


def similarity_pairs(pages):
    docs = [Counter(tokenize(f"{p.title} {p.title} {p.summary}")) for p in pages]
    n = len(docs)
    df = Counter()
    for d in docs:
        df.update(d.keys())
    idf = {t: math.log(1.0 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
    vecs = []
    for d in docs:
        v = {t: (1.0 + math.log(tf)) * idf[t] for t, tf in d.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({t: x / norm for t, x in v.items()})
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            dot = sum(x * vecs[j].get(t, 0.0) for t, x in vecs[i].items())
            if dot >= 0.25:
                pairs.append((dot, pages[i].rel, pages[j].rel))
    pairs.sort(key=lambda x: (-x[0], x[1]))
    return pairs[:20]


def cmd_lint(args, root):
    root = Path(root)
    pages, inbox_pages, missing, big = [], [], [], []
    counts = Counter()
    indexes = page_stem_index(root)
    broken, outside, ambiguous = [], [], []

    for p in iter_md(root):
        rel = rel_posix(p, root)
        if is_exempt(rel) or not (is_knowledge(rel) or is_inbox(rel)):
            continue
        page = Page(p, root)
        if is_inbox(rel):
            inbox_pages.append(page)
            continue
        pages.append(page)
        counts[rel.split("/")[0]] += 1
        errs, _ = validate_page(page, rel, root, indexes)
        for e in errs:
            if e.startswith("断链："):
                broken.append((rel, e[3:]))
            elif e.startswith("库外链接："):
                outside.append((rel, e[5:]))
            elif e.startswith("链接歧义："):
                ambiguous.append((rel, e[5:]))
            else:
                missing.append((rel, e))
        if p.stat().st_size > BIG_PAGE:
            big.append((rel, p.stat().st_size))

    dups = duplicate_names(root)
    # 技术卡格式统一（英文引子），彼此相似度没有意义，不参与疑似重复比对
    tech_prefix = EXTENSION_DIRS[0] + "/"
    pairs = similarity_pairs([pg for pg in pages if not pg.rel.startswith(tech_prefix)] + inbox_pages)
    tech_cards = [pg.rel for pg in pages if is_tech_card(pg)]
    mp = root / MAINT_LIST
    maint_count = sum(1 for l in read_text(mp).splitlines() if l.strip().startswith("- ")) if mp.exists() else 0

    zero, pack_runs, pack_counts = [], 0, Counter()
    qlog = root / QUERY_LOG
    if qlog.exists():
        cutoff = datetime.now() - timedelta(days=30)
        for line in read_text(qlog).splitlines():
            try:
                obj = json.loads(line)
                t = datetime.strptime(obj.get("时间", ""), "%Y-%m-%d %H:%M:%S")
                if t < cutoff:
                    continue
                if obj.get("范围") == "出包":
                    pack_runs += 1
                    if obj.get("出包"):
                        pack_counts.update(obj["出包"])
                elif int(obj.get("结果数", 1)) == 0:
                    zero.append((obj.get("时间", ""), obj.get("问题", ""), obj.get("范围", "")))
            except Exception:
                continue

    cat = root / CATALOG
    cat_chars = len(read_text(cat)) if cat.exists() else 0
    out = [
        "# 体检报告",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        f"知识层页数：{len(pages)}（{'，'.join(f'{k} {counts[k]}' for k in KNOWLEDGE_DIRS)}）",
        f"收件：{len(inbox_pages)} 条；维护清单：{maint_count} 条",
        f"目录体积：{cat_chars} 字符（约 {cat_chars * 0.7 / 10000:.2f} 万 token，量级估算）",
        "",
    ]

    def add_sec(title, rows, fmt):
        out.extend([f"## {title}（{len(rows)}）", ""])
        out.extend([fmt(r) for r in rows] if rows else ["无"])
        out.append("")

    add_sec("断链", broken, lambda r: f"- {r[0]}：{r[1]}")
    add_sec("库外链接", outside, lambda r: f"- {r[0]}：{r[1]}")
    add_sec("链接歧义", ambiguous, lambda r: f"- {r[0]}：{r[1]}")
    add_sec("字段/格式问题", missing, lambda r: f"- {r[0]}：{r[1]}")
    add_sec("页名重名", list(dups.items()), lambda r: f"- {r[0]}：{'、'.join(r[1])}")
    add_sec("超大页（>15 KB）", big, lambda r: f"- {r[0]}：{r[1] / 1024:.1f} KB")
    add_sec("疑似重复页（相似度 ≥0.25）", pairs, lambda r: f"- {r[0]:.3f} {r[1]} ↔ {r[2]}")
    add_sec("近 30 天零结果查询", zero, lambda r: f"- {r[0]}｜{r[1]}｜{r[2]}")
    if tech_cards:
        out.extend([f"## 技术卡出包（近 30 天 {pack_runs} 次；技术卡 {len(tech_cards)} 张）", ""])
        for rel, cnt in pack_counts.most_common():
            out.append(f"- {rel}：{cnt} 次")
        never = [Path(r).stem for r in tech_cards if r not in pack_counts]
        out.extend([f"- 未出过包（{len(never)} 张）：{'、'.join(never) if never else '无'}", ""])

    write_utf8(root / LINT_REPORT, "\n".join(out).rstrip() + "\n")
    print(f"已生成 {LINT_REPORT.as_posix()}")
    print(
        f"知识层 {len(pages)} 页；断链 {len(broken)}，库外链接 {len(outside)}，"
        f"格式问题 {len(missing)}，重名 {len(dups)}，收件 {len(inbox_pages)}"
    )
    return 0


def _pack_index(root):
    """知识层页面按 页名 / title / 卡号 建索引（收件、原件、系统不参与出包）。"""
    idx = defaultdict(dict)
    for p in iter_md(root):
        rel = rel_posix(p, root)
        if not is_knowledge(rel):
            continue
        page = Page(p, root)
        keys = {p.stem, page.title}
        cid = meta_text(page.meta, "id")
        if cid:
            keys.add(cid.upper())
        for k in keys:
            idx[k][page.rel] = page
    return idx


def _pack_resolve(idx, name):
    name = name.strip()
    hits = list((idx.get(name) or idx.get(name.upper()) or {}).values())
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, f"找不到 {name}（可写卡号、页名或 title）"
    return None, f"{name} 有歧义：{'、'.join(h.rel for h in hits)}"


def cmd_pack(args, root):
    """出上下文包：拼选中技术卡的「## 引子」，或「页名#片段」指定的 <!-- cue:片段 --> 块；
    卡头 pack_with 声明的全局规则自动排在最前并去重。"""
    root = Path(root)
    idx = _pack_index(root)
    if args.cues:
        page, err = _pack_resolve(idx, args.cues)
        if err:
            die(err)
        names = [m.group(1) for m in CUE_BLOCK_RE.finditer(page.body)]
        print(f"{page.path.stem} 的片段：{' '.join(names) if names else '（没有）'}")
        return 0
    if not args.items:
        die("至少给一个卡号、页名，或 页名#片段")
    problems, explicit, extra, seen = [], [], [], set()
    for item in args.items:
        name, _, cue = item.partition("#")
        page, err = _pack_resolve(idx, name)
        if err:
            problems.append(err)
        else:
            explicit.append((page, cue.strip()))
    for page, cue in explicit:
        if cue:
            continue
        for w in meta_list(page.meta, "pack_with"):
            if w in seen:
                continue
            seen.add(w)
            wname, _, wcue = w.partition("#")
            wpage, err = _pack_resolve(idx, wname)
            if err:
                problems.append(f"pack_with {w}：{err}")
            else:
                extra.append((wpage, wcue.strip()))
    ordered = extra + [x for x in explicit if x[1]] + [x for x in explicit if not x[1]]
    out, done, cards = [f"# 上下文包（kb pack {' '.join(args.items)}）", ""], set(), []
    for page, cue in ordered:
        if (page.rel, cue) in done:
            continue
        done.add((page.rel, cue))
        if cue:
            blocks = {m.group(1): m.group(2).strip() for m in CUE_BLOCK_RE.finditer(page.body)}
            if cue not in blocks:
                problems.append(f"{page.path.stem} 没有片段 {cue}（可选：{' '.join(blocks) or '无'}）")
                continue
            out += [f"## {page.path.stem} · {cue}", "", blocks[cue], ""]
            continue
        m = CUE_SECTION_RE.search(page.body)
        if not m or not m.group(1).strip():
            problems.append(f"{page.path.stem} 没有「## 引子」一节")
            continue
        cid = meta_text(page.meta, "id")
        out += [f"## {cid + ' · ' if cid else ''}{page.title}", "", m.group(1).strip(), ""]
        ex = meta_text(page.meta, "example")
        if ex and ex != "无":
            spec = (page.path.parent / ex).resolve()
            out += [f"Specimen: {spec.as_posix()}{'' if spec.exists() else '（文件不存在）'}", ""]
        cards.append(page.rel)
    text = "\n".join(out).rstrip() + "\n"
    if args.out:
        write_utf8(args.out, text)
        print(f"已写入 {Path(args.out).as_posix()}（{len(done)} 块，{len(text)} 字符）")
    else:
        sys.stdout.write(text)
    log_query(root, "pack " + " ".join(args.items), "出包", len(cards), cards, {"出包": cards})
    for p in problems:
        sys.stderr.write(f"问题：{p}\n")
    return 1 if problems else 0


def cmd_semantic(args, root):
    semantic = _import_semantic()
    if not semantic or not hasattr(semantic, "cli"):
        die("未找到语义检索客户端模块（semantic_client.py / semantic_client_example.py）")
    return semantic.cli(args, root, sys.modules[__name__])


def cmd_pool(args, root):
    pools = load_pools(root)
    print("已登记外部资料池：")
    if not pools:
        print("  （无）")
        return 0
    for name, path in pools:
        p = Path(path).expanduser()
        if not p.is_absolute():
            p = Path(root) / p
        print(f"  {name}\t{path}\t[{'可访问' if p.is_dir() else '不可访问'}]")
    return 0


# ---------------------------------------------------------------- CLI 入口


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    # 关键防坑：使用 SUPPRESS 防止子命令默认值覆盖写在子命令之前的 --root
    common.add_argument("--root", default=argparse.SUPPRESS, help="知识库根目录")

    p = argparse.ArgumentParser(prog="kb", description="本地共享知识库命令行工具（参考示例）")
    p.add_argument("--root", default=None, help="知识库根目录（也可用环境变量 KB_ROOT）")
    sub = p.add_subparsers(dest="cmd", required=True)

    ini = sub.add_parser("init", parents=[common], help="初始化新知识库骨架")
    ini.add_argument("--extensions", action="store_true", help="同时创建可选扩展区（技术/、技能库/）")
    ini.add_argument("--force", action="store_true", help="允许在非空目录或已有仓库中初始化")
    ini.set_defaults(func=cmd_init)

    a = sub.add_parser("ask", parents=[common], help="检索知识库")
    a.add_argument("question", help="自然语言问题或关键词")
    a.add_argument("-n", type=int, default=5, help="返回条数（默认 5）")
    a.add_argument("--inbox-only", "--收件只看", dest="inbox_only", action="store_true")
    a.add_argument("--originals", "--原件", dest="originals", action="store_true")
    a.add_argument("--pool", dest="pool", default=None, help="检索指定外部资料池")
    a.add_argument("--all", dest="all", action="store_true", help="包含过时页")
    a.set_defaults(func=cmd_ask)

    n = sub.add_parser("note", parents=[common], help="随手记一条进收件")
    n.add_argument("text", help="内容：什么情况 → 怎么做 → 依据")
    n.add_argument("--type", default="踩坑", choices=TYPES)
    n.add_argument("--title", default=None)
    n.add_argument("--source", default=None)
    n.set_defaults(func=cmd_note)

    w = sub.add_parser("write", parents=[common], help="校验并写入正式知识页")
    w.add_argument("draft", nargs="+", help="一份或多份拟稿路径")
    w.add_argument("--to", default=None, help="目标路径（多份时只能给目录）")
    w.set_defaults(func=cmd_write)

    c = sub.add_parser("check", parents=[common], help="校验改动页并提交")
    c.add_argument("files", nargs="*")
    c.set_defaults(func=cmd_check)

    f = sub.add_parser("flag", parents=[common], help="登记纠错或改进建议")
    f.add_argument("page")
    f.add_argument("issue")
    f.set_defaults(func=cmd_flag)

    sub.add_parser("catalog", parents=[common], help="重生成一页目录").set_defaults(func=cmd_catalog)
    sub.add_parser("lint", parents=[common], help="全库体检并输出报告").set_defaults(func=cmd_lint)

    pk = sub.add_parser("pack", parents=[common], help="出上下文包（可选扩展：技术区）")
    pk.add_argument("items", nargs="*", help="卡号、页名，或 页名#片段")
    pk.add_argument("-o", "--out", default=None, help="写到文件（不给就打印）")
    pk.add_argument("--cues", default=None, metavar="页名", help="列出这一页有哪些片段")
    pk.set_defaults(func=cmd_pack)

    sem = sub.add_parser("semantic", parents=[common], help="可选 L2 语义服务管理（status/stop/doctor）")
    sem.add_argument("action", choices=["status", "stop", "doctor"])
    sem.set_defaults(func=cmd_semantic)

    pool = sub.add_parser("pool", parents=[common], help="查看外部资料池")
    pool_sub = pool.add_subparsers(dest="pool_cmd", required=True)
    pool_sub.add_parser("list", parents=[common]).set_defaults(func=cmd_pool)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    raw_root = getattr(args, "root", None) or os.environ.get("KB_ROOT")
    if not raw_root:
        die("未指定知识库根目录：请传入 --root <路径> 或设置环境变量 KB_ROOT")
    root = Path(raw_root).expanduser().resolve()

    # 结构门禁：除 init 外，拒绝在未初始化目录执行，防止误写用户其他文件夹
    if args.cmd != "init":
        if not (root / KNOWLEDGE_DIRS[0]).is_dir() or not (root / SYSTEM).is_dir():
            die(
                f"{root.as_posix()} 不是已初始化的知识库（缺少 {KNOWLEDGE_DIRS[0]}/ 或 {SYSTEM}/）；"
                "新建库请先运行 init，或核对 --root / KB_ROOT"
            )
    return args.func(args, root)


if __name__ == "__main__":
    sys.exit(main())
