# FastDDD v1 → v2 마이그레이션

v1 템플릿으로 만든 프로젝트를 v2 구조로 옮기는 방법이다. v2는 v1과 호환되지 않는다(PRD D-13). 옮기지 않고 v1을 계속 쓰려면 `v1.0.0` 태그를 쓴다(태그는 생성 예정).

```bash
curl -fsSL https://raw.githubusercontent.com/isak-kang/FastDDD/dev/scripts/create.sh \
  | bash -s -- ddd ./my-v1-backend --ref v1.0.0
```

## 왜 바꾸나

v1은 규칙을 문서와 스킬로 주입했다. 써 보니 다음이 반복됐다.

- 레시피 스킬을 에이전트가 건너뛰었다. context 하나를 추가하려면 최상위 폴더 5개에 걸친 7곳을 고쳐야 했다.
- 의존 방향이 문서에만 있어 위반을 잡지 못했다.
- `.claude/skills`와 `.cursor/skills`, `AGENTS.md`와 `CLAUDE.md`가 따로 관리돼 서로 어긋났다.

v2는 context 추가를 생성기 한 번으로, 의존 방향을 import 계약으로, 완료 여부를 gate 종료 코드로 바꿨다. 규칙과 스킬 원본은 `AGENTS.md`와 `agent/` 한 곳에 둔다. 자세한 배경은 [PRD](prd/fastddd-v2.prd.md)에 있다.

## 경로 매핑

### 공통

| v1 | v2 |
|---|---|
| `app/presentation/router/api_router.py` | `app/api/router.py` (context router는 마커 사이에 등록) |
| `app/presentation/router/health_router.py` | `app/api/health.py` |
| `app/infrastructure/persistence/` | `app/platform/persistence/` |
| `app/infrastructure/external/` | `app/platform/external/` (한 context만 쓰는 연동은 그 context의 `infrastructure/`) |
| `app/infrastructure/scheduler/` | `app/platform/scheduler/` |
| `app/domain/shared/enumeration/` | 한 context에서 쓰면 그 context의 `domain/`. context끼리 공유하는 도메인 값은 두지 않는다(아래 FAQ) |
| `app/shared/exceptions/domains/{ctx}/` | `app/contexts/{ctx}/domain/errors.py` (`DomainError` 상속) |
| `app/shared/`, `app/config/` | 그대로. `settings.py`에 scaffold용 마커 두 줄이 추가됨 |

### context 하나 (예: `order`, aggregate `order`)

| v1 | v2 |
|---|---|
| `app/domain/order/order.py` | `app/contexts/order/domain/order.py` |
| `app/domain/order/repository/order_repository.py` | `app/contexts/order/domain/repository.py` |
| `app/shared/exceptions/domains/order/error_code.py`, `order_error.py` | `app/contexts/order/domain/errors.py` |
| `app/application/service/order_service.py` | `app/contexts/order/application/service.py` (+ DTO는 `dto.py`) |
| `app/infrastructure/repositories/order_repository_impl.py` (`OrderRepositoryImpl`) | `app/contexts/order/infrastructure/{tech}_repository.py` (`{Tech}OrderRepository`, 예: `SqlOrderRepository`) |
| `app/infrastructure/dependencies/order_dependencies.py` | `app/contexts/order/dependencies.py` |
| `app/presentation/router/order_router.py` | `app/contexts/order/presentation/router.py` (+ 스키마는 `schemas.py`) |
| `tests/test_order_*.py` 등 | `tests/contexts/order/test_order_{domain,service,api}.py` (`__init__.py` 없음) |

### 에러 정의

v1:

```python
# app/shared/exceptions/domains/order/error_code.py
class OrderErrorCode(Enum):
    NOT_FOUND = (404, "ORDER_001", "Order not found.")

# app/shared/exceptions/domains/order/order_error.py
class OrderError(BaseAppException):
    def __init__(self, error_code: OrderErrorCode, message=None, detail=None): ...
```

v2 (`app/contexts/order/domain/errors.py`):

```python
from enum import Enum

from app.shared.exceptions.domain_error import DomainError


class OrderErrorCode(Enum):
    NOT_FOUND = (404, "ORDER_001", "Order not found.")


class OrderError(DomainError):
    """Errors raised by the order context."""
```

`DomainError`가 `(status, code, message)` 풀기를 대신하므로 `__init__`을 다시 쓰지 않는다. 멤버 이름에는 context 접두어를 붙이지 않는다(`ORDER_NOT_FOUND`가 아니라 `NOT_FOUND`). 클래스 이름 `OrderErrorCode`가 이미 context를 말한다. 응답의 `code` 값(`ORDER_001`)과 에러 응답 형식은 v1과 같다.

## import 변경

| v1 | v2 |
|---|---|
| `from app.presentation.router.api_router import api_router` | `from app.api.router import api_router` |
| `from app.presentation.router.health_router import router` | `from app.api.health import router` |
| `from app.domain.order.order import Order` | `from app.contexts.order.domain.order import Order` |
| `from app.domain.order.repository.order_repository import OrderRepository` | `from app.contexts.order.domain.repository import OrderRepository` |
| `from app.application.service.order_service import OrderService` | `from app.contexts.order.application.service import OrderService` |
| `from app.infrastructure.dependencies.order_dependencies import get_order_service` | `from app.contexts.order.dependencies import get_order_service` |
| `from app.infrastructure.persistence.<module> import ...` | `from app.platform.persistence.<module> import ...` |
| `from app.shared.exceptions.domains.order.error_code import OrderErrorCode` | `from app.contexts.order.domain.errors import OrderErrorCode` |

남은 v1 import 찾기:

```bash
grep -rnE "app\.(domain|application|infrastructure|presentation)\b|app\.shared\.exceptions\.domains" app tests main.py
```

## 개발 의존성과 환경

| 항목 | v1 | v2 |
|---|---|---|
| Python | `>=3.10,<3.13` | `>=3.11,<3.14` (import-linter 2.18이 3.11 이상 필요) |
| format | black | `ruff format` |
| import 정렬 | isort | `ruff check` (규칙 `I`) |
| lint | 없음 | `ruff check` (규칙 E, F, I, B, UP) |
| 의존 방향 검사 | 없음 | `import-linter>=2.18,<3` + `.importlinter` |
| 완료 판정 | `uv run pytest` | `uv run python -m tools.gate` |

`pyproject.toml`에서 바꿀 곳:

- `requires-python`, dev 의존성(`black`, `isort` 빼고 `ruff`, `import-linter>=2.18,<3` 추가).
- `[tool.black]`, `[tool.isort]`를 지우고 `[tool.ruff]`, `[tool.ruff.lint]`, `[tool.ruff.lint.isort]`, `[tool.fastddd]`를 v2 템플릿에서 가져온다.
- `pytest.ini`에 `tooling` 마커를 추가한다.

## 옮기는 순서

1. **기준 만들기.** 작업 브랜치를 만들고 v1에서 `uv run pytest`가 통과하는지 확인한다. 참고용 v2 프로젝트를 따로 만든다.

   ```bash
   ./scripts/create.sh ddd /tmp/v2-ref        # 카탈로그 clone에서
   ```

2. **도구와 설정 가져오기.** `/tmp/v2-ref`에서 `tools/`, `.importlinter`, `pyproject.toml`의 위 항목, `pytest.ini`를 가져오고 `uv lock && uv sync --extra dev`를 실행한다. `uv run ruff format . && uv run ruff check --fix .`로 코드 스타일을 한 번 맞추고 따로 커밋한다.

3. **공통 뼈대 옮기기.** `app/api/`(`router.py`, `health.py`), `app/platform/`, `app/contexts/__init__.py`, `app/shared/exceptions/domain_error.py`를 만들고 `main.py`의 import를 `app.api.router`로 바꾼다. `app/config/settings.py`에 마커 두 줄을 넣는다. `uv run pytest`로 확인한다.

4. **context를 하나씩 옮긴다.** 한 번에 한 context만 옮기고 매번 시험을 돌린다.
   1. 폴더를 만든다. 생성기를 쓰면 구조와 router 등록이 한 번에 된다: `uv run python -m tools.scaffold context order --dry-run`으로 만들 파일을 보고, 실행한 뒤 생성된 예시 코드를 v1 코드로 바꾼다. 손으로 옮길 때는 `git mv`로 위 매핑대로 옮기고 `app/api/router.py`의 마커 사이에 등록한다.
      - URL을 지킨다. 생성기의 prefix 기본값은 context 이름의 단수 kebab-case(`/order`, `/user-profile`)다. v1에서 복수형(`/orders`)을 썼다면 `--prefix /orders`를 준다: `uv run python -m tools.scaffold context order --prefix /orders`.
   2. 에러 코드를 `domain/errors.py`로 옮기고 `DomainError`를 상속한다.
   3. 시험을 `tests/contexts/order/`로 옮긴다. 이름은 `test_order_*.py`처럼 context 이름을 붙인다.
   4. `uv run python -m tools.gate`를 돌려 structure·lint·imports 실패를 고친다. 의존 방향 위반은 `.importlinter`를 고치지 말고 의존을 포트 뒤로 옮긴 뒤 `dependencies.py`에서 연결한다.

5. **v1 폴더 지우기.** `app/domain/`, `app/application/`, `app/infrastructure/`, `app/presentation/`, `app/shared/exceptions/domains/`가 비면 지운다. gate structure 단계는 `app/` 바로 아래에 `api`, `config`, `contexts`, `platform`, `shared`만 허용한다.

6. **에이전트 파일 바꾸기.**
   1. `/tmp/v2-ref`에서 `AGENTS.md`, `CLAUDE.md`, `agent/`를 가져온다. 프로젝트 고유 규칙은 `AGENTS.md`(예산 이하) 또는 `agent/rules/`에 다시 적는다. 프로젝트에서 직접 만든 스킬은 `agent/skills/<skill>/`로 옮긴다.
   2. **첫 `agent_sync` 전에** v1 스킬·규칙 사본을 지운다: `.claude/skills/`, `.cursor/skills/`, `.agents/skills/` 아래 v1 스킬 폴더(`start-feature`, `create-bounded-context` 등과 v1 `--with-shared-skills`로 복사된 `write-api-spec` 등), 그리고 `.cursor/rules/*.mdc` 중 생성 표시가 없는 파일. 생성 파일은 frontmatter 바로 뒤에 `<!-- generated by tools/agent_sync ... -->` 표시가 있다. `agent_sync`는 표시가 없는 파일을 사용자 파일로 보고 절대 고치거나 지우지 않는다. 그래서 `agent/`의 스킬·규칙과 이름이 같은 표시 없는 파일이 있으면 아무것도 쓰지 않고 종료 코드 1로 끝난다.
   3. v1 공통 스킬 위치(`.claude/skills/fastddd/`, `.claude/commands/fastddd/`)도 지우고 공통 스킬을 다시 설치한다: `./scripts/bootstrap.sh /path/to/project`. v2 프로젝트에서는 `agent/skills/`에 복사된 뒤 `agent_sync`가 실행된다. 이름이 겹치는 v1 사본이 남아 있으면 스크립트가 지울 경로를 출력하고 멈춘다(파일은 지우지 않는다).
   4. `uv run python -m tools.agent_sync` 뒤 `uv run python -m tools.agent_sync --check`가 0인지 확인한다.
   5. 리팩토링 문서 경로가 `docs/refactoring/<name>.refactoring.md`에서 `docs/refactoring/<name>.md`로 바뀌었다. 기존 문서는 그대로 둬도 되지만 새 문서는 새 경로에 쓴다.

7. **훅 켜기.** `/tmp/v2-ref/.claude/settings.json`의 `hooks` 항목을 가져온다. 이미 `settings.json`이 있으면 `hooks`만 합친다. 훅은 `uv run --no-sync`로 돌고, Stop 훅은 git으로 바뀐 파일을 보므로 프로젝트가 git 저장소여야 한다(아니면 멈출 때마다 gate를 돌린다). `.fastddd/`(훅 상태)를 `.gitignore`에 추가한다. 끄려면 해당 항목을 지운다.

8. **CI.** CI에서 `uv sync --extra dev` 뒤 `uv run python -m tools.gate --ci`를 최종 판정으로 쓴다. 카탈로그의 `.github/workflows/ci.yml`이 예시다.

## FAQ

**context에서 다른 context를 호출해야 한다.**
v2에서는 금지다. `.importlinter`의 independence 계약(`app.contexts.*` 서로 import 금지)이 gate에서 실패시킨다. 협업 방식(이벤트, application 공개 API)은 v2 범위 밖이며 v2.1 후보다. 그때까지는 다음 중 하나를 고른다.

- 두 context가 늘 함께 바뀐다면 한 context로 합친다.
- DB 엔진, HTTP 클라이언트처럼 기술 자원만 공유한다면 `app/platform/`에 둔다.
- 그 밖의 경우는 멈추고 팀과 방식을 정한다. 계약을 풀어서 통과시키지 않는다.

**`app/domain/shared/enumeration/`의 공용 enum은 어디로 가나?**
쓰는 context가 하나면 그 context의 `domain/`으로 옮긴다. 여러 context가 같은 도메인 값을 공유한다면 경계를 다시 볼 신호다. 도메인 의미가 없는 기술 상수는 `app/shared/`에 둘 수 있다(`app/shared`는 context를 import하지 않는다).

**Python 3.10을 계속 써야 한다.**
v2 템플릿은 Python 3.11–3.13(`>=3.11,<3.14`)을 지원한다. 하한은 gate가 쓰는 import-linter 2.18의 요구 사항이다. 3.10이 필요하면 v1(`v1.0.0`)을 쓴다.

**black·isort 설정은 어떻게 옮기나?**
`ruff format`이 black과 거의 같은 결과를 낸다. isort는 `ruff check`의 `I` 규칙이 대신하고, first-party 패키지는 `[tool.ruff.lint.isort] known-first-party`에 적는다. 줄 길이는 120이다.

**gate가 느리거나 훅이 거슬린다.**
작업 중에는 `uv run python -m tools.gate --quick`을 쓴다. Stop 훅은 git으로 본 변경 파일 중에 `.py`, `pyproject.toml`, `pytest.ini`, `.importlinter`, `AGENTS.md`, `CLAUDE.md`, `agent/`, `.claude/skills/`, `.cursor/`, `.agents/` 아래 파일이 없으면 건너뛴다. git 저장소가 아니면 멈출 때마다 gate를 돌리므로 `git init`을 해 둔다. 실패하면 첫째·둘째는 종료를 막고, 같은 실패가 세 번째면 재시도를 멈추고 사용자에게 보고하라고 알리며, 그다음부터는 경고만 남기고 종료를 허용한다. 끄려면 `.claude/settings.json`의 `hooks`에서 해당 항목을 지운다. 최종 판정은 CI의 `gate --ci`다.

**v1 레시피 스킬(`create-bounded-context`, `add-api-router`)은 어떻게 되나?**
`create-bounded-context`는 생성기를 부르는 얇은 스킬이 됐고, `add-api-router`는 생성기가 router 등록까지 하므로 `create-bounded-context`에 합쳐져 없어졌다. `add-config-component`는 `scaffold config`를 쓴다. `add-error-code`, `add-lifespan-resource`는 새 경로에 맞게 고쳐졌다. 스킬 폴더의 `README.md`도 없어졌다. v2 템플릿 스킬은 `create-bounded-context`, `add-config-component`, `add-error-code`, `add-lifespan-resource`, `start-feature`, `start-refactoring`, `review-code` 7개다.

**`agent_sync`가 "... collides with agent/..."로 실패한다.**
`agent/`의 스킬·규칙과 같은 이름의 사용자 파일(생성 표시 없음)이 `.claude/skills/`, `.cursor/skills/`, `.agents/skills/`, `.cursor/rules/`에 있다. 대개 v1 사본이다. 내용이 필요하면 `agent/`로 옮긴 뒤 그 경로를 지우고 다시 실행한다.
