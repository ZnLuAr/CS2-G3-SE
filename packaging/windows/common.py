"""Windows 打包脚本共用的路径、提交与版本信息读取和子进程工具。

路径约定：本文件位于 <仓库>/packaging/windows/。产物写到 <仓库>/dist/，其中 dist/release/ 是发布目录，只放随
发布包分发的文件（单文件 exe、目录形态的 zip 压缩包和三个构建信息文件）；构建虚拟环境、生成的 spec、
版本文件、构建记录、日志和冒烟目录这些中间文件写在 <仓库>/build/windows/ 下。两个目录都被 .gitignore 忽略。

各脚本把自己的目录加进 sys.path 后按文件名互相导入（import common），不按 packaging.windows.xxx 导入：
目录名 packaging 与 PyInstaller 依赖的同名第三方包重名，按包名导入时解析到的是那个第三方包。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

PACKAGING_DIR = Path(__file__).resolve().parent
REPO = PACKAGING_DIR.parents[1]
BUILD_ROOT = REPO / "build" / "windows"
VENV = BUILD_ROOT / "venv"
VENV_PY = VENV / "Scripts" / "python.exe"
DIST = REPO / "dist"
# 发布目录：持续集成上传和 Release 附件用的就是它的全部内容，文件都在同一层。
RELEASE = DIST / "release"
WORK = BUILD_ROOT / "work"
SPEC_DIR = BUILD_ROOT / "spec"
LOGS = BUILD_ROOT / "logs"
GEN = BUILD_ROOT / "gen"
LAUNCHERS = PACKAGING_DIR / "launchers"
CONSTRAINTS = PACKAGING_DIR / "constraints.txt"
RUNTIME_REQUIREMENTS = REPO / "requirements" / "all.txt"

# 构建虚拟环境用的解释器版本；PyInstaller 的产物绑定构建时的 Python 版本。
PYTHON_VERSION = (3, 13)
COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")
# 发布标签的写法：v 加 1 到 4 段数字，例如 v1.0.0；版本号去掉开头的 v。
TAG_PATTERN = re.compile(r"v([0-9]+(?:\.[0-9]+){0,3})")
# 没有标签也没有 --version 时用的版本号，与 src/web/main.py 里 FastAPI(title=..., version="1.0.0") 一致。
DEFAULT_PRODUCT_VERSION = "1.0.0"
# Windows 的固定版本信息里版本号的四段各占 16 位，超过 65535 的部分在写进 exe 时被丢弃。
MAX_VERSION_PART = 0xFFFF
# 提交短号是完整提交号开头的 8 位，写进校验和文件和镜像包的文件名：发布页上一眼能看出产物基于哪次提交。
SHORT_COMMIT_LENGTH = 8

# 退出码：2 是参数或构建前提不满足，3 是工作树有未提交的改动。
EXIT_BAD_PRECONDITION = 2
EXIT_DIRTY_TREE = 3


class BuildInfoError(Exception):
    """提交号、版本号或构建前提不满足；异常文本是给人看的说明。"""


def version_tuple(product_version: str) -> tuple[int, int, int, int]:
    """把 1.2.3 这样的版本号变成 Windows 版本资源要的四段整数元组，缺的段补 0；每段不超过 65535。"""
    parts = product_version.strip().split(".")
    if not 1 <= len(parts) <= 4 or not all(re.fullmatch(r"[0-9]+", part) for part in parts):
        raise ValueError(f"版本号只能由 1 到 4 段非负整数组成：{product_version}")
    if any(int(part) > MAX_VERSION_PART for part in parts):
        raise ValueError(f"版本号的每一段不能超过 {MAX_VERSION_PART}：{product_version}")
    numbers = [int(part) for part in parts]
    padded = (numbers + [0, 0, 0, 0])[:4]
    return padded[0], padded[1], padded[2], padded[3]


def parse_version_tag(name: str) -> str | None:
    """标签名形如 v1.2.3 时返回版本号 1.2.3，其余返回 None。"""
    match = TAG_PATTERN.fullmatch(name)
    return match.group(1) if match else None


def short_commit(commit: str) -> str:
    """完整提交号开头的 SHORT_COMMIT_LENGTH 位。"""
    return commit[:SHORT_COMMIT_LENGTH]


def checksum_file_name(commit: str) -> str:
    """发布目录里校验和文件的文件名：SHA256SUMS-<提交短号>.txt，例如 SHA256SUMS-01234567.txt。"""
    return f"SHA256SUMS-{short_commit(commit)}.txt"


def _git(*args: str) -> str | None:
    """在仓库根目录执行 git 并返回去掉首尾空白的输出；没有 git 或命令失败时返回 None。"""
    try:
        completed = subprocess.run(
            ["git", "-C", str(REPO), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except OSError:
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def in_git_checkout() -> bool:
    """仓库根目录本身是一个 Git 工作树的根目录时为 True。

    从 Git 导出的源码目录没有 .git。这样的目录即使放在别的仓库里面，也不算 Git 检出：那个仓库的提交
    与这里的源码没有对应关系，提交号要由 --commit 或环境变量 GITHUB_SHA 给出。
    """
    top_level = _git("rev-parse", "--show-toplevel")
    return top_level is not None and Path(top_level).resolve() == REPO


def git_head() -> str | None:
    """Git 检出的 HEAD 的完整提交号，由 git 直接给出；不是 Git 检出时返回 None。"""
    return _git("rev-parse", "HEAD") if in_git_checkout() else None


def tracked_tree_dirty() -> bool | None:
    """Git 检出里有未提交的改动（含未跟踪的文件）时为 True；被忽略的目录不算。不是 Git 检出时返回 None。

    未跟踪的文件按 Git 的默认口径列出，不受本机配置 status.showUntrackedFiles 的影响；git 执行失败时
    无法判断，按构建前提不满足处理，不当作干净的树。
    """
    if not in_git_checkout():
        return None
    output = _git("status", "--porcelain", "--untracked-files=normal")
    if output is None:
        raise BuildInfoError("无法确认工作树有没有未提交的改动：git status 执行失败。")
    return bool(output)


def version_tags_at_head() -> list[str]:
    """HEAD 上的发布标签（v 加数字），按版本号从低到高排列；不是 Git 检出时是空列表。

    段数或大小不合要求的标签（例如某一段超过 65535）取不出版本号，不参与排列。
    """
    output = _git("tag", "--points-at", "HEAD") if in_git_checkout() else None
    tagged: list[tuple[tuple[int, int, int, int], str]] = []
    for tag in (output or "").splitlines():
        tagged_version = parse_version_tag(tag)
        if tagged_version:
            try:
                tagged.append((version_tuple(tagged_version), tag))
            except ValueError:
                continue
    return [tag for _, tag in sorted(tagged)]


def commit_subject(commit: str) -> str | None:
    """提交说明的第一行；查不到这个提交时返回 None。"""
    return _git("show", "-s", "--format=%s", commit)


def commit_time_utc(commit: str) -> datetime | None:
    """提交时间（世界时）；查不到这个提交时返回 None。"""
    stamp = _git("show", "-s", "--format=%cI", commit)
    if not stamp:
        return None
    return datetime.fromisoformat(stamp).astimezone(timezone.utc)


@dataclass(frozen=True)
class BuildContext:
    """一次构建对应的提交、版本和源码状态，各步骤脚本共用同一份。"""

    commit: str
    version: str
    tag: str | None
    version_source: str
    tracked_tree_dirty: bool | None
    git_checkout: bool

    @property
    def tree_state(self) -> str:
        """源码与提交的对应关系，写进构建信息文件。"""
        if not self.git_checkout:
            return (
                "源码目录不是 Git 检出：提交号由 --commit 或环境变量 GITHUB_SHA 给出，"
                "这里无法核对源码与该提交是否一致。"
            )
        if self.tracked_tree_dirty:
            return "构建时工作树有未提交的改动，产物与上面的提交不对应。"
        return "构建时工作树没有未提交的改动，产物对应该提交。"


def resolve_context(version: str | None = None, commit: str | None = None) -> BuildContext:
    """确定本次构建的提交号和版本号。

    提交号：--commit 给出的；没给时取 Git 检出的 HEAD；两者都没有时取环境变量 GITHUB_SHA（导出的源码
    目录没有 .git，由调用方传入；持续集成 runner 自动设置它）。--commit、HEAD、GITHUB_SHA 三者中出现的
    任意两个必须相同，构建信息只指向一个提交。
    版本号：--version 给出的；没给时取构建所在的标签：GITHUB_REF_TYPE 为 tag 时是 GITHUB_REF_NAME，
    否则取 HEAD 上 v 开头标签里版本最高的一个；都没有时是 DEFAULT_PRODUCT_VERSION。
    """
    checkout = in_git_checkout()
    head = git_head() if checkout else None
    env_commit = os.environ.get("GITHUB_SHA", "").strip().lower() or None

    if commit is not None:
        commit = commit.strip().lower()
        if not COMMIT_PATTERN.fullmatch(commit):
            raise BuildInfoError(f"--commit 要给 40 位十六进制的完整提交号，收到：{commit!r}")
        if head is not None and head != commit:
            raise BuildInfoError(
                f"--commit 给出的提交（{commit}）与这里检出的 HEAD（{head}）不同；"
                "构建的是检出的源码，两者必须相同。"
            )
        resolved_commit = commit
    else:
        resolved_commit = head or env_commit
    if resolved_commit is None:
        raise BuildInfoError(
            "无法确定构建提交：这里不是 Git 检出，用 --commit 给出 40 位提交号，或设置环境变量 GITHUB_SHA。"
        )
    if not COMMIT_PATTERN.fullmatch(resolved_commit):
        raise BuildInfoError(f"环境变量 GITHUB_SHA 不是 40 位十六进制的提交号，收到：{resolved_commit!r}")
    if env_commit is not None and env_commit != resolved_commit:
        raise BuildInfoError(f"环境变量 GITHUB_SHA（{env_commit}）与构建提交（{resolved_commit}）不同。")

    known_tag = (
        os.environ.get("GITHUB_REF_NAME", "").strip()
        if os.environ.get("GITHUB_REF_TYPE", "").strip() == "tag" else None
    )
    if known_tag is None and checkout:
        tags = version_tags_at_head()
        known_tag = tags[-1] if tags else None
    tag_version = parse_version_tag(known_tag) if known_tag else None
    if tag_version is not None:
        try:
            version_tuple(tag_version)
        except ValueError as error:
            raise BuildInfoError(f"标签 {known_tag} 对应的版本号无效：{error}") from None
    if version is None:
        if known_tag is not None and tag_version is None:
            raise BuildInfoError(f"标签名要形如 v1.2.3（v 加 1 到 4 段数字），收到：{known_tag!r}")
        resolved_version = tag_version or DEFAULT_PRODUCT_VERSION
        source = "标签" if known_tag else "默认值（构建提交上没有 v 开头的版本标签）"
    else:
        resolved_version = version.strip()
        try:
            version_tuple(resolved_version)
        except ValueError as error:
            raise BuildInfoError(f"--version 给的版本号无效：{error}") from None
        if tag_version is not None and tag_version != resolved_version:
            raise BuildInfoError(
                f"标签 {known_tag} 对应的版本号是 {tag_version}，与 --version 给出的 {resolved_version} 不同。"
            )
        source = "--version"
    return BuildContext(
        commit=resolved_commit,
        version=resolved_version,
        tag=known_tag if tag_version else None,
        version_source=source,
        tracked_tree_dirty=tracked_tree_dirty(),
        git_checkout=checkout,
    )


def context_or_exit(version: str | None = None, commit: str | None = None) -> BuildContext:
    """resolve_context 的命令行入口形式：前提不满足时把说明写到标准错误并结束进程。"""
    try:
        context = resolve_context(version, commit)
    except BuildInfoError as error:
        print(f"构建前提不满足：{error}", file=sys.stderr)
        raise SystemExit(EXIT_BAD_PRECONDITION) from None
    if context.tracked_tree_dirty:
        print("工作树有未提交的改动，构建信息无法对应到提交；先提交或还原后再构建。", file=sys.stderr)
        raise SystemExit(EXIT_DIRTY_TREE)
    return context


def builder_info() -> dict[str, object]:
    """这次构建由谁执行：持续集成运行（运行编号与地址）或本机。"""
    run_id = os.environ.get("GITHUB_RUN_ID", "").strip()
    if not run_id:
        return {"kind": "本机"}
    server_url = os.environ.get("GITHUB_SERVER_URL", "").rstrip("/")
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    return {
        "kind": "GitHub Actions",
        "run_id": run_id,
        "run_number": os.environ.get("GITHUB_RUN_NUMBER", "").strip(),
        "run_url": f"{server_url}/{repository}/actions/runs/{run_id}",
        "event": os.environ.get("GITHUB_EVENT_NAME", "").strip(),
        "ref": os.environ.get("GITHUB_REF", "").strip(),
    }


def read_requirements(path: Path = RUNTIME_REQUIREMENTS) -> list[str]:
    """读一个 requirements 文件，连同它用 -r 引用的其他文件，返回去掉注释和空行后的依赖声明列表。"""
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-r"):
            referenced = Path(line[2:].strip())
            lines.extend(read_requirements(referenced if referenced.is_absolute() else path.parent / referenced))
        else:
            lines.append(line)
    return lines


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_logged(
    command: list[str], log_path: Path, *, cwd: Path | None = None,
) -> tuple[int, float]:
    """运行命令，标准输出与错误合并写入日志；返回退出码与耗时秒数。"""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with log_path.open("wb") as log:
        completed = subprocess.run(
            command, cwd=str(cwd) if cwd else None,
            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        )
    return completed.returncode, time.perf_counter() - started


def append_record(record: dict[str, object]) -> None:
    """把一条构建记录追加为 JSON 行，供写构建信息文件时汇总。"""
    GEN.mkdir(parents=True, exist_ok=True)
    with (GEN / "build-records.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
