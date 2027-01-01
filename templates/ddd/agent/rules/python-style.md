---
description: Python 이름, 타입, 로깅, 포맷
globs:
  - "**/*.py"
alwaysApply: false
---

# Python 스타일

- 모듈·함수·변수는 snake_case, 클래스와 Pydantic 모델은 PascalCase, 상수와 에러 코드는 UPPER_SNAKE_CASE.
- 공개 함수와 메서드에는 타입 힌트를 단다. router 함수에는 `response_model`과 반환 타입을 적는다.
- 요청·응답 모델은 `presentation/schemas.py`의 Pydantic 모델로 명시한다. domain 객체를 그대로 응답으로 내보내지 않는다.
- domain 객체는 dataclass나 일반 클래스로 쓴다. Pydantic은 presentation과 config에서만 쓴다.
- I/O가 있는 포트와 service 메서드는 `async`로 쓴다.
- 로거는 `app.shared.logging.logger.get_logger(__name__)`. `print`를 쓰지 않는다. 비밀 값과 개인정보를 로그에 남기지 않는다.
- 포맷과 lint는 ruff다: `uv run ruff format .`, `uv run ruff check --fix .` (gate는 확인만 한다).
- lint를 끄지 않는다: 파일 단위 `# ruff: noqa`, 하위 폴더 `ruff.toml`, `pyproject.toml`의 `per-file-ignores`나 `app`·`tests`·`tools`를 빼는 `exclude`는 gate가 실패시킨다. 줄 단위 `# noqa: <코드>`는 이유를 주석으로 남길 때만 쓴다.
- 코드 주석과 docstring은 영어로, 왜 그렇게 했는지를 쓴다.
