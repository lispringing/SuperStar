# -*- coding: utf-8 -*-
"""机构账号登录（单位名称/UC码 + 学号/工号 + 学习通密码），成功后写出 cookies.txt。

默认用有头浏览器（Edge）登录：
    学习通的机构账号登录一定会弹「文字点选验证码」，
    脚本会自动填好单位、学号、密码，你只需在弹出的浏览器里按提示点几下文字，
    验证通过后脚本自动把 cookies 写入 cookies.txt，之后用 --use-cookies 运行即可。

用法：
    python org_login.py -u 20250000 -p 密码 --unit 示例大学
    python org_login.py -u 20250000 -p 密码 --fid 28948
    python org_login.py --units 示例大学                # 只查机构候选
    python org_login.py -u 20250000 -p 密码 --no-browser  # 旧的无头接口（容易被验证码拦住）

说明：
- 连续输错密码会被冻结 15 分钟，脚本不会循环猜密码。
- 依赖 Playwright（pip install playwright），使用系统自带的 Edge（channel="msedge"），无需下载浏览器内核。
"""
import argparse
import getpass
import os
import sys
import time
from urllib.parse import urlparse

import requests

from api.cipher import AESCipher

LOGIN_URL = ("https://passport2.xuexitong.com/login?loginType=3&newversion=true&fid=-1"
             "&hidecompletephone=0&ebook=0&allowSkip=0&forbidotherlogin=0"
             "&refer=https%3A%2F%2Fi.xuexitong.com&accounttip=&pwdtip=&quick=0"
             "&doubleFactorLogin=0&independentId=0&independentNameId=0"
             "&retainlogin=2&showForgetPwd=3")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")


def parse_args():
    p = argparse.ArgumentParser(description="学习通机构账号登录")
    p.add_argument("-u", "--username", help="学号/工号")
    p.add_argument("-p", "--password", help="学习通密码")
    p.add_argument("--unit", help="单位名称或 UC 码，例如 示例大学")
    p.add_argument("--fid", help="机构 schoolid（同名机构很多时用它精确指定）")
    p.add_argument("--units", help="只查询机构候选，不登录")
    p.add_argument("--cookies", default="cookies.txt", help="输出 cookie 文件")
    p.add_argument("--product", default="44", help="产品线参数，默认 44")
    p.add_argument("--no-browser", action="store_true",
                   help="不用浏览器，直接请求登录接口（学习通会弹验证码，通常无法通过）")
    p.add_argument("--timeout", type=int, default=300,
                   help="等待浏览器中完成验证码的最长秒数（默认 300）")
    return p.parse_args()


def search_units(sess, keyword, product="44"):
    r = sess.get("https://passport2.xuexitong.com/org/searchUnis",
                 params={"filter": keyword, "product": product, "type": ""}, timeout=30)
    try:
        data = r.json()
    except Exception:
        print("机构查询返回异常:", r.text[:200])
        return []
    return data.get("froms") or []


def _rank_domain(dom):
    d = dom or ""
    if "mooc" in d:
        return 3
    if "xuexitong" in d:
        return 2
    return 1


def save_flat_cookies(cookies, path):
    """从 Playwright cookie 列表生成 use_cookies() 能读的 k=v;k=v 文件"""
    chosen = {}
    for c in sorted(cookies, key=lambda x: _rank_domain(x.get("domain", ""))):
        name, value = c.get("name"), c.get("value")
        if name and value is not None:
            chosen[name] = value
    buf = ";".join(f"{k}={v}" for k, v in chosen.items())
    if os.path.exists(path):
        try:
            os.replace(path, path + ".bak")
        except Exception:
            pass
    with open(path, "w", encoding="utf8") as f:
        f.write(buf)
    print(f"cookies 已写入 {path}（{len(chosen)} 条，旧文件备份为 {path}.bak）")
    return len(chosen)


def verify_cookies(path):
    """用导出的 cookies 请求一次课程列表接口，确认可用"""
    try:
        from api.cookies import use_cookies
        ck = use_cookies()
        r = requests.post(
            "https://mooc2-ans.chaoxing.com/mooc2-ans/visit/courselistdata",
            data={"courseType": 1, "courseFolderId": 0, "query": "", "superstarClass": 0},
            cookies=ck, timeout=30, headers={"User-Agent": UA})
        ok = ("用户登录" not in r.text) and (r.status_code == 200)
        print("cookie 校验:", "通过" if ok else "未通过（可能已过期）")
        if ok:
            from api.decode import decode_course_list
            courses = decode_course_list(r.text)
            print(f"已登录，可访问课程数: {len(courses)}")
            for c in courses[:10]:
                print("  -", c.get("title", "")[:40], c.get("courseId", ""))
        return ok
    except Exception as e:
        print("cookie 校验异常（不影响已保存）:", e)
        return False


def browser_login(username, password, fid, unit_name, timeout=300):
    """打开有头 Edge，自动填表；用户手工过点选验证码；返回 cookie 列表"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        print("缺少 playwright，请先执行: .venv\\Scripts\\python.exe -m pip install playwright")
        return None

    print("=" * 66)
    print("将打开 Edge 浏览器并自动填好单位 / 学号 / 密码。")
    print("随后会出现「请依次点击 \"x\" \"y\" \"z\"」的验证码 —— 请在浏览器里按顺序点那三个字。")
    print("验证通过、进入学习通后，脚本会自动保存 cookies（不需要手动关窗口）。")
    print("=" * 66)

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge", headless=False)
        except Exception as e:
            print("启动 Edge 失败:", e)
            print("请确认本机装有 Microsoft Edge；或执行 playwright install chromium 后重试。")
            return None
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        try:
            page.goto(LOGIN_URL, timeout=60000)
            if unit_name:
                page.fill("#inputunitname", unit_name)
                page.wait_for_selector('li[id="%s"]' % fid, timeout=15000)
                page.locator('li[id="%s"]' % fid).click()
            else:
                page.evaluate("document.querySelector('#fid').value = '%s'" % fid)
            page.fill("#uname", username)
            page.fill("#password", password)
            page.click("#loginBtn")
        except Exception as e:
            print("自动填表失败（可在浏览器窗口中手动填写）:", e)

        print("等待你在浏览器中完成验证码…（最多 %d 秒，Ctrl+C 取消）" % timeout)
        deadline = time.time() + timeout
        success = False
        while time.time() < deadline:
            time.sleep(1.5)
            try:
                cookies = ctx.cookies()
                names = {c["name"] for c in cookies}
                host = (urlparse(page.url).hostname or "")
                if "_uid" in names and "passport2" not in host:
                    success = True
                    break
            except Exception:
                pass

        if not success:
            print("等待超时：没有检测到登录成功。请确认验证码是否点对、密码是否正确。")
            browser.close()
            return None

        time.sleep(2)
        cookies = ctx.cookies()
        browser.close()
        print("登录成功，共获取 %d 个 cookie" % len(cookies))
        return cookies


def http_login(args, fid, sess):
    """旧的无头接口（通常会因验证码被拦，保底保留）"""
    cipher = AESCipher()
    payload = {
        "fid": str(fid),
        "uname": cipher.encrypt(args.username),
        "password": cipher.encrypt(args.password),
        "refer": "https%3A%2F%2Fi.xuexitong.com",
        "t": "true",
        "forbidotherlogin": "0",
        "validate": "",
        "doubleFactorLogin": "0",
        "independentId": "0",
        "pid": "0",
    }
    r = sess.post("https://passport2.xuexitong.com/fanyalogin", data=payload, timeout=30,
                  headers={"X-Requested-With": "XMLHttpRequest", "Referer": LOGIN_URL,
                           "Origin": "https://passport2.xuexitong.com"})
    print("登录返回:", r.status_code, r.text[:300])
    try:
        data = r.json()
    except Exception:
        data = {}

    if data.get("status"):
        buf = ";".join(f"{c.name}={c.value}" for c in sess.cookies if c.name)
        with open(args.cookies, "w", encoding="utf8") as f:
            f.write(buf)
        print(f"登录成功，cookie 已写入 {args.cookies}（共 {len(sess.cookies)} 条）")
        print("接着可以这样用：python main.py --use-cookies -l 课程ID -s 2 -j 1")
        return True

    msg = data.get("msg2") or data.get("msg") or r.text[:200]
    print("登录失败:", msg)
    print("机构账号登录一般都会弹文字点选验证码，请去掉 --no-browser 让浏览器帮你完成。")
    return False


def main():
    args = parse_args()
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA})

    if args.units:
        for it in search_units(sess, args.units, args.product):
            print(f'schoolid={it.get("schoolid")}  dxfid={it.get("dxfid")}  name={it.get("name")}')
        return

    if not args.username:
        args.username = input("学号/工号: ").strip()
    if not args.password:
        args.password = getpass.getpass("学习通密码（输入不回显）: ")
    if not (args.username and args.password):
        print("需要 -u 学号 和 -p 密码")
        sys.exit(1)

    fid = args.fid
    unit_name = args.unit
    if not fid:
        if not unit_name:
            unit_name = input("单位名称（如：示例大学）: ").strip()
        units = search_units(sess, unit_name, args.product)
        if not units:
            print("没查到该单位，请换个写法（可用 --units 先查）")
            sys.exit(1)
        exact = [u for u in units if str(u.get("name", "")).strip() == unit_name.strip()]
        picked = exact[0] if exact else units[0]
        if len(units) > 1 and not exact:
            print(f"'{unit_name}' 命中 {len(units)} 个机构，默认用第一个；不对就加 --fid 指定：")
            for it in units:
                print(f'  schoolid={it.get("schoolid")}  name={it.get("name")}')
        fid = str(picked.get("schoolid"))
        unit_name = picked.get("name") or unit_name
        print(f"机构: {unit_name} (schoolid={fid})")

    if args.no_browser:
        sess.get(LOGIN_URL, timeout=30)
        http_login(args, fid, sess)
        return

    cookies = browser_login(args.username, args.password, fid, unit_name, args.timeout)
    if not cookies:
        sys.exit(1)
    n = save_flat_cookies(cookies, args.cookies)
    verify_cookies(args.cookies)
    print()
    print("完成！接下来可以这样用：")
    print("  run.bat --use-cookies -l 课程ID")
    print("  或: .venv\\Scripts\\python.exe main.py --use-cookies -l 课程ID")
    print("cookies 会过期（通常几天到几周），失效时重新运行本脚本即可。")


if __name__ == "__main__":
    main()
