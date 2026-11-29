# -*- coding: utf-8 -*-
"""学习通『作业』板块：按链接做，或批量做未交作业。

用法：
    # 1) 按链接（把链接写进 作业列表.txt）
    python do_homework.py -u 手机号 -p 密码
    python do_homework.py -u 手机号 -p 密码 --submit

    # 2) 批量：自动拉取课程「作业」列表，处理未交的
    python do_homework.py -u 手机号 -p 密码 --all --course 266408986 --enc <课程enc> --submit
    python do_homework.py -u 手机号 -p 密码 --all --course 266408986 --limit 1 --submit

说明：--all 需要课程 enc。第一次可以从任意一条作业提交后的返回里拿到，
之后脚本会自动缓存到 .homework_enc.json。
"""
import argparse
import html as H
import json
import os
import re
import sys

from bs4 import BeautifulSoup, NavigableString

from api.base import Chaoxing, Account, SessionManager
from api.answer import Tiku
from api.logger import configure_console_logger
from api import mathfmt, logger

TYPE_MAP = {
    "单选题": "single", "多选题": "multiple", "判断题": "judgement",
    "填空题": "completion", "简答题": "shortanswer", "计算题": "shortanswer",
    "论述题": "shortanswer", "名词解释": "shortanswer", "其他": "shortanswer",
}
ENC_CACHE = ".homework_enc.json"
HOST = "https://mooc1.chaoxing.com"


def host_of(url):
    """从 URL 取 origin，取不到就用默认域名"""
    m = re.match(r"(https?://[^/]+)", url or "")
    return m.group(1) if m else HOST


def parse_args():
    p = argparse.ArgumentParser(description="学习通作业助手")
    p.add_argument("-u", "--username")
    p.add_argument("-p", "--password")
    p.add_argument("--use-cookies", action="store_true", help="用 cookies.txt 登录（机构账号验证码的替代方案）")
    p.add_argument("-f", "--file", default="作业列表.txt", help="按链接模式使用的文件")
    p.add_argument("--submit", action="store_true", help="真正提交")
    p.add_argument("--all", action="store_true", help="批量模式：拉取作业列表")
    p.add_argument("--course", help="课程 ID（--all 必填）")
    p.add_argument("--enc", help="课程 enc（可选，不给则读缓存）")
    p.add_argument("--limit", type=int, default=0, help="最多处理几份作业，0=不限")
    p.add_argument("--list-only", action="store_true", help="只列作业，不做题")
    p.add_argument("--seed", help="种子作业链接：没有 enc 时先用它做一份，从提交返回里拿到课程 enc")
    p.add_argument("--host", help="作业模块域名，默认从种子链接推断，例如 https://mooc1.xuexitong.com")
    p.add_argument("--title", help="只做标题包含这些关键字的作业，多个用逗号分隔，例如：第三次作业")
    p.add_argument("--no-cache", action="store_true", help="关闭答题缓存")
    return p.parse_args()


def load_links(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(s)
    return out


def text_with_images(el):
    if el is None:
        return ""
    parts = []
    for item in el.descendants:
        if isinstance(item, NavigableString):
            parts.append(str(item))
        elif getattr(item, "name", None) == "img":
            parts.append(f'<img src="{item.get("src", "")}">')
    return re.sub(r"[\r\t\n]", "", "".join(parts)).strip()


def question_stem_text(div):
    frag = BeautifulSoup(str(div), "lxml")
    for node in frag.find_all("div", class_="stem_answer"):
        node.decompose()
    for node in frag.find_all("input"):
        node.decompose()
    return text_with_images(frag.find("div"))


SUBTYPE_MAP = {0: "single", 1: "multiple", 2: "completion", 3: "judgement", 4: "shortanswer"}


def decode_sub_questions(group_div):
    """解析复合题（听力/阅读）里的小题"""
    subs = []
    for item in group_div.select("div.readComprehensionQues div.reading_answer"):
        item_id = item.get("itemid") or item.get("itemId") or ""
        try:
            qtype_num = int(item.get("qtype") or 0)
        except Exception:
            qtype_num = 0
        title = text_with_images(item.find("div", class_="reader_answer_tit"))
        title = re.sub(r"^\s*\(\d+\)\s*", "", title)
        title = re.sub(r"^\s*[（(][单多判填简][选答]题[)）]\s*", "", title).strip()
        options = []
        for opt in item.select("div.stem_answer div.hoverDiv, div.stem_answer div.answerBg"):
            span = opt.find("span", class_="num_option") or opt.find("span")
            letter = span.get("data") if span else ""
            body = opt.find("div", class_="answer_p")
            options.append(f"{letter}. {text_with_images(body)}")
        subs.append({
            "id": item_id,
            "type": SUBTYPE_MAP.get(qtype_num, "single"),
            "qtype": qtype_num,
            "title": title,
            "options": "\n".join(options),
        })
    return subs


def group_media_ids(group_div):
    ids = []
    for f in group_div.find_all("iframe"):
        for attr in ("data", "objectid"):
            v = f.get(attr)
            if v and re.fullmatch(r"[0-9a-f]{32}", v) and v not in ids:
                ids.append(v)
    return ids


_WHISPER = None


def load_math_format():
    import configparser
    cfg = configparser.ConfigParser()
    try:
        cfg.read("config.ini", encoding="utf8")
        return cfg.getboolean("answer", "math_format", fallback=True)
    except Exception:
        return True


MATH_FORMAT = load_math_format()


def load_asr_config():
    """读取 [asr] 配置；默认本地 faster-whisper，engine=off 可关闭"""
    import configparser
    cfg = configparser.ConfigParser()
    try:
        cfg.read("config.ini", encoding="utf8")
    except Exception:
        cfg = None
    sec = cfg["asr"] if (cfg and cfg.has_section("asr")) else {}
    engine = (sec.get("engine", "local") or "local").strip().lower()
    if engine in ("off", "none", "false"):
        return None
    asr = {
        "engine": engine,
        "model": (sec.get("model", "base.en") or "base.en").strip(),
        "device": (sec.get("device", "cpu") or "cpu").strip(),
        "compute_type": (sec.get("compute_type", "int8") or "int8").strip(),
        "ffmpeg": (sec.get("ffmpeg", "") or "").strip(),
        "endpoint": (sec.get("endpoint", "") or "").strip(),
        "key": (sec.get("key", "") or "").strip(),
        "remote_model": (sec.get("remote_model", "whisper-1") or "whisper-1").strip(),
    }
    if engine == "remote" and (not asr["endpoint"] or not asr["key"]):
        print("    [asr] engine=remote 但没配 endpoint/key，跳过转写")
        return None
    if engine == "local":
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            print("    未安装 faster-whisper，无法本地转写（pip install faster-whisper）")
            return None
    return asr


def _local_model(asr):
    global _WHISPER
    if _WHISPER is not None:
        return _WHISPER
    os.environ.setdefault("HF_HOME", os.path.abspath("_hf"))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", os.path.join(os.path.abspath("_hf"), "hub"))
    from faster_whisper import WhisperModel
    print(f"    加载本地语音模型 {asr['model']}（首次会下载）...")
    _WHISPER = WhisperModel(asr["model"], device=asr["device"], compute_type=asr["compute_type"])
    return _WHISPER


def transcribe_media(sess, cx, host, objectid, asr):
    """下载音频/视频 -> ffmpeg 转 16k wav -> 本地 Whisper 或远程 ASR"""
    if not asr or not objectid:
        return None
    import tempfile
    import shutil
    import subprocess
    import requests

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
    headers = {"User-Agent": ua, "Referer": host + "/"}
    try:
        st = sess.get(f"{host}/ananas/status/{objectid}",
                      params={"k": cx.get_fid(), "flag": "normal"}, headers=headers, timeout=20).json()
    except Exception as e:
        print("    媒体状态获取失败:", str(e)[:80])
        return None
    url = st.get("download")
    if not url:
        print("    媒体没有 download 地址")
        return None
    try:
        raw = sess.get(url, headers=headers, timeout=300).content
    except Exception as e:
        print("    媒体下载失败:", str(e)[:80])
        return None
    suffix = ".mp4" if ".mp4" in url.lower() else ".mp3"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(raw)
    tmp.close()
    media_path = tmp.name
    wav_path = media_path + ".wav"
    ffmpeg = asr.get("ffmpeg") or shutil.which("ffmpeg")
    if not ffmpeg:
        print("    没有找到 ffmpeg，无法转码")
        os.unlink(media_path)
        return None
    try:
        subprocess.run([ffmpeg, "-y", "-i", media_path, "-vn", "-ar", "16000", "-ac", "1", wav_path],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900, check=True)
    except Exception as e:
        print("    ffmpeg 转码失败:", str(e)[:80])
        return None
    finally:
        try:
            os.unlink(media_path)
        except Exception:
            pass

    try:
        if asr["engine"] == "remote":
            with open(wav_path, "rb") as f:
                r = requests.post(asr["endpoint"].rstrip("/") + "/audio/transcriptions",
                                  headers={"Authorization": f"Bearer {asr['key']}"},
                                  data={"model": asr["remote_model"]},
                                  files={"file": ("audio.wav", f, "audio/wav")}, timeout=900)
            if r.status_code == 200:
                try:
                    return (r.json() or {}).get("text")
                except Exception:
                    return r.text
            print("    远程转写失败:", r.status_code, r.text[:120])
            return None

        import wave
        import numpy as np
        model = _local_model(asr)
        with wave.open(wav_path, "rb") as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        segments, info = model.transcribe(audio, language="en", beam_size=5, vad_filter=True)
        text = " ".join(s.text.strip() for s in segments).strip()
        print(f"    转写完成：{info.duration:.0f}s 音频 -> {len(text)} 字符")
        return text
    except Exception as e:
        print("    转写异常:", str(e)[:120])
        return None
    finally:
        try:
            os.unlink(wav_path)
        except Exception:
            pass


def decode_homework(html_text):
    soup = BeautifulSoup(html_text, "lxml")
    form = soup.find("form")
    action = form.get("action") if form else ""
    fields = {}
    type_values = {}
    if form:
        for inp in form.find_all("input"):
            name = inp.get("name")
            if not name:
                continue
            m_at = re.fullmatch(r"answertype(\d+)", name)
            if m_at:
                type_values[m_at.group(1)] = inp.get("value", "")
                continue
            if re.fullmatch(r"answer\d+", name):
                continue
            fields[name] = inp.get("value", "")
    questions = []
    for div in soup.find_all("div", class_="singleQuesId"):
        qid = div.get("data") or ""
        qtype = TYPE_MAP.get((div.get("typeName") or "").strip())
        _stem_probe = question_stem_text(div)
        if not qtype:
            for _cn, _en in TYPE_MAP.items():
                if _cn in _stem_probe:
                    qtype = _en
                    break
        qtype = qtype or "single"
        title = re.sub(r"^\s*(\d+\.?)?\s*[（(]?[单多判填简]答题[)）]?\s*", "", _stem_probe).strip()
        options = []
        for opt in div.select("div.stem_answer > div.answerBg"):
            letter_el = opt.find("span")
            letter = letter_el.get("data") if letter_el else ""
            body = opt.find("div", class_="answer_p")
            options.append(f"{letter}. {text_with_images(body)}")
        atype = type_values.get(qid, "")
        typename = (div.get("typeName") or "").strip()
        if atype == "19" or typename in ("听力题", "阅读题"):
            subs = decode_sub_questions(div)
            if subs:
                questions.append({
                    "id": qid, "group": True, "type": "group", "answertype": atype or "19",
                    "title": title or f"复合题 {qid}", "options": "",
                    "subs": subs, "media": group_media_ids(div), "answerField": {},
                })
                continue
        questions.append({"id": qid, "type": qtype, "title": title,
                          "options": "\n".join(options), "answerField": {},
                          "answertype": atype})
    return action, fields, questions


def to_submit_value(res, q):
    if not res:
        return ""
    if isinstance(res, list):
        res = "".join(str(x) for x in res)
    res = str(res).strip()
    if q["type"] in ("single", "multiple"):
        if re.fullmatch(r"[A-Ha-h]{1,8}", res):
            return "".join(sorted(set(res.upper())))
        for line in q["options"].split("\n"):
            if res and res in line:
                return line[:1]
    if q["type"] == "judgement":
        if res in ("正确", "对", "√", "是", "true", "True"):
            return "true"
        if res in ("错误", "错", "×", "否", "false", "False"):
            return "false"
    return res


def submit_homework(sess, cx, tiku, page_html, url, do_submit, host=HOST):
    action, fields, qs = decode_homework(page_html)
    print(f"  题目数: {len(qs)}")
    if not qs:
        print("  没有解析到题目（可能已提交或页面结构变了）")
        return None
    asr = load_asr_config()
    for i, q in enumerate(qs, 1):
        if q.get("group"):
            transcript = None
            for oid in q.get("media") or []:
                transcript = transcribe_media(sess, cx, host, oid, asr)
                if transcript:
                    print(f"    已转写媒体 {oid[:8]}…：{transcript[:80]}…")
                    break
            if q.get("media") and not transcript:
                print("    （未配置/无法转写音频，听力小题只能按选项语义猜）")
            context = (f"（听力/视频原文：{transcript}）\n" if transcript else "")
            obj = {}
            for j, sub in enumerate(q["subs"], 1):
                sub_q = dict(sub)
                sub_q["title"] = context + sub["title"]
                ans = to_submit_value(tiku.query(sub_q), sub)
                sub["answer"] = ans
                val = ans
                if sub.get("qtype") == 3:
                    val = str(ans).strip().lower() in ("true", "正确", "对", "1")
                obj[sub["id"]] = {"type": sub.get("qtype", 0), "answer": val}
                print(f"   Q{i}.{j} ({sub['type']}) -> {ans}")
            q["answerField"][f'answer{q["id"]}'] = json.dumps([obj], ensure_ascii=False)
        else:
            ans = to_submit_value(tiku.query(dict(q)), q)
            if q["type"] in ("shortanswer", "completion") and MATH_FORMAT:
                ans = mathfmt.to_html(ans)
            q["answerField"][f'answer{q["id"]}'] = ans
            print(f"   Q{i} ({q['type']}) -> {str(ans)[:120]}")
    if not do_submit:
        print("  预览结束")
        return None

    payload = dict(fields)
    payload["pyFlag"] = ""
    payload["answerwqbid"] = ",".join(q["id"] for q in qs) + ","
    for q in qs:
        if q.get("group"):
            payload[f'answer{q["id"]}'] = q["answerField"][f'answer{q["id"]}']
            payload[f'answertype{q["id"]}'] = q.get("answertype") or "19"
            for sub in q["subs"]:
                payload[f'answer{q["id"]}{sub["id"]}'] = sub.get("answer", "")
            continue
        tl = q.get("answertype") or {"single": "0", "multiple": "1", "completion": "2",
                                       "judgement": "3", "shortanswer": "4"}.get(q["type"], "0")
        payload[f'answer{q["id"]}'] = q["answerField"][f'answer{q["id"]}']
        payload[f'answertype{q["id"]}'] = tl

    try:
        sess.get(host + "/mooc-ans/work/validate",
                 params={"courseId": payload.get("courseId", ""),
                         "classId": payload.get("classId", ""),
                         "cpi": payload.get("cpi", "")})
    except Exception:
        pass

    full = action if action.startswith("http") else host + action
    if "ua=" not in full:
        full += ("&" if "?" in full else "?") + "ua=pc&formType=post&saveStatus=1&version=1"
    r = sess.post(full, data=payload, headers={
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": host,
    })
    print("  提交:", r.status_code, r.text[:200])
    try:
        j = r.json()
    except Exception:
        return None
    # 提交成功会带回新的课程 enc，缓存起来给 --all 用
    for field in ("url", "backUrl"):
        m = re.search(r"[?&]enc=([0-9a-f]{32})", str(j.get(field, "")))
        if m:
            cache_enc(payload.get("courseId", ""), m.group(1), cx.get_uid())
    if j.get("status") and j.get("stuStatus") == 5:
        try:
            cx._record_failed_work("作业", "", url, qs)
        except Exception:
            pass
    return j


def cache_enc(course_id, enc, uid=""):
    try:
        data = {}
        if os.path.exists(ENC_CACHE):
            data = json.load(open(ENC_CACHE, encoding="utf8"))
        data[f"{uid}:{course_id}"] = enc
        json.dump(data, open(ENC_CACHE, "w", encoding="utf8"))
    except Exception:
        pass


def get_cached_enc(course_id, uid=""):
    try:
        data = json.load(open(ENC_CACHE, encoding="utf8"))
        return data.get(f"{uid}:{course_id}")
    except Exception:
        return None


def parse_work_page(html_text):
    items = []
    for li in re.findall(r'<li onclick="goTask\(this\);".*?</li>', html_text, re.S):
        data = re.search(r'data="([^"]+)"', li)
        title = re.search(r'overHidden2 fl">(.*?)</p>', li, re.S)
        status = re.search(r'status fl">(.*?)</p>', li, re.S)
        if data:
            items.append({
                "url": H.unescape(data.group(1)),
                "title": H.unescape(title.group(1)).strip() if title else "",
                "status": H.unescape(status.group(1)).strip() if status else "",
            })
    return items


def list_works(sess, course_id, class_id, user_id, enc, host=HOST):
    """翻页拉取全部作业（每页 12 条，页码参数 pageNum）"""
    items, seen, page = [], set(), 1
    while True:
        r = sess.get(host + "/mooc-ans/mooc2/work/list",
                     params={"courseId": course_id, "classId": class_id, "userId": user_id,
                             "enc": enc, "pageNum": page})
        if page == 1 and "无权限" in r.text:
            return None
        batch = parse_work_page(r.text)
        if not batch:
            break
        for it in batch:
            if it["url"] not in seen:
                seen.add(it["url"])
                items.append(it)
        m = re.search(r"pageNum\s*:\s*(\d+)", r.text)
        total_pages = int(m.group(1)) if m else 1
        if page >= total_pages:
            break
        page += 1
    return items


def main():
    args = parse_args()
    configure_console_logger("INFO")
    tiku = Tiku()
    tiku.config_set({})
    tiku = tiku.get_tiku_from_config()
    tiku.init_tiku()
    if args.no_cache:
        tiku.USE_CACHE = False
        print("已关闭答题缓存（--no-cache）")
    if tiku.DISABLE:
        print("题库未启用，检查 config.ini")
        sys.exit(1)

    cx = Chaoxing(account=Account(args.username or "", args.password or ""), tiku=tiku)
    sess = SessionManager.get_session()
    if args.use_cookies:
        from api.cookies import use_cookies
        sess.cookies.update(use_cookies())
        print("已加载 cookies.txt（如失效请重新导出）")
    else:
        if not args.username or not args.password:
            print("需要 -u/-p，或用 --use-cookies")
            sys.exit(1)
        if not cx.login().get("status"):
            print("登录失败")
            sys.exit(1)
        print("登录成功")

    if args.all:
        if not args.course:
            print("--all 模式需要 --course 课程ID")
            sys.exit(1)
        course = next((c for c in cx.get_course_list() if c["courseId"] == str(args.course)), None)
        if not course:
            print("课程列表里找不到该课程")
            sys.exit(1)
        uid = cx.get_uid()
        seed = args.seed

        # 域名：--host > 种子链接推断 > 默认 chaoxing
        host = HOST
        if args.host:
            host = args.host.rstrip("/")
            if not host.startswith("http"):
                host = "https://" + host
        elif seed:
            host = host_of(seed)
        print(f"作业域名: {host} | 账号 uid: {uid}")

        enc = args.enc or get_cached_enc(args.course, uid)

        if not enc and not seed:
            links_in_file = load_links(args.file)
            if links_in_file:
                seed = links_in_file[0]
                host = host_of(seed)
                print(f"没有缓存的课程 enc，自动使用 {args.file} 里第一条作业作为种子")

        def do_seed():
            print("=" * 70)
            print("[seed] 先用种子作业换取课程 enc")
            print(f"       {seed[:110]}")
            r0 = sess.get(seed, allow_redirects=True)
            if r0.status_code != 200:
                print("  种子链接打开失败:", r0.status_code)
                return None
            if not args.submit:
                print("  注意：不带 --submit 时只预览，无法拿到 enc；加 --submit 才会真正提交并缓存 enc")
            submit_homework(sess, cx, tiku, r0.text, seed, args.submit, host)
            return get_cached_enc(args.course, uid)

        if not enc and seed:
            enc = do_seed()
        if not enc:
            print("缺少课程 enc：请用 --seed <任意作业链接> --submit 先做一份，或 --enc 直接传")
            sys.exit(1)

        items = list_works(sess, course["courseId"], course["clazzId"], uid, enc, host)
        if items is None and seed:
            print("缓存的 enc 对这个账号无效，用种子重新获取一次…")
            enc = do_seed()
            if enc:
                items = list_works(sess, course["courseId"], course["clazzId"], uid, enc, host)
        if items is None:
            print("enc 已失效，请用 --enc 换一个（可从任意作业提交后的返回 url 里取）")
            sys.exit(1)
        todo = [x for x in items if x["status"] in ("未交", "待重做")]
        print(f"作业共 {len(items)} 条，未交/待重做 {len(todo)} 条")
        for it in items:
            print(f"  [{it['status']}] {it['title']}")
        if args.title:
            kws = [k.strip() for k in args.title.split(",") if k.strip()]
            todo = [x for x in todo if any(k in x["title"] for k in kws)]
            print(f"按标题 {args.title} 过滤后剩 {len(todo)} 条：")
            for it in todo:
                print(f"  -> [{it['status']}] {it['title']}")
            if not todo:
                print("没有匹配的未交作业（已完成的不在待做列表里）")
                return
        if args.list_only:
            return
        if args.limit:
            todo = todo[:args.limit]
        for idx, it in enumerate(todo, 1):
            print("=" * 70)
            print(f"[{idx}/{len(todo)}] {it['title']}")
            r = sess.get(it["url"], allow_redirects=True)
            submit_homework(sess, cx, tiku, r.text, it["url"], args.submit, host_of(it["url"]))
        return

    links = load_links(args.file)
    print(f"共 {len(links)} 条链接，模式：{'提交' if args.submit else '预览'}")
    for idx, url in enumerate(links, 1):
        print("=" * 70)
        print(f"[{idx}/{len(links)}] {url[:110]}")
        if "/mycourse/stu" in url:
            print("  这是课程页面，不是作业本身。请在学习通里点开具体作业，复制它的地址")
            print("  （应形如 .../mooc-ans/mooc2/work/dowork?...workId=...&enc=...）")
            continue
        r = sess.get(url, allow_redirects=True)
        if r.status_code != 200:
            print("  打开失败:", r.status_code)
            continue
        submit_homework(sess, cx, tiku, r.text, url, args.submit, host_of(url))


if __name__ == "__main__":
    main()
