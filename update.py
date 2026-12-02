"""수집 + 화면 생성을 한 번에. 작업 스케줄러나 GitHub Actions 가 이 파일을 실행한다."""
import os
import sys
from datetime import datetime

import build
import collect
import config as C


def run():
    print(f"\n===== {datetime.now():%Y-%m-%d %H:%M} =====")
    collect.main()
    build.main()


if os.environ.get("GITHUB_ACTIONS"):      # Actions 에서는 로그를 화면(실행 기록)에 남긴다
    run()
else:
    with open(C.ROOT / "update.log", "a", encoding="utf-8") as f:
        sys.stdout = sys.stderr = f
        run()
