---
name: add-error-code
description: context 에러 코드나 공통 에러 코드를 추가·변경하고 예외를 던지는 곳과 시험을 맞춘다. 새 도메인 실패, API 에러 응답, 에러 코드 정리가 필요할 때 사용한다.
---

# 에러 코드 추가

## 어디에 둘까

| 에러 | 위치 | 형식 |
|---|---|---|
| 한 context의 업무 실패 (없음, 상태 충돌, 규칙 위반) | `app/contexts/<ctx>/domain/errors.py` | `<Ctx>ErrorCode(Enum)` 값 `(status, code, message)` |
| context에 속하지 않는 API 오류 (인증, 권한 등) | `app/shared/exceptions/error_code.py` | `ErrorCode(str, Enum)` 값 `"CODE"` |

`shared`에 context 에러를 두지 않는다(shared는 contexts를 모른다).

## context 에러

1. `app/contexts/<ctx>/domain/errors.py`를 읽고 이미 있는 코드와 번호를 확인한다.
2. `<Ctx>ErrorCode`에 항목을 더한다.
   - 값: `(HTTP status, "<CTX>_NNN", "기본 메시지")`. 번호는 마지막 번호 다음으로 붙인다.
   - 지운 코드의 번호와 이름을 다른 뜻으로 다시 쓰지 않는다.
   - 동작이 다르면 일반 코드 하나로 뭉치지 말고 코드를 나눈다.
3. 던진다: `raise <Ctx>Error(<Ctx>ErrorCode.<NAME>)`. 메시지를 바꿀 때만 `message=`를 준다.
   - 업무 규칙 위반은 domain에서, "없음"처럼 조회 결과에 따른 실패는 application에서 던진다.
   - router에서 `HTTPException`을 쓰지 않는다.

```python
class OrderErrorCode(Enum):
    NOT_FOUND = (404, "ORDER_001", "Order not found.")
    INVALID_NAME = (400, "ORDER_002", "Order name must not be blank.")
    ALREADY_SHIPPED = (409, "ORDER_003", "Order already shipped.")


class OrderError(DomainError):
    """Errors of the order context."""
```

## 공통 에러

- `ErrorCode`에 항목을 더하고 `raise AppException(ErrorCode.<NAME>, "메시지", status_code=...)`로 던진다.

## 응답 (자동)

전역 핸들러(`app/shared/exceptions/handlers.py`)가 envelope로 바꾼다. 핸들러를 고치거나 새로 등록하지 않는다.

```json
{"status": 404, "code": "ORDER_001", "message": "Order not found.", "data": null}
```

- 입력 검증 실패는 422 `VALIDATION_ERROR`, 예상 못 한 예외는 500 `COMMON_INTERNAL_SERVER_ERROR`다.
- 이미 공개된 `code`와 메시지는 함부로 바꾸지 않는다. 클라이언트가 의존한다.

## 시험

- 실패를 일으키는 domain·service 시험: `pytest.raises(<Ctx>Error)`와 `exc.code`
- API 시험: HTTP status, `code`, `data is None`
- `uv run python -m tools.gate` 종료 0.

세부 규칙: `agent/rules/api-response.md`
