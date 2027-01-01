# write-error-code-spec

See `SKILL.md` for the workflow definition.

## Install

FastDDD catalog shared skill. Install it into a project with `scripts/bootstrap.sh <project>`
(or `scripts/create.sh ... --with-shared-skills` for a new project):

- v2 project (has `tools/agent_sync/`): copied to `agent/skills/write-error-code-spec/`, then
  `python -m tools.agent_sync` generates `.claude/skills/write-error-code-spec/`, `.cursor/skills/write-error-code-spec/` and
  `.agents/skills/write-error-code-spec/`.
- v1 project: copied to `.claude/skills/fastddd/write-error-code-spec/` (+ `.claude/commands/fastddd/write-error-code-spec.md`),
  `.agents/skills/write-error-code-spec/` and `.cursor/skills/write-error-code-spec/`.

The catalog owns this skill and replaces it on the next install; to change it, copy it under a new name.
