---
description: 시험 작성 규칙 (네트워크 금지, 가짜 객체, dependency_overrides)
globs:
  - "tests/**/*.py"
alwaysApply: false
---

# 시험 규칙

- 시험 위치: `tests/contexts/{ctx}/test_{ctx}_{domain|service|api}.py`. 폴더에 `__init__.py`를 두지 않으므로 파일 이름이 겹치지 않게 context 이름을 붙인다.
- 실제 DB, 캐시, 스토리지, 외부 API, LLM을 호출하지 않는다. integration 시험은 두지 않는다.
- `tests/conftest.py`가 모든 TCP 연결을 막는다. 외부에 붙으려는 시험은 `NetworkAccessError`로 실패한다. 이 가드를 끄지 않는다.
- API 시험은 `TestClient(create_app())`를 `with` 없이 쓴다. lifespan이 돌지 않아 외부 클라이언트가 연결되지 않는다.
- 의존성은 `app.dependency_overrides`로 바꾼다. service는 진짜를 쓰고 그 뒤의 포트(repository, 외부 클라이언트)만 가짜로 바꿔 router와 service 연결까지 검증한다.
- 여러 시험이 쓰는 가짜 객체는 `tests/fakes.py`에 모은다. 외부 HTTP 어댑터는 `httpx.MockTransport`로 검증한다.
- 마커: `@pytest.mark.unit`, `@pytest.mark.api`(tools 시험은 `tooling`). `--strict-markers`라 등록 안 된 마커는 오류다.
- 커버리지 기준은 `pytest.ini`의 `--cov-fail-under`이고 `[tool.fastddd] coverage-floor` 아래로 내릴 수 없다.
- 측정 범위를 줄이지 않는다: `# pragma: no cover`(꼭 필요하면 같은 줄이나 윗줄에 `# gate: allow-no-cover <이유>`), coverage 설정의 `omit`·`exclude_lines`·`source`, `--cov-config`는 gate가 실패시킨다.
- pytest 설정은 `pytest.ini` 한 곳에 둔다. `pyproject.toml`의 `[tool.pytest.ini_options]`는 무시되므로 쓰지 않는다. `testpaths`, `python_files` 같은 수집 범위를 좁히지 않는다.
- `tooling` 마커는 `tests/tools/`에서만 쓴다.
- 이유 없는 `skip`·`xfail`(보조 함수나 별칭을 거쳐도 실행 결과로 잡힌다), `pytest.importorskip`, `pytest.ini`의 `--deselect`·`--ignore`·`-k`·`-m`·`--co`, 허용 표시(`# gate: allow-collection-hook <이유>`) 없는 conftest 수집 훅은 gate가 실패시킨다. 실패하는 시험은 고치거나, 사용자와 합의한 뒤 이유를 적어 건너뛴다.
