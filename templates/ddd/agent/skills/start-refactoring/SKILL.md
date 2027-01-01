---
name: start-refactoring
description: 외부 동작을 바꾸지 않는 리팩토링을 계획 문서로 착수하고, 작은 단계마다 gate로 확인하며 진행한다. 책임 분리, 구조 이동, 중복·미사용 코드 정리, 회귀 방지가 필요할 때 사용한다.
---

# 리팩토링 착수

리팩토링은 외부 동작(API 경로·응답·에러 코드, 저장 데이터, 부작용)을 바꾸지 않는다.
완료는 `uv run python -m tools.gate` 종료 0이다.

## Phase A — 계획 문서 (코드 변경 금지)

1. 기준선: `uv run python -m tools.gate`를 돌려 결과(종료 코드, 실패 단계)를 적어 둔다. 이미 실패하면 사용자에게 알리고 리팩토링과 따로 다룰지 정한다.
2. `docs/refactoring/<name>.md`를 만든다. 틀은 `agent/skills/start-refactoring/templates/refactoring-template.md`를 복사한다.
3. 범위를 고정한다. In-scope는 3~7줄, 기능 변경은 Out-of-scope로 뺀다.
4. 동작 보존 기준과 그것을 지키는 시험을 적는다. 시험이 없으면 "먼저 추가할 시험"으로 적는다.
5. 단계를 작게 나눈다. 단계마다 되돌릴 수 있어야 한다.
6. 사용자에게 보여 주고 합의를 받는다.

## Phase B — 실행 (합의 후)

1. 동작 고정: 빠진 시험을 먼저 추가하고 gate 종료 0을 확인한다.
2. 한 단계씩 바꾼다. 작업 중에는 `uv run python -m tools.gate --quick`, 단계 끝에는 `uv run python -m tools.gate`. 실패하면 다음 단계로 가지 않는다.
3. 지우기 전에 참조를 검색한다(`rg <name>`).
4. 구조 이동
   - 새 context로 떼어 낼 때는 `uv run python -m tools.scaffold context <name>`으로 만든 뒤 코드를 옮긴다.
   - context끼리 import가 필요해지면 멈추고 사용자와 경계를 다시 정한다.
5. 문서의 "변경 로그"를 갱신한다.
6. gate 종료 0 뒤 `review-code`로 점검하고 보고한다: 바뀐 파일, 동작 보존 근거, 남은 위험.

## 하지 않을 일

- `.importlinter`, `pytest.ini`, 커버리지 기준을 바꿔서 통과시키지 않는다.
- 기존 시험의 기대값(assert)을 바꾸지 않는다. 옮긴 코드에 맞춰 import 경로를 고치는 것은 된다. 기대값을 바꿔야 한다면 동작이 바뀐 것이니 멈추고 사용자에게 묻는다.
- 기능 추가, 응답·에러 형식 변경, 계획에 없는 저장 구조 변경을 섞지 않는다.
- 필요 없는 추상화를 더하지 않는다.
- 같은 실패가 3번 반복되면 멈추고 시도한 것을 보고한다.

세부 절차: `agent/rules/workflow.md` · 구조 규칙: `agent/rules/architecture.md`
