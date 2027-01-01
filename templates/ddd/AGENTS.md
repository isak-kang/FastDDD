# 프로젝트 규칙 (FastAPI + DDD)

FastAPI + DDD 백엔드다. 이 파일이 규칙 원본이고, 세부 규칙은 `agent/rules/`에 두어 필요할 때 읽는다.

## 완료 기준

- 작업의 끝은 `uv run python -m tools.gate` 종료 코드 0이다. "다 된 것 같다"로 끝내지 않는다.
- gate가 실패하면 출력된 위치를 고친다. `.importlinter`, `pytest.ini`, 기존 시험을 고쳐서 통과시키지 않는다.
- 같은 실패가 3번 반복되면 멈추고 사용자에게 상황을 보고한다.

## 구조

```text
app/
  contexts/{ctx}/      # 기능(bounded context) 단위
    domain/            # 규칙: aggregate, repository 포트, errors.py
    application/       # 유스케이스: service, dto
    infrastructure/    # repository 구현, 이 context 전용 외부 연동
    presentation/      # router, schemas
    dependencies.py    # 포트에 구현체 주입
  api/                 # router 집계, health
  platform/            # 여러 context가 같이 쓰는 DB·Redis 클라이언트, 스케줄러
  shared/              # 응답 envelope, 공통 예외, 로깅, 미들웨어
  config/              # settings, components, lifespan
tests/contexts/{ctx}/
```

## 의존 방향 (gate가 검사)

- presentation → application → domain. 거꾸로 import하지 않는다.
- application은 infrastructure와 platform을 모른다. domain의 repository 포트만 쓴다.
- presentation은 infrastructure를 직접 import하지 않는다. `dependencies.py`를 거친다.
- domain은 fastapi, pydantic, DB·HTTP 클라이언트, config, platform을 import하지 않는다.
- context끼리 import하지 않는다. shared와 platform은 contexts를 모른다.

## 정해진 일은 명령으로

| 할 일 | 명령 |
|---|---|
| 새 context | `uv run python -m tools.scaffold context <name>` |
| 새 설정 컴포넌트 | `uv run python -m tools.scaffold config <name>` |
| 완료 판정 | `uv run python -m tools.gate` (빠른 확인 `--quick`) |
| 스킬·규칙 동기화 | `uv run python -m tools.agent_sync` |

생성기가 만드는 파일과 router 등록을 손으로 만들지 않는다.

## 코드 규칙 요약

- 응답은 `ApiResponse.success()`, 데이터가 없으면 `ApiResponse.no_content()`(HTTP 200, `data: null`). envelope에는 항상 `data`가 있다.
- context 에러는 `contexts/{ctx}/domain/errors.py`에 `(status, code, message)` enum과 `{Ctx}Error(DomainError)`로 둔다.
- `FastAPI(debug=...)`를 켜지 않는다.
- 새 환경 변수는 component, `.env.example`, `docs/environment.md`를 함께 고친다.
- 시험은 네트워크를 쓰지 않는다. 가짜 객체와 `app.dependency_overrides`를 쓴다.
- lint와 format은 ruff다.

## 작업 방식

- 기능은 `start-feature`, 리팩토링은 `start-refactoring`, 리뷰는 `review-code` 스킬을 따른다.
- 한 번에 context 하나씩 작게 바꾼다.
- 스킬·규칙 원본은 `agent/`다. `.claude/`, `.cursor/`, `.agents/`의 생성 파일은 고치지 않는다.

## 세부 규칙

| 파일 | 읽을 때 |
|---|---|
| `agent/rules/architecture.md` | 레이어 책임, 파일 위치, repository 이름 |
| `agent/rules/api-response.md` | 응답 envelope, 에러 코드, 예외 |
| `agent/rules/config-and-resources.md` | 설정, 환경 변수, lifespan, 외부 리소스 |
| `agent/rules/testing.md` | 시험 작성 |
| `agent/rules/python-style.md` | 이름, 타입, 로깅 |
| `agent/rules/workflow.md` | 기능·리팩토링 절차, gate 사용법 |

## 실행

```bash
uv sync --extra dev
uv run uvicorn main:app --reload
uv run python -m tools.gate
```
