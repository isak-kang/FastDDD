---
doc_id: "{feature}-kickoff"
type: "kickoff"
status: "draft"
---

# Kickoff: {기능 이름}

> 착수 계획 문서다. 구현 결과 보고서처럼 쓰지 않는다.
> 규칙은 `AGENTS.md`와 `agent/rules/`를 따르고, 여기에 옮겨 적지 않는다.

## 1. 문제

- 배경:
- 문제:
- 목표:
- 하지 않을 것:
- 제약:

## 2. 범위

- 포함:
- 제외:

## 3. 설계

- context: 새로 만듦(`uv run python -m tools.scaffold context <name>`) / 기존 `<ctx>` 확장

| 요구사항·정책 | domain (aggregate, 포트) | application (service) | presentation (router) |
|---|---|---|---|
| | | | |

## 4. API 계약

| 메서드 | 경로 | 요청 | 성공 (status, data) | 실패 (status, code) |
|---|---|---|---|---|
| | `/api/...` | | | |

- 인증·권한:

## 5. 데이터 모델과 상태

- aggregate와 필드:

| 상태 | 설명 | 전이 조건 |
|---|---|---|
| | | |

## 6. 에러 코드

| 이름 | status | code | 언제 |
|---|---|---|---|
| | | `<CTX>_001` | |

## 7. 설정·외부 리소스

- 새 환경 변수 (`add-config-component`):
- 시작·종료 연결 (`add-lifespan-resource`):

## 8. 엣지 케이스·실패 시나리오

-

## 9. 시험 계획

- domain:
- service:
- API:

## 10. 완료 기준

- [ ] `uv run python -m tools.gate` 종료 0
- [ ] 범위의 요구사항마다 시험이 있다
- [ ] `review-code` 점검

## 11. 열린 질문

-

## 12. 구현 메모 (Phase B에서 갱신)

| 단계 | 한 일 | 확인 |
|---|---|---|
| 1 | | |
