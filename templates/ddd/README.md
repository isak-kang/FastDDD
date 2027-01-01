# FastAPI DDD 백엔드

FastAPI + DDD 백엔드 프로젝트다. 기능은 `app/contexts/{ctx}/` 단위로 나누고, 정해진 파일은 생성기(`tools.scaffold`)로 만들고, 완료 여부는 `tools.gate` 종료 코드로 판정한다.

## 빠른 시작

```bash
git init                             # Stop 훅이 git으로 바뀐 파일을 본다
uv sync --extra dev
cp .env.example .env                 # 선택. 없어도 기본값으로 돈다
uv run python -m tools.gate          # 0이면 통과
uv run uvicorn main:app --reload     # http://localhost:8000/api/health, 문서는 /docs
```

Python 3.11–3.13(`>=3.11,<3.14`)이 필요하다. 하한은 import-linter 2.18 요구 사항이다. uv가 맞는 버전을 받아 준다.

컨테이너로 실행할 때:

```bash
docker build -t my-backend .
docker run --rm -p 8000:8000 --env-file .env my-backend
```

## 구조

```text
main.py                    # create_app(): 로깅, CORS, 처리시간 미들웨어, 예외 핸들러, api_router
app/
  contexts/{ctx}/          # 기능(bounded context) 단위
    domain/                # aggregate, repository 포트(repository.py), errors.py
    application/           # service.py, dto.py
    infrastructure/        # repository 구현, 이 context 전용 외부 연동
    presentation/          # router.py, schemas.py
    dependencies.py        # 포트에 구현체 주입
  api/                     # router.py(router 집계), health.py
  platform/                # 여러 context가 같이 쓰는 DB·Redis 클라이언트, 스케줄러
  shared/                  # ApiResponse, 공통 예외(DomainError), 로깅, 미들웨어
  config/                  # settings, components/, lifespan
tests/
  contexts/{ctx}/          # test_{ctx}_domain.py, test_{ctx}_service.py, test_{ctx}_api.py
  tools/                   # tools/ 시험
tools/                     # scaffold, gate, agent_sync, hooks (표준 라이브러리만 사용)
agent/                     # 규칙·스킬 원본
```

`app/` 바로 아래에는 `api`, `config`, `contexts`, `platform`, `shared`만 둔다(gate가 검사).

## 코드는 어디에

| 무엇 | 어디 |
|---|---|
| 불변식, 상태 전이, 도메인 규칙 | `app/contexts/{ctx}/domain/{aggregate}.py` |
| repository 포트(ABC) | `app/contexts/{ctx}/domain/repository.py` |
| context 에러 코드와 예외 | `app/contexts/{ctx}/domain/errors.py` (`{Ctx}ErrorCode`, `{Ctx}Error(DomainError)`) |
| 유스케이스 조합, DTO 변환 | `app/contexts/{ctx}/application/` |
| 쿼리, 매핑, 외부 API 호출 구현 | `app/contexts/{ctx}/infrastructure/` |
| router, 요청·응답 스키마 | `app/contexts/{ctx}/presentation/` |
| 포트에 구현체 주입 | `app/contexts/{ctx}/dependencies.py` |
| 여러 context가 쓰는 연결(DB 엔진, Redis 클라이언트) | `app/platform/` |
| 공통 응답, 공통 예외, 로깅, 미들웨어 | `app/shared/` |
| router 집계, health | `app/api/` |

의존 방향은 `.importlinter`가 강제한다. presentation → application → domain만 허용하고, context끼리 import하지 않는다. 자세한 내용은 `agent/rules/architecture.md`에 있다.

## 명령

| 명령 | 하는 일 |
|---|---|
| `uv run python -m tools.scaffold context <name> [--aggregate <name>] [--prefix /path] [--dry-run]` | context 폴더 전체와 시험 파일을 만들고 `app/api/router.py`의 `# fastddd:routers:start` ~ `end` 사이에 등록한다. 기본 repository는 in-memory다. URL prefix 기본값은 context 이름의 단수 kebab-case(`/order`, `/user-profile`)이고, 복수형 URL이 필요하면 `--prefix /orders`처럼 준다 |
| `uv run python -m tools.scaffold config <name> [--dry-run]` | `app/config/components/<name>.py`를 만들고 `Settings`, `.env.example`, `docs/environment.md`에 연결한다 |
| `uv run python -m tools.gate [--quick \| --ci] [--only <stages>] [--json] [--root <path>]` | 완료 판정 (아래) |
| `uv run python -m tools.agent_sync [--check] [--root <path>]` | `agent/` 원본으로 도구별 스킬·규칙 파일을 만든다. 종료 코드 0 일치(또는 동기화 완료), 2 어긋남, 1 오류 |

생성기는 이름을 검사한다(snake_case, 예약어·이미 있는 이름 거절). 기존 파일은 덮어쓰지 않는다. 종료 코드는 0 성공, 2 거절(이름 오류, 이미 있음 등), 1 예상 못 한 오류(그 실행에서 쓴 파일은 되돌림)다.

## gate

단계를 순서대로 실행한다.

| 단계 | 검사 |
|---|---|
| 1. structure | context 필수 파일, router 등록, `tests/contexts/{ctx}/` 시험 파일, `app/` 최상위 폴더 |
| 2. lint | `ruff check`, `ruff format --check` |
| 3. imports | `.importlinter` 계약 |
| 4. agent | 생성 파일과 `agent/` 원본 일치, `AGENTS.md`·`CLAUDE.md` 토큰 예산 |
| 5. test-integrity | 이유 없는 `skip`·`xfail`, `pytest.ini`로 시험 빼기 |
| 6. tests | pytest (커버리지 기준 포함) |

| 종료 코드 | 뜻 |
|---|---|
| 0 | 통과 |
| 2 | 실패. 출력된 위치를 고친다 |
| 1 | 실행 불가(환경 문제) |

- 기본: 모든 단계를 실행하고 첫 실패에서 멈춘다. 작업의 완료 판정용이다.
- `--ci`: 첫 실패에서 멈추지 않고 모든 실패를 보고한다. CI 최종 판정용이다. 통과할 때 실행하는 단계는 기본과 같다.
- `--quick`: 작업 중 빠른 확인과 Stop 훅용. tools 시험과 커버리지를 빼고 첫 실패에서 멈춘다.
- `--only structure,lint`: 고른 단계만 실행한다. `--json`: 결과를 JSON으로 출력한다. `--root`: 프로젝트 루트를 지정한다(기본은 가장 가까운 `pyproject.toml` 폴더).
- 실패를 고칠 때 `.importlinter`, `pytest.ini`, 기존 시험을 고쳐서 통과시키지 않는다.

## Claude Code 훅

`.claude/settings.json`에 두 개가 있다.

- Stop(`python -m tools.hooks.stop_gate`): git으로 본 변경 파일 중에 `.py`, `pyproject.toml`, `pytest.ini`, `.importlinter`, `AGENTS.md`, `CLAUDE.md`, `agent/`, `.claude/skills/`, `.cursor/`, `.agents/` 아래 파일이 있으면 `gate --quick`을 돌린다.
  - 첫째·둘째 실패는 종료를 막고 결과를 대화에 붙인다.
  - 같은 실패가 세 번째면 종료를 막으면서 재시도를 멈추고 사용자에게 보고한 뒤 턴을 끝내라고 알린다.
  - 그다음부터는 종료를 막지 않고 경고만 남긴다. 상태는 `.fastddd/gate-state.json`(gitignore 대상)에 둔다.
  - git 저장소가 아니면 바뀐 파일을 알 수 없어 멈출 때마다 gate를 돌린다. 프로젝트를 만들면 먼저 `git init`을 한다.
- PreToolUse(`python -m tools.hooks.guard_files`): `.env`와 키 파일 편집은 거절하고, gate 설정·`tools/`·`agent/`·생성 파일 편집은 확인을 받는다.

훅은 `uv run --no-sync`로 실행되므로 먼저 `uv sync --extra dev`를 해 둔다. 끄려면 `.claude/settings.json`의 `hooks`에서 해당 항목을 지운다. 같은 파일의 `permissions.deny`는 `.env` 읽기를 막는다. 훅과 gate는 실수 방지 장치이고 보안 장치가 아니다.

## 에이전트 파일

| 파일 | 역할 |
|---|---|
| `AGENTS.md` | 규칙 원본. Codex·Cursor가 직접 읽는다. 추정 2,000토큰 이하(gate가 검사) |
| `CLAUDE.md` | `@AGENTS.md` + Claude Code 전용 몇 줄 |
| `agent/rules/*.md` | 필요할 때 읽는 세부 규칙(architecture, api-response, config-and-resources, testing, python-style, workflow) |
| `agent/skills/{skill}/` | 스킬 원본 |
| `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`, `.cursor/rules/*.mdc` | `tools.agent_sync`가 생성. 직접 고치지 않는다 |

스킬을 고칠 때는 `agent/skills/`를 고친 뒤 `uv run python -m tools.agent_sync`를 실행한다.

작업 절차 스킬: `start-feature`(기능 kickoff → 구현), `start-refactoring`(범위 고정 → 리팩토링), `review-code`(완료 전 점검). 세 스킬 모두 완료 기준은 gate 종료 0이다.

## 시험

- 시험은 네트워크를 쓰지 않는다. `tests/conftest.py`가 모든 TCP 연결을 막아 외부에 붙으려는 시험은 `NetworkAccessError`로 실패한다.
- 실제 DB, 캐시, 스토리지, 외부 API 대신 가짜 객체를 쓰고 `app.dependency_overrides`로 바꾼다. 여러 시험이 쓰는 가짜 객체는 `tests/fakes.py`에 둔다.
- API 시험은 `TestClient(create_app())`를 `with` 없이 쓴다. lifespan이 돌지 않아 외부 클라이언트가 연결되지 않는다.
- `tests/contexts/{ctx}/`에는 `__init__.py`를 두지 않는다. 파일 이름에 context 이름을 붙여 겹치지 않게 한다.
- 마커는 `unit`, `api`, `tooling`만 쓴다(`--strict-markers`).

## API 응답 형식

모든 응답은 같은 envelope를 쓴다. 없는 경로, 허용되지 않은 메서드, `HTTPException`도 마찬가지다. `data`는 항상 있고, 값이 없으면 `null`이다.

```json
{"status": 200, "code": "COMMON_SUCCESS", "message": "", "data": {}}
```

```json
{"status": 404, "code": "NOT_FOUND", "message": "Not Found", "data": null}
```

## 환경 변수

`.env.example`을 기준으로 `.env`를 만든다. 변수 설명은 `docs/environment.md`에 있다. 새 설정 영역은 `uv run python -m tools.scaffold config <name>`으로 추가한다.

## 개발 문서 경로

| 용도 | 경로 | 스킬 |
|---|---|---|
| 기능 kickoff | `docs/features/{name}.kickoff.md` | `start-feature` |
| 리팩토링 | `docs/refactoring/{name}.md` | `start-refactoring` |
