# -*- coding: utf-8 -*-
"""机构账号登录（单位名称/UC码 + 学号/工号 + 学习通密码），成功后写出 cookies.txt。

用法：
    python org_login.py -u 20250000 -p 密码 --unit 示例大学
    python org_login.py -u 20250000 -p 密码 --fid 191804      # 已知 schoolid 时直接指定
    python org_login.py --units 示例大学                    # 只查机构候选，不登录

说明：
- 学习通登录失败次数有限（提示 6 次后冻结 15 分钟），脚本默认只尝试一次，绝不循环猜密码。
- 若服务端要求图形点选验证码，本脚本无法自动通过（验证码是 captcha.chaoxing.com 的 textclick SDK），
  请改用浏览器登录后导出 cookies，或手工完成一次验证拿 validate。
"""
import argparse
import json
import os
import sys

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


def main():
    args = parse_args()
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA})

    if args.units:
        for it in search_units(sess, args.units, args.product):
            print(f'schoolid={it.get("schoolid")}  dxfid={it.get("dxfid")}  name={it.get("name")}')
        return

    if not (args.username and args.password):
        print("需要 -u 学号 和 -p 密码")
        sys.exit(1)

    sess.get(LOGIN_URL, timeout=30)

    fid = args.fid
    if not fid:
        if not args.unit:
            print("需要 --unit 单位名称，或 --fid 直接指定 schoolid")
            sys.exit(1)
        units = search_units(sess, args.unit, args.product)
        if not units:
            print("没查到该单位，请换个写法（可用 --units 先查）")
            sys.exit(1)
        if len(units) > 1:
            print(f"'{args.unit}' 命中 {len(units)} 个机构，默认用第一个；不对就加 --fid 指定：")
            for i, it in enumerate(units, 1):
                print(f"  {i}) schoolid={it.get('schoolid')}  name={it.get('name')}")
        fid = str(units[0].get("schoolid"))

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
        return

    msg = data.get("msg2") or data.get("msg") or r.text[:200]
    print("登录失败:", msg)
    if "验证码" in msg or "captcha" in msg.lower():
        print("服务端要求图形验证码：这是 captcha.chaoxing.com 的 textclick 组件，")
        print("脚本无法自动通过。请在浏览器登录成功后导出 cookies.txt，再用 --use-cookies。")
    elif "冻结" in msg:
        print("账号已触发次数限制，请等 15 分钟后再试，或直接用浏览器登录导出 cookie。")
    else:
        print("请确认单位（schoolid）与账号密码；学习通连续输错会冻结 15 分钟，脚本不会自动重试。")


if __name__ == "__main__":
    main()
