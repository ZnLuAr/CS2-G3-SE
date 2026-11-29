"""课程标签与推荐的 CLI 交互处理器；授权和事务由 Logic 与服务处理。"""

from __future__ import annotations

from collections.abc import Callable

from src.logic.recommendation_logic import RecommendationLogic
from src.models.contracts import Actor, CourseTagInput, RecommendationQuery, Role
from src.ui.cli import formatters, prompts


class RecommendationHandler:
    """采集标签与推荐输入，调用用例并展示固定 View。"""

    def __init__(
        self,
        logic: RecommendationLogic,
        get_actor: Callable[[], Actor],
        *,
        timezone_name: str,
    ) -> None:
        self._logic = logic
        self._get_actor = get_actor
        self._timezone_name = timezone_name

    @property
    def current_role(self) -> Role:
        """取得菜单展示使用的当前角色，实际权限由服务复核。"""
        return self._get_actor().role

    def recommend_courses(self) -> None:
        """会员查本人推荐；前台和管理员输入目标会员编号；推荐数量限定 1～20。"""
        actor = self._get_actor()
        member_id = actor.member_id if actor.role == "member" else prompts.prompt_member_id()
        top_n = prompts.prompt_int("推荐数量（1～20，q 取消）：", minimum=1, maximum=20)
        page = self._logic.recommend_courses(actor, RecommendationQuery(member_id=member_id, top_n=top_n))
        if not page.items:
            print("暂无推荐。")
            return
        print(formatters.format_recommendations(page, timezone_name=self._timezone_name))

    def add_course_tag(self) -> None:
        """读取课程编号和标签，确认后调用写用例；取消或拒绝确认不写库。"""
        actor = self._get_actor()
        course_id = prompts.prompt_int("课程编号（q 取消）：", minimum=1)
        tag = prompts.prompt_text("标签（1～32 位小写字母、数字、下划线或短横线，以字母开头）：")
        if not prompts.prompt_confirm(f"确认给课程 {course_id} 添加标签 {tag}？"):
            return
        view = self._logic.add_course_tag(actor, CourseTagInput(course_id=course_id, tag=tag))
        print(formatters.format_course_tag(view, timezone_name=self._timezone_name))

    def remove_course_tag(self) -> None:
        """读取课程编号和标签，确认后调用删除用例；标签不存在时展示未删除结果。"""
        actor = self._get_actor()
        course_id = prompts.prompt_int("课程编号（q 取消）：", minimum=1)
        tag = prompts.prompt_text("标签：")
        if not prompts.prompt_confirm(f"确认移除课程 {course_id} 的标签 {tag}？"):
            return
        view = self._logic.remove_course_tag(actor, course_id, tag)
        print(formatters.format_course_tag_removal(view, timezone_name=self._timezone_name))

    def list_course_tags(self) -> None:
        """按课程编号分页浏览标签；课程不存在由服务统一处理。"""
        from src.ui.cli.menus import browse_pages

        actor = self._get_actor()
        course_id = prompts.prompt_int("课程编号（q 取消）：", minimum=1)
        browse_pages(
            lambda paging: self._logic.list_course_tags(actor, course_id, paging),
            lambda page: formatters.format_course_tags(page, timezone_name=self._timezone_name),
        )
