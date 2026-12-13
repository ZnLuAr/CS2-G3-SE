"""本机日志查询入口的薄启动脚本：与 `python -m src.cmd.logs` 的行为一致。"""

from __future__ import annotations

from src.cmd.logs import main

if __name__ == "__main__":
    raise SystemExit(main())
