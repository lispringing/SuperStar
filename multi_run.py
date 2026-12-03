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
                  "开始任务", "视频进度", "任务完成", "瞬间完成", "未通过")


def _emit(name, line):
    with _PRINT_LOCK:
        print(f"[{name}] {line}", flush=True)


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
            print(f"[{name}] {label}: {' '.join(cmd)}  (cwd={d})")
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
            t0 = time.time()
            _emit(name, f">> {label} 开始")
            p = subprocess.Popen(cmd, cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", bufsize=1,
                                 env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                                      "PYTHONUNBUFFERED": "1", "TQDM_DISABLE": "1", "SUPERSTAR_NONINTERACTIVE": "1"})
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
            try:
                p.stdout.close()
            except Exception:
                pass
            cost = time.time() - t0
            log.write(f"\n[{label}] exit={rc} cost={cost:.0f}s\n")
            log.flush()
            results.append((label, rc, cost, tail))
            if rc == 0:
                _emit(name, f"<< {label} 完成，用时 {cost:.0f}s")
            elif rc == 3221225786:
                _emit(name, f"<< {label} 被中断（Ctrl+C），用时 {cost:.0f}s")
            else:
                _emit(name, f"<< {label} 失败 exit={rc}，用时 {cost:.0f}s | {tail[:140]}")
    return name, results


def main():
    args = parse_args()
    accounts = load_accounts(os.path.join(ROOT, args.accounts) if not os.path.isabs(args.accounts) else args.accounts)
    valid_modes = ("both", "chapters", "homework")
    for a in accounts:
        m = a.get("mode", "both")
        if m not in valid_modes:
            raise SystemExit(f"账号 {a.get('name') or a.get('username')} 的 mode={m!r} 无效，"
                             f"只能是 {' / '.join(valid_modes)}")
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
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=len(accounts)) as pool:
        futures = [pool.submit(run_one, a, args.dry_run) for a in accounts]
        summary = [f.result() for f in futures]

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
