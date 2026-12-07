#!/usr/bin/env python3
"""V2 日报流水线入口（仓库根目录可直接运行）。

`scripts/v2/` 是包，直接 `python -m v2` 要求当前目录是 `scripts/`，或者把
`scripts/` 放进 `PYTHONPATH`；而文档与自动化都在仓库根目录执行。这个薄壳
只做一件事：把 `scripts/` 加进导入路径，再转给 `v2.cli.main`。

这样 `out/`、`data/` 这些相对路径始终相对仓库根目录解析，命令也不必再写
`cd scripts && ...`。

用法：
    python scripts/daily_v2.py base 261207
    python scripts/daily_v2.py plan 261207
    python scripts/daily_v2.py --help
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from v2.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
