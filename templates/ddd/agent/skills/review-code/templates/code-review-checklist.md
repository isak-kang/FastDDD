# 코드 리뷰: {변경 제목}

- gate: `uv run python -m tools.gate` 종료 코드 =
- 기준 문서: `docs/features/...` / `docs/refactoring/...`

## 범위

- [ ] kickoff·리팩토링 문서와 일치한다
- [ ] 범위 밖 동작이 없다 (리팩토링: 외부 동작 그대로)

## 도메인·구조

- [ ] 불변식과 상태 전이가 aggregate에 있다
- [ ] 여러 aggregate를 묶는 흐름과 트랜잭션 경계가 application에 있다
- [ ] repository 구현에 업무 판단이 없다
- [ ] 이름이 업무 용어와 이름 규칙에 맞다

## 에러·API

- [ ] 에러 코드의 위치, status, 번호가 맞다
- [ ] envelope, `response_model`, HTTP 상태 코드가 맞다

## 시험

- [ ] 업무 규칙과 실패 경로를 검증한다
- [ ] 생성기 뼈대 그대로인 시험이 남아 있지 않다

## 보안·신뢰성

- [ ] 입력 검증과 권한 확인
- [ ] 비밀 값과 개인정보가 로그·응답에 없다
- [ ] 부분 실패, 멱등성, async 안의 블로킹

## 결정

- [ ] Approve
- [ ] Request changes
- [ ] Needs discussion

## 메모

- 심각한 문제:
- 수정 제안:
- 빠진 시험:
