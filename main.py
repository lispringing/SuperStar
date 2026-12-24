# -*- coding: utf-8 -*-
import argparse
import configparser
import enum
import getpass
import json
import os
import sys
import threading
import time
import traceback
from concurrent.futures.thread import ThreadPoolExecutor
from dataclasses import dataclass, field
from queue import PriorityQueue
from threading import RLock
from typing import Any

from tqdm import tqdm

from api.answer import Tiku
from api.base import Chaoxing, Account, StudyResult
from api.exceptions import LoginError, InputFormatError
from api.logger import configure_console_logger, logger
from api.notification import Notification
from api.live import Live
from api.live_process import LiveProcessor

class ChapterResult(enum.Enum):
    SUCCESS=0,
    ERROR=1,
    NOT_OPEN=2,
    PENDING=3


def log_error(func):
    def wrapper(*args, **kwargs):
        try:
            func(*args, **kwargs)
        except BaseException as e:
            logger.error(f"Error in thread {threading.current_thread().name}: {e}")
            traceback.print_exception(type(e), e, e.__traceback__)
            raise

    return wrapper


def str_to_bool(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


PROFILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".run_profile.json")


def _load_profile():
    try:
        with open(PROFILE_PATH, encoding="utf8") as f:
            return json.load(f)
    except Exception:
        return {}


def _clear_profile():
    try:
        os.remove(PROFILE_PATH)
        print("已清除记住的账号和课程")
    except FileNotFoundError:
        print("本来就没有记住的账号")
    except Exception as e:
        print(f"清除失败: {e}")


def _save_profile(**kwargs):
    data = _load_profile()
    data.update({k: v for k, v in kwargs.items() if v not in (None, "")})
    try:
        with open(PROFILE_PATH, "w", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="Samueli924/chaoxing",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument("--use-cookies", action="store_true", help="使用cookies登录")

    parser.add_argument(
        "-c", "--config", type=str, default=None, help="使用配置文件运行程序"
    )
    parser.add_argument("-u", "--username", type=str, default=None, help="手机号账号")
    parser.add_argument("-p", "--password", type=str, default=None, help="登录密码")
    parser.add_argument(
        "-l", "--list", type=str, default=None, help="要学习的课程ID列表, 以 , 分隔"
    )
    parser.add_argument(
        "-s", "--speed", type=float, default=None, help="视频播放倍速 (默认1, 最大2)"
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=4, help="同时进行的章节数 (默认4, 如果一个章节有多个任务点，不会限制同时处理任务点的数量)"
    )

    parser.add_argument(
        "-v",
        "--verbose",
        "--debug",
        action="store_true",
        help="启用调试模式, 输出DEBUG级别日志",
    )
    parser.add_argument(
        "-a", "--notopen-action", type=str, default="retry", 
        choices=["retry", "ask", "continue"],
        help="遇到关闭任务点时的行为: retry-重试, ask-询问, continue-继续"
    )

    parser.add_argument("--auto-sign", action="store_true", help="自动签到")

    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="关闭答题缓存：每一题都重新问题库/模型，且结果不写入 cache.json",
    )

    parser.add_argument(
        "--redo-finished",
        action="store_true",
        help="强制重新处理平台标记为已完成的章节（用于补救保存但未提交的测验）",
    )

    parser.add_argument(
        "--reset",
        action="store_true",
        help="清除记住的账号和课程（.run_profile.json），重新交互选择",
    )

    parser.add_argument(
        "--skip-work",
        action="store_true",
        help="跳过章节测验/前测任务点，只做视频、文档等（测验不提交，章节可能保持未完成）",
    )

    # 在解析之前捕获 -h 的行为
    if len(sys.argv) == 2 and sys.argv[1] in {"-h", "--help"}:
        parser.print_help()
        sys.exit(0)

    return parser.parse_args()


def load_config_from_file(config_path):
    """从配置文件加载设置"""
    config = configparser.ConfigParser()
    config.read(config_path, encoding="utf8")
    
    common_config: dict[str, Any] = {}
    tiku_config: dict[str, Any] = {}
    notification_config: dict[str, Any] = {}
    
    # 检查并读取common节
    if config.has_section("common"):
        common_config = dict(config.items("common"))
        # 处理course_list，将字符串转换为列表
        if "course_list" in common_config and common_config["course_list"]:
            common_config["course_list"] = [item.strip() for item in common_config["course_list"].split(",") if item.strip()]
        # 处理speed，将字符串转换为浮点数
        if "speed" in common_config:
            common_config["speed"] = float(common_config["speed"])
        if "jobs" in common_config:
            common_config["jobs"] = int(common_config["jobs"])
        # 处理notopen_action，设置默认值为retry
        if "notopen_action" not in common_config:
            common_config["notopen_action"] = "retry"
        if "use_cookies" in common_config:
            common_config["use_cookies"] = str_to_bool(common_config["use_cookies"])
        if "username" in common_config and common_config["username"] is not None:
            common_config["username"] = common_config["username"].strip()
        if "password" in common_config and common_config["password"] is not None:
            common_config["password"] = common_config["password"].strip()
        if "verbose" in common_config:
            common_config["verbose"] = str_to_bool(common_config["verbose"])
        if "redo_finished" in common_config:
            common_config["redo_finished"] = str_to_bool(common_config["redo_finished"])
        if "no_cache" in common_config:
            common_config["no_cache"] = str_to_bool(common_config["no_cache"])
        if "skip_work" in common_config:
            common_config["skip_work"] = str_to_bool(common_config["skip_work"])

    # 检查并读取tiku节
    if config.has_section("tiku"):
        tiku_config = dict(config.items("tiku"))
        # 处理数值类型转换
        for key in ["delay", "cover_rate"]:
            if key in tiku_config:
                tiku_config[key] = float(tiku_config[key])

    # 检查并读取notification节
    if config.has_section("notification"):
        notification_config = dict(config.items("notification"))
    
    return common_config, tiku_config, notification_config


def build_config_from_args(args):
    """从命令行参数构建配置（未传的参数沿用上次交互选择）"""
    profile = {} if args.reset else _load_profile()
    if args.list:
        course_list = [item.strip() for item in args.list.split(",") if item.strip()]
    else:
        course_list = profile.get("courses") or None
    common_config = {
        "use_cookies": args.use_cookies,
        "username": args.username or profile.get("username"),
        "password": args.password,
        "course_list": course_list,
        "speed": args.speed if args.speed is not None else profile.get("speed", 1.0),
        "jobs": args.jobs,
        "notopen_action": args.notopen_action if args.notopen_action else "retry",
        "verbose": args.verbose,
        "redo_finished": args.redo_finished,
        "no_cache": args.no_cache,
        "skip_work": args.skip_work,
        "_explicit_courses": bool(args.list),
        "_explicit_user": bool(args.username),
    }
    return common_config, {}, {}


def init_config():
    """初始化配置"""
    args = parse_args()

    if args.config:
        common_config, tiku_config, notification_config = load_config_from_file(args.config)
        if args.verbose:
            common_config["verbose"] = True
        common_config["_explicit_courses"] = bool(common_config.get("course_list"))
        common_config["_explicit_user"] = bool(common_config.get("username"))
        return common_config, tiku_config, notification_config
    else:
        return build_config_from_args(args)



def _resolve_username(common_config, use_cookies=False):
    """交互确认账号：显示上次手机号，回车沿用，输入新号码切换账号"""
    username = common_config.get("username") or ""
    saved = _load_profile().get("username") or ""
    can_prompt = (not use_cookies and not common_config.get("_explicit_user")
                  and os.environ.get("SUPERSTAR_NONINTERACTIVE") != "1"
                  and sys.stdin.isatty())
    if can_prompt:
        default = username or saved
        tip = (f"手机号 [上次: {default}]（回车沿用，输入新号码切换）: "
               if default else "手机号: ")
        raw = input(tip).strip()
        if raw:
            username = raw
        elif default:
            username = default
        while not username:
            username = input("手机号不能为空，请重新输入: ").strip()
        if saved and username != saved:
            _save_profile(courses=[])
            common_config["course_list"] = None
            common_config["_explicit_courses"] = False
            common_config["password"] = ""
            print(f"已切换账号：{saved} -> {username}，课程需要重新选择，密码请重新输入")
    if username:
        _save_profile(username=username)
    return username


def _resolve_password(common_config, use_cookies=False):
    """交互输入密码（不回显）；-p 已提供则直接使用"""
    password = common_config.get("password", "")
    if not password and not use_cookies:
        try:
            password = getpass.getpass("密码（输入不回显）: ")
        except Exception:
            try:
                password = input("密码: ")
            except Exception:
                password = ""
        common_config["password"] = password
    if not password and not use_cookies:
        raise InputFormatError("未提供密码，且当前不是交互终端；请用 -p 指定密码")
    return password


def init_chaoxing(common_config, tiku_config):
    """初始化超星实例"""
    use_cookies = common_config.get("use_cookies", False)
    username = _resolve_username(common_config, use_cookies)
    password = common_config.get("password", "")
    if not username and not use_cookies:
        raise InputFormatError("未提供账号，且当前不是交互终端；请用 -u 指定手机号")
    password = _resolve_password(common_config, use_cookies)
    common_config["username"] = username
    
    account = Account(username, password)
    
    # 设置题库
    tiku = Tiku()
    tiku.config_set(tiku_config)  # 载入配置
    tiku = tiku.get_tiku_from_config()  # 载入题库
    tiku.init_tiku()  # 初始化题库
    if common_config.get("no_cache"):
        tiku.USE_CACHE = False
        logger.warning("已关闭答题缓存（--no-cache）：每题都会重新查询，结果不写入 cache.json")
    
    # 获取查询延迟设置
    
    # 检查大模型连接（如果使用的是大模型题库）
    # 根据配置文件中的 provider 判断是否为大模型题库
    provider = tiku_config.get('provider', '')
    provider_list = [name.strip() for name in provider.split(',') if name.strip()]
    if any(name in ['AI', 'SiliconFlow'] for name in provider_list):
        check_connection = tiku_config.get('check_llm_connection', 'true').lower() == 'true'
        if check_connection:
            logger.info(f'正在验证大模型配置 (provider={provider})...')
            if not tiku.check_llm_connection():
                logger.error('大模型连接检查失败')
                choice = input('大模型连接检查失败，无法准确答题，是否继续运行？(Y/n): ').strip().lower()
                # 直接回车默认继续运行
                if choice not in ('', 'y', 'yes'):
                    raise RuntimeError('用户取消运行')
                logger.info('用户选择继续运行...')

    query_delay = tiku_config.get("delay", 0)
    
    # 实例化超星API
    chaoxing = Chaoxing(account=account, tiku=tiku, query_delay=query_delay)
    # 强制重做已完成章节（补救“已保存未提交”的测验）
    chaoxing.force_redo = bool(common_config.get("redo_finished", False))
    chaoxing.skip_work = bool(common_config.get("skip_work", False))
    if chaoxing.skip_work:
        logger.warning("已开启 --skip-work：章节测验/前测任务点将全部跳过，只做视频、文档等")
    if chaoxing.force_redo:
        logger.warning("已开启 --redo-finished：平台标记为已完成的章节也会重新处理")
    
    return chaoxing

def process_job(chaoxing: Chaoxing, course: dict, job: dict, job_info: dict, speed: float) -> StudyResult:
    """处理单个任务点"""
    # 视频任务
    if job["type"] == "video":
        logger.trace(f"识别到视频任务, 任务章节: {course['title']} 任务ID: {job['jobid']}")
        # 超星的接口没有返回当前任务是否为Audio音频任务
        video_result = chaoxing.study_video(
            course, job, job_info, _speed=speed, _type="Video"
        )
        if video_result.is_failure():
            logger.warning("当前任务非视频任务, 正在尝试音频任务解码")
            video_result = chaoxing.study_video(
                course, job, job_info, _speed=speed, _type="Audio")
        if video_result.is_failure():
            logger.warning(
                f"出现异常任务 -> 任务章节: {course['title']} 任务ID: {job['jobid']}, 已跳过"
            )
        return video_result
    # 文档任务
    elif job["type"] == "document":
        logger.trace(f"识别到文档任务, 任务章节: {course['title']} 任务ID: {job['jobid']}")
        return chaoxing.study_document(course, job)
    # 测验任务
    elif job["type"] == "workid":
        logger.trace(f"识别到章节检测任务, 任务章节: {course['title']}")
        return chaoxing.study_work(course, job, job_info)
    # 阅读任务
    elif job["type"] == "read":
        logger.trace(f"识别到阅读任务, 任务章节: {course['title']}")
        return chaoxing.study_read(course, job, job_info)
    # 直播任务
    elif job["type"] == "live":
        logger.trace(f"识别到直播任务, 任务章节: {course['title']} 任务ID: {job['jobid']}")
        try:
            # 准备直播所需参数
            defaults = {
                "userid": chaoxing.get_uid(),
                "clazzId": course.get("clazzId"),
                "knowledgeid": job_info.get("knowledgeid")
            }
            
            # 创建直播对象
            live = Live(
                attachment=job,
                defaults=defaults,
                course_id=course.get("courseId")
            )
            
            # 启动直播处理线程
            thread = threading.Thread(
                target=LiveProcessor.run_live,
                args=(live, speed),
                daemon=True
            )
            thread.start()
            thread.join()  # 等待直播处理完成
            return StudyResult.SUCCESS
        except Exception as e:
            logger.error(f"处理直播任务时出错: {str(e)}")
            return StudyResult.ERROR

    logger.error(f"未知任务类型: {job['type']}")
    return StudyResult.ERROR


@dataclass(order=True)
class ChapterTask:
    index: int
    point: dict[str, Any] = field(compare=False)
    result: ChapterResult = field(default=ChapterResult.PENDING, compare=False)
    tries: int = field(default=0, compare=False)

class JobProcessor:
    STOP_POINT = {"__stop__": True}

    def __init__(self, chaoxing: Chaoxing, course: dict[str, Any], tasks: list[ChapterTask],
                 config: dict[str, Any], progress_ctx: dict | None = None):
        if "jobs" not in config or not config["jobs"]:
            config["jobs"] = 4
        
        self.chaoxing = chaoxing
        self.course = course
        self.speed = config["speed"]
        self.max_tries = 5
        self.tasks = tasks
        self.failed_tasks: list[ChapterTask] = []
        self.task_queue: PriorityQueue[ChapterTask] = PriorityQueue()
        self.retry_queue: PriorityQueue[ChapterTask] = PriorityQueue()
        self.wait_queue: PriorityQueue[ChapterTask] = PriorityQueue()
        self.threads: list[threading.Thread] = []
        self.retry_worker: threading.Thread | None = None
        self.worker_num = config["jobs"]
        self.config = config
        self.total = len(tasks)
        self.done = 0
        self._progress_lock = threading.Lock()
        self.progress_ctx = progress_ctx or {}

    def _stop_task(self) -> ChapterTask:
        return ChapterTask(index=sys.maxsize, point=self.STOP_POINT)

    @staticmethod
    def _is_stop_task(task: ChapterTask) -> bool:
        return task.point.get("__stop__") is True

    def _progress_line(self, done):
        c = self.progress_ctx
        return (f"PROGRESS course={done}/{self.total} "
                f"overall={c.get('overall_base', 0) + done}/{c.get('overall_total', self.total)} "
                f"course_no={c.get('idx', 1)}/{c.get('count', 1)} "
                f"course_name={c.get('title', '')}")

    def run(self):
        logger.info(self._progress_line(0))
        for task in self.tasks:
            self.task_queue.put(task)

        for i in range(self.worker_num):
            thread = threading.Thread(target=self.worker_thread, daemon=True)
            self.threads.append(thread)
            thread.start()

        self.retry_worker = threading.Thread(target=self.retry_thread, daemon=True)
        self.retry_worker.start()

        self.task_queue.join()

        self.retry_queue.put(self._stop_task())
        for _ in self.threads:
            self.task_queue.put(self._stop_task())

        for thread in self.threads:
            thread.join()
        if self.retry_worker:
            self.retry_worker.join()

        return self.done


    @log_error
    def worker_thread(self):
        tqdm.set_lock(tqdm.get_lock())
        while True:
            task = self.task_queue.get()
            if self._is_stop_task(task):
                self.task_queue.task_done()
                logger.debug("Queue worker stopped")
                return

            task.result = process_chapter(self.chaoxing, self.course, task.point, self.speed)

            match task.result:
                case ChapterResult.SUCCESS:
                    logger.debug("Task success: {}", task.point["title"])
                    with self._progress_lock:
                        self.done += 1
                        _done, _total = self.done, self.total
                    logger.info(self._progress_line(_done))
                    self.task_queue.task_done()
                    logger.debug(f"unfinished task: {self.task_queue.unfinished_tasks}")

                case ChapterResult.NOT_OPEN:
                    if self.config["notopen_action"] == "continue":
                        logger.warning("章节未开启: {}, 正在跳过", task.point["title"])
                        self.task_queue.task_done()
                        continue

                    task.tries += 1
                    if task.tries >= self.max_tries:
                        logger.error(
                            "章节未开启: {} 可能由于上一章节的章节检测未完成, 也可能由于该章节因为时效已关闭，"
                            "请手动检查完成并提交再重试。或者在配置中配置(自动跳过关闭章节/开启题库并启用提交)"
                        , task.point["title"])
                        self.task_queue.task_done()
                        continue

                    # self.wait_queue.put(task)
                    self.retry_queue.put(task)

                case ChapterResult.ERROR:
                    task.tries += 1
                    logger.warning("Retrying task {} ({}/{} attempts)", task.point["title"], task.tries,
                                   self.max_tries)
                    if task.tries >= self.max_tries:
                        logger.error("Max retries reached for task: {}", task.point["title"])
                        self.failed_tasks.append(task)
                        self.task_queue.task_done()
                        continue
                    self.retry_queue.put(task)

                case _:
                    logger.error("Invalid task state {} for task {}", task.result, task.point["title"])
                    self.failed_tasks.append(task)
                    self.task_queue.task_done()

    @log_error
    def retry_thread(self):
        while True:
            task = self.retry_queue.get()
            if self._is_stop_task(task):
                self.retry_queue.task_done()
                return
            self.task_queue.put(task)
            # task_done is not called when a task failed and needs to be retried so if is reinserted into the queue,
            # the task num will increase by one and become more than the real task number
            self.task_queue.task_done()
            self.retry_queue.task_done()
            time.sleep(1) # TODO: Replace with a configurable wait time


def process_chapter(chaoxing: Chaoxing, course:dict[str, Any], point:dict[str, Any], speed:float) -> ChapterResult:
    """处理单个章节"""
    logger.info(f'当前章节: {point["title"]}')
    if point["has_finished"] and not getattr(chaoxing, "force_redo", False):
        logger.info(f'章节：{point["title"]} 已完成所有任务点')
        return ChapterResult.SUCCESS
    
    # 随机等待，避免请求过快
    chaoxing.rate_limiter.limit_rate(random_time=True,random_min=0, random_max=0.2)
    
    # 获取当前章节的所有任务点
    job_info = None
    jobs, job_info = chaoxing.get_job_list(course, point)

    # 发现未开放章节, 根据配置处理
    if job_info.get("notOpen", False):
        return ChapterResult.NOT_OPEN

    # 只刷视频/文档：跳过所有章节测验任务点
    if getattr(chaoxing, "skip_work", False):
        _work_count = sum(1 for j in jobs if j.get("type") == "workid")
        if _work_count:
            jobs = [j for j in jobs if j.get("type") != "workid"]
            logger.info(f'章节：{point["title"]} 按要求跳过 {_work_count} 个测验任务点')

    # 强制重做模式：已完成的章节只处理测验（workid），不重看视频/文档
    if getattr(chaoxing, "force_redo", False) and point["has_finished"]:
        work_jobs = [j for j in jobs if j.get("type") == "workid"]
        if not work_jobs:
            logger.info(f'章节：{point["title"]} 没有测验任务，跳过')
            return ChapterResult.SUCCESS
        logger.info(f'章节：{point["title"]} 发现 {len(work_jobs)} 个测验任务，开始重做')
        jobs = work_jobs

    # 已经默认处理空任务，此处不需要判断
    if not jobs:
        pass

    def _run_jobs(job_list, info):
        results = []
        with ThreadPoolExecutor(max_workers=5) as executor:
            for result in executor.map(
                    lambda job: process_job(chaoxing, course, job, info, speed), job_list):
                results.append(result)
        return results

    # 有些章节的测验要等视频/文档完成后才会出现在任务点列表里，
    # 所以做完第一轮后再拉一次，补做新出现的任务（常见于章节前测）。
    processed = set()
    current = jobs
    for _round in range(2):
        pending = [j for j in current if j.get("jobid") not in processed]
        if not pending:
            break
        if _round > 0:
            time.sleep(3)
        results = _run_jobs(pending, job_info)
        processed.update(j.get("jobid") for j in pending)
        if any(r.is_failure() for r in results):
            return ChapterResult.ERROR

        _had_media = any(j.get("type") in ("video", "document") for j in current)
        _had_work = any(j.get("type") == "workid" for j in current)
        if _round == 0 and _had_media and not _had_work:
            try:
                current, job_info = chaoxing.get_job_list(course, point)
            except Exception as e:
                logger.warning(f"重新读取任务点失败: {e}")
                break
            if job_info.get("notOpen", False):
                return ChapterResult.NOT_OPEN
        else:
            break

    return ChapterResult.SUCCESS



def process_course(chaoxing: Chaoxing, course:dict[str, Any], config: dict,
                   points=None, progress_ctx=None):
    """处理单个课程"""
    logger.info(f"开始学习课程: {course['title']}")

    # 获取当前课程的所有章节（已预读则直接复用）
    if points is None:
        point_list = chaoxing.get_course_point(
            course["courseId"], course["clazzId"], course["cpi"]
        )
        points = point_list["points"]

    # 为了支持课程任务回滚, 采用下标方式遍历任务点

    _old_format_sizeof = tqdm.format_sizeof
    tqdm.format_sizeof = format_time
    tqdm.set_lock(RLock())

    tasks=[]

    for i, point in enumerate(points):
        task = ChapterTask(point=point, index=i)
        tasks.append(task)
    p = JobProcessor(chaoxing, course, tasks, config, progress_ctx=progress_ctx)
    done = p.run()


    tqdm.format_sizeof = _old_format_sizeof
    return done

def filter_courses(all_course, course_list, allow_change=True):
    """过滤要学习的课程；交互模式下可沿用或修改上次选择"""
    _interactive = (allow_change and sys.stdin.isatty()
                    and not os.environ.get("SUPERSTAR_NONINTERACTIVE"))
    if _interactive:
        _current = {str(c) for c in (course_list or [])}
        print("=" * 12 + " 课程列表 " + "=" * 12)
        for _idx, _course in enumerate(all_course, 1):
            _mark = "   <- 当前" if _course["courseId"] in _current else ""
            print(f"  {_idx}) {_course['title']}   [{_course['courseId']}]{_mark}")
        print("=" * 30)
        if _current:
            print("直接回车=沿用上次；输入序号/课程ID=重新选择；输入 a=全部")
        else:
            print("输入序号（可多选，如 1,3）或课程ID；回车=全部")
        _raw = input("选择: ").strip()
        if _raw.lower() == "a":
            course_list = []
        elif _raw:
            _picked = []
            for _token in _raw.replace("，", ",").split(","):
                _token = _token.strip()
                if not _token:
                    continue
                if _token.isdigit() and len(_token) <= 2 and 1 <= int(_token) <= len(all_course):
                    _picked.append(all_course[int(_token) - 1]["courseId"])
                else:
                    _picked.append(_token)
            course_list = _picked
    elif not course_list:
        logger.warning("未指定课程ID，将学习全部课程")
        return all_course
    course_list = [str(course_id).strip() for course_id in course_list if str(course_id).strip()]
    if not course_list:
        logger.warning("未指定课程ID，将学习全部课程")
        return all_course

    # 筛选需要学习的课程
    course_task = []
    course_ids = []
    for course in all_course:
        if course["courseId"] in course_list and course["courseId"] not in course_ids:
            course_task.append(course)
            course_ids.append(course["courseId"])
    
    if not course_task:
        raise InputFormatError(f"未找到指定课程ID: {', '.join(course_list)}")
    
    return course_task


def format_time(num, suffix='', divisor=''):
    total_time = round(num)
    sec = total_time % 60
    mins = (total_time % 3600) // 60
    hrs = total_time // 3600

    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{sec:02d}"

    return f"{mins:02d}:{sec:02d}"


def main():
    """主程序入口"""
    try:
        # 初始化配置
        common_config, tiku_config, notification_config = init_config()
        configure_console_logger("DEBUG" if common_config.get("verbose", False) else "INFO")
        
        # 强制播放按照配置文件调节
        common_config["speed"] = min(2.0, max(1.0, common_config.get("speed", 1.0)))
        common_config["notopen_action"] = common_config.get("notopen_action", "retry")
        
        # 初始化超星实例
        chaoxing = init_chaoxing(common_config, tiku_config)
        
        # 设置外部通知
        notification = Notification()
        notification.config_set(notification_config)
        notification = notification.get_notification_from_config()
        notification.init_notification()
        
        # 检查当前登录状态
        _login_state = chaoxing.login(login_with_cookies=common_config.get("use_cookies", False))
        if not _login_state["status"]:
            raise LoginError(_login_state["msg"])
        
        # 获取所有的课程列表
        all_course = chaoxing.get_course_list()
        
        # 过滤要学习的课程
        course_task = filter_courses(all_course, common_config.get("course_list"),
                                     allow_change=not common_config.get("_explicit_courses", False))
        _save_profile(username=common_config.get("username", ""),
                      courses=[c["courseId"] for c in course_task],
                      speed=common_config.get("speed", 1.0))
        
        # 开始学习
        logger.info(f"课程列表过滤完毕, 当前课程任务数量: {len(course_task)}")
        # 预读每门课的章节数，用于"账号总进度 + 课程进度"
        _prefetched = []
        _total_all = 0
        for _c in course_task:
            try:
                _pts = chaoxing.get_course_point(_c["courseId"], _c["clazzId"], _c["cpi"])["points"]
            except Exception as _e:
                logger.warning(f"预读课程章节失败（稍后重试）: {_e}")
                _pts = []
            _prefetched.append(_pts)
            _total_all += len(_pts)
        logger.info(f"账号总章节数: {_total_all}（{len(course_task)} 门课）")

        _done_all = 0
        for _ci, course in enumerate(course_task):
            _ctx = {
                "idx": _ci + 1,
                "count": len(course_task),
                "title": course["title"],
                "overall_base": _done_all,
                "overall_total": _total_all,
            }
            _retries = 0
            _course_done = 0
            while True:
                try:
                    _course_done = process_course(chaoxing, course, common_config,
                                                  points=(_prefetched[_ci] or None),
                                                  progress_ctx=_ctx) or 0
                    break
                except Exception as _e:
                    _err = f"{type(_e).__name__}: {_e}"
                    _network = any(k in _err for k in (
                        "ConnectionError", "Max retries exceeded", "Failed to establish",
                        "Timeout", "ProxyError", "SSLError", "Connection aborted",
                        "RemoteDisconnected", "Network is unreachable", "MaxRetryExceeded"))
                    if not _network or _retries >= 10:
                        raise
                    _retries += 1
                    _wait = min(300, 30 * _retries)
                    logger.warning(f"网络异常，{_wait}s 后自动重试（{_retries}/10）：{_err[:120]}")
                    time.sleep(_wait)
            _done_all += _course_done
        
        logger.info("所有课程学习任务已完成")
        notification.send("chaoxing : 所有课程学习任务已完成")
        
    except SystemExit as e:
        if e.code != 0:
            logger.error(f"错误: 程序异常退出, 返回码: {e.code}")
        sys.exit(e.code)
    except KeyboardInterrupt as e:
        logger.error(f"错误: 程序被用户手动中断, {e}")
    except BaseException as e:
        logger.error(f"错误: {type(e).__name__}: {e}")
        logger.error(traceback.format_exc())
        try:
            notification.send(f"chaoxing : 出现错误 {type(e).__name__}: {e}\n{traceback.format_exc()}")
        except Exception:
            pass  # 如果通知发送失败，忽略异常
        raise e


if __name__ == "__main__":
    main()
