"""命令行界面入口的薄启动脚本：与仓库根目录 `python main.py` 的行为一致。"""

from __future__ import annotations

from main import main

if __name__ == "__main__":
    raise SystemExit(main())
