# -*- coding: utf-8 -*-
"""L2 可选语义检索客户端参考示例（semantic_client_example.py）

【重要声明】
本文件仅为参考示例（Reference Example），展示「按需拉起 + 并发防重 + 失败熔断 + 无感降级」的客户端设计模式。
仅使用 Python 标准库，不依赖 torch / numpy。任何异常都返回 (None, 降级原因, 耗时ms)，由 kb_example.py 自动退回 L1 关键词检索。
"""

import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER_SCRIPT = (HERE / "semantic_server.py") if (HERE / "semantic_server.py").exists() else (HERE / "semantic_server_example.py")
FAIL_RETRY_SEC = 600   # 启动失败后 10 分钟熔断，避免每次查询都卡顿重试
LOCK_STALE_SEC = 45    # 锁超时自动回收，防僵尸锁
WAIT_HINT = "语义服务启动中，稍后下一问自动切换混合检索"


def default_tooldir(root=None):
    """按库根路径哈希隔离运行目录，防止同一机器多个知识库串库，且绝不放进知识库 Git 仓库。"""
    base = Path.home() / ".cache" / "kb-semantic"
    if not root:
        return base
    sig = hashlib.sha1(str(Path(root).expanduser().resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return base / sig


def settings(cfg, root=None):
    s = cfg.get("语义检索") if isinstance(cfg, dict) else None
    s = s if isinstance(s, dict) else {}
    enabled = bool(s.get("启用"))
    env = os.environ.get("KB_SEMANTIC", "").strip().lower()
    if env in ("off", "0", "false", "关"):
        enabled = False
    elif env in ("on", "1", "true", "开"):
        enabled = True

    tooldir = Path(os.environ.get("KB_SEMANTIC_DIR") or s.get("运行目录") or default_tooldir(root)).expanduser()
    # 本机相关配置（后端类型、模型、Python 路径等）放在运行目录配置.json，与库内 Git 解耦
    machine = {
        "python": sys.executable,
        "backend": "ollama",
        "ollama_url": "http://127.0.0.1:11434",
        "model": "bge-m3",
    }
    mc = tooldir / "配置.json"
    if mc.exists():
        try:
            machine.update(json.loads(mc.read_text(encoding="utf-8")))
        except Exception:
            pass
    return {
        "enabled": enabled,
        "idle": int(s.get("空闲分钟", 30)),
        "first_wait": float(s.get("首问等待秒", 0)),
        "tooldir": tooldir,
        "machine": machine,
    }


def _http(port, path, payload=None, timeout=0.3):
    url = f"http://127.0.0.1:{int(port)}{path}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
    # 关键：本机回环直连，强制绕过系统 HTTP/SOCKS 代理
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def read_run(tooldir):
    try:
        return json.loads((Path(tooldir) / "run.json").read_text(encoding="utf-8"))
    except Exception:
        return None


def live(tooldir, timeout=0.3, root=None):
    run = read_run(tooldir)
    if not run:
        return None, None
    if root and run.get("root"):
        try:
            if Path(run["root"]).expanduser().resolve() != Path(root).expanduser().resolve():
                return None, None
        except OSError:
            return None, None
    try:
        return run, _http(run["port"], "/health", timeout=timeout)
    except Exception:
        try:
            if time.time() - float(run.get("started", 0)) > 5:
                (Path(tooldir) / "run.json").unlink()
        except OSError:
            pass
        return None, None


def spawn(root, st):
    """跨平台（Windows / macOS / Linux）后台脱离宿主拉起服务。"""
    tooldir = st["tooldir"]
    m = st["machine"]
    try:
        tooldir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"运行目录不可写：{exc}"
    if not SERVER_SCRIPT.exists():
        return f"缺少服务脚本：{SERVER_SCRIPT}"

    # 10 分钟失败熔断检查
    fj = tooldir / "fail.json"
    if fj.exists():
        try:
            f = json.loads(fj.read_text(encoding="utf-8"))
            if time.time() - float(f.get("时间", 0)) < FAIL_RETRY_SEC:
                return f"语义服务上次启动失败（{str(f.get('错误', ''))[:60]}），熔断中"
        except Exception:
            pass

    # 原子文件锁防并发重复拉起
    lock = tooldir / "spawn.lock"
    for _ in range(2):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            age = (time.time() - lock.stat().st_mtime) if lock.exists() else 0
            if age < LOCK_STALE_SEC:
                return "starting"
            try:
                lock.unlink()
            except OSError:
                return "starting"
    else:
        return "starting"

    cmd = [
        str(m.get("python") or sys.executable),
        str(SERVER_SCRIPT),
        "--root", str(root),
        "--tooldir", str(tooldir),
        "--model", str(m.get("model", "bge-m3")),
        "--ollama-url", str(m.get("ollama_url", "http://127.0.0.1:11434")),
        "--idle-min", str(st["idle"]),
    ]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        with open(tooldir / "server.err.log", "a", encoding="utf-8") as err_log:
            kwargs = dict(stdin=subprocess.DEVNULL, stdout=err_log, stderr=err_log, close_fds=True, env=env, cwd=str(tooldir))
            if os.name == "nt":
                # Windows：脱离控制台和进程组，防止调用方命令结束时把后台服务一起杀掉
                flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                try:
                    subprocess.Popen(cmd, creationflags=flags | 0x01000000, **kwargs)
                except OSError:
                    subprocess.Popen(cmd, creationflags=flags, **kwargs)
            else:
                # macOS / Linux：独立会话脱离宿主终端
                subprocess.Popen(cmd, start_new_session=True, **kwargs)
        return None
    except OSError as exc:
        try:
            lock.unlink()
        except OSError:
            pass
        return f"无法后台拉起服务：{exc}"


def search(root, st, question, inbox_only=False):
    """返回 (results | None, 提示文字, 耗时ms)。任何异常均静默降级返回 None。"""
    t0 = time.perf_counter()
    ms = lambda: int((time.perf_counter() - t0) * 1000)

    try:
        run, h = live(st["tooldir"], root=root)
        if h is None:
            note = spawn(root, st)
            if st["first_wait"] > 0 and note in (None, "starting"):
                end = time.time() + st["first_wait"]
                while time.time() < end:
                    time.sleep(0.5)
                    run, h = live(st["tooldir"], root=root)
                    if h and h.get("state") == "ready":
                        break
            if not (h and h.get("state") == "ready"):
                reason = note if (note and note != "starting") else WAIT_HINT
                return None, f"仅关键词：{reason}", ms()
        if h.get("state") != "ready":
            return None, f"仅关键词：{WAIT_HINT}", ms()
        r = _http(run["port"], "/search", {"q": question, "inbox_only": bool(inbox_only), "topk": 50}, timeout=3.0)
        if r.get("state") != "ready":
            return None, f"仅关键词：{WAIT_HINT}", ms()
        pending = r.get("pending")
        return r.get("results", []), (f"语义索引还有 {pending} 页待补" if pending else ""), ms()
    except Exception as exc:
        return None, f"仅关键词：语义服务无响应（{type(exc).__name__}）", ms()


def notify(root, cfg):
    """写入后通知常驻服务增量刷新（不延长空闲倒计时，服务未开则忽略）。"""
    st = settings(cfg, root)
    if not st["enabled"]:
        return
    run, _h = live(st["tooldir"], timeout=0.3, root=root)
    if not run:
        return
    try:
        _http(run["port"], "/refresh", {}, timeout=0.3)
    except Exception:
        pass


def cli(args, root, kb):
    """对应 `kb semantic status|stop|doctor` 子命令。"""
    st = settings(kb.load_config(root), root)
    act = args.action
    if act == "status":
        print(f"启用：{'是' if st['enabled'] else '否'}｜运行目录：{st['tooldir']}")
        _run, h = live(st["tooldir"], timeout=1.0, root=root)
        if h:
            print(f"服务运行中：state={h.get('state')}｜已索引 {h.get('pages')} 页｜待补 {h.get('pending')}｜距空闲退出 {h.get('idle_left')}s")
        else:
            print("服务未运行")
        return 0
    if act == "stop":
        run, _h = live(st["tooldir"], timeout=1.0, root=root)
        if not run:
            print("服务未运行")
            return 0
        try:
            _http(run["port"], "/stop", {}, timeout=2.0)
            print("已通知语义服务退出")
        except Exception as exc:
            print(f"停止通知失败（可能已退出）：{type(exc).__name__}")
        return 0
    if act == "doctor":
        m = st["machine"]
        print(f"Python：{m.get('python')}（存在={Path(m.get('python', '')).exists()}）")
        print(f"服务脚本：{SERVER_SCRIPT}（存在={SERVER_SCRIPT.exists()}）")
        print(f"运行目录：{st['tooldir']}｜后端：{m.get('backend')}｜模型：{m.get('model')}")
        fj = st["tooldir"] / "fail.json"
        if fj.exists():
            print("最近失败记录：" + fj.read_text(encoding="utf-8", errors="replace").strip()[:200])
        _run, h = live(st["tooldir"], timeout=1.0, root=root)
        print("当前服务：" + (f"运行中（state={h.get('state')}）" if h else "未运行"))
        return 0
    return 2
