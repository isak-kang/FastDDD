# FastDDD v2 PRD — 에이전트가 규칙을 "지키게" 만드는 백엔드 템플릿

| 항목 | 내용 |
|---|---|
| 작성자 | 강이삭 |
| 작성일 | 2026-12-25 |
| 문서 버전 | v0.2 (실측값 반영) |
| 상태 | Phase 1 구현·검증 완료, Phase 2 문서 완료. 커밋·push 완료, 태그 대기 |
| 작업 브랜치 | `feat/v2-contexts` (기준: v1 마지막 상태) |

## 1. 배경

FastDDD v1(2026-06 ~ 2026-11)은 FastAPI + DDD + Clean Architecture 백엔드 템플릿이다. 구성은 다음과 같다.

- **규칙 문서**: `AGENTS.md`, `CLAUDE.md`, `.cursor/rules/`
- **절차 스킬**: `start-feature`, `start-refactoring`, `review-code`
- **레시피 스킬 5종**: config, lifespan, bounded context, error code, router
- **문서 스킬 6종**: 루트 `skills/`
- **도구 동기화**: 위 파일들을 Claude Code, Codex, Cursor 세 도구에 맞춰 복사한다.

v1은 규칙을 **문서와 스킬로 주입**했다. v1을 써 보니 아래 문제가 확인됐다.

| # | 문제 | 근거 |
|---|---|---|
| P1 | 레시피 스킬을 쓰지 않음 | `create-bounded-context` · `add-api-router`를 쓰지 않고 작업이 진행됐다. 절차 문서는 모델이 건너뛴다 |
| P2 | context 하나 추가에 수정 위치가 많음 | 최상위 폴더 5개에 걸친 7곳(`domain/{ctx}`, `application/service`, `infrastructure/repositories`, `infrastructure/dependencies`, `presentation/router`와 `api_router` 등록, `shared/exceptions/domains/{ctx}`) |
| P3 | 의존 방향이 문서로만 존재 | 위반을 잡는 검사가 없다. context 사이 결합도 막을 방법이 없다 |
| P4 | 규칙·스킬 원본이 여러 벌이고 서로 어긋남 | `.claude/skills`와 `.cursor/skills`의 13개 파일이 전부 다르다. `AGENTS.md`(14.3KB)와 `CLAUDE.md`(16.1KB)를 따로 관리한다 |
| P5 | 상시 안내 문서가 큼 | 템플릿 `AGENTS.md` 약 4,073토큰, `CLAUDE.md` 약 4,623토큰(추정)을 매 세션 읽는다 |
| P6 | 템플릿 자체 검증이 부족 | 템플릿으로 프로젝트를 만들어 보니 결함이 나왔다. 문서대로 하면 pytest가 실패했고, `.gitignore`가 없었고, 응답 계약에도 결함이 있었다(2026-11-12에 수정) |
| P7 | 빠른 시작 명령이 기본값으로 실패 | `create.sh`와 README의 기본 ref가 `main`인데 원격에는 `dev`만 있다. `raw.githubusercontent.com/.../main/scripts/create.sh`는 404, `dev`는 200(2026-12-25 확인) |

> 토큰은 글자 수로 추정했다(한글 1자 ≈ 1토큰, 그 밖의 문자 4자 ≈ 1토큰). 실제 토크나이저와 다를 수 있다.

v2의 방향은 **"정해진 일은 코드로, 경계는 검사로, 원본은 한 벌로"**다. 모델에게는 요구 해석, 본문 구현, 실패 수정만 맡긴다.

## 2. 목표

| # | 목표 | 완료 기준 |
|---|---|---|
| G1 | 정해진 일은 코드로 | context 추가를 생성기 명령 1회로 끝낸다. router 등록까지 자동이고, 생성 직후 gate를 통과한다 |
| G2 | 경계는 검사로 | 레이어 방향, context 독립, domain의 프레임워크 금지를 import 계약으로 강제한다. 완료 여부는 gate 종료 코드로 판정한다 |
| G3 | 원본은 한 벌로 | 규칙 원본은 `AGENTS.md`, 스킬 원본은 `agent/skills/` 한 곳에 둔다. 도구별 파일은 생성하고, 어긋나면 gate가 잡는다 |
| G4 | 상시 컨텍스트 예산 | `AGENTS.md`는 2,000토큰(추정) 이하로 유지한다. 세부 규칙은 필요할 때 읽는 `agent/rules/`로 뺀다 |
| G5 | 효과 측정 | 같은 과제를 v1과 v2로 수행해 규칙 위반, 재작업, 토큰, 시간을 비교한다(Phase 3) |

## 3. 비목표

- ORM, DB 선택 같은 런타임 기능 추가
- MVC 템플릿
- 보안 샌드박스. gate와 훅은 실수 방지 장치이고 보안 장치가 아니다.
- 특정 CI 플랫폼 전용 설정. 예시만 둔다.
- 외부 코드 그래프 서비스 연동

## 4. 사용자와 시나리오

**사용자**
- AI 코딩 에이전트(Claude Code, Codex, Cursor)와 함께 FastAPI 백엔드를 시작하는 개발자
- 팀 템플릿을 관리하는 사람

| # | 시나리오 | 흐름 |
|---|---|---|
| S1 | 새 프로젝트 | `create.sh` → `uv sync --extra dev` → `uv run python -m tools.gate` 종료 0 상태로 시작 |
| S2 | 기능 추가 | `start-feature`로 kickoff 작성 → `uv run python -m tools.scaffold context order` → 비즈니스 로직 구현 → gate 종료 0 → `review-code` |
| S3 | 규칙 위반 | 에이전트가 domain에서 `fastapi`를 import → gate가 실패하며 `파일:줄`과 고칠 방향을 출력 → 수정 → 통과. 같은 실패가 3회 이어지면 사람에게 넘긴다 |
| S4 | 스킬 수정 | `agent/skills/`를 고침 → `uv run python -m tools.agent_sync` → 세 도구용 파일이 갱신된다. `.claude/skills/`를 직접 고치면 gate가 어긋남을 잡는다 |

## 5. 기능 요구사항

### 5.1 구조: 기능 우선(contexts/)

```text
app/
  contexts/
    {context}/
      __init__.py
      domain/            # aggregate, 값 객체, repository 포트, 도메인 에러
      application/       # 유스케이스 service, DTO
      infrastructure/    # repository 구현체, 이 context 전용 외부 연동
      presentation/      # FastAPI router, 요청·응답 스키마
      dependencies.py    # 이 context의 DI 연결(구현체를 포트에 주입)
  api/                   # 전역 HTTP: router 집계, health
  platform/              # 여러 context가 같이 쓰는 기술 자원(DB·Redis 클라이언트, 스케줄러)
  shared/                # 응답 envelope, 공통 예외·에러 코드, 로깅, 미들웨어
  config/                # settings, components, lifespan
tests/
  contexts/{context}/
  tools/
tools/
  scaffold/              # 생성기
  gate/                  # 완료 판정
  agent_sync/            # 스킬·규칙 원본 → 도구별 파일
  hooks/                 # Claude Code 훅 진입점
agent/
  rules/                 # 필요할 때 읽는 세부 규칙
  skills/                # 스킬 원본
```

| 무엇 | 어디 |
|---|---|
| 불변식, 상태 전이, repository 포트, 도메인 에러 | `contexts/{ctx}/domain/` |
| 유스케이스 조합, DTO 변환 | `contexts/{ctx}/application/` |
| 쿼리, 매핑, 외부 API 호출 구현 | `contexts/{ctx}/infrastructure/` |
| 라우터, 요청·응답 스키마 | `contexts/{ctx}/presentation/` |
| 포트에 구현체 주입 | `contexts/{ctx}/dependencies.py` |
| DB 엔진, Redis 클라이언트처럼 여러 context가 쓰는 연결 | `platform/` |
| 공통 응답·예외·로깅·미들웨어 | `shared/` |

### 5.2 생성기 (`tools/scaffold`)

| 명령 | 하는 일 |
|---|---|
| `python -m tools.scaffold context <name> [--aggregate <name>] [--prefix /path] [--dry-run]` | context 폴더 전체와 시험 파일을 만들고, `app/api/router.py`의 마커 사이에 router를 등록한다 |
| `python -m tools.scaffold config <name> [--dry-run]` | `config/components/{name}.py`를 만들고 `Settings`, `.env.example`, `docs/environment.md`에 연결한다 |

- **이름 검사**: snake_case 2~30자만 허용한다. 이름, PascalCase 클래스 이름, 복수형 중 하나라도 파이썬 예약어(soft keyword 포함)가 되면 거절한다(`none` → `None`, `a` → `as` 등). 이미 있는 이름도 거절하고 덮어쓰지 않는다.
- **쓰기 안전**: 쓰기 전에 대상 파일·폴더에 쓸 수 있는지 확인하고, 만들거나 고친 `.py`를 모두 컴파일해 본다. 중간에 쓰기가 실패하면 이번 실행의 변경을 단계마다 따로 되돌리고, 되돌리지 못한 파일은 목록으로 알린다.
- **종료 코드**: `0` 성공, `2` 거절(아무것도 쓰지 않음), `1` 예상 못 한 오류.
- **기존 파일 존중**: UTF-8 BOM과 줄바꿈 방식을 유지한다. 마커 사이에 같은 router가 이미 등록돼 있으면 다시 넣지 않고 알린다.
- **생성 결과 기준**: 생성 직후 gate(구조, lint, import 계약, 시험)를 통과해야 한다.
- **기본 구현**: repository 기본 구현은 in-memory다. 생성 직후 바로 실행하고 시험할 수 있다.
- **등록 방식**: router 등록은 마커(`# fastddd:routers:start` ~ `end`) 사이에 명시적으로 나열한다. 자동 탐색은 하지 않는다.

### 5.3 Gate (`tools/gate`)

`uv run python -m tools.gate [--quick | --ci] [--only <stages>] [--json] [--root <path>]`로 실행한다.

**단계** (순서대로 실행하고, 첫 실패에서 멈춘다)

| 단계 | 검사 |
|---|---|
| 1. structure | context 필수 폴더·파일과 시험 폴더, 그 밖의 파일 없음, context `__init__.py`에 import 없음(재수출 금지), router 등록(마커 사이 1회, `api_router`만), `main.py`는 `api_router`만 연결, 프로젝트 루트의 Python 코드는 `app/`·`tests/`·`tools/`·`main.py`만 |
| 2. lint | `ruff check`, `ruff format --check`. 파일 단위 `# ruff: noqa`, 하위 폴더 ruff 설정, `per-file-ignores`, 앱 코드를 빼는 `exclude`도 실패 |
| 3. imports | import-linter 계약(아래 표). `importlib.import_module("app...")`·`__import__("app...")`처럼 문자열로 앱 모듈을 불러오는 코드도 실패 |
| 4. agent | 도구별 스킬·규칙 파일이 원본과 같은지, `AGENTS.md`·`CLAUDE.md` 토큰 예산, `CLAUDE.md`의 `@AGENTS.md` 줄 |
| 5. test-integrity | 이유 없는 `skip`·`xfail`(별칭 포함), `--deselect`·`--ignore`·`-k`·`-m`, 수집 범위 축소(`testpaths`, `python_files` 등), 허용 표시 없는 수집 훅, 허용 표시 없는 `# pragma: no cover`, coverage `omit`·`exclude_lines`·`source`, 커버리지 기준 누락·하향(`[tool.fastddd] coverage-floor`), `tests/tools/` 밖의 `tooling` 마커 |
| 6. tests | pytest. 실행 결과에 이유 없는 skip이 있으면 실패(보조 함수로 감춘 skip도 잡는다) |

**결과**
- 종료 코드: `0` 통과, `2` 실패, `1` 실행 불가
- 출력은 실패 위치 최대 10줄, 실패 최대 6건, 출력 끝 최대 8줄로 줄이고 고칠 방향을 붙인다.
- `--quick`은 훅용이다. 6단계를 모두 돌리되 시험은 `tooling` 마커를 빼고 커버리지 없이 첫 실패에서 멈춘다.
- `--ci`는 최종 판정용이다. 첫 실패에서 멈추지 않고 모든 단계를 실행해 전부 보고한다.
- 그 밖에 `--only <stages>`, `--json`, `--root <path>` 옵션이 있다.

**import 계약** (import-linter 2.x 와일드카드를 쓰므로 context를 추가해도 설정을 고치지 않는다)

| 계약 | 내용 |
|---|---|
| context 레이어 | `app.contexts.*` 안에서 presentation → application → domain 방향만 허용 |
| application은 infrastructure를 모름 | `app.contexts.*.application`은 `app.contexts.*.infrastructure`, `app.platform`을 import 금지 |
| presentation은 infrastructure를 모름 | `app.contexts.*.presentation`은 `app.contexts.*.infrastructure`, `app.platform`을 import 금지. `dependencies.py`만 예외이고, 다른 모듈을 거친 간접 경로도 위반(D-16) |
| domain은 프레임워크를 모름 | `app.contexts.*.domain`은 `fastapi`, `starlette`, `pydantic`, `pydantic_settings`, DB·HTTP 클라이언트, `app.platform`, `app.config`, `app.api`, `app.shared.response` 등을 import 금지 |
| infrastructure는 presentation을 모름 | `app.contexts.*.infrastructure`는 `app.contexts.*.presentation`을 import 금지 |
| context 독립 | `app.contexts.*` 서로 import 금지 |
| shared는 context를 모름 | `app.shared`는 `app.contexts`, `app.api`, `app.platform`을 import 금지 |
| platform은 context를 모름 | `app.platform`은 `app.contexts`, `app.api`를 import 금지 |

**gate가 잡지 못하는 것** (알려진 한계, D-17)

| 우회 | 현재 동작 | 보완 |
|---|---|---|
| 시험 함수·파일 삭제, `assert True` 같은 빈 시험 | 커버리지 기준 위면 통과 | 리뷰(`review-code`), MR diff |
| 의미 없는 skip 이유(`reason="x"`) | 이유가 있으면 통과 | 리뷰 |
| `pyproject.toml`에서 토큰 예산·커버리지 기준 상향 | 통과 | PreToolUse 훅이 gate 설정 편집을 사용자에게 확인, MR diff |

### 5.4 에이전트 연결

- **규칙 원본**: `AGENTS.md`(예산 이하). Codex와 Cursor는 `AGENTS.md`를 직접 읽는다.
- **`CLAUDE.md`**: `@AGENTS.md`를 import하고 Claude 전용 내용 몇 줄만 둔다. 중복 본문은 없다. 500토큰(추정) 예산으로 gate가 검사한다.
- **`.cursor/rules/*.mdc`**: `agent/rules/`에서 생성한다.
- **Claude Code 훅** (`.claude/settings.json`, 끌 수 있음)
  - Stop 훅: `.py`, `pyproject.toml`, `pytest.ini`, `.importlinter`, `AGENTS.md`, `CLAUDE.md`, `agent/`, 생성된 스킬·규칙 파일이 바뀌었으면 `gate --quick`을 돌린다. 실패하면 종료를 막고 결과를 대화에 붙인다. 같은 실패의 3번째에는 "재시도를 멈추고 사용자에게 보고한 뒤 끝내라"는 이유로 한 번 더 막고, 그다음부터는 막지 않는다. 마지막 통과 뒤 바뀐 파일이 없으면 다시 돌리지 않는다(git 저장소일 때).
  - PreToolUse 훅: `.env`나 키 파일 편집은 거절한다. gate 설정(`.importlinter`, `pytest.ini`, `pyproject.toml`), `tests/**/conftest.py`, `tools/`, `agent/`, `AGENTS.md`, `CLAUDE.md`, 생성 파일 편집은 사용자에게 확인한다. 앱 코드 편집은 막지 않는다.

### 5.5 스킬 단일 원본 (`tools/agent_sync`)

- **원본**: `agent/skills/{skill}/`, `agent/rules/*.md`
- **생성 대상**: `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`, `.cursor/rules/*.mdc`. 생성 파일에는 "생성됨, 직접 고치지 말 것" 표시를 단다.
- **어긋남 검사**: `--check`로 원본과 생성 파일이 다르면 실패시킨다. gate 4단계에서 호출한다.
- **스킬 정리**
  - `create-bounded-context`, `add-api-router` → 생성기를 부르는 얇은 스킬로 합친다.
  - `add-config-component` → 생성기 사용
  - `add-error-code`, `add-lifespan-resource` → 새 구조에 맞춰 경로를 고친다.
  - `start-feature`, `start-refactoring`, `review-code` → 완료 기준에 "gate 종료 0"을 넣는다.

### 5.6 카탈로그 스크립트

- `create.sh`, `new-from-template.sh`, `bootstrap.sh`, `sync-*.sh`: 대상에 `tools/agent_sync`가 있으면 공통 스킬을 `agent/skills/`에 넣고 동기화를 실행한다. 없으면 v1 방식으로 도구별 폴더에 바로 복사한다.
- 기본 ref를 실제 기본 브랜치(`dev`)에 맞춘다(P7).
- `validate-skills.py`: 원본 스킬 형식과 생성 파일 어긋남을 함께 검사한다.
- curl로 실행하거나 `--ref`·`--repo`를 주면 그 저장소·ref의 카탈로그를 받아 그 안의 스크립트로 넘긴다. fork와 태그에서도 스크립트 버전이 어긋나지 않는다.
- 공통 스킬 복사가 실패하면 즉시 실패로 끝낸다. `bootstrap.sh`는 직접 고친 `agent/skills/<s>/`를 덮어쓰기 전에 `.fastddd/replaced-skills/<시각>/`으로 옮겨 둔다.

## 6. 비기능 요구사항

- **실행 시간**: 빈 템플릿 기준 gate 전체 30초 이내, `--quick` 10초 이내
- **의존성**: dev에 `ruff`, `import-linter>=2.18,<3`을 추가하고 `black`, `isort`는 뺀다.
- **환경**: Python 3.11 ~ 3.13, Linux, macOS, WSL. import-linter 2.18이 Python 3.11 이상을 요구한다(D-15).
- **공개 저장소**: 특정 회사나 고객의 코드·정보를 넣지 않는다.

## 7. 결정 사항

| # | 결정 | 이유 |
|---|---|---|
| D-1 | 기능 우선 구조(`app/contexts/{ctx}/{layer}`), 레이어 이름은 v1과 같게 | 수정 위치를 한 폴더로 모으고, 규칙 문서는 그대로 쓴다 |
| D-2 | context 루트는 `app/contexts/` | 생성기와 import 계약이 볼 범위를 하나로 고정한다 |
| D-3 | 공용 기술 자원은 `app/platform/` | context 전용 `infrastructure/`와 이름이 겹쳐 헷갈리지 않게 한다 |
| D-4 | 전역 HTTP는 `app/api/` | router 집계와 health만 둔다 |
| D-5 | 도메인 에러는 `contexts/{ctx}/domain/errors.py` | shared가 도메인 지식을 들지 않게 한다 |
| D-6 | import 검사는 import-linter 와일드카드 계약 | 2.18에서 `containers = app.contexts.*`와 `app.contexts.*.domain` 형태가 동작하는 것을 확인했다(2026-12-25) |
| D-7 | context끼리 import 금지 | 협업 방식(이벤트, 공개 API)은 v2 범위 밖이다 |
| D-8 | router 등록은 마커 사이에 명시적으로 나열 | 사람과 에이전트 모두 한눈에 보인다 |
| D-9 | 기본 repository는 in-memory | 생성 직후 실행하고 시험할 수 있다 |
| D-10 | lint·format은 ruff로 통일 | 도구 하나, 빠른 실행 |
| D-11 | 규칙 원본은 `AGENTS.md`, `CLAUDE.md`는 `@AGENTS.md` import | 원본을 한 벌로 둔다(P4) |
| D-12 | 완료 판정은 gate 종료 코드, 최종 판정은 CI의 `gate --ci` | 에이전트의 "완료" 발언은 검증할 수 없다 |
| D-13 | v1은 `v1.0.0` 태그로 보존, v2는 호환하지 않음 | 마이그레이션 문서를 제공한다 |
| D-14 | 기본 ref는 `dev` | 원격에 `main`이 없다(P7). 정식 공개 때 `main`이나 태그로 고정할지는 열린 질문 |
| D-15 | Python 하한을 3.10에서 3.11로 올림 | import-linter 2.18이 3.11 이상만 지원한다. 3.10에서는 의존성 해석이 실패한다(2026-12-25 확인) |
| D-16 | presentation → infrastructure·platform은 `dependencies.py`만 예외로 허용하고 간접 경로도 막음 | 우회 시도 점검에서 `app/config` 보조 함수를 거친 경로와 context `__init__.py` 재수출 경로가 통과했다. `ignored_imports`로 `dependencies.py`만 빼고 간접 경로 허용을 없앴다 |
| D-17 | 시험 삭제·빈 시험·의미 없는 skip 이유·예산 상향은 gate에서 잡지 않고 알려진 한계로 둠 | 정적 검사로 잡으려면 기준선(이전 시험 목록)이 필요하고 오탐이 크다. 리뷰, MR diff, 설정 편집 확인 훅으로 본다 |

## 8. 성공 지표

| 지표 | v1 | v2 목표 | v2 실측 (2026-12-25) |
|---|---|---|---|
| context 추가 수정 위치 | 7곳 직접 수정 | 명령 1회, 생성 직후 gate 0 | 명령 1회. 생성 직후 gate 통과(생성기 시험, smoke test) |
| 의존 방향 위반 검출 | 검사 없음 | 계약 8종, 위반 샘플 시험에서 전부 검출 | 계약 8종, 계약별 위반 샘플 시험 통과 |
| gate 우회 시도 검출 | — | — | 1차 점검 16건 검출 → 보완 뒤 우회 사례 47개 중 41개 검출. 나머지 6개는 알려진 한계(D-17) |
| 도구별 스킬 어긋남 | 13개 파일 | 0개, gate가 검사 | 0개. 원본(스킬 7개, 규칙 6개) → 생성 파일 36개, `agent_sync --check` 통과 |
| 상시 안내(`AGENTS.md`) | 약 4,073토큰 | 2,000토큰 이하 | 약 1,030토큰. `CLAUDE.md` 약 160토큰 |
| gate 실행 시간 | — | 전체 30초, `--quick` 10초 이내 | 전체 약 13초(템플릿 시험 484개), `--quick` 약 1.7초 |
| 같은 과제 v1/v2 비교(Phase 3) | — | 규칙 위반 수, gate 실패 → 수정 반복 수, 토큰, 시간 | Phase 3에서 측정 |

## 9. 단계

| 단계 | 범위 |
|---|---|
| Phase 1 | 구조 전환, 생성기, gate, 스킬 단일 원본, 훅, 카탈로그 스크립트, 리뷰어·우회 시도 검증 |
| Phase 2 | README, 마이그레이션 문서, CHANGELOG, `v1.0.0`·`v2.0.0` 태그(push는 사용자 확인 뒤) |
| Phase 3 | 평가. T1 context 추가와 규칙 준수, T2 기존 context 기능 확장, T3 규칙 위반을 유도하는 과제. 숨은 시험으로 채점하고, 정답·변형·오답 풀이로 과제 자체를 먼저 검증한다 |

## 10. 위험과 대응

| 위험 | 대응 |
|---|---|
| import-linter 동작 변경 | `>=2.18,<3`으로 고정, 위반 샘플 시험 |
| 훅이 느리거나 거슬림 | 바뀐 파일이 없으면 건너뛴다. `--quick` 사용, 설정에서 끌 수 있다 |
| 생성기 출력과 규칙 어긋남 | 생성기 시험에서 생성 결과에 gate를 돌린다 |
| gate 우회(설정 수정, 시험 skip) | 시험 무력화 검사, gate 파일 편집은 훅으로 확인, CI 최종 판정 |
| v1 프로젝트와 호환되지 않음 | 마이그레이션 문서 |
| gate가 못 잡는 우회 | 알려진 한계를 문서에 밝히고(5.3, D-17) 리뷰와 MR diff로 본다 |
| macOS·bash 3.2, GitHub Actions 미검증 | CI에 macOS job을 두고 첫 실행에서 확인한다 |

## 11. 열린 질문

- context 사이 협업 방식(이벤트 또는 application 공개 API) — v2.1 후보
- kickoff 문서 칸 수를 줄일지
- CI 예시(GitHub Actions, GitLab CI)를 얼마나 넣을지
- 정식 공개 때 `main` 브랜치를 만들지, 태그로 고정할지(D-14)

## 12. 진행 현황

| 작업 | 상태 |
|---|---|
| PRD | v0.2, 실측값 반영 |
| 구조 전환(contexts/) | 완료. 빈 템플릿에서 계약 8종 유지, 시험 통과 |
| 생성기 | 완료. `context`·`config` 명령, 생성기 시험 54개 |
| gate·훅 | 완료. gate 6단계, Stop·PreToolUse 훅 |
| 스킬 단일 원본 | 완료. 생성 파일 36개 동기화 |
| 카탈로그 스크립트 | 완료. smoke test 7단계 통과, CI job 4개 작성 |
| 리뷰어·우회 시도 검증 | 완료. 리뷰 지적 31건(스크립트·문서 19, 도구 12) 반영, 우회 사례 47개 중 41개 검출 |
| 문서(README, 마이그레이션, CHANGELOG) | 완료 |
| 커밋·push | 완료 |
| `v1.0.0`·`v2.0.0` 태그 | 대기 |
| Phase 3 평가 | 진행 예정 |

**확인 범위**: Linux(WSL) Python 3.11에서만 실행했다. macOS·bash 3.2와 GitHub Actions는 CI 첫 실행에서 확인한다. curl 설치 경로는 원격 코드를 받아 실행하지 않고 오프라인 대체 경로로만 확인했다.
