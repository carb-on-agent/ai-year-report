#!/usr/bin/env python3
"""从已安装的 Skill 目录直接启动 AI Year Report。"""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ai_year_report.cli import main

    sys.exit(main())
