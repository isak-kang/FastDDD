---
description: 기능·리팩토링 절차와 gate 사용법
globs:
  - "docs/features/**"
  - "docs/refactoring/**"
alwaysApply: false
---

# 작업 절차

## 기능

1. 요구가 복잡하거나 불명확하면 `start-feature` 스킬로 `docs/features/{feature}.kickoff.md`를 먼저 쓴다. API가 바뀌면 계약을 kickoff에 먼저 적는다.
2. kickoff 범위 밖은 구현하지 않는다.
3. 새 context가 필요하면 `uv run python -m tools.scaffold context <name>`. 기존 context면 그 폴더 안에서 고친다.
4. domain → application → presentation → 시험 순으로 채운다. 비즈니스 규칙은 시험을 먼저 쓰는 편을 택한다.
5. `uv run python -m tools.gate`가 0이 될 때까지 고친다. 그다음 `review-code` 스킬로 점검한다.

## 리팩토링

1. `start-refactoring` 스킬로 `docs/refactoring/{name}.md`에 범위(In/Out)를 고정한다. 기능 변경을 섞지 않는다.
2. 시작 전에 gate를 돌려 기준을 남긴다. 동작을 고정하는 시험이 없으면 먼저 추가한다.
3. 작게 바꾸고 단계마다 gate를 돌린다. 지우기 전에 참조를 검색한다.

## gate

| 명령 | 쓰임 |
|---|---|
| `uv run python -m tools.gate --quick` | 작업 중 빠른 확인 (tools 시험과 커버리지 제외) |
| `uv run python -m tools.gate` | 완료 판정 |
| `uv run python -m tools.gate --ci` | CI 최종 판정, 모든 단계 실행 |

- 단계: structure → lint → imports → agent → test-integrity → tests. 기본은 첫 실패에서 멈춘다.
- 종료 코드: 0 통과, 2 실패(고칠 것), 1 실행 불가(환경 문제, 사용자에게 알린다).
- 실패를 고칠 때 검사 설정, 시험, 커버리지 기준을 바꾸지 않는다. 바꿔야 한다고 판단되면 멈추고 사용자에게 이유를 말한다.
- 같은 실패가 3번 반복되면 멈추고 무엇을 시도했는지 보고한다.
