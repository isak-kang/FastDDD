---
name: add-lifespan-resource
description: DB·Redis·스토리지·스케줄러·외부 API 클라이언트를 앱 시작 때 연결하고 종료 때 정리한다. app.state 클라이언트, graceful shutdown, readiness, context에 클라이언트 주입이 필요할 때 사용한다.
---

# Lifespan 리소스 연결

설정값만 필요하면 `add-config-component`로 끝난다. 연결과 정리가 필요할 때 이 스킬을 쓴다.

## 어디에 둘까

| 책임 | 위치 |
|---|---|
| 환경 변수 (먼저 `add-config-component`) | `app/config/components/<name>.py` |
| 여러 context가 쓰는 클라이언트 생성·종료 함수 | `app/platform/{persistence,external,scheduler}/<name>.py` |
| 한 context만 쓰는 어댑터 | `app/contexts/<ctx>/infrastructure/` |
| 시작 시 연결, 종료 시 정리 | `app/config/lifespan.py`의 `_startup()` / `_shutdown()` |
| 클라이언트를 포트 구현에 넣기 | `app/contexts/<ctx>/dependencies.py` |

새 라이브러리가 필요하면 `pyproject.toml`을 고치기 전에 사용자에게 묻는다.

## 진행

1. 새 환경 변수가 있으면 `add-config-component`를 먼저 한다.
2. `app/platform/...`에 생성·종료 함수를 만든다(예: `create_redis_client(config)`, `close_redis_client(client)`).
3. `app/config/lifespan.py`
   - `_startup`: 클라이언트를 만들어 `app.state.<resource>`에 둔다. 필수 리소스가 모두 성공한 뒤에만 `app.state.ready = True`. 실패하면 예외를 그대로 올려 시작을 멈춘다.
   - `_shutdown`: 시작의 역순으로 정리하고 `app.state.ready = False`. 두 번 불려도 안전하게 쓴다.
4. context에서 쓰기: `dependencies.py`에서 `request.app.state.<resource>`를 읽어 infrastructure 구현에 넘긴다. `app.state`를 읽는 곳은 `dependencies.py`뿐이다.
   - domain·application·presentation은 클라이언트와 `app.platform`을 import하지 않는다(gate의 imports 단계).
5. readiness가 필요하면 `app/api/health.py`에 엔드포인트를 더한다.
6. 시험 (실제 연결 없음)
   - API 시험: `TestClient(create_app())`를 `with` 없이 쓰면 lifespan이 돌지 않는다. 포트 의존성은 `app.dependency_overrides`로 가짜 구현을 넣는다.
   - lifespan 시험: 생성 함수를 가짜로 바꾸고(`monkeypatch`) `_startup` / `_shutdown`이 `app.state`를 채우고 정리하는지 본다.
7. `uv run python -m tools.gate` 종료 0.

```python
# app/config/lifespan.py
async def _startup(app: FastAPI) -> None:
    settings = get_settings()
    app.state.redis = await create_redis_client(settings.redis)
    app.state.ready = True


async def _shutdown(app: FastAPI) -> None:
    app.state.ready = False
    if getattr(app.state, "redis", None) is not None:
        await close_redis_client(app.state.redis)
        app.state.redis = None


# app/contexts/order/dependencies.py
def get_order_repository(request: Request) -> OrderRepository:
    return RedisOrderRepository(request.app.state.redis)
```

## 하지 않을 일

- `main.py`에서 클라이언트를 만들지 않는다. router를 lifespan에 등록하지 않는다.
- `app/config/components/` 밖에서 환경 변수를 읽지 않는다.
- 시험에서 진짜 DB·Redis에 붙지 않는다. 네트워크 가드를 끄지 않는다.

세부 규칙: `agent/rules/config-and-resources.md`, `agent/rules/testing.md`
