"""查询参数声明形式的运行期表现：约束别名在默认值写法下丢失，在 `Annotated` 带查询声明的写法下保留。

静态守卫（`tests/contracts/test_web_query_declaration.py`）里别名相关的放行规则在这里都有对应的
运行期依据；框架升级后如果这里变了，守卫的规则要跟着复核。
"""

from __future__ import annotations

from typing import Annotated, Optional

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import FastAPI, Query
from fastapi.testclient import TestClient

from src.web.schemas import BusinessId


def _default_value_route(x: BusinessId = Query()) -> str:
    return x


def _annotated_without_query_route(x: Annotated[BusinessId, "description"] = Query()) -> str:
    return x


def _annotated_query_route(x: Annotated[BusinessId, Query()]) -> str:
    return x


def _annotated_bare_query_route(x: Annotated[BusinessId, Query]) -> str:
    return x


def _nullable_union_route(x: BusinessId | None = Query(None)) -> str | None:
    return x


def _optional_subscript_route(x: Optional[BusinessId] = Query(None)) -> str | None:
    return x


def _annotated_query_with_default_route(x: Annotated[BusinessId, Query()] = Query()) -> str:
    return x


def _status_codes(route) -> dict[str, int]:
    """给路由挂一个临时应用，返回 x 缺省、取 0、12、abc 四种情况下的响应状态码。"""
    app = FastAPI()
    app.get("/probe")(route)
    with TestClient(app) as client:
        codes = {"missing": client.get("/probe").status_code}
        for value in ("0", "12", "abc"):
            codes[value] = client.get("/probe", params={"x": value}).status_code
    return codes


def test_default_value_forms_drop_alias_constraints():
    """默认值写法下别名上的约束被丢掉，非法值也返回 200。

    注解是约束别名本身，或是元数据里没有 `Query` 的 `Annotated`，结果一样；两种写法的参数都是必填。
    """
    assert _status_codes(_default_value_route) == {"missing": 422, "0": 200, "12": 200, "abc": 200}
    assert _status_codes(_annotated_without_query_route) == {
        "missing": 422, "0": 200, "12": 200, "abc": 200,
    }


def test_annotated_query_form_keeps_alias_constraints():
    """`Annotated[别名, Query(...)]` 写法下非法值按 422 拒绝。"""
    assert _status_codes(_annotated_query_route) == {"missing": 422, "0": 422, "12": 200, "abc": 422}


def test_annotated_bare_query_form_keeps_alias_constraints():
    """`Annotated[别名, Query]`（元数据是不带括号的类名）同样保留约束，非法值按 422 拒绝。"""
    assert _status_codes(_annotated_bare_query_route) == {"missing": 422, "0": 422, "12": 200, "abc": 422}


def test_nullable_union_form_keeps_alias_constraints():
    """`别名 | None = Query(None)` 写法下参数可缺省，传了值仍按别名约束校验。"""
    assert _status_codes(_nullable_union_route) == {"missing": 200, "0": 422, "12": 200, "abc": 422}


def test_optional_subscript_form_keeps_alias_constraints():
    """`Optional[别名] = Query(None)` 写法下参数可缺省，传了值仍按别名约束校验。"""
    assert _status_codes(_optional_subscript_route) == {"missing": 200, "0": 422, "12": 200, "abc": 422}


def test_annotated_query_with_default_is_rejected_at_registration():
    """`Annotated[别名, Query(...)]` 又另给 `Query(...)` 默认值：路由注册期就被拒绝，不是可用的声明形式。"""
    app = FastAPI()

    with pytest.raises(AssertionError, match="Annotated"):
        app.get("/probe")(_annotated_query_with_default_route)
