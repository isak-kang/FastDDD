---
name: add-config-component
description: 환경 변수로 읽는 설정 컴포넌트(Redis, DB, 인증, 스토리지, 외부 API, 스케줄러 등)를 생성기로 추가하고 필드를 채운다. 새 환경 변수나 설정 영역이 필요할 때 사용한다.
---

# 설정 컴포넌트 추가

연결 코드는 생성기가 만든다. 여기서 할 일은 필드 정의와 문서다.

## 먼저 판단

- 기존 컴포넌트(`app`, `logging`, `cors` 등) 영역의 값이면 새로 만들지 않고 그 파일에 필드를 더한다. 이때는 아래 3~5단계만 한다.
- 시작할 때 연결이 필요한 리소스(DB, Redis, 스케줄러)는 이 스킬 다음에 `add-lifespan-resource`를 이어서 한다.

## 진행

1. 이름: snake_case (예: `redis`).
2. 결과가 확실하지 않으면 먼저 본다: `uv run python -m tools.scaffold config redis --dry-run`
3. 생성: `uv run python -m tools.scaffold config redis`
   - `app/config/components/redis.py`(`RedisConfig(BaseConfig)`)를 만들고 `app/config/settings.py`의 `Settings`와 `get_settings()`에 연결한다. `.env.example`과 `docs/environment.md`에도 자리를 만든다.
   - `settings.py`의 `# fastddd:` 마커 줄은 지우지 않는다.
4. 필드를 채운다.
   - 필드 이름에 컴포넌트 이름을 접두어로 붙인다: `redis_host` → 환경 변수 `REDIS_HOST`.
   - 타입을 적고, 로컬에서 안전한 기본값을 둔다. 비밀 값은 기본값 없이 두거나 `None`으로 둔다.
5. 같은 변경에서 함께 고친다.
   - `.env.example`: 변수와 예시 값. 비밀 값은 비워 둔다.
   - `docs/environment.md`: 표에 변수, 기본값, 설명.
6. 코드에서는 `get_settings().redis.redis_host`처럼 읽는다. `os.environ`을 직접 읽지 않고, domain에서는 설정을 읽지 않는다(필요한 값은 인자로 받는다).
7. `uv run python -m tools.gate` 종료 0.

```python
class RedisConfig(BaseConfig):
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_password: str | None = None
```

## 하지 않을 일

- `.env`를 만들거나 고치지 않는다. 실제 값은 사용자가 넣는다.
- router, service, repository, domain에 환경 변수 값을 하드코딩하지 않는다.

세부 규칙: `agent/rules/config-and-resources.md`
관련 스킬: `add-lifespan-resource`
