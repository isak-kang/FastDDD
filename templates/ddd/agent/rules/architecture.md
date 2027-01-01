---
description: 레이어 책임, 파일 위치, repository 이름, context 경계
globs:
  - "app/**/*.py"
alwaysApply: false
---

# 아키텍처 규칙

## 무엇을 어디에 두나

| 무엇 | 어디 |
|---|---|
| 불변식, 상태 전이, 도메인 규칙 | `app/contexts/{ctx}/domain/{aggregate}.py` |
| repository 포트(ABC) | `app/contexts/{ctx}/domain/repository.py` |
| context 에러 코드와 예외 | `app/contexts/{ctx}/domain/errors.py` |
| 유스케이스 조합, DTO 변환 | `app/contexts/{ctx}/application/service.py`, `dto.py` |
| 쿼리, 매핑, 외부 API 호출 구현 | `app/contexts/{ctx}/infrastructure/` |
| router, 요청·응답 스키마 | `app/contexts/{ctx}/presentation/router.py`, `schemas.py` |
| 포트에 구현체 주입 | `app/contexts/{ctx}/dependencies.py` |
| 여러 context가 쓰는 DB 엔진, Redis 클라이언트, 스케줄러 | `app/platform/` |
| 공통 응답, 공통 예외, 로깅, 미들웨어 | `app/shared/` |
| router 집계, health | `app/api/` |

`app/` 바로 아래에는 `api`, `config`, `contexts`, `platform`, `shared`만 둔다. 새 최상위 폴더를 만들지 않는다(gate가 검사).

gate가 함께 검사하는 것:

- 프로젝트 루트에서 Python 코드는 `app/`, `tests/`, `tools/`, `main.py`에만 둔다.
- `main.py`는 앱 조립만 한다. route를 정의하거나 context를 import하지 않고, `api_router`만 `include_router`한다.
- router 등록은 `app/api/router.py`의 마커 사이에서 `api_router.include_router(...)`로만 한다. 그 파일에 다른 `APIRouter`를 만들지 않는다.
- context의 `__init__.py`에는 import를 두지 않는다(재수출로 레이어 규칙을 돌아가지 않게).
- `importlib.import_module("app...")`, `__import__("app...")`처럼 문자열로 앱 모듈을 불러오지 않는다. import 문을 써야 계약이 본다.

## 레이어 책임

| 레이어 | 하는 일 | 하지 않을 일 |
|---|---|---|
| domain | aggregate 상태 변경, 불변식 검증, 포트 정의 | DB·HTTP 호출, 설정 읽기, FastAPI 사용 |
| application | 포트 호출, 여러 aggregate 조율, 트랜잭션 경계, DTO 변환 | 쿼리 작성, 클라이언트 직접 사용, `app.state` 접근 |
| infrastructure | 데이터를 어떻게 읽고 쓸지(쿼리, projection, 매핑) | 비즈니스 판단, 유스케이스 흐름 |
| presentation | HTTP 입출력, 스키마 검증, 응답 envelope | 비즈니스 규칙, 저장소 접근 |

판단 예:

- "주문을 취소할 수 있나?" → domain (`Order.cancel()`)
- "상품을 조회하고 재고를 확인한 뒤 주문 생성" → application
- "id로 Order를 읽는다" → repository 포트 (`get`)
- "`orders` 테이블에서 id로 SELECT" → infrastructure

## 의존 방향 (`.importlinter`, gate의 imports 단계)

- context 안: presentation → application → domain.
- application은 `infrastructure`와 `app.platform`을 import하지 않는다.
- presentation은 `infrastructure`와 `app.platform`에 `dependencies.py`를 통해서만 닿는다. 다른 모듈을 거친 간접 경로도 위반이다.
- domain은 `fastapi`, `starlette`, `pydantic`, `pydantic_settings`, DB·HTTP 클라이언트, `app.config`, `app.platform`, `app.api`, `app.shared.response`, `app.shared.middleware`를 import하지 않는다. `app.shared.exceptions`의 `DomainError`는 쓸 수 있다.
- infrastructure는 presentation을 import하지 않는다.
- context끼리 import하지 않는다. 다른 context의 데이터가 필요하면 멈추고 사용자와 방식을 정한다.
- `app.shared`와 `app.platform`은 `app.contexts`를 import하지 않는다.

위반을 고칠 때 `.importlinter`를 고치지 않는다. 의존을 포트 뒤로 옮기고 `dependencies.py`에서 연결한다.

## 이름

| 역할 | 위치 | 이름 |
|---|---|---|
| aggregate | `domain/{aggregate}.py` | `{Aggregate}` |
| repository 포트 | `domain/repository.py` | `{Aggregate}Repository` |
| repository 구현 | `infrastructure/{tech}_repository.py` | `{Tech}{Aggregate}Repository` (예: `InMemoryOrderRepository`, `SqlOrderRepository`) |
| service | `application/service.py` | `{Ctx}Service` |
| 에러 | `domain/errors.py` | `{Ctx}ErrorCode`, `{Ctx}Error` |

aggregate가 여러 개면 `domain/{aggregate}.py`를 aggregate마다 추가하고, 포트도 `repository.py`에 함께 둔다. 값 객체가 많아지면 `domain/value_objects.py`로 뺀다.

## 인덱스 (DB를 붙일 때)

- 필요한 필드와 조합(스펙)은 `domain/`에 상수로 둔다.
- 적용은 한곳에서 한다. RDB는 migration, 문서 DB는 startup 때 `app/platform/`의 registry에서 적용한다.
- repository마다 `ensure_*_indexes`를 만들지 않는다.
