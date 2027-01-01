---
name: create-bounded-context
description: 새 bounded context(기능 영역)를 생성기로 만들거나, 기존 context에 유스케이스·엔드포인트를 추가한다. 새 aggregate·새 API 리소스가 필요할 때, 기존 context의 router에 엔드포인트를 더할 때 사용한다.
---

# Bounded context 추가·확장

폴더, 기본 구현, 시험 뼈대, router 등록은 생성기가 만든다. 손으로 만들지 않는다.
여기서 할 일은 도메인 규칙, 유스케이스, 엔드포인트 본문, 시험이다.

## 새로 만들까, 넓힐까

| 상황 | 할 일 |
|---|---|
| 용어·규칙·생명주기가 다른 업무 영역 (예: 주문과 회원) | 새 context |
| 기존 aggregate에 필드·상태·유스케이스 추가 | 기존 context 확장 |
| 기존 리소스에 엔드포인트 추가 | 기존 context 확장 (아래 "엔드포인트 추가") |
| 다른 context의 코드가 필요해 보인다 | 멈추고 사용자와 경계를 정한다. context끼리 import는 gate가 막는다 |

## 새 context

1. 이름: snake_case 단수형, 2~30자 (예: `order`). 파이썬 예약어와 `shared`, `platform`, `api`, `config`, `contexts`, `test`, `tests`는 쓸 수 없다.
2. 결과가 확실하지 않으면 먼저 본다: `uv run python -m tools.scaffold context order --dry-run`
3. 생성: `uv run python -m tools.scaffold context order [--aggregate <name>] [--prefix /orders]`
   - `--aggregate`: 대표 aggregate 이름이 context 이름과 다를 때
   - `--prefix`: URL prefix를 기본값과 다르게 할 때
   - `app/contexts/order/`, `tests/contexts/order/`, `app/api/router.py` 등록까지 만들고, 이 상태로 gate를 통과한다.
   - 생성된 파일 이름과 위치는 바꾸지 않는다. 이미 있는 이름은 생성기가 거절한다.
4. 아래 순서로 채운다.
   1. `domain/`: aggregate의 불변식과 상태 전이 메서드, `repository.py` 포트, `errors.py` 에러 코드 (`add-error-code`)
   2. `application/`: `service.py` 유스케이스, `dto.py`. repository 포트만 쓴다.
   3. `presentation/`: `schemas.py` 요청·응답 모델, `router.py` 엔드포인트
   4. `infrastructure/`: 기본 in-memory 구현으로 충분하면 둔다. 바꾸면 `dependencies.py`에서 연결한다.
   5. 시험: `tests/contexts/order/`의 domain·service·API 시험을 실제 규칙에 맞게 고치고 실패 경로를 더한다.
5. `uv run python -m tools.gate` 종료 0으로 끝낸다.

## 엔드포인트 추가 (기존 context)

1. `app/contexts/<ctx>/presentation/router.py`에 handler를 더한다. 새 router 파일을 만들지 않고 `app/api/router.py`도 고치지 않는다(이미 등록됨).
2. 경로는 router `prefix` 아래 상대 경로로 쓴다. `/api`는 `api_router`가 붙인다.
3. handler는 얇게 둔다: 요청 스키마 → service 호출 → `ApiResponse.success(...)`. 판단은 domain과 service에 둔다.
4. service는 `Depends(get_<ctx>_service)`(`dependencies.py`)로 받는다. router에서 infrastructure나 `app.platform`을 import하지 않는다.
5. `response_model=ApiResponse[...]`과 반환 타입을 적는다. 실패는 `<Ctx>Error`를 던진다.
6. `tests/contexts/<ctx>/test_<ctx>_api.py`에 성공·실패 응답 시험을 더한다.
7. `uv run python -m tools.gate` 종료 0.

생성된 `router.py`의 handler가 본보기다(`scaffold context order` 결과).

```python
OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]


@router.get("/{order_id}", response_model=ApiResponse[OrderResponse])
async def get_order(order_id: str, service: OrderServiceDep) -> ApiResponse[OrderResponse]:
    found = await service.get_order(order_id)  # raises OrderError(OrderErrorCode.NOT_FOUND)
    return ApiResponse.success(OrderResponse.from_dto(found))
```

repository 포트의 전체 조회 메서드는 `list_all()`이다(`list`는 내장 이름을 가린다).

## 세부 규칙

- 레이어 책임, 파일 위치, 이름: `agent/rules/architecture.md`
- 응답 envelope, 에러: `agent/rules/api-response.md`
- 시험: `agent/rules/testing.md`

관련 스킬: `add-error-code`, `add-config-component`, `add-lifespan-resource`
