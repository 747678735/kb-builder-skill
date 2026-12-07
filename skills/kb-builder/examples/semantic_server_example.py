# -*- coding: utf-8 -*-
"""L2 可选语义检索常驻服务参考示例（semantic_server_example.py）

【重要声明】
本文件仅为架构参考示例（Reference Example），展示：
1. 结构化切块（第 0 块“摘要卡” + 正文按 Markdown 标题分节 + 长短合并）；
2. 基于段落 SHA-1 内容指纹的增量向量缓存（文件改名/移动零重算）；
3. 只绑 127.0.0.1 随机端口 + 空闲自动退出 watchdog；
4. 可插拔的 `embed_texts()` 接口：本示例默认演示 Ollama HTTP 后端（Win/Mac 零 PyTorch 依赖），
   你也可以把 `embed_texts()` 替换为本地 transformers/sentence-transformers 或云端 OpenAI-compatible Embedding API。

依赖（Ollama / API 路线）：Python 3.9+ 标准库 + numpy（pip install numpy）
"""

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import kb  # 优先导入适配改名后的 kb.py
except ImportError:
    import kb_example as kb  # 回退示例名，与 kb ask 共用页面解析和范围定义

MAX_CHARS = 800
TOPK = 50
SCAN_GAP = 0.5
INDEX_VERSION = 1


# ---------------------------------------------------------------- 结构化切块


def _split_long(text, limit=MAX_CHARS):
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(para[:limit])
            para = para[limit:]
        if cur and len(cur) + 2 + len(para) > limit:
            parts.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        parts.append(cur)
    return parts


def chunk_page(page):
    """返回 [(切块文本, 段落标题)]。"""
    title = page.title
    card = [title]
    if page.summary:
        card.append(page.summary)
    if page.questions:
        card.append("问法：" + page.questions)
    if page.keywords:
        card.append("关键词：" + page.keywords)
    chunks = [("\n".join(card), "摘要卡")]

    sections, cur, fence = [], [], False
    for line in page.body.split("\n"):
        if re.match(r"^\s*(```|~~~)", line):
            fence = not fence
        if not fence and re.match(r"^#{1,6}\s+", line) and cur:
            sections.append(cur)
            cur = []
        cur.append(line)
    if cur:
        sections.append(cur)

    units = []
    for lines in sections:
        text = "\n".join(lines).strip()
        if not text:
            continue
        m = re.match(r"^#{1,6}\s+(.+)$", lines[0].strip())
        heading = m.group(1).strip() if m else "（开头）"
        for part in (_split_long(text) if len(text) > MAX_CHARS else [text]):
            units.append((part, heading))

    # 合并极短段落（<80 字），避免碎片向量噪声
    merged, carry = [], None
    for text, heading in units:
        if carry:
            text = carry[0] + "\n\n" + text
            heading = carry[1]
            carry = None
        if len(text) < 80:
            carry = (text, heading)
            continue
        merged.append((text, heading))
    if carry:
        if merged and len(merged[-1][0]) + len(carry[0]) <= MAX_CHARS:
            merged[-1] = (merged[-1][0] + "\n\n" + carry[0], merged[-1][1])
        else:
            merged.append(carry)

    for text, heading in merged:
        chunks.append((f"{title}\n{text}", heading))
    return chunks


def chash(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]


# ---------------------------------------------------------------- Embedding 后端接口（可替换）


def embed_texts_ollama(texts, ollama_url, model, np):
    """默认示例后端：调用本机 Ollama /api/embed（无需 PyTorch/CUDA，Win/Mac 通吃）。
    如需改用本地 transformers 或云端 OpenAI Embedding API，替换本函数即可，
    只需保证返回 L2 归一化后的 float32 二维矩阵 (N, D)。
    """
    url = ollama_url.rstrip("/") + "/api/embed"
    payload = json.dumps({"model": model, "input": texts}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
    arr = np.asarray(data["embeddings"], dtype="float32")
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


# ---------------------------------------------------------------- 常驻服务核心


class SemanticService:
    def __init__(self, args):
        import numpy as np
        self.np = np
        self.root = Path(args.root)
        self.tooldir = Path(args.tooldir)
        self.model = args.model
        self.ollama_url = args.ollama_url
        self.idle = args.idle_min * 60
        self.started = time.time()
        self.state = "loading"
        self.error = ""
        self.lock = threading.RLock()
        self.pages = {}   # rel -> {sig, kind, skip, hashes, heads}
        self.cache = {}   # chunk_hash -> float16 归一化向量
        self.mat = None
        self.starts = None
        self.row_pages = []
        self.row_heads = []
        self.last_use = time.time()
        self.last_scan = 0.0
        self.pending = 0
        self.wake = threading.Event()
        self.sync_done = threading.Event()
        self.stop_event = threading.Event()
        self.httpd = None

    def encode(self, texts):
        return embed_texts_ollama(texts, self.ollama_url, self.model, self.np)

    def _index_paths(self):
        return self.tooldir / "index.json", self.tooldir / "vectors.npy"

    def load_index(self):
        pj, pv = self._index_paths()
        if not (pj.exists() and pv.exists()):
            return
        try:
            meta = json.loads(pj.read_text(encoding="utf-8"))
            if meta.get("version") != INDEX_VERSION or meta.get("model") != self.model:
                return
            vecs = self.np.load(pv)
            hashes = meta["vec_hashes"]
            if len(hashes) != len(vecs):
                return
            with self.lock:
                self.cache = {h: vecs[i] for i, h in enumerate(hashes)}
                self.pages = meta["pages"]
                self.rebuild_matrix()
        except Exception:
            self.cache, self.pages = {}, {}

    def save_index(self):
        pj, pv = self._index_paths()
        with self.lock:
            used, seen = [], set()
            for e in self.pages.values():
                for h in e.get("hashes", []):
                    if h not in seen and h in self.cache:
                        seen.add(h)
                        used.append(h)
            vecs = self.np.stack([self.cache[h] for h in used]).astype("float16") if used else self.np.zeros((0, 1), "float16")
            meta = {"version": INDEX_VERSION, "model": self.model, "vec_hashes": used, "pages": self.pages}
            text = json.dumps(meta, ensure_ascii=False)
        tmpj, tmpv = pj.with_suffix(".json.tmp"), Path(str(pv) + ".tmp")
        tmpj.write_text(text, encoding="utf-8")
        with open(tmpv, "wb") as f:
            self.np.save(f, vecs)
        os.replace(tmpj, pj)
        os.replace(tmpv, pv)

    def rebuild_matrix(self):
        rows, starts, rels, heads = [], [], [], []
        for rel, e in self.pages.items():
            if e.get("skip") or not e.get("hashes"):
                continue
            vs = [self.cache.get(h) for h in e["hashes"]]
            if any(v is None for v in vs):
                continue
            starts.append(len(rows))
            rels.append(rel)
            rows.extend(vs)
            heads.append(e["heads"])
        with self.lock:
            self.mat = self.np.stack(rows).astype("float32") if rows else None
            self.starts = self.np.array(starts, dtype="int64")
            self.row_pages = rels
            self.row_heads = heads

    def scan(self):
        now = {}
        for p, rel, kind in kb.collect_scope(self.root):
            try:
                st = p.stat()
                now[rel] = (p, kind, [st.st_mtime_ns, st.st_size])
            except OSError:
                continue
        work, changed = [], False
        with self.lock:
            for rel in [r for r in self.pages if r not in now]:
                del self.pages[rel]
                changed = True
            for rel, (p, kind, sig) in now.items():
                e = self.pages.get(rel)
                if e is None or e.get("sig") != sig or e.get("kind") != kind:
                    work.append((rel, p, kind, sig))
            if changed:
                self.rebuild_matrix()
        self.last_scan = time.time()
        return work

    def embed_one(self, rel, path, kind, sig):
        page = kb.Page(path, self.root)
        if page.status == "过时":
            with self.lock:
                self.pages[rel] = {"sig": sig, "kind": kind, "skip": True, "hashes": [], "heads": []}
                self.rebuild_matrix()
            return
        chunks = chunk_page(page)
        hashes = [chash(t) for t, _ in chunks]
        need, seen = [], set()
        for h, (t, _) in zip(hashes, chunks):
            if h not in self.cache and h not in seen:
                seen.add(h)
                need.append((h, t))
        if need:
            vecs = self.encode([t for _, t in need])
            with self.lock:
                for (h, _), v in zip(need, vecs):
                    self.cache[h] = v.astype("float16")
        with self.lock:
            self.pages[rel] = {"sig": sig, "kind": kind, "skip": False, "hashes": hashes, "heads": [h for _, h in chunks]}
            self.rebuild_matrix()

    def worker(self):
        try:
            # 启动前探活后端，确保模型可用
            self.encode(["ping"])
            self.load_index()
            self.state = "ready"
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.state = "failed"
            try:
                (self.tooldir / "fail.json").write_text(
                    json.dumps({"时间": time.time(), "错误": self.error}, ensure_ascii=False), encoding="utf-8"
                )
            except Exception:
                pass
            self.shutdown()
            return

        self.wake.set()
        while not self.stop_event.is_set():
            self.wake.wait(timeout=30)
            self.wake.clear()
            if self.stop_event.is_set():
                break
            try:
                work = self.scan()
                self.pending = len(work)
                if not work:
                    self.sync_done.set()
                for idx, (rel, p, kind, sig) in enumerate(work, 1):
                    if self.stop_event.is_set():
                        break
                    self.embed_one(rel, p, kind, sig)
                    self.pending = len(work) - idx
                    if idx % 20 == 0:
                        self.save_index()
                if work:
                    self.save_index()
                self.pending = 0
            finally:
                self.sync_done.set()

    def search(self, q, inbox_only=False, topk=TOPK):
        self.last_use = time.time()
        if time.time() - self.last_scan > SCAN_GAP:
            self.sync_done.clear()
            self.wake.set()
            self.sync_done.wait(timeout=1.5)
        if self.state != "ready":
            return {"state": self.state, "results": []}
        qv = self.encode([q])[0]
        with self.lock:
            mat, starts, rels, heads = self.mat, self.starts, self.row_pages, self.row_heads
            kinds = [self.pages[r]["kind"] for r in rels] if rels else []
        if mat is None or not len(rels):
            return {"state": "ready", "results": [], "pending": self.pending}
        sims = mat @ qv
        best = self.np.maximum.reduceat(sims, starts)
        order = self.np.argsort(-best)
        ends = list(starts[1:]) + [len(sims)]
        res = []
        for i in order:
            if inbox_only and kinds[i] != "inbox":
                continue
            j = int(sims[starts[i] : ends[i]].argmax())
            res.append({"rel": rels[i], "score": round(float(best[i]), 4), "head": heads[i][j], "kind": kinds[i]})
            if len(res) >= topk:
                break
        return {"state": "ready", "results": res, "pending": self.pending}

    def health(self):
        with self.lock:
            embedded = len(self.row_pages)
        return {
            "state": self.state,
            "pid": os.getpid(),
            "pages": embedded,
            "pending": self.pending,
            "idle_left": max(0, int(self.idle - (time.time() - self.last_use))),
            "error": self.error,
        }

    def shutdown(self):
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        self.wake.set()
        try:
            rj = self.tooldir / "run.json"
            if rj.exists() and json.loads(rj.read_text(encoding="utf-8")).get("pid") == os.getpid():
                rj.unlink()
        except Exception:
            pass
        if self.httpd:
            threading.Thread(target=self.httpd.shutdown, daemon=True).start()

    def watchdog(self):
        while not self.stop_event.wait(5):
            if time.time() - self.last_use > self.idle:
                self.shutdown()
                return


def make_handler(svc):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, obj, code=200):
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.startswith("/health"):
                self._send(svc.health())
            else:
                self._send({"error": "not found"}, 404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if self.path.startswith("/search"):
                self._send(svc.search(str(body.get("q", "")), bool(body.get("inbox_only")), int(body.get("topk") or TOPK)))
            elif self.path.startswith("/refresh"):
                svc.wake.set()
                self._send({"ok": True})
            elif self.path.startswith("/stop"):
                self._send({"ok": True})
                svc.shutdown()
            else:
                self._send({"error": "not found"}, 404)

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--tooldir", required=True)
    ap.add_argument("--model", default="bge-m3")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--idle-min", type=int, default=30)
    args = ap.parse_args()

    tooldir = Path(args.tooldir)
    tooldir.mkdir(parents=True, exist_ok=True)
    svc = SemanticService(args)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(svc))
    httpd.daemon_threads = True
    svc.httpd = httpd

    run = {"pid": os.getpid(), "port": httpd.server_address[1], "started": svc.started, "root": str(svc.root)}
    tmp = tooldir / "run.json.tmp"
    tmp.write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, tooldir / "run.json")
    try:
        (tooldir / "spawn.lock").unlink()
    except OSError:
        pass

    threading.Thread(target=svc.worker, daemon=True).start()
    threading.Thread(target=svc.watchdog, daemon=True).start()
    try:
        httpd.serve_forever()
    finally:
        svc.shutdown()


if __name__ == "__main__":
    main()
