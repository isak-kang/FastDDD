---
name: start-feature
description: 기능 개발을 kickoff 문서로 착수하고, 합의된 범위만 구현해 gate 종료 0까지 끝낸다. 새 기능·API를 추가할 때, 요구가 크거나 불명확해 범위와 순서를 먼저 합의해야 할 때 사용한다.
---

# 기능 착수

완료는 `uv run python -m tools.gate` 종료 0이다. "다 된 것 같다"는 완료가 아니다.

## Phase A — kickoff 문서 (코드 변경 금지)

1. `docs/features/<feature>.kickoff.md`를 만든다(`<feature>`는 kebab-case).
   틀은 `agent/skills/start-feature/templates/kickoff-template.md`를 복사한다.
2. 요청과 코드베이스를 읽고 칸을 채운다. 특히 아래는 빠뜨리지 않는다.
   - 범위(포함·제외)와 하지 않을 것
   - 새 context인지, 기존 context 확장인지
   - API가 바뀌면 계약: 경로, 요청, 응답, 에러 코드
   - 시험 계획과 완료 기준
3. 모르는 것은 추측으로 채우지 않고 "열린 질문"에 적는다. 요청에 없는 요구사항을 더하지 않는다.
4. 사용자에게 문서를 보여 주고 합의를 받는다.

요구가 분명한 작은 변경(엔드포인트 하나, 필드 하나)은 사용자와 합의해 Phase A를 건너뛸 수 있다.

## Phase B — 구현 (합의 후)

1. kickoff 문서를 다시 읽는다. 범위 밖은 구현하지 않는다.
2. 필요한 것만 이 순서로 준비한다.
   1. 새 환경 변수 → `add-config-component`
   2. 시작·종료 때 연결할 리소스 → `add-lifespan-resource`
   3. 새 context → `uv run python -m tools.scaffold context <name>` (`create-bounded-context`)
3. domain → application → presentation → 시험 순으로 채운다. 비즈니스 규칙은 시험을 먼저 써도 좋다. 에러 코드는 `add-error-code`를 따른다.
4. 작업 중에는 `uv run python -m tools.gate --quick`, 마지막에는 `uv run python -m tools.gate`를 돌린다.
   - 실패하면 출력된 위치를 고친다. `.importlinter`, `pytest.ini`, 기존 시험, 커버리지 기준을 바꿔서 통과시키지 않는다.
   - 같은 실패가 3번 반복되면 멈추고, 시도한 것을 사용자에게 보고한다.
5. gate 종료 0 뒤 `review-code`로 점검한다.
6. kickoff 문서의 "구현 메모"를 갱신하고 사용자에게 보고한다: 바뀐 파일, gate 결과, 남은 열린 질문.

## kickoff에 넣지 않을 것

- `AGENTS.md`나 `agent/rules/`의 규칙을 옮겨 적은 내용
- 구현 전에는 정할 수 없는 응답 예시 나열, 실행 계획과 무관한 배경
- 구현 후 회고나 결과 보고 (계획 문서다)

세부 절차: `agent/rules/workflow.md`
