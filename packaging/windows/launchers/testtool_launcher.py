"""冒烟专用的辅助入口，不随发布包分发。

web-nodb：按 src.web.main.main() 相同的方式读取配置并创建应用，但让 uvicorn 跳过应用的
          lifespan（数据库连接和后台任务在 lifespan 里启动），用来在没有数据库时验证冻结后的
          HTTP 栈能处理请求。这不是发布入口的行为。
probe：   在冻结环境里逐项检查本地扩展、时区数据、MySQL 方言、结构脚本读取、文件锁和编码设置，
          结果以一行 JSON 输出；全部通过返回 0，否则返回 1。
"""

from __future__ import annotations

import sys


def _argon2_roundtrip() -> dict[str, object]:
    """探测打包进去的 argon2 能算能验：正确口令要通过校验，错误口令要被拒绝，否则抛错。"""
    from src.security.passwords import hash_password, verify_password

    hashed = hash_password("smoke-password")
    verified = verify_password("smoke-password", hashed)
    wrong_password_rejected = not verify_password("smoke-password-2", hashed)
    if not (verified and wrong_password_rejected):
        # 只把结果写成 False 的话这一项会被记成通过：冒烟只看每一项的 ok，不看这一项的值。
        raise AssertionError("打包进去的 argon2 校验口令的结果不对：正确口令没有通过，或错误口令没有被拒绝")
    return {
        "hash_prefix": hashed.split("$")[1],
        "verified": verified,
        "wrong_password_rejected": wrong_password_rejected,
    }


def _pydantic_validate() -> dict[str, object]:
    """探测打包进去的 pydantic 按模型里的校验规则处理输入：用户名被规范化、非法用户名被拒绝，否则抛错。"""
    from pydantic import ValidationError

    from src.web.schemas import LoginRequest

    accepted = LoginRequest(username=" Demo_Member ", password="secret-pass-1")
    try:
        LoginRequest(username="x", password="secret-pass-1")
        rejected = None
    except ValidationError as exc:
        rejected = exc.error_count()
    if accepted.username != "demo_member" or rejected is None:
        # 用户名的规范化没有生效时带空格大小写的输入照样通过，不抛错的话这一项会被记成通过。
        raise AssertionError("打包进去的 pydantic 校验登录请求的结果不对：用户名没有被规范化，或非法的用户名没有被拒绝")
    return {"normalized_username": accepted.username, "invalid_username_error_count": rejected}


def _serve_without_lifespan() -> None:
    import uvicorn

    from src.config import load_config
    from src.web.main import create_app

    settings = load_config()
    uvicorn.run(
        create_app(settings),
        host=settings.web.host,
        port=settings.web.port,
        lifespan="off",
    )


def _probe() -> int:
    import hashlib
    import json
    import locale
    from pathlib import Path
    import tempfile
    from types import SimpleNamespace

    report = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "python": sys.version.split()[0],
        "executable": Path(sys.executable).name,
        "bundle_dir": Path(getattr(sys, "_MEIPASS", ".")).name,
        "utf8_mode": sys.flags.utf8_mode,
        "stdout_encoding": sys.stdout.encoding,
        "preferred_encoding": locale.getpreferredencoding(False),
        "checks": {},
    }

    def check(name: str, function) -> None:
        try:
            report["checks"][name] = {"ok": True, "value": function()}
        except Exception as exc:  # 每一项独立记录失败原因，不中断其余检查
            report["checks"][name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def native_imports() -> dict[str, str]:
        import importlib

        names = [
            "_cffi_backend", "argon2", "pydantic_core._pydantic_core",
            "cryptography.hazmat.bindings._rust", "greenlet._greenlet", "_ctypes",
            "msvcrt", "_ssl", "select", "tzdata", "zoneinfo",
        ]
        return {
            name: Path(file).name if (file := getattr(importlib.import_module(name), "__file__", None))
            else "builtin"
            for name in names
        }

    def jwt_roundtrip() -> dict[str, str]:
        import jwt

        secret = "smoke-secret-" * 4
        token = jwt.encode({"sub": "1"}, secret, algorithm="HS256")
        return {"decoded_sub": jwt.decode(token, secret, algorithms=["HS256"])["sub"]}

    def cryptography_rsa() -> dict[str, object]:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        signature = key.sign(b"smoke", padding.PKCS1v15(), hashes.SHA256())
        key.public_key().verify(signature, b"smoke", padding.PKCS1v15(), hashes.SHA256())
        return {"key_size": key.key_size, "signature_verified": True}

    def zoneinfo_lookup() -> dict[str, object]:
        import importlib.metadata
        from datetime import datetime
        import zoneinfo
        from zoneinfo import ZoneInfo

        zone = ZoneInfo("Asia/Shanghai")
        offset = datetime(2026, 7, 1, tzinfo=zone).utcoffset()
        try:
            tzdata_version: object = importlib.metadata.version("tzdata")
        except importlib.metadata.PackageNotFoundError:
            tzdata_version = None
        return {
            "zone": str(zone),
            "utcoffset_seconds": int(offset.total_seconds()),
            "tzdata_version": tzdata_version,
            "system_tzpath_entries": len(zoneinfo.TZPATH),
        }

    def sqlalchemy_dialect() -> dict[str, str]:
        # 走应用自己的建引擎路径：它按 mysql+pymysql 解析方言，这一步只创建引擎，不连接数据库。
        from src.config import AppSettings, DatabaseConfig
        from src.db.connection import create_engine

        settings = AppSettings(
            database=DatabaseConfig(
                host="127.0.0.1", port=1, database="smoke", username="smoke", password="smoke",
            ),
        )
        engine = create_engine(settings)
        try:
            return {
                "dialect_class": type(engine.dialect).__name__,
                "dbapi_module": engine.dialect.dbapi.__name__,
            }
        finally:
            engine.dispose()

    def pymysql_connect_refused() -> dict[str, int]:
        import pymysql

        try:
            pymysql.connect(
                host="127.0.0.1", port=1, user="smoke", password="smoke", connect_timeout=3,
            )
        except pymysql.err.OperationalError as exc:
            return {"error_code": int(exc.args[0])}
        raise AssertionError("端口 1 不应接受连接")

    def schema_script() -> dict[str, object]:
        import src.cmd.db

        bundle_root = Path(src.cmd.db.__file__).resolve().parents[2]
        path = bundle_root / "sql" / "001_initial_schema.sql"
        data = path.read_bytes()
        return {
            "path": path.relative_to(bundle_root).as_posix(),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    def init_database_reads_script() -> dict[str, object]:
        from src.cmd.db import init_database
        from src.errors.storage import InitializationError

        class RefusingConnection:
            # 只提供 init_database 在首次执行 SQL 前会读取的属性；首次执行即抛错。
            engine = SimpleNamespace(url=SimpleNamespace(database="smoke"))

            def execute(self, *args, **kwargs):
                raise RuntimeError("stand-in connection refuses every statement")

        try:
            init_database(RefusingConnection())
        except InitializationError as exc:
            return {"message": exc.message, "completed_tables": len(exc.completed_tables)}
        raise AssertionError("应当抛出 InitializationError")

    def file_lock() -> str:
        from src.logging._filelock import exclusive_file_lock

        with tempfile.TemporaryDirectory() as folder:
            with exclusive_file_lock(Path(folder) / "smoke.lock"):
                pass
        return "acquired_and_released"

    check("native_imports", native_imports)
    check("argon2_roundtrip", _argon2_roundtrip)
    check("jwt_roundtrip", jwt_roundtrip)
    check("pydantic_validate", _pydantic_validate)
    check("cryptography_rsa", cryptography_rsa)
    check("zoneinfo_lookup", zoneinfo_lookup)
    check("sqlalchemy_dialect", sqlalchemy_dialect)
    check("pymysql_connect_refused", pymysql_connect_refused)
    check("schema_script", schema_script)
    check("init_database_reads_script", init_database_reads_script)
    check("file_lock", file_lock)
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0 if all(item["ok"] for item in report["checks"].values()) else 1


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments == ["web-nodb"]:
        _serve_without_lifespan()
        return 0
    if arguments == ["probe"]:
        return _probe()
    print("用法：gym-testtool.exe web-nodb | probe", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
