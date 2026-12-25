<p align="center">
  <a href="https://www.springing.top" target="blank">
    <img src="images/logo.png" alt="Logo" width="156" height="156">
  </a>
  <h2 align="center" style="font-weight: 600">Spring-Superstar</h2>
  <p align="center">
    学习通在线刷课脚本 超星 学习通 云端刷课
  </p>
</p>

本项目宗旨是帮助大学生们解放双手，根据教程操作后就可以完成刷课，简单易懂，仅需手机就可以使用！

- 可完成章节任务如视频（自选倍速）、文档、阅读、直播回放等
- 章节测验 / 前测自动答题，支持选项乱序（`randomOptions`）的正确映射
- 支持**大多数超星脚本都不支持**的**作业项**，支持列表翻页、未交/待重做批量作答、计算题与简答题
- 答题遇到题干/选项为图片时，自动转多模态识别
- 主观题可由大模型直接做答，且可将生成的 LaTeX 公式渲染为学习通可显示的内联 SVG
- 可完成校内布置的各类如听力等带有音频/视频的题目，脚本内自动下载音频/视频，本地 Whisper 转写后作答
- 支持多账号独立目录并发运行，实时日志 + 底部固定进度栏
- 断网自动重试
- 登录方式多样，可使用手机号+密码、Cookie、机构账号（单位+学号，浏览器内完成点选验证码）

本项目仅供学习娱乐使用，切勿用于倒卖、售卖、二次传播等不被允许的违法违规行为，若出现以上行为，与本项目无关。使用本项目即默认已遵守该条款。

广告乱入（要吃饭的嘛）：

雨云是 2018 年做云服务器的老牌厂家，控制台顺手、产品线全。有自研平台和电信经营许可，云服务器、游戏云、裸金属、对象存储、国内备案都能一站搞定。注册可以先试用，条件符合还支持七天无理由退订。

同时雨云的游戏云支持一键开服，Minecraft 整合包能直接选包选版本，RGP 面板还能升降 CPU、按量弹性计费，平时没人不开机就不烧钱。节点覆盖宁波、十堰、深圳、宿迁、香港、日本、美国等，带高防，联机服也能带防护。

推荐给所有正在挑选云厂家的个人站长、游戏服主使用！（同时也可以辅助到咱家下方的 部署方式：三 哦）

[![](https://algobeat.online/self/banner/b2d481bd59573d63946e00a4240ff85c.png)](https://www.rainyun.com/UnrChtr_)

> 如果本项目对希望各位同学们给本仓库点一个免费的 Star，或者给 repo 的拥有者小春子和后续维护者 ZemuZzz 点一个 Follow，谢谢大家！

> 仓库原作者小春子现在忙于考研实习，现在仓库的维护由 ZemuZzz 完成，在此感谢。

![截图](/images/star.png)

<a href="https://github.com/Samueli924/chaoxing" target="blank">灵感来源</a>

## 用前必读

本项目提供以下三种部署方式：

| 部署方式 | 推荐度 | 适用场景 | 特点与限制 |
| --- | --- | --- | --- |
| **方式一：本地部署** | **推荐（首选）** | 有 Windows 电脑，希望安全、功能完整 | 凭据仅留本地；支持交互选课、作业、听力转写、公式渲染、多账号进度栏；无时长上限 |
| **方式二：GitHub Actions 云端部署** | 备选（不优先推荐） | 仅有手机、无法在本地运行 | 需先断开 Fork 并转为私有仓库、配置 Secrets；单次运行上限 6 小时；误操作易泄露账号 |
| **方式三：Docker 自托管** | 备选 | 自有 Linux 服务器 / NAS | 无 6 小时上限，适合长期常驻运行 |

**对于小白 / 新手用户，强烈优先推荐「方式一：本地部署」**，凭据仅保存在本机、功能最完整、无运行时长上限。

如使用 GitHub Actions，**务必先将 Fork 仓库设为 Private（私有）并使用 Secrets**，**切勿直接向主仓库提交包含账号、密码、Cookie、API Key 的 Pull Request**，由此造成的个人账号信息泄露概不负责。

以下是对于使用 Actions 的用户的的用前提示，使用“本地部署”请忽略：

---

fork 后的仓库由于 GitHub 内部限制，是无法直接修改为 Private 状态的。**请一定参考以下步骤**，将自己的已修改 yml 文件的仓库设为 Private 模式：

1. 点击“Leave fork network”：在你截图的“Danger Zone”区域，找到并点击 “Leave fork network” 按钮。

2. 此时系统会弹出警告，提示你将失去与上游仓库的同步能力等。阅读后，按提示输入仓库名称以确认。

3. 操作完成后，该仓库就成为一个独立的公共仓库。刷新页面，你会发现在“Change repository visibility”旁边，“Change visibility”按钮变为可点击状态。

4. 点击该按钮，同样此时系统会弹出警告，选择“Make private”并完成确认即可。

## 方式一：本地部署（推荐）

### 环境要求

- Windows 10 / 11
- Python 3.13（`install.bat` 会优先使用 `D:\Python3.13`，没有则用 PATH 里的 python）
- 可访问学习通与所用大模型接口的网络

### 1. 下载到本地

在 GitHub 页面点 **Code → Download ZIP**，解压到一个**本地目录**（例如 `D:\SuperStar`）。

不建议放在会公开同步的网盘目录。

### 2. 安装依赖

双击 **`install.bat`**，等待出现 `依赖 OK`。

脚本会在当前目录创建 `.venv` 的虚拟环境，不用担心会影响到系统原装的 Python 环境。

### 3. 配置模型

> 如果仅需脚本后台代看视频，无需大模型辅助完成章节测 / 作业，可忽略本章。

复制 `config_template.ini` 为 `config.ini`（或用记事本新建），填入你的模型接口：

```ini
[tiku]
provider = AI
endpoint = https://xxx供应商/v1
key = sk-你的key
model = deepseek-flash # 可填写任意一个供应商内提供的模型代号 推荐部署支持多模态输入的模型
submit = true # 大模型获取答案后是否直接提交至章节测 / 作业中1
cover_rate = 0.6 # 题库覆盖率，检测模型提交的题目是否通过的验证因素之一，0.6 即限制覆盖率不可低于 60%，否则不予提交
```

> 也可使用其他免费/付费题库，详见下方「题库与进阶配置」。

### 4. 运行

双击 `run.bat`，按照交互的提示操作：

```
手机号 [上次: 138****0000]（回车沿用，输入新号码切换）:
密码（输入不回显）:

============ 课程列表 ============
  1) 高等数学B（2026-2027-1）   [2xxxxxxxx]   ← 当前
  2) 大学英语视听说（一）       [2xxxxxxxx]
==============================
直接回车=沿用上次；输入序号/课程ID=重新选择；输入 a=全部
选择:
```

脚本只对手机号和课程（`.run_profile.json`）进行存储，默认**不保存密码**。

若想清除脚本默认保存的账号及内部课程信息，运行 `run.bat --reset` 可清空记忆。

同时若想直接指定账号、课程信息，也可以直接用命令行：

```bat
run.bat -u 手机号 -p 密码 -l 课程ID
run.bat -u 手机号 -p 密码 -l 课程ID --skip-work     :: 只刷视频/文档，跳过测验
run.bat -u 手机号 -p 密码 -l 课程ID --redo-finished  :: 重做已完成的测验
```

### 5. 作业

对于作业功能，目前的解决方案是点击进入任意作业后，直接复制整个作业链接以让脚本获取到通用 enc，再沿用至该账号所有作业。

<img width="2559" height="1416" alt="image" src="https://github.com/user-attachments/assets/2db0e77e-8d7f-4514-8776-fce4b93ca168" />

<img width="2532" height="519" alt="image" src="https://github.com/user-attachments/assets/02ae7df3-f8db-4309-85c9-8d40554dc519" />

最后使用 `.venv\Scripts\python.exe do_homework.py -u 手机号 -p 密码 --all --course 267354306 --submit ^
  --seed "https://mooc1.xuexitong.com/mooc-ans/mooc2/work/dowork?courseId=...&workId=...&enc=..."`

先完成该条指定连接的作业后，后续该 enc 即可沿用至同一账号该课程所有作业，无需再次使用 `--seed` 引导脚本获取 enc。

```bat

:: 首次引导 enc（账号 / 课程第一次使用时）
.venv\Scripts\python.exe do_homework.py -u 手机号 -p 密码 --all --course 267354306 --submit ^
  --seed "https://mooc1.xuexitong.com/mooc-ans/mooc2/work/dowork?courseId=...&workId=...&enc=..."

:: 按链接模式预览（默认读取 作业列表.txt）
.venv\Scripts\python.exe do_homework.py -u 手机号 -p 密码

:: 按链接模式真正提交
.venv\Scripts\python.exe do_homework.py -u 手机号 -p 密码 --submit

:: 批量模式：先查看这门课有哪些作业
.venv\Scripts\python.exe do_homework.py -u 手机号 -p 密码 --all --course 267354306 --list-only

:: 批量模式：只做标题含“第三次作业”的作业
.venv\Scripts\python.exe do_homework.py -u 手机号 -p 密码 --all --course 267354306 --title 第三次作业 --submit

:: Cookie 登录 + 关闭缓存 + 提交
.venv\Scripts\python.exe do_homework.py --use-cookies --all --course 267354306 --no-cache --submit
```

参数说明：

| 参数 | 分类 | 说明 | 示例 |
| --- | --- | --- | --- |
| `-u` / `--username` | 登录 | 学习通手机号 | `-u 10000000000` |
| `-p` / `--password` | 登录 | 学习通密码 | `-p 你的密码` |
| `--use-cookies` | 登录 | 用本地 `cookies.txt` 登录，适合有图形验证码/二次验证的账号；此时不可关联参数 `-u -p` | `--use-cookies` |
| `-f` / `--file` 或无指定参数 | 模式 | 链接模式使用的作业链接文件，默认 `作业列表.txt` | `-f 我的作业.txt` |
| `--all` | 模式 | 批量模式：登录后拉取整门课的作业列表 | `--all --course 267354306` |
| `--course` | 模式 | 课程 ID，`--all` 模式必填 | `--course 267354306` |
| `--submit` | 提交 | 真正提交作业；不加则只预览答案 | `--submit` |
| `--limit` | 筛选 | 最多处理 N 份作业，`0` 表示不限 | `--limit 3` |
| `--list-only` | 筛选 | 只列作业标题和状态，不做题 | `--list-only` |
| `--title` | 筛选 | 只做标题包含关键字的作业，多个用逗号分隔 | `--title 第三次作业,第三章` |
| `--enc` | 高级 | 指定课程作业 enc（32 位 hex），一般不用手填，脚本会按账号缓存 | `--enc 8xxxxxxxxxxxxxxxxxxxxx` |
| `--seed` | 高级 | 没有 enc 时，先用这条作业链接做一份，从提交返回里自动取 enc 并缓存 | `--seed "https://mooc1.xuexitong.com/..."` |
| `--host` | 高级 | 作业模块域名；由于学习通对于不同课程的域名可能不同，脚本默认从 `--seed` 链接推断，支持 `xuexitong.com`、`chaoxing.com` 等域名 | `--host https://mooc1.xuexitong.com` |
| `--no-cache` | 调试 | 关闭答题缓存，每题重新向模型发起询问，同时返回的结果不会写入 `cache.json` | `--no-cache` |

> 提示：
> - 使用 `--title` 参数指定的标题，只会在「未交 / 待重做」的作业中筛选，已完成的不会重复做；
> - 主观题是否渲染 LaTeX 公式，由 `config.ini` 的 `[answer] math_format` 控制，不是命令行参数；
> - 听力/视频题是否自动转写由 `config.ini` 的 `[asr] engine` 控制；
> - 查看完整参数可运行 `do_homework.py -h`。

### 6. 多账号

```bat
accounts.bat add 张三 -u 手机号 -p 密码 -c 课程ID
accounts.bat list
accounts.bat run
```

`accounts.bat run` 会列出账号 → 选择要跑的账号 → 逐个登录拉取课程 → 勾选课程 → 并发运行，底部固定显示每个账号的章节进度。

<img width="1734" height="927" alt="image" src="https://github.com/user-attachments/assets/23fcf2bb-600a-4904-bbef-5175a24e4c64" />

账号密码保存在本地 `accounts.json`。

### 常用命令

| 命令 | 作用 |
| --- | --- |
| `run.bat` | 交互式运行（推荐） |
| `run.bat -u .. -p .. -l ..` | 指定账号和课程 |
| `run.bat --skip-work` | 只做视频/文档，跳过章节测验 |
| `run.bat --redo-finished` | 重做平台标记已完成的章节测验 |
| `run.bat --no-cache` | 关闭答题缓存，每题重新查询 |
| `accounts.bat run` | 多账号交互运行 |
| `accounts.bat run -y` | 多账号直接运行全部（跳过交互，按照默认设置 / 上一次执行后保存的信息运行） |
| `do_homework.py --all --course ID --submit` | 批量做作业 |
| `.venv\Scripts\python.exe cookies_import.py cookies_raw.txt` | 浏览器 cookie 转 `cookies.txt` |
| `org_login.bat -u 学号 -p 密码 --unit 单位` | 机构账号登录（打开 Edge 人工过验证码，自动保存 cookies） |
| `fix_python.bat` | `.venv\Scripts\python.exe` 变成 0 字节时一键修复 |

### 可选组件

- 公式渲染：需要 Node.js，进入 `_mathjax` 目录执行 `npm install`，可将主观题中的 LaTeX 公式渲染为学习通支持的内联 SVG；未安装时自动退化为纯文本。
- 听力题转写：`.venv\Scripts\python.exe -m pip install faster-whisper`，模型缓存在 `_hf/`（约 150MB）。

---

## 题库与进阶配置（本地 / 云端通用）

以下配置适用于 `config.ini` 和命令行参数，在本地运行、GitHub Actions、Docker 中均可使用。

### 1. 题库 `provider` 备选方案

除大模型外，项目内置了多种题库供应商，在 `config.ini` 的 `[tiku]` 段替换 `provider=` 即可：

| provider | 类型 | 需要什么 | 适合谁 |
| --- | --- | --- | --- |
| `TikuYanxi` | 免费题库 | 注册拿 Token | 想零成本、题目普通 |
| `TikuGo` | 免费题库 | 可选的免限流 Token | 想零成本、能接受限流 |
| `TikuLike` | 付费题库 | Token（按次计费） | 想高准确率 + 图片题 |
| `TikuAdapter` | 自建服务 | 自己部署一套 | 有服务器、想完全自控 |
| `AI` | 大模型 | 任意 OpenAI 兼容 Key | 有 API Key、题目偏理解型 / 图片题 / 主观题 |
| `SiliconFlow` | 大模型 | 硅基流动 Key | 国内直连、模型便宜 |

> 使用 `AI` 时：`min_interval_seconds` 是两次请求的最小间隔，建议设为 `5`；没有代理时 `http_proxy=` 保持留空即可，但建议保留该行。

### 2. 多题库回退链

可以把多个题库用逗号串成回退链：

```ini
provider = AI,TikuGo,TikuYanxi
```

程序会按顺序查询，前一个题库没搜到（或返回的答案类型不对）时自动换下一个。把免费题库放前面、按次计费的放后面，可以明显降低 Token 消耗。

### 3. 跑完推送手机

在 `config.ini` 中增加 `[notification]` 段，即可在所有课程学习完成或程序报错时收到推送。支持 `ServerChan`、`Qmsg`、`Bark`、`Telegram` 四家：

```ini
[notification]
provider = Bark
url = https://api.day.app/你的KEY/
```

> 使用 `Telegram` 时还需再加一行 `tg_chat_id = xxx`。

### 4. 倍速与并发

可通过命令行参数控制播放倍速和并发章节数：

```bat
run.bat -u 手机号 -p 密码 -l 课程ID -s 2 -j 2
```

`-s` 最大为 `2`（2 倍速）；`-j` 默认为 `4`，开启大模型题库时建议降到 `2` 甚至 `1`，否则容易触发 403 / 429 限流。

### 5. Cookie 免密登录

适用于账号被风控、登录要求验证码或二次验证的情况。正常密码登录一次后程序会自动生成 `cookies.txt`（也可从浏览器导出后用 `cookies_import.py` 转换），随后使用 `--use-cookies` 启动：

```bat
run.bat --use-cookies -l 课程ID -s 2 -j 2
```

Cookie 一般有效期为几天到几周；同时提供账号密码时，Cookie 失效会自动回退到密码登录。

### 6. 本地验证配置

在修改完 `config.ini` 后，可执行以下命令验证大模型或题库连通性（会消耗少量 Token）：

```bat
.venv\Scripts\python.exe main.py -c config.ini
```

> 注意：使用 `-c` 时，账号密码必须写在 `config.ini` 的 `[common]` 段，命令行的 `-u/-p` 会被忽略。

### 7. 自动签到（实验性）

仓库内提供了普通签到的基础方法（默认未接入主流程），有需要可自行新建 `signin.py` 调用：

```python
from api.base import Chaoxing, Account, ActivityType
from api.logger import configure_console_logger, logger

configure_console_logger("INFO")
cx = Chaoxing(account=Account("手机号", "密码"))
if cx.login()["status"]:
    for course in cx.get_course_list():
        for act in cx.get_activity_list(course):
            if act.get("activeType") == ActivityType.SIGNIN and act.get("status") == 1:
                cx.pre_sign(course, act["id"])
                logger.info(cx.sign_in_normal(course, act["id"], name=act.get("name", "")))
```

> 注意：活动列表字段（`activeType` / `status` / `id`）需按实际接口返回核对；位置签到暂未实现，**仅支持普通签到**。

---

## 方式二：GitHub Actions 云端部署（原部署方式，仅作无环境时备选，不推荐）

1. 进入项目页面后，点击 fork，复制本项目（可以的话顺便点一个旁边的 Star！）；

<img width="1182" height="196" alt="image" src="https://github.com/user-attachments/assets/f567612d-93b8-4ca9-92ce-1ef443d151b1" />

2. 点击项目上方的 Actions 按钮（手机端的被折叠起来了），开启 Actions 功能；

<img width="1079" height="573" alt="image" src="https://github.com/user-attachments/assets/80dcf22b-2f69-4b61-a8d1-6bb3c153a8a2" />

3. 回到（1）中的项目主页，在出现的文件夹目录中，点击 `.github/workflows`，进入这个文件夹；

<img width="1242" height="667" alt="image" src="https://github.com/user-attachments/assets/5509318b-83a7-41d2-ad49-e8a0f4cca394" />

进入该文件夹，会发现里面有一个名为 `main.yml` 的文件，点击它，再点击右上方的编辑按钮，进入文件编辑界面；

<img width="390" height="141" alt="image" src="https://github.com/user-attachments/assets/0683cecb-ef3f-4814-a143-2e8132f5cb67" />

此时先不着急编辑，你需要先获取需要刷的课程 id。

在电脑网页版本登录超星学习通，点进你要学习的课程。

<img width="2515" height="1258" alt="image" src="https://github.com/user-attachments/assets/110857d1-ed4f-4b02-ad07-5dbd726609bf" />

点击后，新的网址中 `courseid` 后的一串数字，就是我们需要的课程 ID 了。

<img width="1578" height="441" alt="image" src="https://github.com/user-attachments/assets/5bd3e9d7-9b10-4a77-aa87-f7fbff82dae3" />

复制该 ID，回到文件编辑界面。

若只需要该项目帮你看视频，则只需要修改最后一行，即：

```
- name: Run main.py
        run: python main.py -u 学习通账号 -p 学习通密码 -l 课程id
```

替换账号密码或课程 id 时，**需要将该行中自带的双引号一并除去**。

4. 修改完成后，点击“Commit Changes”提交文件。

<img width="1368" height="1204" alt="image" src="https://github.com/user-attachments/assets/be4ffa47-c004-4754-9763-c04c2be20c83" />

因为你修改了文件（提交这个 workflow）后，会因文件的 push 而自动触发一次 Action 的执行。

此时回到（2）中主页上方的 Actions 界面，若刚才的账号密码等信息你没有填写错误，此时 Actions 就会自动帮你运行脚本了！

<img width="2559" height="1315" alt="image" src="https://github.com/user-attachments/assets/a870f477-5e5f-4ee7-afb2-1abd776f3eb2" />

<img width="2558" height="1098" alt="image" src="https://github.com/user-attachments/assets/5225d67c-a860-47d9-8018-31be08c8aaa3" />

<img width="2520" height="1266" alt="image" src="https://github.com/user-attachments/assets/ef9a9fb0-2b04-458e-86f1-cf3901784bc4" />

之后可以在 Actions → 刷课 → Run workflow 手动触发这个操作，不用更新了任务就必须修改一次文件了！

## 方式三：Docker 自托管（备选）

由于 GitHub Actions 存在单次 6 小时上限，如果你有自己的服务器或 NAS，可以用 Docker 常驻运行：

```bash
docker build -t superstar .
docker run -d --name superstar -v /你的目录:/config superstar
```

镜像默认以 `-c /config/config.ini` 启动，请提前在挂载目录下准备好 `config.ini`，其中账号密码写在 `[common]` 段，题库配置写在 `[tiku]` 段即可。

---

## 常见问题

**登录成功但课程列表是 0？**
账号开启了二次验证（短信/设备验证）。请在学习通安全中心关闭登录保护，或浏览器登录后导出 Cookie 使用 `--use-cookies`。

**章节测验分数很低？**
早期版本存在选项乱序的映射问题（即终端中显示的选项字母 ≠ 提交时提交的选项字母），在新版本中已修复。若旧成绩未刷新，用 `--redo-finished` 重做该测验。

**作业提示 enc 已失效？**
作业列表需要一个由提交响应下发的 enc。用 `--seed <任意作业链接> --submit` 引导一次，脚本会按账号缓存。

**Ctrl+C 后终端没反应？**
新版本会先结束所有子进程再退出；若仍异常，直接关闭窗口，再用 `accounts.bat run` 继续（已完成的章节会自动跳过）。

**网络中断？**
主程序和多账号执行器都会自动重试（最多 10 次，间隔 60s 起），恢复后继续，无需重开命令行。

**`.venv\Scripts\python.exe` 报“不是有效的应用程序”？**
文件被安全软件截断成 0 字节，运行 `fix_python.bat` 自动修复，并把项目目录加入杀软白名单。

## 赞助

> 如果觉得这个代码 repo 对你有帮助，可以赞赏一下最厉害的、提供最牛逼的逆向思路的原开发者，以及后续一直提供稳定更新的 collaborator ZemuZzz：

![截图](/images/reward.jpg)

<img width="1281" height="1919" alt="c649fff23c8f276b3b472b7803a33fef" src="https://github.com/user-attachments/assets/cd8a168a-869f-4223-af08-5e0a309efeec" />
