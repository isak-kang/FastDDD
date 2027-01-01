---
name: review-code
description: 기능 구현이나 리팩토링 뒤 변경을 리뷰한다. gate를 먼저 돌리고, gate가 보지 못하는 도메인 모델링·이름·트랜잭션 경계·에러 코드·시험의 의미·보안을 점검한다. 작업 마무리나 머지 전에 사용한다.
---

# 코드 리뷰

## 1. gate 먼저

`uv run python -m tools.gate`를 돌린다. 종료 0이 아니면 리뷰를 멈추고 실패부터 고친다(리뷰만 할 때는 "심각한 문제"로 보고한다).
구조, lint, import 방향, 생성 파일 어긋남, 시험 무력화, 시험 통과는 gate가 봤다. 다시 보지 않는다.

## 2. 범위 대조

- `docs/features/*.kickoff.md` 또는 `docs/refactoring/*.md`와 변경(`git diff`)을 대조한다.
- 범위 밖 동작이 들어왔는지, 빠진 요구사항이 있는지 본다. 리팩토링이면 외부 동작이 그대로인지 본다.

## 3. gate가 못 보는 것

| 관점 | 볼 것 |
|---|---|
| 도메인 모델링 | 불변식과 상태 전이가 aggregate 메서드에 있는가. service·router·repository 구현에 업무 판단이 새지 않았는가. setter만 있는 빈약한 모델이 아닌가 |
| 이름 | 업무 용어와 맞는가. `{Ctx}Service`, `{Aggregate}Repository`, `{Tech}{Aggregate}Repository` 규칙을 따르는가 |
| 트랜잭션·일관성 경계 | 여러 aggregate를 바꾸는 흐름과 경계가 application에 있는가. 부분 실패, 재시도, 멱등성 |
| 에러 코드 | 위치(context `errors.py` / 공통 `ErrorCode`), HTTP status, 동작이 다르면 코드도 다른가, 번호 재사용이 없는가 |
| API 계약 | `ApiResponse` envelope, `response_model`, 생성은 201, domain 객체를 응답으로 그대로 내보내지 않는가 |
| 시험의 의미 | 업무 규칙과 실패 경로를 검증하는가. 생성기 뼈대 그대로이거나 구현을 그대로 베낀 assert가 아닌가 |
| 보안 | 입력 검증, 권한 확인 위치, 비밀 값·개인정보가 로그·응답·코드·`.env.example`에 없는가 |
| 비동기·성능 | async 안의 블로킹 호출, N+1 조회, 요청 경로의 긴 작업 |
| 유지보수성 | 함수 크기, 정당한 중복인가, 필요 없는 추상화 |

## 4. 출력

심각도 순으로 짧게 쓴다.

1. 심각한 문제 (머지 전에 고칠 것): `파일:줄`, 이유, 고칠 방향
2. 수정 제안
3. 빠진 시험
4. 위험 요약과 결정: Approve / Request changes / Needs discussion

기록이 필요하면 `agent/skills/review-code/templates/code-review-checklist.md`를 복사해 쓴다.

세부 규칙: `agent/rules/architecture.md`, `agent/rules/api-response.md`, `agent/rules/testing.md`
