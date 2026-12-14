"""数据库工具入口的薄启动脚本：与 `python -m src.cmd.db` 的行为一致（init、check、seed）。"""

from __future__ import annotations

from src.cmd.db import main

if __name__ == "__main__":
    raise SystemExit(main())
