---
doc_id: "{name}-refactoring"
type: "refactoring"
status: "draft"
---

# Refactoring: {대상}

> 착수·실행 계획 문서다. 외부 동작을 바꾸지 않는다.
> 규칙은 `AGENTS.md`와 `agent/rules/`를 따르고, 여기에 옮겨 적지 않는다.

## 1. 배경

- 현재 구조:
- 문제:

## 2. 범위

- In-scope (3~7줄):
- Out-of-scope (기능 변경 포함):

## 3. 기준선

- 시작 전 `uv run python -m tools.gate`: 종료 코드 / 실패 단계

## 4. 동작 보존 기준

- 바뀌면 안 되는 API 경로·응답·에러 코드:
- 바뀌면 안 되는 부작용 (저장 데이터, 외부 호출):

## 5. 동작을 고정하는 시험

| 시험 | 고정하는 동작 | 있음 / 추가 |
|---|---|---|
| | | |

## 6. 설계

- 책임을 옮길 곳 (domain / application / infrastructure / presentation / `dependencies.py`):
- 지울 것 (중복, 미사용, 죽은 분기):

## 7. 단계

| 단계 | 할 일 | 확인 (gate) |
|---|---|---|
| 1 | | |
| 2 | | |

## 8. 위험과 되돌리기

- 위험:
- 되돌리기:

## 9. 완료 기준

- [ ] `uv run python -m tools.gate` 종료 0
- [ ] 동작 보존 기준의 시험이 모두 통과
- [ ] `review-code` 점검

## 10. 열린 질문

-

## 11. 변경 로그 (Phase B에서 갱신)

- 바뀐 파일:
- 요약:
- 동작 보존 근거:
- 남은 위험·후속:
