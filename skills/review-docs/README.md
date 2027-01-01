# review-docs

See `SKILL.md` for the workflow definition.

## Install

FastDDD catalog shared skill. Install it into a project with `scripts/bootstrap.sh <project>`
(or `scripts/create.sh ... --with-shared-skills` for a new project):

- v2 project (has `tools/agent_sync/`): copied to `agent/skills/review-docs/`, then
  `python -m tools.agent_sync` generates `.claude/skills/review-docs/`, `.cursor/skills/review-docs/` and
  `.agents/skills/review-docs/`.
- v1 project: copied to `.claude/skills/fastddd/review-docs/` (+ `.claude/commands/fastddd/review-docs.md`),
  `.agents/skills/review-docs/` and `.cursor/skills/review-docs/`.

The catalog owns this skill and replaces it on the next install; to change it, copy it under a new name.
