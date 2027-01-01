@AGENTS.md

## Claude Code 전용

- 훅은 `.claude/settings.json`에 있다.
  - Stop 훅: 바뀐 `.py`가 있으면 `gate --quick`을 돌리고, 실패하면 종료를 막는다. 같은 실패가 3번이면 사용자에게 넘긴다.
  - PreToolUse 훅: `.env`와 키 파일 편집은 거절한다. gate 설정, `tools/`, `agent/`, 생성 파일 편집은 사용자 확인을 받는다.
- 스킬은 `.claude/skills/`(생성됨)에서 읽힌다. 고칠 때는 `agent/skills/`를 고친 뒤 `uv run python -m tools.agent_sync`를 실행한다.
