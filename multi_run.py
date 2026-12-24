# -*- coding: utf-8 -*-
"""多账号并发运行器：同时跑多个学习通账号的「章节任务」和「作业」。

每个账号有独立工作目录 runs/<name>/，互不干扰：
    runs/<name>/config.ini      题库配置副本
    runs/<name>/resource/       字体映射表副本
    runs/<name>/cache.json      答题缓存
    runs/<name>/chaoxing.log    日志
    runs/<name>/未通过测验记录.md
    runs/<name>/run.log         本启动器记录的输出

用法：
    python multi_run.py --dry-run          # 只打印将要执行的命令
    python multi_run.py                    # 全量执行
    python multi_run.py --accounts a.json  # 指定账号文件

accounts.json 格式：
[
  {
    "name": "alice",
    "username": "18000000000",
    "password": "xxx",
    "courses": ["266408986"],
    "mode": "both",
    "speed": 2,
    "jobs": 2,
    "redo_finished": false,
    "no_cache": true,
    "homework_submit": true,
    "homework_limit": 0,
    "homework_enc": {"266408986": "2f958e8fa8f5c25e5a86978127cf9ab6"}
  }
]
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_PRINT_LOCK = threading.Lock()
# 这些行会实时打印到控制台（完整内容仍在 runs/<name>/run.log）
_PROGRESS_KEYS = ("当前章节", "开始学习课程", "章节：", "提交", "登录", "错误", "失败",
                  "警告", "跳过", "任务点", "课程列表", "未找到", "完成", "重试",
                  "开始任务", "视频进度", "任务完成", "瞬间完成", "未通过", "PROGRESS", "网络异常")


ESC = chr(27)
_SPLIT = False
_SPLIT_ROWS = 0
_SPLIT_H = 0


def _setup_split(n_accounts):
    """用滚动区域把底部 N 行划给状态栏，实现上下分栏"""
    global _SPLIT, _SPLIT_ROWS, _SPLIT_H
    if os.environ.get("SUPERSTAR_SPLIT") == "0" or not sys.stdout.isatty():
        return False
    try:
        _cols, rows = shutil.get_terminal_size((100, 30))
    except Exception:
        return False
    h = min(n_accounts + 3, 12)
    if rows - h < 8:
        return False
    _SPLIT_ROWS = rows
    _SPLIT_H = h
    _SPLIT = True
    sys.stdout.write(ESC + "[1;" + str(rows - h) + "r")
    sys.stdout.write(ESC + "[" + str(rows - h) + ";1H")
    sys.stdout.flush()
    return True


def _split_status_lines():
    with _STATUS_LOCK:
        snap = {k: dict(v) for k, v in _STATUS.items()}
    lines = [_c("=" * 10 + " 进度 " + "=" * 10, "36")]
    for nm, st in snap.items():
        lines.append("  " + _c(_status_text(nm, st), _status_color(st.get("state", ""))))
    lines.append(_c("=" * 26, "36"))
    return lines


def _status_text(nm, st):
    parts = [f"{nm}:"]
    if st.get("cno"):
        parts.append(f"{st['cno'][0]}/{st['cno'][1]}门")
    course = st.get("course_name") or ""
    if course:
        parts.append(course[:14])
    prog = st.get("progress")
    if prog and prog[1]:
        pct = prog[0] * 100 // prog[1]
        parts.append(f"{prog[0]}/{prog[1]} ({pct}%)")
    elif not course:
        parts.append("准备中")
    overall = st.get("overall")
    if overall and overall[1]:
        opct = overall[0] * 100 // overall[1]
        parts.append(f"总{overall[0]}/{overall[1]} ({opct}%)")
    text = " ".join(parts)
    if st.get("video") is not None:
        text += f" 视频{st['video']}%"
    state = st.get("state", "")
    if state:
        text += "  " + state
    return text


def _status_color(state):
    return "32" if state == "完成" else ("31" if state == "失败" else "33")


def _draw_status():
    lines = _split_status_lines()
    out = []
    for i in range(_SPLIT_H):
        row = _SPLIT_ROWS - _SPLIT_H + 1 + i
        text = lines[i] if i < len(lines) else ""
        out.append(ESC + "[" + str(row) + ";1H" + ESC + "[2K" + text)
    out.append(ESC + "[" + str(_SPLIT_ROWS - _SPLIT_H) + ";1H")
    sys.stdout.write("".join(out))
    sys.stdout.flush()


def _split_write(text):
    sys.stdout.write(ESC + "[" + str(_SPLIT_ROWS - _SPLIT_H) + ";1H")
    sys.stdout.write(text + chr(10))
    sys.stdout.flush()


def _finish_split():
    if _SPLIT:
        try:
            sys.stdout.write(ESC + "[r")
            sys.stdout.write(ESC + "[" + str(_SPLIT_ROWS) + ";1H" + chr(10))
            sys.stdout.flush()
        except Exception:
            pass


def _emit(name, line):
    with _PRINT_LOCK:
        text = f"[{name}] {line}"
        if _SPLIT:
            _split_write(text)
        else:
            print(text, flush=True)


_PROGRESS_RE = re.compile(
    r"PROGRESS course=(\d+)/(\d+) overall=(\d+)/(\d+) "
    r"course_no=(\d+)/(\d+) course_name=(.*)")
_PROGRESS_OLD_RE = re.compile(r"PROGRESS (\d+)/(\d+)$")
_VIDEO_RE = re.compile(r"视频进度 (\d+)%")
_CHILDREN = {}
_CHILDREN_LOCK = threading.Lock()
_STATUS = {}
_STATUS_LOCK = threading.Lock()


def _is_network_error(text):
    text = text or ""
    return any(k in text for k in (
        "ConnectionError", "Max retries exceeded", "Failed to establish",
        "Timeout", "ProxyError", "SSLError", "Connection aborted",
        "RemoteDisconnected", "Network is unreachable", "MaxRetryExceeded",
        "urlopen error"))


def _kill_children():
    with _CHILDREN_LOCK:
        pids = list(_CHILDREN.values())
    for pid in pids:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass


def _on_sigint(signum, frame):
    print()
    print("收到 Ctrl+C，正在结束所有账号进程...")
    _kill_children()
    _finish_split()
    os._exit(130)


def _supports_color():
    if not sys.stdout.isatty():
        return False
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
                return True
        except Exception:
            return False
        return False
    return True


_COLOR = _supports_color()


def _c(text, code):
    return ("\033[" + code + "m" + text + "\033[0m") if _COLOR else text


def _status_worker(stop):
    last_block = 0.0
    while not stop.wait(2):
        with _PRINT_LOCK:
            if _SPLIT:
                _draw_status()
            elif time.time() - last_block >= 15:
                last_block = time.time()
                with _STATUS_LOCK:
                    snap = {k: dict(v) for k, v in _STATUS.items()}
                if snap:
                    print()
                    print(_c("=" * 10 + " 进度 " + "=" * 10, "36"))
                    for nm, st in snap.items():
                        print("  " + _c(_status_text(nm, st), _status_color(st.get("state", ""))))
                    print(_c("=" * 26, "36"))
                    sys.stdout.flush()


def _pump(proc, log, name):
    """边读子进程输出边写日志，并实时打印关键进度行"""
    tail = ""
    for raw in proc.stdout:
        log.write(raw)
        log.flush()
        line = _ANSI_RE.sub("", raw).replace("\r", " ").strip()
        if not line:
            continue
        tail = line
        _m = _PROGRESS_RE.search(line)
        if _m:
            with _STATUS_LOCK:
                st = _STATUS.setdefault(name, {})
                st["progress"] = (int(_m.group(1)), int(_m.group(2)))
                st["overall"] = (int(_m.group(3)), int(_m.group(4)))
                st["cno"] = (int(_m.group(5)), int(_m.group(6)))
                st["course_name"] = (_m.group(7) or "").strip()
        else:
            _mo = _PROGRESS_OLD_RE.search(line)
            if _mo:
                with _STATUS_LOCK:
                    _STATUS.setdefault(name, {})["progress"] = (int(_mo.group(1)), int(_mo.group(2)))
        _m = _VIDEO_RE.search(line)
        if _m:
            with _STATUS_LOCK:
                _STATUS.setdefault(name, {})["video"] = int(_m.group(1))
        if any(k in line for k in _PROGRESS_KEYS):
            _emit(name, line)
    return tail

ROOT = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(ROOT, "runs")


def parse_args():
    p = argparse.ArgumentParser(description="多账号并发运行")
    p.add_argument("--accounts", default="accounts.json", help="账号配置文件")
    p.add_argument("--dry-run", action="store_true", help="只打印命令不执行")
    p.add_argument("--only", help="只跑指定 name 的账号")
    p.add_argument("-i", "--interactive", action="store_true", help="交互选择账号、课程和模式")
    p.add_argument("-y", "--yes", action="store_true", help="跳过交互，直接运行全部账号")
    p.add_argument("--no-split", action="store_true", help="关闭上下分栏，退回滚动日志模式")
    return p.parse_args()


def load_accounts(path):
    if not os.path.exists(path):
        raise SystemExit(f"找不到账号文件 {path}，可先复制 accounts.example.json")
    with open(path, encoding="utf8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("accounts", [])
    if not isinstance(data, list) or not data:
        raise SystemExit("账号文件格式不对：应为数组，或 {\"accounts\": [...]}")
    return data


def safe_name(s):
    keep = [c for c in str(s) if c.isalnum() or c in "-_."]
    return "".join(keep) or "account"


def _mask_user(user):
    u = str(user)
    return (u[:3] + "****" + u[-3:]) if len(u) >= 7 else u


_TIKU = None


def _shared_tiku():
    global _TIKU
    if _TIKU is None:
        from api.answer import Tiku
        tiku = Tiku()
        tiku.config_set({})
        tiku = tiku.get_tiku_from_config()
        tiku.init_tiku()
        _TIKU = tiku
    return _TIKU


def fetch_course_list(acc):
    """登录账号并拉取课程列表（失败抛异常）；结束后还原 cookies.txt"""
    from api.base import Chaoxing, Account, SessionManager
    from api.config import GlobalConst as gc

    backup = None
    try:
        if os.path.exists(gc.COOKIES_PATH):
            with open(gc.COOKIES_PATH, "r", encoding="utf8", errors="ignore") as f:
                backup = f.read()
    except Exception:
        backup = None

    try:
        SessionManager.get_session().cookies.clear()
        cx = Chaoxing(account=Account(acc["username"], acc["password"]), tiku=_shared_tiku())
        state = cx.login()
        if not state.get("status"):
            raise RuntimeError(state.get("msg") or "登录失败")
        return cx.get_course_list()
    finally:
        try:
            if backup is not None:
                with open(gc.COOKIES_PATH, "w", encoding="utf8") as f:
                    f.write(backup)
            elif os.path.exists(gc.COOKIES_PATH):
                os.remove(gc.COOKIES_PATH)
        except Exception:
            pass


def _pick_courses(name, acc, courses):
    """展示课程菜单，回车沿用，序号/ID 重选，a=全部"""
    current = [str(c) for c in (acc.get("courses") or [])]
    cur_set = set(current)
    print(f"\n[{name}] 可选课程：")
    for i, c in enumerate(courses, 1):
        mark = "   <- 当前" if str(c["courseId"]) in cur_set else ""
        print(f'  {i}) {c["title"]}   [{c["courseId"]}]{mark}')
    raw = input("回车=沿用上次；序号/课程ID=重新选择（逗号分隔）；a=全部: ").strip()
    if raw.lower() == "a":
        return [str(c["courseId"]) for c in courses], True
    if not raw:
        return current, False
    picked = []
    for token in raw.replace("，", ",").split(","):
        token = token.strip()
        if not token:
            continue
        if token.isdigit() and len(token) <= 2 and 1 <= int(token) <= len(courses):
            picked.append(str(courses[int(token) - 1]["courseId"]))
        else:
            picked.append(token)
    return picked, True


def interactive_select(accounts, path):
    """交互选择要跑的账号，逐个登录后选课程，改动写回 accounts.json"""
    print("\n账号列表：")
    for i, a in enumerate(accounts, 1):
        courses = ",".join(str(c) for c in (a.get("courses") or [])) or "未设置"
        flag = "" if a.get("enabled", True) else "  [已禁用]"
        print(f'  {i}) {a.get("name") or a["username"]}  {_mask_user(a["username"])}  '
              f'课程:{courses}  模式:{a.get("mode", "both")}{flag}')

    raw = input("选择要运行的账号（如 1,3；回车=全部；q=退出）: ").strip()
    if raw.lower() == "q":
        raise SystemExit("已取消")
    selected = []
    if raw:
        for token in raw.replace("，", ",").split(","):
            token = token.strip()
            if token.isdigit() and 1 <= int(token) <= len(accounts):
                selected.append(accounts[int(token) - 1])
    if not selected:
        selected = list(accounts)
        print("将运行全部账号")
    else:
        print("将运行：" + "、".join(a.get("name") or a["username"] for a in selected))

    changed = False
    for a in selected:
        name = a.get("name") or a["username"]
        print(f"\n[{name}] 正在登录并获取课程...")
        courses = None
        try:
            courses = fetch_course_list(a)
        except Exception as exc:
            print(f"[{name}] 获取课程失败：{exc}")

        if courses:
            picked, did = _pick_courses(name, a, courses)
            if did:
                a["courses"] = picked
                changed = True
        else:
            cur = ",".join(str(c) for c in (a.get("courses") or []))
            new_courses = input(f'[{name}] 课程ID [{cur or "空"}]（回车沿用，逗号分隔）: ').strip()
            if new_courses:
                a["courses"] = [x.strip() for x in new_courses.replace("，", ",").split(",") if x.strip()]
                changed = True

        cur_mode = a.get("mode", "both")
        new_mode = input(f'[{name}] 模式 [{cur_mode}]（回车沿用，c=chapters，b=both，h=homework）: ').strip().lower()
        if new_mode:
            mapped = {"c": "chapters", "b": "both", "h": "homework"}.get(new_mode, new_mode)
            if mapped in ("chapters", "both", "homework"):
                a["mode"] = mapped
                changed = True
            else:
                print(f"[{name}] 未知模式 {new_mode!r}，保持 {cur_mode}")

    if changed:
        with open(path, "w", encoding="utf8") as f:
            json.dump(accounts, f, ensure_ascii=False, indent=2)
        print(f"已保存到 {path}")
    return selected


def prepare_dir(acc):
    name = safe_name(acc.get("name") or acc["username"])
    d = os.path.join(RUNS, name)
    os.makedirs(d, exist_ok=True)

    cfg = os.path.join(ROOT, "config.ini")
    if os.path.exists(cfg):
        shutil.copy2(cfg, os.path.join(d, "config.ini"))

    res_src = os.path.join(ROOT, "resource")
    res_dst = os.path.join(d, "resource")
    if os.path.isdir(res_src) and not os.path.isdir(res_dst):
        shutil.copytree(res_src, res_dst)

    # 每个账号自己的课程 enc 缓存
    enc_map = acc.get("homework_enc") or {}
    enc_file = os.path.join(d, ".homework_enc.json")
    try:
        if enc_map:
            json.dump({str(k): v for k, v in enc_map.items()}, open(enc_file, "w", encoding="utf8"))
        elif os.path.exists(os.path.join(ROOT, ".homework_enc.json")):
            shutil.copy2(os.path.join(ROOT, ".homework_enc.json"), enc_file)
    except Exception:
        pass
    return d


def chapter_cmd(acc):
    cmd = [sys.executable, os.path.join(ROOT, "main.py"),
           "-u", acc["username"], "-p", acc["password"],
           "-s", str(acc.get("speed", 2)), "-j", str(acc.get("jobs", 2))]
    courses = acc.get("courses") or []
    if courses:
        cmd += ["-l", ",".join(str(c) for c in courses)]
    if acc.get("redo_finished"):
        cmd.append("--redo-finished")
    if acc.get("no_cache"):
        cmd.append("--no-cache")
    if acc.get("skip_work"):
        cmd.append("--skip-work")
    return cmd


def homework_cmd(acc, course):
    cmd = [sys.executable, os.path.join(ROOT, "do_homework.py"),
           "-u", acc["username"], "-p", acc["password"],
           "--all", "--course", str(course)]
    if acc.get("no_cache"):
        cmd.append("--no-cache")
    seed = acc.get("homework_seed")
    if seed:
        cmd += ["--seed", str(seed)]
    if acc.get("list_only"):
        cmd.append("--list-only")
    if acc.get("homework_submit"):
        cmd.append("--submit")
    if acc.get("homework_limit"):
        cmd += ["--limit", str(acc["homework_limit"])]
    return cmd


def steps_for(acc):
    mode = acc.get("mode", "both")
    steps = []
    if mode in ("chapters", "both"):
        steps.append(("chapters", chapter_cmd(acc)))
    if mode in ("homework", "both"):
        for c in acc.get("courses") or []:
            cmd = homework_cmd(acc, c)
            enc = (acc.get("homework_enc") or {}).get(str(c))
            if enc:
                cmd += ["--enc", str(enc)]
            steps.append((f"homework:{c}", cmd))
    return steps


def run_one(acc, dry_run=False):
    name = safe_name(acc.get("name") or acc["username"])
    d = prepare_dir(acc) if not dry_run else os.path.join(RUNS, name)
    steps = steps_for(acc)
    results = []
    print(f"[{name}] 开始（{len(steps)} 步）")
    if dry_run:
        for label, cmd in steps:
            shown = list(cmd)
            for i, token in enumerate(shown[:-1]):
                if token in ("-p", "--password"):
                    shown[i + 1] = "******"
            print(f"[{name}] {label}: {' '.join(shown)}  (cwd={d})")
        return name, results

    delay = float(acc.get("start_delay") or 0)
    if delay > 0:
        print(f"[{name}] 错开 {delay:.0f}s 后启动")
        time.sleep(delay)

    log_path = os.path.join(d, "run.log")
    with open(log_path, "a", encoding="utf8") as log:
        log.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} | {acc.get('name')} | {acc['username']} =====\n")
        for label, cmd in steps:
            log.write(f"\n--- {label} ---\n")
            log.flush()
            attempt = 0
            max_retry = int(acc.get("retry") or 10)
            while True:
                t0 = time.time()
                _emit(name, f">> {label} 开始" + (f"（第 {attempt + 1} 次）" if attempt else ""))
                with _STATUS_LOCK:
                    _STATUS.setdefault(name, {})["state"] = "运行中"
                p = subprocess.Popen(cmd, cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1,
                                     env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                                          "PYTHONUNBUFFERED": "1", "TQDM_DISABLE": "1",
                                          "SUPERSTAR_NONINTERACTIVE": "1"})
                with _CHILDREN_LOCK:
                    _CHILDREN[name] = p.pid
                _stop_hb = threading.Event()

                def _heartbeat(_name=name, _label=label, _t0=t0, _stop=_stop_hb):
                    while not _stop.wait(60):
                        _emit(_name, f"…仍在运行（{_label}），已 {time.time() - _t0:.0f}s")

                _hb = threading.Thread(target=_heartbeat, daemon=True)
                _hb.start()
                try:
                    tail = _pump(p, log, name)
                    rc = p.wait()
                finally:
                    _stop_hb.set()
                    with _CHILDREN_LOCK:
                        _CHILDREN.pop(name, None)
                try:
                    p.stdout.close()
                except Exception:
                    pass
                cost = time.time() - t0
                log.write(f"\n[{label}] exit={rc} cost={cost:.0f}s\n")
                log.flush()

                if rc == 0:
                    _emit(name, f"<< {label} 完成，用时 {cost:.0f}s")
                    with _STATUS_LOCK:
                        _STATUS.setdefault(name, {})["state"] = "完成"
                    break
                if rc == 3221225786:
                    _emit(name, f"<< {label} 被中断（Ctrl+C），用时 {cost:.0f}s")
                    with _STATUS_LOCK:
                        _STATUS.setdefault(name, {})["state"] = "中断"
                    break
                if _is_network_error(tail) and attempt < max_retry:
                    attempt += 1
                    wait = min(300, 60 * attempt)
                    _emit(name, f"!! {label} 网络异常，{wait}s 后自动重试（{attempt}/{max_retry}）")
                    with _STATUS_LOCK:
                        _STATUS.setdefault(name, {})["state"] = f"等待重试 {attempt}/{max_retry}"
                    time.sleep(wait)
                    continue
                _emit(name, f"<< {label} 失败 exit={rc}，用时 {cost:.0f}s | {tail[:140]}")
                with _STATUS_LOCK:
                    _STATUS.setdefault(name, {})["state"] = "失败"
                break
            results.append((label, rc, cost, tail))
    return name, results


def main():
    args = parse_args()
    signal.signal(signal.SIGINT, _on_sigint)
    account_path = (os.path.join(ROOT, args.accounts) if not os.path.isabs(args.accounts)
                    else args.accounts)
    accounts = load_accounts(account_path)
    valid_modes = ("both", "chapters", "homework")
    for a in accounts:
        m = a.get("mode", "both")
        if m not in valid_modes:
            raise SystemExit(f"账号 {a.get('name') or a.get('username')} 的 mode={m!r} 无效，"
                             f"只能是 {' / '.join(valid_modes)}")
    if (not args.dry_run and not args.only and not args.yes
            and (args.interactive or sys.stdin.isatty())):
        accounts = interactive_select(accounts, account_path)
    accounts = [a for a in accounts if a.get("enabled", True)]
    if args.only:
        want = {x.strip() for x in args.only.split(",") if x.strip()}
        accounts = [a for a in accounts if safe_name(a.get("name") or a["username"]) in want]
    if not accounts:
        raise SystemExit("没有要运行的账号")

    for a in accounts:
        for c in a.get("courses") or []:
            s = str(c)
            if not s.isdigit() or not (6 <= len(s) <= 10):
                print(f"[警告] {a.get('name')} 的课程ID {s} 看起来不对（正常是 9 位数字），"
                      f"可能导致“未找到指定课程ID”")
    print(f"共 {len(accounts)} 个账号，并发执行（每账号独立目录 runs/<name>/）")
    if not args.dry_run and not args.no_split:
        _setup_split(len(accounts))
    _stop_status = threading.Event()
    if not args.dry_run and sys.stdout.isatty():
        threading.Thread(target=_status_worker, args=(_stop_status,), daemon=True).start()
    t0 = time.time()
    try:
        with ThreadPoolExecutor(max_workers=len(accounts)) as pool:
            futures = [pool.submit(run_one, a, args.dry_run) for a in accounts]
            summary = [f.result() for f in futures]
    finally:
        _stop_status.set()
        _finish_split()

    if not args.dry_run:
        print("\n===== 汇总 =====")
        lines = ["# 多账号运行汇总", "", f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
        for name, results in summary:
            ok = all(rc == 0 for _, rc, _, _ in results)
            detail = "" if ok else next((t for _, rc, _, t in results if rc != 0), "")
            print(f"- {name}: {'全部步骤成功' if ok else '有失败步骤'}"
                  + (f" | {detail[:100]}" if detail else ""))
            lines.append(f"## {name}")
            lines.append("")
            lines.append(f"- 结果：{'全部成功' if ok else '有失败'}")
            for label, rc, cost, tail in results:
                lines.append(f"- {label}: exit={rc}, {cost:.0f}s")
                if rc != 0 and tail:
                    lines.append(f"  - 最后输出：{tail[:200]}")
            lines.append("")
        with open(os.path.join(RUNS, "summary.md"), "w", encoding="utf8") as f:
            f.write("\n".join(lines))
        print(f"总耗时 {time.time() - t0:.0f}s，明细见 runs/summary.md")


if __name__ == "__main__":
    main()
