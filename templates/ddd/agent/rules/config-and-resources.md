---
description: 설정 컴포넌트, 환경 변수, lifespan, 외부 리소스 연결
globs:
  - "app/config/**"
  - "app/platform/**"
  - "**/dependencies.py"
  - ".env.example"
  - "docs/environment.md"
alwaysApply: false
---

# 설정과 외부 리소스

## 설정

- 진입점은 `app/config/settings.py`의 `get_settings()`(캐시됨). `settings.app`, `settings.logging`, `settings.cors`처럼 컴포넌트로 접근한다.
- 새 설정 영역은 `uv run python -m tools.scaffold config <name>`으로 만든다. 컴포넌트 파일, `Settings` 연결, `.env.example`, `docs/environment.md`가 함께 생긴다.
- 환경 변수를 추가하거나 바꾸면 컴포넌트, `.env.example`, `docs/environment.md`를 함께 고친다.
- 비밀 값은 `.env`에만 둔다. `.env`는 커밋하지 않고 에이전트도 고치지 않는다.
- domain은 설정을 읽지 않는다. 필요한 값은 application이나 `dependencies.py`에서 인자로 넘긴다.

## 외부 리소스 붙이기

| 책임 | 위치 |
|---|---|
| 환경 변수, 타입, 기본값 | `app/config/components/{name}.py` |
| 여러 context가 쓰는 연결, 풀, 클라이언트 | `app/platform/{persistence,external,scheduler}/` |
| 한 context만 쓰는 어댑터 | `app/contexts/{ctx}/infrastructure/` |
| 시작 시 연결, 종료 시 정리 | `app/config/lifespan.py`의 `_startup()` / `_shutdown()` |
| 포트에 구현 주입 | `app/contexts/{ctx}/dependencies.py` |

- 연결된 클라이언트는 `app.state.{resource}`에 둔다(예: `app.state.redis`). `request.app.state`를 읽는 곳은 `dependencies.py`뿐이다.
- 필수 리소스 초기화가 실패하면 `app.state.ready = True` 전에 실패시킨다.
- 종료는 시작의 역순으로 정리한다.
- readiness 확인이 필요하면 `app/api/health.py`에 엔드포인트를 추가한다.
- router 등록을 lifespan에 두지 않는다. router는 `app/api/router.py`에만 등록한다.

## 미들웨어

- 구현은 `app/shared/middleware/`, 등록은 `main.py`의 `create_app()`.
- `ProcessTimeMiddleware`가 모든 응답에 `X-Process-Time-Ms`를 붙인다.
- CORS는 `CORS_ALLOW_ORIGINS`에 값이 있을 때만 붙는다.
