"""Windows 打包脚本（packaging/windows/）里不依赖 Windows 构建环境的单元测试。

覆盖版本号与标签的解析（含构建所在提交上的标签按版本号排序）、提交号与版本号的取值规则、requirements 与
约束文件的读取、版本资源文本的生成与读取、spec 的生成、构建方信息、解释器版本自检、入口名各处登记的一致性、
打包清单的排除规则、build.py 交给各步的命令、第 7 步汇总用到的核对函数与发布目录的重建、冒烟的环境变量、
用例判定、冒烟目录、子进程收尾与结果文件、发布目录的文件清单、文件名里的提交短号，以及发布构建工作流里的
文件名、标签核对与构建脚本是否一致。

不执行 git、不构建：读 Git 检出的函数用 monkeypatch 换成固定返回值，冒烟里查询进程和扫描解压目录的函数
也换成固定返回值。起子进程的用例有三处，都是用当前解释器执行 python -c，共四次：解释器版本自检一次，
已安装版本与约束文件的比较一次，冒烟的 run 一次用例里两次（一个超时被强制结束，一个正常结束）。
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path, PurePosixPath
import platform
import re
import sys
from unittest import mock

import pytest

PACKAGING_WINDOWS = Path(__file__).resolve().parents[2] / "packaging" / "windows"

# 这些脚本按文件名互相导入（目录名 packaging 与 PyInstaller 依赖的同名第三方包重名，不能按包名导入），
# 这里用同样的方式加载它们。
sys.path.insert(0, str(PACKAGING_WINDOWS))
import build
import build_exe
import check_version_files
import common
import create_venv
import inspect_bundle
import make_archives
import make_version_info
import smoke
import write_build_info

COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER_COMMIT = "89abcdef0123456789abcdef0123456789abcdef"


def build_context(**changes):
    values = dict(
        commit=COMMIT, version="1.0.0", tag=None, version_source="标签",
        tracked_tree_dirty=False, git_checkout=True,
    )
    return common.BuildContext(**{**values, **changes})


def release_records():
    """第 7 步拿到的产物记录与压缩包记录：4 个单文件 exe 里只列 1 个，另有一个目录形态和一个冒烟专用产物。"""
    artifacts = [
        {"entry": "cli", "form": "onefile", "path": "dist/onefile/gym-cli.exe",
         "exe_sha256": "a" * 64, "for_release": True},
        {"entry": "cli", "form": "onedir", "path": "dist/onedir/gym-cli",
         "exe_sha256": "b" * 64, "for_release": True},
        {"entry": "testtool", "form": "onefile", "path": "dist/onefile/gym-testtool.exe",
         "exe_sha256": "c" * 64, "for_release": False},
    ]
    zips = [{"path": "dist/zip/gym-cli-1.0.0-windows-x64.zip", "sha256": "d" * 64}]
    return artifacts, zips


@pytest.fixture(autouse=True)
def without_ci_environment(monkeypatch):
    """去掉持续集成 runner 设置的变量；需要它们的用例自己设置。"""
    for name in (
        "GITHUB_SHA", "GITHUB_REF_TYPE", "GITHUB_REF_NAME", "GITHUB_REF", "GITHUB_EVENT_NAME",
        "GITHUB_RUN_ID", "GITHUB_RUN_NUMBER", "GITHUB_SERVER_URL", "GITHUB_REPOSITORY",
    ):
        monkeypatch.delenv(name, raising=False)


def fake_git(monkeypatch, *, head: str | None = None, dirty: bool | None = None, tags: tuple[str, ...] = ()) -> None:
    """把读 Git 检出的函数换成固定返回值；head 为 None 表示这里不是 Git 检出。"""
    monkeypatch.setattr(common, "in_git_checkout", lambda: head is not None)
    monkeypatch.setattr(common, "git_head", lambda: head)
    monkeypatch.setattr(common, "tracked_tree_dirty", lambda: dirty)
    monkeypatch.setattr(common, "version_tags_at_head", lambda: list(tags))


class TestVersionParsing:
    @pytest.mark.parametrize(("text", "expected"), [
        ("1.2.3", (1, 2, 3, 0)), ("2", (2, 0, 0, 0)), ("1.2.3.4", (1, 2, 3, 4)), (" 10.20 ", (10, 20, 0, 0)),
    ])
    def test_version_tuple_pads_to_four_numbers(self, text, expected):
        assert common.version_tuple(text) == expected

    @pytest.mark.parametrize("text", ["", "1.2.3.4.5", "1.a", "v1.0", "1.-1", "-1", "１.２"])
    def test_version_tuple_rejects_other_writings(self, text):
        with pytest.raises(ValueError):
            common.version_tuple(text)

    @pytest.mark.parametrize("text", ["70000", "1.65536.0", "1.2.3.65536"])
    def test_version_parts_are_limited_to_what_the_fixed_version_info_holds(self, text):
        with pytest.raises(ValueError, match="65535"):
            common.version_tuple(text)

    def test_largest_storable_version_is_accepted(self):
        assert common.version_tuple("65535.65535.65535.65535") == (65535, 65535, 65535, 65535)

    @pytest.mark.parametrize(("tag", "expected"), [
        ("v1.0.0", "1.0.0"), ("v2", "2"), ("v1.2.3.4", "1.2.3.4"),
        ("1.0.0", None), ("v", None), ("v1.0.0-rc1", None), ("release-v1.0.0", None), ("V1.0.0", None),
    ])
    def test_parse_version_tag(self, tag, expected):
        assert common.parse_version_tag(tag) == expected


class TestResolveContext:
    def test_commit_and_default_version_from_checkout(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        context = common.resolve_context()
        assert context.commit == COMMIT
        assert (context.git_checkout, context.tracked_tree_dirty) == (True, False)
        assert (context.version, context.tag) == ("1.0.0", None)
        assert "默认值" in context.version_source
        assert "对应该提交" in context.tree_state

    def test_highest_version_tag_on_head_is_used(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False, tags=("v1.9.0", "v1.10.0"))
        context = common.resolve_context()
        assert (context.version, context.tag, context.version_source) == ("1.10.0", "v1.10.0", "标签")

    @pytest.mark.parametrize(("listed", "expected_order", "chosen"), [
        ("v1.9.0\nv1.10.0\nv1.2\nv2\n", ["v1.2", "v1.9.0", "v1.10.0", "v2"], "v2"),
        # git 按名字排列标签：v1.10.0 排在 v1.9.0 前面，按版本号它才是最高的一个。
        ("v1.10.0\nv1.9.0\n", ["v1.9.0", "v1.10.0"], "v1.10.0"),
    ])
    def test_tags_on_head_are_ordered_by_version_number_not_by_name(self, monkeypatch, listed, expected_order, chosen):
        def git(*arguments):
            return {
                ("rev-parse", "--show-toplevel"): str(common.REPO),
                ("rev-parse", "HEAD"): COMMIT,
                ("status", "--porcelain", "--untracked-files=normal"): "",
                ("tag", "--points-at", "HEAD"): listed,
            }.get(arguments)

        monkeypatch.setattr(common, "_git", git)
        assert common.version_tags_at_head() == expected_order
        assert common.resolve_context().tag == chosen

    def test_explicit_commit_must_match_checked_out_head(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        with pytest.raises(common.BuildInfoError, match="HEAD"):
            common.resolve_context(commit=OTHER_COMMIT)

    def test_exported_tree_takes_commit_from_argument(self, monkeypatch):
        fake_git(monkeypatch)
        context = common.resolve_context(commit=COMMIT.upper())
        assert context.commit == COMMIT
        assert (context.git_checkout, context.tracked_tree_dirty) == (False, None)
        assert "不是 Git 检出" in context.tree_state

    def test_exported_tree_takes_commit_from_github_sha(self, monkeypatch):
        fake_git(monkeypatch)
        monkeypatch.setenv("GITHUB_SHA", COMMIT)
        assert common.resolve_context().commit == COMMIT

    @pytest.mark.parametrize("sha", ["abc", "0" * 39, "g" * 40, COMMIT[:-1]])
    def test_malformed_github_sha_is_rejected(self, monkeypatch, sha):
        fake_git(monkeypatch)
        monkeypatch.setenv("GITHUB_SHA", sha)
        with pytest.raises(common.BuildInfoError, match="GITHUB_SHA"):
            common.resolve_context()

    def test_github_sha_is_trimmed_and_lowercased(self, monkeypatch):
        fake_git(monkeypatch)
        monkeypatch.setenv("GITHUB_SHA", f"  {COMMIT.upper()}\n")
        assert common.resolve_context().commit == COMMIT

    def test_tag_whose_version_cannot_be_stored_is_rejected(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
        monkeypatch.setenv("GITHUB_REF_NAME", "v1.70000.0")
        with pytest.raises(common.BuildInfoError, match="v1.70000.0.*无效"):
            common.resolve_context()

    def test_tag_whose_version_cannot_be_stored_is_left_out_of_head_tags(self, monkeypatch):
        monkeypatch.setattr(common, "in_git_checkout", lambda: True)
        monkeypatch.setattr(common, "_git", lambda *args: "v1.0.0\nv70000.0\n")
        assert common.version_tags_at_head() == ["v1.0.0"]

    def test_dirty_check_asks_git_for_untracked_files(self, monkeypatch):
        calls = []

        def recording_git(*arguments):
            calls.append(arguments)
            return "?? new.py"

        monkeypatch.setattr(common, "in_git_checkout", lambda: True)
        monkeypatch.setattr(common, "_git", recording_git)
        assert common.tracked_tree_dirty() is True
        assert calls == [("status", "--porcelain", "--untracked-files=normal")]

    def test_dirty_check_fails_when_git_does_not_answer(self, monkeypatch):
        monkeypatch.setattr(common, "in_git_checkout", lambda: True)
        monkeypatch.setattr(common, "_git", lambda *arguments: None)
        with pytest.raises(common.BuildInfoError, match="git status"):
            common.tracked_tree_dirty()
        monkeypatch.setattr(common, "_git", lambda *arguments: "")
        assert common.tracked_tree_dirty() is False

    def test_exported_tree_without_commit_is_rejected(self, monkeypatch):
        fake_git(monkeypatch)
        with pytest.raises(common.BuildInfoError, match="无法确定构建提交"):
            common.resolve_context()

    @pytest.mark.parametrize("commit", ["abc", "0" * 39, "z" * 40])
    def test_malformed_commit_is_rejected(self, monkeypatch, commit):
        fake_git(monkeypatch)
        with pytest.raises(common.BuildInfoError, match="提交号"):
            common.resolve_context(commit=commit)

    def test_disagreeing_github_sha_is_rejected(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        monkeypatch.setenv("GITHUB_SHA", OTHER_COMMIT)
        with pytest.raises(common.BuildInfoError, match="GITHUB_SHA"):
            common.resolve_context()

    def test_tag_ref_gives_version_and_tag(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
        monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.3")
        context = common.resolve_context()
        assert (context.version, context.tag, context.version_source) == ("1.2.3", "v1.2.3", "标签")

    def test_tag_ref_that_is_not_a_version_is_rejected(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
        monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.3-rc.1")
        with pytest.raises(common.BuildInfoError, match="v1.2.3-rc.1"):
            common.resolve_context()

    def test_branch_ref_is_not_a_tag(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
        monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.3")
        context = common.resolve_context()
        assert (context.version, context.tag) == ("1.0.0", None)

    def test_version_argument_disagreeing_with_tag_is_rejected(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False, tags=("v1.0.0",))
        with pytest.raises(common.BuildInfoError, match="与 --version"):
            common.resolve_context(version="2.0.0")

    def test_version_argument_agreeing_with_tag_keeps_tag(self, monkeypatch):
        fake_git(monkeypatch, head=COMMIT, dirty=False, tags=("v1.0.0",))
        context = common.resolve_context(version="1.0.0")
        assert (context.version, context.tag, context.version_source) == ("1.0.0", "v1.0.0", "--version")

    @pytest.mark.parametrize("version", ["", "1.2.3.4.5", "latest"])
    def test_malformed_version_is_rejected(self, monkeypatch, version):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        with pytest.raises(common.BuildInfoError, match="--version"):
            common.resolve_context(version=version)

    def test_command_line_entry_exits_on_dirty_tree(self, monkeypatch, capsys):
        fake_git(monkeypatch, head=COMMIT, dirty=True)
        with pytest.raises(SystemExit) as stopped:
            common.context_or_exit()
        assert stopped.value.code == common.EXIT_DIRTY_TREE
        assert "未提交的改动" in capsys.readouterr().err

    def test_command_line_entry_exits_on_unknown_commit(self, monkeypatch):
        fake_git(monkeypatch)
        with pytest.raises(SystemExit) as stopped:
            common.context_or_exit()
        assert stopped.value.code == common.EXIT_BAD_PRECONDITION


class TestInputFiles:
    def test_requirements_follow_references_and_skip_comments(self, tmp_path):
        (tmp_path / "core.txt").write_text(
            "# 核心运行依赖\nSQLAlchemy>=2.0,<2.1\n\nPyMySQL[rsa]>=1.1,<2\n", encoding="utf-8",
        )
        (tmp_path / "all.txt").write_text(
            "# 全部运行依赖\n-r core.txt\n  # 缩进的注释\nuvicorn>=0.34,<1\n", encoding="utf-8",
        )
        assert common.read_requirements(tmp_path / "all.txt") == [
            "SQLAlchemy>=2.0,<2.1", "PyMySQL[rsa]>=1.1,<2", "uvicorn>=0.34,<1",
        ]

    def test_constraints_pin_exact_versions(self):
        lines = [
            line.strip() for line in (PACKAGING_WINDOWS / "constraints.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        assert lines and all(re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][A-Za-z0-9.]*", line) for line in lines)
        assert "pyinstaller==6.22.3" in lines


class TestInterpreterProbe:
    def test_describes_the_interpreter_and_judges_it_against_the_required_version(self):
        described, supported = create_venv.interpreter_is_supported(Path(sys.executable))
        expected = sys.version_info[:2] == common.PYTHON_VERSION and platform.architecture()[0] == "64bit"
        assert described == f"Python {sys.version_info[0]}.{sys.version_info[1]} {platform.architecture()[0]}"
        assert supported is expected

    def test_installed_versions_are_checked_against_the_constraints_except_pip(self, monkeypatch, tmp_path):
        # setuptools 在这个解释器里可能没有安装，两种情况都要报出与约束不同。
        constraints = tmp_path / "constraints.txt"
        constraints.write_text(
            f"packaging=={importlib.metadata.version('packaging')}\nsetuptools==0.0.1\npytest==0.0.1\n"
            "pip==0.0.1\ngym-no-such-package==1.0\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(common, "CONSTRAINTS", constraints)
        try:
            installed_setuptools = importlib.metadata.version("setuptools")
        except importlib.metadata.PackageNotFoundError:
            installed_setuptools = "未安装"
        assert create_venv.installed_mismatches(Path(sys.executable)) == [
            f"setuptools：约束 0.0.1，已安装 {installed_setuptools}",
            f"pytest：约束 0.0.1，已安装 {pytest.__version__}",
            "gym-no-such-package：约束 1.0，已安装 未安装",
        ]


class TestReleaseFiles:
    def test_release_files_keep_single_file_exes_and_archives_under_their_own_names(self):
        assert write_build_info.release_files(*release_records()) == [
            {"path": "dist/onefile/gym-cli.exe", "sha256": "a" * 64, "name": "gym-cli.exe"},
            {"path": "dist/zip/gym-cli-1.0.0-windows-x64.zip", "sha256": "d" * 64,
             "name": "gym-cli-1.0.0-windows-x64.zip"},
        ]

    def test_checksum_lines_are_writable_for_sha256sum_check(self):
        lines = write_build_info.checksum_lines(write_build_info.release_files(*release_records()))
        assert lines == [f"{'a' * 64}  gym-cli.exe", f"{'d' * 64}  gym-cli-1.0.0-windows-x64.zip"]

    def test_short_commit_is_the_first_eight_characters_of_the_commit(self):
        assert common.SHORT_COMMIT_LENGTH == 8
        assert common.short_commit(COMMIT) == "01234567"
        assert common.short_commit(OTHER_COMMIT) == "89abcdef"

    def test_checksum_file_name_carries_the_short_commit_of_the_build(self):
        assert common.checksum_file_name(COMMIT) == "SHA256SUMS-01234567.txt"
        assert common.checksum_file_name(OTHER_COMMIT) == "SHA256SUMS-89abcdef.txt"


class TestReleaseWorkflowFileNames:
    """发布构建工作流里的文件名、标签核对与构建脚本是否一致。

    创建草稿 Release 的作业只在推送标签时执行，PR 触发的运行里跑不到它；校验和文件和镜像包的文件名在工作流
    里是另外拼出来的，与构建脚本给出的名字不一致时要到打标签时才会暴露，所以在这里对照工作流文件的文字：
    期望的文件名按构建脚本的同一条规则生成，工作流里写出来的文件名全部找出来，两边应当是同一组。
    """

    WORKFLOW = PACKAGING_WINDOWS.parents[1] / ".github" / "workflows" / "release.yml"
    # 镜像包的文件名只在工作流里拼出，没有对应的构建脚本：镜像名-版本-linux-amd64-提交短号.tar.gz。
    IMAGE_PACKAGE = "{image}-{version}-linux-amd64-{short}.tar.gz"
    # 工作流里拼镜像包文件名时的三种写法：镜像包作业的两个导出命令用大写的 bash 变量、镜像名写死；
    # 草稿 Release 作业的发布说明里用小写的变量、镜像名写死；它核对和列出附件时用小写的变量，镜像名是循环变量。
    IMAGE_PACKAGE_SPELLINGS = (
        ("$VERSION", "$SHORT", "gym-api"), ("$VERSION", "$SHORT", "gym-web"),
        ("$version", "$short", "gym-api"), ("$version", "$short", "gym-web"), ("$version", "$short", "$image"),
    )

    @classmethod
    def step(cls, name):
        """工作流里某一步的文本：从它的 name 到下一步（最后一步到作业结束）。"""
        text = cls.WORKFLOW.read_text(encoding="utf-8")
        start = text.index(f"- name: {name}\n")
        end = text.find("\n      - name: ", start)
        return text[start:end if end != -1 else len(text)]

    @classmethod
    def lines_without_comments(cls):
        """工作流里不是注释的行，其中的 ${{ ... }} 表达式换成它在镜像包作业里的变量写法。"""
        text = cls.WORKFLOW.read_text(encoding="utf-8")
        text = text.replace("${{ steps.version.outputs.version }}", "$VERSION")
        text = text.replace("${{ steps.version.outputs.short }}", "$SHORT")
        return [line for line in text.splitlines() if not line.lstrip().startswith("#")]

    def test_checksum_file_and_image_packages_carry_the_short_commit(self):
        text = "\n".join(self.lines_without_comments())
        # 文件名从工作流文本里按形状找出来（到空白或引号为止），前面带的目录不要。
        checksum_names = {PurePosixPath(name).name for name in re.findall(r"SHA256SUM[^\s\"']*", text)}
        package_names = {
            PurePosixPath(name).name for name in re.findall(r"[^\s\"']*-linux-[^\s\"']*\.tar\.gz", text)
        }
        short = common.short_commit(COMMIT)
        # 校验和文件的名字由 common.checksum_file_name 给出。工作流里写它有三种写法：exe 作业的 Python 里是
        # f-string，草稿 Release 作业里是 bash 变量 $short，列出文件的命令里是通配写法。
        assert checksum_names == (
            {common.checksum_file_name(COMMIT).replace(short, spelling) for spelling in ("{short}", "$short")}
            | {"SHA256SUMS-*.txt"}
        )
        assert package_names == {
            self.IMAGE_PACKAGE.format(image=image, version=version, short=commit_short)
            for version, commit_short, image in self.IMAGE_PACKAGE_SPELLINGS
        }

    def test_draft_release_is_created_only_while_the_tag_points_at_the_built_commit(self):
        # 标签在构建期间可能被移到别的提交或被删除；创建 Release 的那一步先取标签指向的提交（附注标签指向的是
        # 标签对象，再取它指向的提交），与本次运行的比较后再带着 --verify-tag 创建（标签不存在时不创建，gh 也
        # 不替它新建标签）。
        step = self.step("创建草稿 Release 并附上文件")
        assert "GH_SHA: ${{ github.sha }}" in step
        looks_up = step.index('gh api "repos/$GH_REPO/git/ref/tags/$TAG"')
        dereferences = step.index('gh api "repos/$GH_REPO/git/tags/$tag_commit" --jq .object.sha')
        compares = step.index('[ "$tag_commit" != "$GH_SHA" ]')
        assert looks_up < dereferences < compares < step.index("gh release create")
        assert 'gh release create "$TAG" --verify-tag' in step

    def test_image_job_judges_the_tag_by_the_rule_of_the_build_scripts(self):
        step = self.step("计算镜像标签用的版本号与提交短号")
        assert "common.parse_version_tag(" in step and "common.version_tuple(" in step
        assert "每一段不超过 65535" in step

    def test_workflow_takes_as_many_characters_for_the_short_commit_as_the_build_scripts(self):
        text = self.WORKFLOW.read_text(encoding="utf-8")
        length = common.SHORT_COMMIT_LENGTH
        assert f'echo "short=${{GITHUB_SHA:0:{length}}}" >> "$GITHUB_OUTPUT"' in text
        assert f'short="${{GH_SHA:0:{length}}}"' in text
        assert f'short = info["commit"][:{length}]' in text


class TestBuilderInfo:
    def test_local_build_names_no_run(self):
        assert common.builder_info() == {"kind": "本机"}

    def test_ci_run_has_number_and_address(self, monkeypatch):
        monkeypatch.setenv("GITHUB_RUN_ID", "1234567890")
        monkeypatch.setenv("GITHUB_RUN_NUMBER", "42")
        monkeypatch.setenv("GITHUB_SERVER_URL", "https://ci.example/")
        monkeypatch.setenv("GITHUB_REPOSITORY", "example/gym")
        info = common.builder_info()
        assert (info["kind"], info["run_number"]) == ("GitHub Actions", "42")
        assert info["run_url"] == "https://ci.example/example/gym/actions/runs/1234567890"


class TestVersionResource:
    @staticmethod
    def render(**changes):
        values = dict(
            product_version="1.2.3", commit=COMMIT, built_at_utc="2026-12-13T00:00:00Z", python_version="3.13.9",
            pyinstaller_version="6.22.3", name="gym-cli", description="命令行界面", mode="onefile",
        )
        return make_version_info.render(**{**values, **changes})

    @staticmethod
    def written(tmp_path, **changes):
        """render 的结果写成版本文件，返回文件路径。"""
        path = tmp_path / "version_info.txt"
        path.write_text(TestVersionResource.render(**changes), encoding="utf-8")
        return path

    def test_comments_carry_build_identity_and_read_back(self, tmp_path):
        comments = check_version_files.version_file_strings(self.written(tmp_path))["Comments"]
        assert make_version_info.comment_fields(comments) == {
            "commit": COMMIT, "built": "2026-12-13T00:00:00Z", "python": "3.13.9",
            "pyinstaller": "6.22.3", "form": "onefile",
        }

    def test_version_numbers_fill_fixed_file_info_and_strings(self, tmp_path):
        assert "filevers=(1, 2, 3, 0)" in self.render()
        assert check_version_files.version_file_strings(self.written(tmp_path))["FileVersion"] == "1.2.3"

    def test_private_build_carries_the_full_commit(self, tmp_path):
        strings = check_version_files.version_file_strings(self.written(tmp_path))
        assert strings["PrivateBuild"] == f"commit {COMMIT}"

    @pytest.mark.parametrize("text", ["Tom's tool", "C:\\tools\\", '带"双引号"\n和换行'])
    def test_name_and_description_may_carry_any_text(self, tmp_path, text):
        # --name、--description 直接拼进 u'...' 时，一个引号或结尾的反斜杠就让文件语法错误。
        path = self.written(tmp_path, name=text, description=text)
        compile(path.read_text(encoding="utf-8"), str(path), "eval")
        strings = check_version_files.version_file_strings(path)
        assert (strings["FileDescription"], strings["InternalName"], strings["OriginalFilename"]) == (
            text, text, f"{text}.exe",
        )

    @pytest.mark.parametrize("changes", [{"commit": "abc"}, {"product_version": "1.2.x"}])
    def test_invalid_commit_or_version_is_rejected(self, changes):
        with pytest.raises(ValueError):
            self.render(**changes)


class TestZipTimestamp:
    def test_uses_commit_time_in_utc(self, monkeypatch):
        monkeypatch.setattr(
            common, "commit_time_utc",
            lambda commit: datetime(2026, 12, 12, 10, 59, 52, tzinfo=timezone.utc),
        )
        context = common.BuildContext(
            commit=COMMIT, version="1.0.0", tag=None, version_source="标签",
            tracked_tree_dirty=False, git_checkout=True,
        )
        assert make_archives.zip_timestamp(context) == (2026, 12, 12, 10, 59, 52)

    def test_falls_back_to_now_without_git_checkout(self, monkeypatch):
        def unexpected(*arguments):
            pytest.fail("没有 Git 检出时不该去查提交时间")

        monkeypatch.setattr(common, "commit_time_utc", unexpected)
        context = build_context(version_source="--version", tracked_tree_dirty=None, git_checkout=False)
        timestamp = make_archives.zip_timestamp(context)
        now = datetime.now(timezone.utc)
        assert timestamp[:3] == (now.year, now.month, now.day) and len(timestamp) == 6


needs_build_interpreter = pytest.mark.skipif(
    sys.version_info[:2] != common.PYTHON_VERSION or platform.architecture()[0] != "64bit",
    reason="build.py 只在 Python 3.13 的 64 位解释器上走到后面的步骤",
)


@needs_build_interpreter
class TestBuildSteps:
    """build.py 交给各步脚本的命令。各步不真的执行，只记下命令；发布目录指到临时目录。"""

    @staticmethod
    def recorded_commands(monkeypatch, tmp_path, *arguments):
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        previous = tmp_path / "release"
        previous.mkdir()
        (previous / "gym-cli.exe").write_bytes(b"previous run")
        monkeypatch.setattr(common, "RELEASE", previous)
        commands = []

        def recording_step(number, title, command):
            commands.append((number, command))
            return 1 if number == 3 else 0

        monkeypatch.setattr(build, "step", recording_step)
        return build.main(list(arguments)), commands, previous

    @staticmethod
    def argument(command, flag):
        return command[command.index(flag) + 1]

    def test_version_is_passed_down_only_when_it_was_given(self, monkeypatch, tmp_path):
        code, commands, _ = self.recorded_commands(monkeypatch, tmp_path, "--skip-build")
        step_three = next(command for number, command in commands if number == 3)
        assert code == 1
        assert "--version" not in step_three
        assert self.argument(step_three, "--commit") == COMMIT
        _, commands, _ = self.recorded_commands(monkeypatch, tmp_path, "--skip-build", "--version", "1.2.3")
        step_three = next(command for number, command in commands if number == 3)
        assert self.argument(step_three, "--version") == "1.2.3"

    def test_previous_release_directory_is_removed_when_a_run_starts(self, monkeypatch, tmp_path):
        code, _, previous = self.recorded_commands(monkeypatch, tmp_path, "--skip-build")
        assert code == 1
        assert not previous.exists()

    def test_a_failed_precondition_leaves_the_previous_release_directory(self, monkeypatch, tmp_path):
        fake_git(monkeypatch, head=COMMIT, dirty=True)
        previous = tmp_path / "release"
        previous.mkdir()
        monkeypatch.setattr(common, "RELEASE", previous)
        monkeypatch.setattr(build, "step", lambda *arguments: pytest.fail("前提不满足时不该开始构建"))
        with pytest.raises(SystemExit) as stopped:
            build.main(["--skip-build"])
        assert stopped.value.code == common.EXIT_DIRTY_TREE
        assert previous.exists()


class TestSpecGeneration:
    def test_generated_spec_and_version_file_are_complete_and_valid_python(self, tmp_path):
        version_file, spec_path = build_exe.generate(
            "cli", "onefile", product_version="1.2.3", commit=COMMIT,
            built_at_utc="2026-12-13T00:00:00Z", python_version="3.13.9", pyinstaller_version="6.22.3",
            python_options=["utf8"],
            spec_path=tmp_path / "gym-cli-onefile.spec", version_file=tmp_path / "version_info-gym-cli-onefile.txt",
        )
        spec = spec_path.read_text(encoding="utf-8")
        assert not re.findall(r"@@[A-Z_]+@@", spec)
        assert 'mode = "onefile"' in spec
        assert f'version=r"{version_file.as_posix()}"' in spec
        assert "python_options = [('X utf8', None, 'OPTION')]" in spec
        # PyInstaller 把 spec 当脚本执行、把版本文件当表达式求值，两份文件都要能通过语法检查。
        compile(spec, str(spec_path), "exec")
        compile(version_file.read_text(encoding="utf-8"), str(version_file), "eval")
        assert check_version_files.version_file_strings(version_file)["PrivateBuild"] == f"commit {COMMIT}"

    def test_a_leftover_placeholder_stops_generation(self):
        with pytest.raises(SystemExit, match="占位符"):
            build_exe.render_spec("a = @@MODE@@ b = @@NAME@@", {"MODE": "onedir"})


class TestBundleExclusion:
    """清单核对（inspect_bundle.py）的排除规则。归档里的项是斜杠路径，PYZ 里的模块是点分名字，两种写法都要认出来。"""

    @pytest.mark.parametrize("name", [
        "tests/conftest.py", "_internal/tests/x.dll", "tmp/cache.bin", "logs/app.log", "tests",
        "tests.conftest", "logs.app", "tmp.x",
    ])
    def test_names_in_the_excluded_directories_are_flagged(self, name):
        assert inspect_bundle._excluded(name) == "路径在排除目录里"

    @pytest.mark.parametrize(("name", "reason"), [
        ("config.json", "config*.json"), ("_internal/config.dev.json", "config*.json"),
        (".env", ".env*"), ("_internal/.env.example", ".env*"),
        ("src.cmd.test", "显式排除的模块"), ("src.ui.tui", "显式排除的模块"),
    ])
    def test_config_files_and_modules_excluded_on_purpose_are_flagged(self, name, reason):
        assert inspect_bundle._excluded(name) == reason

    @pytest.mark.parametrize("name", [
        "src/main.py", "src.config", "main", "sql/001_initial_schema.sql", "_internal/python313.dll",
        "base_library.zip", "_internal/tzdata/zoneinfo/__init__.py", "tzdata/zoneinfo/Asia/Shanghai",
    ])
    def test_everything_else_is_kept(self, name):
        assert inspect_bundle._excluded(name) is None


class TestEntryTables:
    def test_entry_names_are_registered_consistently_across_scripts(self):
        names = {entry: values[0] for entry, values in build_exe.ENTRIES.items()}
        assert smoke.EXE_NAMES == names
        unreleased = [entry for entry in build_exe.ENTRIES if entry not in write_build_info.RELEASE_ENTRIES]
        assert unreleased == ["testtool"]
        assert make_archives.SKIPPED == tuple(names[entry] for entry in unreleased)


def build_record(entry, mode, *, commit=COMMIT, version="1.0.0", exit_code=0, **changes):
    """一条构建记录，字段与 build_exe.py 追加到 build-records.jsonl 的一致。"""
    name = f"gym-{entry}"
    onedir = mode == "onedir"
    record = {
        "step": "build_exe", "entry": entry, "mode": mode, "form": mode, "name": name,
        "description": f"{name} 的说明", "commit": commit, "product_version": version,
        "path": f"dist/{mode}/{name}" + ("" if onedir else ".exe"),
        "started_at_utc": "2026-12-13T00:00:00Z", "build_seconds": 1.5, "exit_code": exit_code,
    }
    if onedir:
        record.update(file_count=2, largest_file="_internal/data.bin", largest_bytes=5, exe_bytes=3)
    return {**record, **changes}


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """把仓库根目录和中间文件目录指到临时目录，返回它。"""
    monkeypatch.setattr(common, "REPO", tmp_path)
    monkeypatch.setattr(common, "GEN", tmp_path / "build" / "windows" / "gen")
    common.GEN.mkdir(parents=True)
    return tmp_path


def make_artifact(repository, record):
    """按一条构建记录在临时仓库里造出对应的产物文件，并把校验和与体积填回记录。"""
    artifact = repository / record["path"]
    if record["form"] == "onedir":
        (artifact / "_internal").mkdir(parents=True)
        (artifact / "_internal" / "data.bin").write_bytes(b"12345")
        (artifact / f"{record['name']}.exe").write_bytes(b"exe")
        record.update(total_bytes=8)
    else:
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"exe")
        record.update(total_bytes=3)
    record["exe_sha256"] = hashlib.sha256(b"exe").hexdigest()
    return artifact


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class TestStepSevenChecks:
    # 冒烟一份完整的结果：16 个用例全部通过，收尾时没有残留进程、取到了进程清单、解压目录都已删除。
    builds = [build_record("cli", "onefile"), build_record("testtool", "onedir")]

    @staticmethod
    def complete_smoke_result():
        return {
            "cases": 16, "passed": 16, "failed": 0, "aborted": None, "commit": COMMIT, "product_version": "1.0.0",
            "entries": ["cli", "testtool"], "forms": ["onedir", "onefile"],
            "leftover_processes": {}, "leftover_scan_error": None, "mei_delete_failed": [],
        }

    def test_latest_build_is_taken_per_artifact_ignoring_failures_and_order(self):
        old = build_record("cli", "onefile")
        new = build_record("cli", "onefile")
        failed_after = build_record("cli", "onefile", exit_code=1)
        web = build_record("web", "onedir")
        never_built = build_record("db", "onedir", exit_code=1)
        records = [web, old, failed_after, new, never_built]
        assert write_build_info.latest_builds(records) == [new, web]
        records = [web, new, failed_after]
        assert write_build_info.latest_builds(records) == [new, web]

    def test_only_the_records_in_use_are_judged(self):
        stale = build_record("cli", "onefile", commit=OTHER_COMMIT, version="0.9.0")
        current = build_record("cli", "onefile")
        old_archives = {"step": "make_archives", "commit": OTHER_COMMIT, "product_version": "0.9.0", "archives": []}
        archives = {"step": "make_archives", "commit": COMMIT, "product_version": "1.0.0", "archives": []}
        builds, archive_record = write_build_info.used_records([stale, old_archives, current, archives])
        assert builds == [current] and archive_record is archives
        assert write_build_info.foreign_record_problems([*builds, archive_record], COMMIT, "1.0.0") == []

    def test_a_record_in_use_from_another_commit_or_version_is_reported(self):
        builds, _ = write_build_info.used_records([build_record("cli", "onefile", commit=OTHER_COMMIT)])
        assert write_build_info.foreign_record_problems(builds, COMMIT, "1.0.0") == [
            f"有记录属于别的提交：['{OTHER_COMMIT}']",
        ]
        builds, _ = write_build_info.used_records([build_record("cli", "onefile", version="2.0.0")])
        assert write_build_info.foreign_record_problems(builds, COMMIT, "1.0.0") == [
            "有记录属于别的版本号：['2.0.0']",
        ]

    def test_verify_recomputes_size_and_checksum_of_the_artifact(self, repository):
        record = build_record("cli", "onefile")
        artifact = make_artifact(repository, record)
        assert write_build_info.verify(record) is True
        artifact.write_bytes(b"changed")
        assert write_build_info.verify(record) is False
        artifact.unlink()
        assert write_build_info.verify(record) is False

    def test_verify_counts_every_file_of_a_directory_artifact(self, repository):
        record = build_record("web", "onedir")
        artifact = make_artifact(repository, record)
        assert write_build_info.verify(record) is True
        (artifact / "_internal" / "data.bin").unlink()
        assert write_build_info.verify(record) is False

    def test_version_file_check_needs_every_artifact_passed_for_this_commit(self, repository):
        first, second = build_record("cli", "onefile"), build_record("web", "onefile")
        builds = [first, second]
        result_path = common.GEN / "version-consistency.json"
        assert write_build_info.version_file_check(build_context(), builds)["complete"] is False
        write_json(result_path, [
            {"exe": first["path"], "mode": "onefile", "passed": True, "commit": COMMIT},
            {"exe": second["path"], "mode": "onefile", "passed": True, "commit": OTHER_COMMIT},
        ])
        check = write_build_info.version_file_check(build_context(), builds)
        assert (check["artifacts"], check["passed"], check["complete"]) == (2, 1, False)
        write_json(result_path, [
            {"exe": first["path"], "mode": "onefile", "passed": True, "commit": COMMIT},
            {"exe": second["path"], "mode": "onefile", "passed": True, "commit": COMMIT},
        ])
        assert write_build_info.version_file_check(build_context(), builds)["complete"] is True
        assert write_build_info.version_file_check(build_context(), [])["complete"] is False

    def test_bundle_check_needs_a_clean_report_for_every_artifact(self, repository):
        first, second = build_record("cli", "onefile"), build_record("db", "onedir")
        builds = [first, second]
        assert write_build_info.bundle_check(build_context(), builds)["complete"] is False
        write_json(common.GEN / "inspect-gym-cli-onefile.json", {"problems": [], "commit": COMMIT})
        write_json(common.GEN / "inspect-gym-db-onedir.json", {"problems": ["缺少 sql/001_initial_schema.sql"],
                                                             "commit": COMMIT})
        assert write_build_info.bundle_check(build_context(), builds)["complete"] is False
        write_json(common.GEN / "inspect-gym-db-onedir.json", {"problems": [], "commit": COMMIT})
        assert write_build_info.bundle_check(build_context(), builds)["complete"] is True
        write_json(common.GEN / "inspect-gym-db-onedir.json", {"problems": [], "commit": OTHER_COMMIT})
        assert write_build_info.bundle_check(build_context(), builds)["complete"] is False

    def test_smoke_check_needs_all_cases_passed_and_every_entry_and_form(self, repository):
        builds = self.builds
        result_path = common.GEN / "smoke-results.json"
        result = self.complete_smoke_result()
        assert write_build_info.smoke_check(build_context(), builds)["complete"] is False
        write_json(result_path, result)
        assert write_build_info.smoke_check(build_context(), builds)["complete"] is True
        write_json(result_path, {**result, "failed": 1, "passed": 15})
        assert write_build_info.smoke_check(build_context(), builds)["complete"] is False
        write_json(result_path, {**result, "aborted": "RuntimeError: boom"})
        assert write_build_info.smoke_check(build_context(), builds)["complete"] is False
        write_json(result_path, {**result, "entries": ["cli"], "forms": ["onedir"]})
        assert write_build_info.smoke_check(build_context(), builds)["complete"] is False
        write_json(result_path, {**result, "commit": OTHER_COMMIT})
        assert write_build_info.smoke_check(build_context(), builds)["complete"] is False

    @pytest.mark.parametrize("changes", [
        pytest.param({"product_version": "2.0.0"}, id="不是这次构建的版本号"),
        pytest.param({"leftover_processes": {"gym-web.exe": [{"pid": 7}]}}, id="有残留进程"),
        pytest.param({"leftover_scan_error": "OSError: no powershell"}, id="没有取到进程清单"),
        pytest.param({"mei_delete_failed": ["_MEI123"]}, id="有解压目录没有删掉"),
        # 没有用例；通过数加失败数不等于用例数；有失败的用例。
        pytest.param({"cases": 0, "passed": 0}, id="没有用例"),
        pytest.param({"passed": 15}, id="通过数与用例数不对应"),
        pytest.param({"passed": 15, "failed": 1}, id="有失败的用例"),
        pytest.param({"cases": "16"}, id="用例数不是整数"),
        pytest.param({"passed": "15"}, id="通过数不是整数"),
        pytest.param({"failed": "0"}, id="失败数不是整数"),
    ])
    def test_smoke_check_needs_this_builds_version_a_clean_finish_and_matching_counts(
        self, repository, changes,
    ):
        write_json(common.GEN / "smoke-results.json", {**self.complete_smoke_result(), **changes})
        assert write_build_info.smoke_check(build_context(), self.builds)["complete"] is False

    @pytest.mark.parametrize("field", ["product_version", "leftover_processes", "leftover_scan_error", "mei_delete_failed"])
    def test_a_smoke_result_that_lacks_one_of_these_items_is_not_complete(self, repository, field):
        # 缺了任何一项，说明它不是现行 smoke.py 写出的结果，不能当作这一项没有问题。
        result = self.complete_smoke_result()
        del result[field]
        write_json(common.GEN / "smoke-results.json", result)
        assert write_build_info.smoke_check(build_context(), self.builds)["complete"] is False


class TestReleaseDirectory:
    """第 7 步重建发布目录：只放分发文件和三个信息文件，中途出错时不留下一部分。"""

    @pytest.fixture
    def sources(self, repository, monkeypatch):
        """在临时仓库里造出两个分发文件，发布目录指到仓库里的 release/；返回（文件清单, 发布目录）。"""
        release = repository / "release"
        monkeypatch.setattr(common, "RELEASE", release)
        files = []
        for name in ("gym-cli.exe", "gym-cli-1.0.0-windows-x64.zip"):
            (repository / "dist").mkdir(exist_ok=True)
            (repository / "dist" / name).write_bytes(name.encode("ascii"))
            files.append({"path": f"dist/{name}", "sha256": hashlib.sha256(name.encode("ascii")).hexdigest(),
                          "name": name})
        return files, release

    def test_the_previous_directory_is_replaced_by_the_files_and_documents(self, sources):
        files, release = sources
        release.mkdir()
        (release / "previous-run.exe").write_bytes(b"old")
        write_build_info.rebuild_release(files, {"BUILD-INFO.txt": f"提交：{COMMIT}\n"})
        assert sorted(path.name for path in release.iterdir()) == [
            "BUILD-INFO.txt", "gym-cli-1.0.0-windows-x64.zip", "gym-cli.exe",
        ]
        assert (release / "BUILD-INFO.txt").read_bytes() == f"提交：{COMMIT}\n".encode("utf-8")

    def test_a_copy_that_differs_from_its_record_removes_the_directory_and_raises(self, sources):
        files, release = sources
        files[0]["sha256"] = "0" * 64
        with pytest.raises(common.BuildInfoError, match="校验和"):
            write_build_info.rebuild_release(files, {})
        assert not release.exists()

    @pytest.mark.parametrize("failing", ["BUILD-INFO.txt", "SHA256SUMS-01234567.txt"])
    def test_a_document_that_cannot_be_written_removes_the_directory_and_raises(
        self, sources, monkeypatch, failing,
    ):
        files, release = sources
        write_text = Path.write_text

        def failing_write(self, data, *arguments, **keywords):
            if self.name == failing:
                raise OSError(28, "No space left on device")
            return write_text(self, data, *arguments, **keywords)

        monkeypatch.setattr(Path, "write_text", failing_write)
        with pytest.raises(OSError, match="No space left"):
            write_build_info.rebuild_release(files, {"BUILD-INFO.txt": "x\n", "SHA256SUMS-01234567.txt": "y\n"})
        assert not release.exists()


class TestVersionFileFailureReasons:
    @staticmethod
    def item(**changes):
        values = {
            "matches": {"Comments": True, "PrivateBuild": True, "FileDescription": True, "FileVersion": True,
                        "OriginalFilename": True},
            "version_file_is_per_artifact": True, "exe_commit_is_build_commit": True, "exe_commit": COMMIT,
        }
        return {**values, **changes}

    def test_a_passing_item_has_no_reasons(self):
        assert check_version_files.failure_reasons(self.item()) == []

    def test_each_kind_of_failure_is_named(self):
        assert check_version_files.failure_reasons(self.item(matches={"Comments": True, "FileVersion": False})) == [
            "FileVersion 与版本文件不同",
        ]
        assert check_version_files.failure_reasons(self.item(version_file_is_per_artifact=False)) == [
            "spec 引用的版本文件不是这个产物自己的",
        ]
        assert check_version_files.failure_reasons(
            self.item(exe_commit_is_build_commit=False, exe_commit=OTHER_COMMIT)
        ) == [f"exe 文件属性里的提交号（{OTHER_COMMIT}）不是本次构建的提交"]

    def test_spec_version_file_and_strings_are_read(self, tmp_path):
        version_file = "D:/build/gen/version_info-gym-cli-onefile.txt"
        spec = tmp_path / "gym-cli-onefile.spec"
        spec.write_text(f'version=r"{version_file}"\nversion=r"{version_file}"\n', encoding="utf-8")
        assert check_version_files.spec_version_file(spec) == Path(version_file)
        spec.write_text(f'version=r"{version_file}"\nversion=r"D:/other.txt"\n', encoding="utf-8")
        with pytest.raises(SystemExit, match="version 参数"):
            check_version_files.spec_version_file(spec)
        # 版本文件是一个 Python 表达式，取值按语法树读，不取决于字符串字面量写成 u'...' 还是 u"..."。
        strings = tmp_path / "version_info.txt"
        strings.write_text(
            "[StringStruct(u'Comments', u'commit abc'), StringStruct(u'FileVersion', u'1.0.0')]", encoding="utf-8",
        )
        assert check_version_files.version_file_strings(strings) == {"Comments": "commit abc", "FileVersion": "1.0.0"}
        strings.write_text('StringStruct(u"Comments", u"a \\"quoted\\" C:\\\\ value")', encoding="utf-8")
        assert check_version_files.version_file_strings(strings) == {"Comments": 'a "quoted" C:\\ value'}
        strings.write_text("StringStruct(u'Comments', u'a 'quote' value)", encoding="utf-8")
        with pytest.raises(SyntaxError):
            check_version_files.version_file_strings(strings)


def fake_cases(monkeypatch, *, passed=True, abort=None):
    """把 Smoke 的各个用例方法换成只往 self.cases 追加一条假记录的函数，进程查询与解压目录扫描也换成固定结果。"""
    def case(self, *arguments):
        if abort is not None:
            raise abort
        self.cases.append({"id": "case", "checks": {}, "passed": passed})

    for name in (
        "cli", "web_startup", "web_http", "probe", "db", "logs", "versions", "cold_start",
    ):
        monkeypatch.setattr(smoke.Smoke, name, case)
    monkeypatch.setattr(smoke, "processes_named", lambda name: [])
    monkeypatch.setattr(smoke, "mei_dirs", lambda: {})


class TestSmokePlumbing:
    def test_environment_drops_secrets_and_every_python_setting(self):
        environment = {
            "PATH": "kept", "DB_PASSWORD": "x", "TEST_DB_PASSWORD": "x", "GYM_JWT_SECRET": "x",
            "PYTHONWARNINGS": "error", "pythonhome": "x", "PYTHONPATH": "y",
        }
        with mock.patch.dict(smoke.os.environ, environment, clear=True):
            assert smoke.clean_env() == {"PATH": "kept"}

    def test_paths_are_written_relative_to_the_repository_or_in_full(self, tmp_path):
        assert smoke.display_path(common.REPO / "build" / "windows" / "x") == "build/windows/x"
        shown = smoke.display_path(tmp_path / "冒烟 运行")
        assert shown.endswith("冒烟 运行") and "\\" not in shown

    def test_output_is_normalized_and_a_timed_out_run_has_no_exit_code(self):
        exit_code, out, err = smoke.normalize({
            "exit": None, "stdout": "usage: gym-cli.exe [options]\n", "stderr": "a.py: error: x\nserver process [12]\n",
        })
        assert exit_code is None
        assert out == "usage: <prog> [options]\n"
        assert err == "<prog>: error: x\nserver process [<pid>]\n"
        assert smoke.normalize({"exit": "3", "stdout": "", "stderr": ""}) == (3, "", "")

    @pytest.mark.parametrize(("result", "checks", "expected_checks", "passed"), [
        # 有一项检查没有通过：用例记为不通过，没有通过的检查项原样记在结果里。
        ({"exit": 0}, {"退出码符合文档": True, "输出了程序说明": False},
         {"退出码符合文档": True, "输出了程序说明": False}, False),
        # 超时被强制结束的结果没有退出码，多出一项没有满足的检查。
        ({"exit": None, "timed_out": True}, {"退出码符合文档": True},
         {"在限定时间内结束": False, "退出码符合文档": True}, False),
        ({"exit": 0}, {"退出码符合文档": True}, {"退出码符合文档": True}, True),
    ])
    def test_a_case_passes_only_when_no_check_fails_and_it_did_not_time_out(
        self, runner, result, checks, expected_checks, passed,
    ):
        case = runner()
        recorded = case.record("cli/onefile/help", {**result, "stdout": "", "stderr": ""}, checks)
        assert recorded is passed
        assert (case.cases[-1]["passed"], case.cases[-1]["checks"]) == (passed, expected_checks)

    @pytest.mark.parametrize(("exe_change", "source_change", "unmet"), [
        ({"exit": 1}, {}, ["与源码入口的退出码一致"]),
        ({"stdout": "别的输出\n"}, {}, ["标准输出与源码入口一致"]),
        ({"stderr": "回溯\n"}, {}, ["标准错误与源码入口一致"]),
        # 只有一边不能按 UTF-8 解码时，两边输出相同也不通过。
        ({"stdout_encoding": "gbk"}, {}, ["重定向输出是 UTF-8（与源码入口相同）"]),
        ({}, {"stderr_encoding": "gbk"}, ["重定向输出是 UTF-8（与源码入口相同）"]),
        # 两边的输出相同，但都是导入期故障：这一项看的是 exe 的输出里有没有故障标记。
        ({"stdout": "ModuleNotFoundError: No module named x\n"}, {"stdout": "ModuleNotFoundError: No module named x\n"},
         ["没有导入期或加载期故障"]),
    ])
    def test_compared_checks_name_what_differs_from_the_source_entry(self, exe_change, source_change, unmet):
        result = {"exit": 0, "stdout": "输出\n", "stderr": "", "stdout_encoding": "utf-8", "stderr_encoding": ""}
        assert all(smoke.compared_checks(result, result).values())
        checks = smoke.compared_checks({**result, **exe_change}, {**result, **source_change})
        assert [name for name, ok in checks.items() if not ok] == unmet

    def test_a_subprocess_that_does_not_finish_in_time_is_a_failed_result(self, tmp_path, monkeypatch):
        monkeypatch.setattr(smoke, "processes_named", lambda name: [])
        result = smoke.run([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, timeout=1)
        assert (result["timed_out"], result["exit"], result["ended_children"]) == (True, None, [])
        assert "没有结束" in result["stderr"]
        finished = smoke.run([sys.executable, "-c", "print('done')"], tmp_path, timeout=60)
        assert "timed_out" not in finished and finished["exit"] == 0 and finished["stdout"].strip() == "done"

    def test_stopping_a_process_tree_ends_the_child_that_runs_the_python_code(self, monkeypatch):
        class Launched:
            pid = 11
            killed = False

            def kill(self):
                self.killed = True

        launched = Launched()
        listed = {"gym-web.exe": [{"pid": 11, "parent": 5}, {"pid": 12, "parent": 11}, {"pid": 90, "parent": 3}]}
        monkeypatch.setattr(smoke, "processes_named", lambda name: listed[name])
        killed = []
        monkeypatch.setattr(smoke, "kill_pid", killed.append)
        assert smoke.stop_tree(launched, "gym-web.exe") == [12]
        assert (launched.killed, killed) == (True, [12])

    @staticmethod
    def stopped_server(monkeypatch, listings, killed=None):
        """stop_server 在给定的一串进程清单下的结果：清单按取用顺序给出，None 表示取不到。

        killed 是一个列表，收被结束的进程号；不给时不收。
        """
        answers = iter(listings)
        monkeypatch.setattr(smoke, "processes_named", lambda name: next(answers))
        monkeypatch.setattr(smoke, "stop_process", lambda process: None)
        monkeypatch.setattr(smoke, "kill_pid", (killed if killed is not None else []).append)
        monkeypatch.setattr(smoke, "wait_until", lambda predicate, timeout: True)
        monkeypatch.setattr(smoke.time, "sleep", lambda seconds: None)

        class Launched:
            pid = 1

        return smoke.stop_server(Launched(), "gym-testtool.exe", 5000)

    def test_stopping_the_server_ends_the_child_that_keeps_the_port(self, monkeypatch):
        parent, child = {"pid": 1, "parent": 10}, {"pid": 2, "parent": 1}
        stopped = self.stopped_server(monkeypatch, [[parent, child], [child], []])
        assert (stopped["family"], stopped["survivors"], stopped["leftovers"]) == ([parent, child], [child], [])

    def test_only_the_children_of_the_launched_process_are_killed(self, monkeypatch):
        parent, child = {"pid": 1, "parent": 10}, {"pid": 2, "parent": 1}
        # 同名的另一个进程的父进程号不是启动时拿到的 PID：它属于另一次冒烟或事先就在运行的程序。
        stranger = {"pid": 90, "parent": 3}
        killed = []
        stopped = self.stopped_server(monkeypatch, [[parent, child, stranger], [child, stranger], [stranger]], killed)
        assert (stopped["survivors"], killed) == ([child], [2])
        # 它没有被结束，收尾时还在，所以这次运行因残留进程不通过。
        assert stopped["leftovers"] == [stranger]

    def test_a_missing_process_list_never_passes_as_no_leftover(self, monkeypatch):
        stopped = self.stopped_server(monkeypatch, [None, None, None])
        assert stopped["leftovers"] == [{"listing": "failed"}]
        assert (stopped["family"], stopped["survivors"]) == ([], [])

    @pytest.fixture
    def runner(self, monkeypatch, tmp_path):
        monkeypatch.setattr(common, "GEN", tmp_path / "gen")
        return lambda root=None: smoke.Smoke(
            root or tmp_path / "冒烟 运行", ["onedir", "onefile"], list(smoke.ALL_ENTRIES), build_context(),
        )

    def results(self):
        return json.loads((common.GEN / "smoke-results.json").read_text(encoding="utf-8"))

    def test_run_writes_the_results_file_outside_the_repository(self, runner, monkeypatch):
        fake_cases(monkeypatch)
        assert runner().run() == 0
        results = self.results()
        assert (results["cases"], results["passed"], results["failed"], results["aborted"]) == (16, 16, 0, None)
        assert len(results["details"]) == 16
        assert results["started_root"].endswith("冒烟 运行")
        assert results["commit"] == COMMIT and results["product_version"] == "1.0.0"

    def test_a_failed_case_makes_the_run_fail(self, runner, monkeypatch):
        fake_cases(monkeypatch, passed=False)
        assert runner().run() == 1
        assert (self.results()["passed"], self.results()["failed"]) == (0, 16)

    def test_an_error_in_a_case_still_finishes_and_reports_it(self, runner, monkeypatch):
        fake_cases(monkeypatch, abort=RuntimeError("boom"))
        assert runner().run() == 1
        results = self.results()
        assert results["aborted"] == "RuntimeError: boom" and results["details"] == []

    def test_leftover_processes_make_the_run_fail(self, runner, monkeypatch):
        fake_cases(monkeypatch)
        monkeypatch.setattr(smoke, "processes_named", lambda name: [{"pid": 7}] if name == "gym-web.exe" else [])
        assert runner().run() == 1
        assert self.results()["leftover_processes"] == {"gym-web.exe": [{"pid": 7}]}

    def test_a_process_scan_that_fails_is_recorded_and_fails_the_run(self, runner, monkeypatch):
        fake_cases(monkeypatch)
        monkeypatch.setattr(smoke, "processes_named", lambda name: (_ for _ in ()).throw(OSError("no powershell")))
        assert runner().run() == 1
        results = self.results()
        assert results["leftover_scan_error"] == "OSError: no powershell" and results["aborted"] is None


class TestSmokeRoot:
    """smoke.py 开始时对 --root 目录的删除只针对冒烟自己的目录。用例不真的执行，只记下交给 Smoke 的目录。"""

    @staticmethod
    def start(monkeypatch, tmp_path, capsys, root):
        """带着 --root root 运行 smoke.main（默认的冒烟目录指到 tmp_path/default-root）。

        返回（退出码, 标准错误, 交给 Smoke 的目录）；Smoke 没有被创建时目录是 None。
        """
        fake_git(monkeypatch, head=COMMIT, dirty=False)
        monkeypatch.setattr(smoke, "DEFAULT_ROOT", tmp_path / "default-root")
        handed = []

        def run(self):
            handed.append(self.root)
            return 0

        monkeypatch.setattr(smoke.Smoke, "run", run)
        code = smoke.main(["--root", str(root)])
        return code, capsys.readouterr().err, handed[0] if handed else None

    def test_a_directory_without_the_marker_is_left_alone_and_reported(self, tmp_path, capsys, monkeypatch):
        target = tmp_path / "somewhere-else"
        target.mkdir()
        (target / "keep.txt").write_text("x", encoding="utf-8")
        code, errors, handed = self.start(monkeypatch, tmp_path, capsys, target)
        assert (code, handed) == (common.EXIT_BAD_PRECONDITION, None)
        assert (target / "keep.txt").read_text(encoding="utf-8") == "x"
        assert not target.joinpath(smoke.ROOT_MARKER).exists()
        assert "不删除它" in errors

    @pytest.mark.parametrize("marked", [False, True], ids=["还不存在的目录", "上一次冒烟留下的目录"])
    def test_a_new_or_marked_directory_becomes_an_empty_marked_one(self, tmp_path, capsys, monkeypatch, marked):
        target = tmp_path / "smoke-here"
        if marked:
            target.mkdir()
            (target / "case-from-last-run").mkdir()
            target.joinpath(smoke.ROOT_MARKER).write_text("last run", encoding="utf-8")
        code, _, handed = self.start(monkeypatch, tmp_path, capsys, target)
        assert (code, handed) == (0, target)
        assert [path.name for path in target.iterdir()] == [smoke.ROOT_MARKER]

    def test_the_default_directory_is_replaced_without_the_marker(self, tmp_path, capsys, monkeypatch):
        target = tmp_path / "default-root"
        target.mkdir()
        (target / "leftover").write_text("x", encoding="utf-8")
        code, _, handed = self.start(monkeypatch, tmp_path, capsys, target)
        assert (code, handed) == (0, target)
        assert [path.name for path in target.iterdir()] == [smoke.ROOT_MARKER]
