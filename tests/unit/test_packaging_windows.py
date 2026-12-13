"""Windows 打包脚本（packaging/windows/）里不依赖 Windows 和构建环境的单元测试。

覆盖版本号与标签的解析、提交号与版本号的取值规则、requirements 与约束文件的读取、版本资源文本的
生成、构建方信息、解释器版本自检和发布目录的文件清单。不执行 git、不构建：读 Git 检出的函数用
monkeypatch 换成固定返回值；唯一的子进程是解释器版本自检里对当前解释器的一次 python -c。
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import platform
import re
import sys

import pytest

PACKAGING_WINDOWS = Path(__file__).resolve().parents[2] / "packaging" / "windows"

# 这些脚本按文件名互相导入（目录名 packaging 与 PyInstaller 依赖的同名第三方包重名，不能按包名导入），
# 这里用同样的方式加载它们。
sys.path.insert(0, str(PACKAGING_WINDOWS))
import common
import create_venv
import make_archives
import make_version_info
import write_build_info

COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER_COMMIT = "89abcdef0123456789abcdef0123456789abcdef"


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

    def test_comments_carry_build_identity_and_read_back(self):
        match = re.search(r"StringStruct\(u'Comments', u'([^']*)'\)", self.render())
        assert match is not None
        assert make_version_info.comment_fields(match.group(1)) == {
            "commit": COMMIT, "built": "2026-12-13T00:00:00Z", "python": "3.13.9",
            "pyinstaller": "6.22.3", "form": "onefile",
        }

    def test_version_numbers_fill_fixed_file_info_and_strings(self):
        text = self.render()
        assert "filevers=(1, 2, 3, 0)" in text
        assert "StringStruct(u'FileVersion', u'1.2.3')" in text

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

    def test_falls_back_to_now_without_git_checkout(self):
        context = common.BuildContext(
            commit=COMMIT, version="1.0.0", tag=None, version_source="--version",
            tracked_tree_dirty=None, git_checkout=False,
        )
        timestamp = make_archives.zip_timestamp(context)
        now = datetime.now(timezone.utc)
        assert timestamp[:3] == (now.year, now.month, now.day) and len(timestamp) == 6
