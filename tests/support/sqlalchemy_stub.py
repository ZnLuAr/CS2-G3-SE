"""测试用 sqlalchemy 替身。

仓库环境装了真包时不做任何事；没装时提供一个可断言「字面 SQL」的替身，供
会员、卡产品、课包产品等仓储/服务测试共用。同一进程里多个测试模块先后调用
``install_sqlalchemy_stub`` 是安全的：只补缺失的名字，不替换已装的替身
（否则某个模块的 ``text()`` 工厂会把别的模块的断言弄坏）。
"""

from __future__ import annotations

import sys
import types


class StatementText:
    """替身语句：同时暴露 ``.text`` 与 ``.sql``，断言取哪个都不会踩编译结果。"""

    def __init__(self, sql: str) -> None:
        self.text = sql
        self.sql = sql

    def bindparams(self, *args, **kwargs):
        return self

    def __str__(self) -> str:
        return self.text


class StubModule(types.ModuleType):
    """对任意属性都返回一个可调用占位对象（导入链上的 column/select 等）。"""

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        child = StubModule(f"{self.__name__}.{item}")
        setattr(self, item, child)
        return child

    def __call__(self, *args, **kwargs):
        return self


_EXCEPTION_NAMES = (
    "SQLAlchemyError",
    "IntegrityError",
    "OperationalError",
    "ProgrammingError",
)


def _ensure_exceptions(module: types.ModuleType) -> None:
    """保证 sqlalchemy.exc 可用，并返回真实可 except 的异常类。"""
    existing = sys.modules.get("sqlalchemy.exc")
    if existing is not None:
        module.exc = existing
        return

    exc = StubModule("sqlalchemy.exc")
    sqlalchemy_error = type("SQLAlchemyError", (Exception,), {})
    exc.SQLAlchemyError = sqlalchemy_error
    for name in _EXCEPTION_NAMES[1:]:
        setattr(exc, name, type(name, (sqlalchemy_error,), {}))
    sys.modules["sqlalchemy.exc"] = exc
    module.exc = exc


def _ensure_submodules(module: types.ModuleType) -> None:
    """预注册常用子模块，``from sqlalchemy.orm import Session`` 才不会 404。"""
    for sub in ("orm", "engine", "dialects", "dialects.mysql", "pool", "types", "sql"):
        key = f"sqlalchemy.{sub}"
        if key in sys.modules:
            continue
        submodule = StubModule(key)
        submodule.__path__ = []
        sys.modules[key] = submodule
        parent_name, _, leaf = key.rpartition(".")
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, leaf, submodule)


def _ensure_lazy_getattr(module: types.ModuleType) -> None:
    """模块级 __getattr__（PEP 562）：没显式登记的名字也返回占位对象。"""
    if getattr(module, "__lazy_stub__", False):
        return

    def _lazy(name: str, _module=module):
        child = StubModule(f"sqlalchemy.{name}")
        setattr(_module, name, child)
        return child

    module.__getattr__ = _lazy
    module.__lazy_stub__ = True


def install_sqlalchemy_stub() -> types.ModuleType:
    """装替身（幂等）；仓库装了真包时原样返回真包。"""
    existing = sys.modules.get("sqlalchemy")
    if existing is not None and not getattr(existing, "__dsh_stub__", False):
        return existing

    if existing is None:
        try:
            import sqlalchemy as existing  # noqa: F401

            return existing
        except ModuleNotFoundError:
            existing = StubModule("sqlalchemy")
            sys.modules["sqlalchemy"] = existing

    existing.__dsh_stub__ = True
    existing.__path__ = getattr(existing, "__path__", [])
    existing.text = lambda sql: StatementText(sql)  # 统一字面 SQL 工厂
    _ensure_exceptions(existing)
    _ensure_submodules(existing)
    for name in ("Numeric", "DateTime", "bindparam", "Integer", "String", "Boolean"):
        if not hasattr(existing, name):
            setattr(existing, name, lambda *args, **kwargs: None)
    _ensure_lazy_getattr(existing)
    return existing
