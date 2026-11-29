# -*- coding: utf-8 -*-
"""把浏览器导出的 cookie 转换成仓库需要的 cookies.txt 格式（k=v;k=v）。

支持三种输入：
1) DevTools -> Application -> Cookies 表格里复制出来的 TSV（Name<TAB>Value...）
2) 任意 "name=value" 形式（每行一个，或分号分隔）
3) Netscape cookies.txt（Cookie-Editor 等扩展导出的格式）

用法：
    python cookies_import.py cookies_raw.txt
    Get-Clipboard | python cookies_import.py        # 直接读剪贴板
    python cookies_import.py --check                 # 只看当前 cookies.txt 里有哪些
"""
import os
import re
import sys

OUT = "cookies.txt"
DOMAIN_HINT = ("chaoxing", "xuexitong", "cangjie", "chaoxing.cn")


def parse_text(text):
    pairs = {}
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        # Netscape 格式：domain \t flag \t path \t secure \t expiry \t name \t value
        parts = line.split("\t")
        if len(parts) >= 7 and re.match(r"^#?(\.[a-z0-9.-]+)$", parts[0].strip(), re.I):
            name, value = parts[5].strip(), parts[6].strip()
            if name:
                pairs[name] = value
            continue
        # DevTools 表格复制：Name<TAB>Value<TAB>Domain...
        if len(parts) >= 2 and "=" not in parts[0]:
            name = parts[0].strip()
            value = parts[1].strip()
            if name and re.fullmatch(r"[A-Za-z0-9_.\-]+", name):
                pairs[name] = value
                continue
        # name=value; name2=value2
        for item in line.split(";"):
            item = item.strip()
            if "=" not in item:
                continue
            name, value = item.split("=", 1)
            name = name.strip()
            if name and re.fullmatch(r"[A-Za-z0-9_.\-]+", name):
                pairs[name] = value.strip()
    return pairs


def main():
    if "--check" in sys.argv:
        if not os.path.exists(OUT):
            print("还没有 cookies.txt")
            return
        data = open(OUT, encoding="utf8").read().strip()
        names = [seg.split("=", 1)[0] for seg in data.split(";") if "=" in seg]
        print(f"cookies.txt 共 {len(names)} 条：{', '.join(names)}")
        return

    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    if files:
        text = open(files[0], encoding="utf8", errors="ignore").read()
    else:
        text = sys.stdin.read()
    if not text.strip():
        print("没有读到内容。请在 DevTools 里复制 cookie 表格后重试。")
        sys.exit(1)

    pairs = parse_text(text)
    if not pairs:
        print("没解析出任何 cookie，请确认复制的是 Name/Value 两列。")
        sys.exit(1)

    if os.path.exists(OUT):
        try:
            os.replace(OUT, OUT + ".bak")
            print(f"已备份原文件为 {OUT}.bak")
        except Exception:
            pass
    with open(OUT, "w", encoding="utf8") as f:
        f.write(";".join(f"{k}={v}" for k, v in pairs.items()))
    print(f"已写入 {OUT}，共 {len(pairs)} 条：{', '.join(list(pairs)[:8])}...")
    missing = [k for k in ("JSESSIONID", "_uid", "uf") if k not in pairs]
    if missing:
        print(f"提示：缺少常见登录 cookie {missing}，可能复制不全（HttpOnly 列要一起复制）。")


if __name__ == "__main__":
    main()
