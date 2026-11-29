# -*- coding: utf-8 -*-
"""把答案里的 $...$ LaTeX 渲染成学习通能显示的 SVG 公式（MathJax 输出，内联 <span><svg>）。"""
import json
import os
import re
import shutil
import subprocess
import tempfile

_BASE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_BASE)
_SCRIPT = os.path.join(_ROOT, "_mathjax", "tex2svg.js")
_NODE = shutil.which("node")

MATH_RE = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$|\\\((.+?)\\\)", re.S)


def available():
    return bool(_NODE and os.path.exists(_SCRIPT))


def _render_batch(texs):
    with tempfile.TemporaryDirectory() as d:
        inp = os.path.join(d, "in.json")
        out = os.path.join(d, "out.json")
        with open(inp, "w", encoding="utf8") as f:
            json.dump([{"tex": t} for t in texs], f, ensure_ascii=False)
        subprocess.run([_NODE, _SCRIPT, inp, out], check=True, timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(out, encoding="utf8") as f:
            return json.load(f)


def to_html(text):
    """纯文本 -> HTML；$...$ 片段替换为 SVG 公式"""
    text = text or ""
    if not MATH_RE.search(text) or not available():
        return _escape(text)
    parts, texs, pos = [], [], 0
    for m in MATH_RE.finditer(text):
        parts.append(("text", text[pos:m.start()]))
        parts.append(("math", len(texs)))
        texs.append((m.group(1) or m.group(2) or m.group(3) or "").strip())
        pos = m.end()
    parts.append(("text", text[pos:]))
    try:
        rendered = _render_batch(texs)
    except Exception:
        return _escape(text)
    out = []
    for kind, val in parts:
        out.append(_escape(val) if kind == "text" else rendered[val])
    return "".join(out)


def _escape(t):
    t = (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return t.replace("\r\n", "\n").replace("\n", "<br>")
