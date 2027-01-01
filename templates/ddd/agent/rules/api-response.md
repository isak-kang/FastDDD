---
description: 응답 envelope, 에러 코드, 예외 처리
globs:
  - "app/**/*.py"
alwaysApply: false
---

# API 응답과 에러

## 응답 envelope

`app/shared/response/api_response.py`의 `ApiResponse`를 쓴다. 성공과 실패 모두 `data` 키가 항상 있다.

```json
{"status": 200, "code": "COMMON_SUCCESS", "message": "", "data": {"id": "..."}}
{"status": 404, "code": "ORDER_001", "message": "Order not found.", "data": null}
```

- 성공: `ApiResponse.success(data, status=...)`. 생성은 `status=201`과 router의 `status_code=201`을 함께 쓴다.
- 데이터 없는 성공: `ApiResponse.no_content()` → HTTP 200 + `data: null`. HTTP 204는 본문을 가질 수 없어 envelope와 쓰지 않는다. 본문 없는 204가 필요하면 `Response(status_code=204)`를 반환한다.
- router 함수에는 `response_model=ApiResponse[...]`과 반환 타입을 적는다.

## 에러 코드

- 공통 코드: `app/shared/exceptions/error_code.py`의 `ErrorCode`.
- context 코드: `app/contexts/{ctx}/domain/errors.py`

```python
class OrderErrorCode(Enum):
    NOT_FOUND = (404, "ORDER_001", "Order not found.")
    INVALID_NAME = (400, "ORDER_002", "Order name must not be blank.")
    ALREADY_SHIPPED = (409, "ORDER_003", "Order already shipped.")


class OrderError(DomainError):
    """Errors of the order context."""
```

- 값은 `(HTTP status, code, 기본 메시지)`. 코드는 `{CTX}_{NNN}`, 번호는 이어서 붙이고 재사용하지 않는다. 멤버 이름에는 context 접두어를 붙이지 않는다(enum이 이미 context 단위다).
- 던질 때: `raise OrderError(OrderErrorCode.NOT_FOUND)`. 메시지를 바꿀 때만 `message=`를 준다.
- context에 속하지 않는 API 오류는 `AppException(code, message, status_code)`.

## 처리 흐름

- 전역 핸들러는 `app/shared/exceptions/handlers.py`에 있고 `main.py`는 `register_exception_handlers(app)`만 호출한다.
- 4xx는 warning, 5xx와 예상 못 한 예외는 error/exception으로 기록된다.
- 입력 검증 실패는 422 + `VALIDATION_ERROR`.
- `FastAPI(debug=...)`를 켜지 않는다. Starlette debug 모드는 raw traceback을 반환해 envelope를 깨뜨린다. `DEBUG`는 `settings.app.debug`로만 읽는다.
