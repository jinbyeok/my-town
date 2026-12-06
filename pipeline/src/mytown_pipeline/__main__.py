import sys

from .cli import main

# 병렬 빌드의 작업 프로세스(spawn)가 이 모듈을 다시 읽으므로 직접 실행할 때만 명령을 돈다
if __name__ == "__main__":
    sys.exit(main())
