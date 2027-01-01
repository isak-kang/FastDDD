# FastDDD 카탈로그 — 에이전트 작업 규칙

이 저장소는 템플릿 카탈로그다. 앱 개발 규칙은 루트가 아니라 각 템플릿의 `templates/{name}/AGENTS.md`에 있다. 템플릿 안 파일을 고칠 때는 그 파일을 먼저 읽고 따른다.

## 위치

| 무엇 | 어디 |
|---|---|
| 실행 가능한 템플릿(코드, 규칙, 스킬 원본, tools) | `templates/{name}/` |
| 템플릿 스킬·규칙 원본 | `templates/{name}/agent/skills/`, `templates/{name}/agent/rules/` |
| 스택과 무관한 문서 스킬 | `skills/{skill}/SKILL.md` |
| 생성·설치 스크립트 | `scripts/` (공용 함수는 `scripts/lib/`) |
| 명세와 결정 | `docs/prd/fastddd-v2.prd.md` |
| 마이그레이션, 변경 이력 | `docs/migration-v1-to-v2.md`, `CHANGELOG.md` |

## 규칙

- 템플릿 작업의 완료 기준은 그 템플릿에서 `uv run python -m tools.gate` 종료 코드 0이다.
- `templates/{name}/.claude/`, `.cursor/`, `.agents/` 아래 생성 파일은 고치지 않는다. `agent/`를 고치고 `uv run python -m tools.agent_sync`를 실행한다.
- 루트 `skills/`에는 스택 전제가 없는 문서 스킬만 둔다. 폴더 이름과 frontmatter `name`이 같아야 하고 `description`이 있어야 한다. 스크립트가 `skills/*/SKILL.md`를 찾으므로 목록을 따로 고치지 않는다.
- 스크립트는 bash, `set -euo pipefail`, 경로는 따옴표로 감싼다. macOS 기본 bash 3.2에서도 돌게 쓴다(`mapfile`, 연관 배열 금지).
- 카탈로그 기본 ref는 `dev`다. 다른 ref는 `--ref`로 받는다.
- 공개 저장소다. 회사·고객 이름, 내부 호스트·IP, 비밀값을 넣지 않는다.
- 없는 모듈, 명령, 설정값을 지어내지 않는다.
- 사용자용 문서는 한국어, 코드 주석과 docstring은 영어로 쓴다.
- 동작이 바뀌면 `CHANGELOG.md`에 적는다. 경로나 명령이 바뀌면 `README.md`와 마이그레이션 문서도 함께 고친다.

## 바꾼 뒤 확인

```bash
bash -n scripts/*.sh scripts/lib/*.sh   # shellcheck가 있으면 함께
python3 scripts/validate-skills.py
bash scripts/smoke-test.sh
(cd templates/ddd && uv run python -m tools.gate --ci)
```

## 템플릿 추가

1. `templates/{name}/`에 자급자족 starter를 만든다: 코드, `AGENTS.md`, `CLAUDE.md`(`@AGENTS.md`), `agent/`.
2. 개발 workflow 스킬은 템플릿의 `agent/skills/`에 둔다.
3. `tools/agent_sync/`를 두면 스크립트가 공통 스킬을 `agent/skills/`에 넣고 동기화한다.
