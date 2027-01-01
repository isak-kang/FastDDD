# write-api-spec

See `SKILL.md` for the workflow definition.

## Install

FastDDD catalog shared skill. Install it into a project with `scripts/bootstrap.sh <project>`
(or `scripts/create.sh ... --with-shared-skills` for a new project):

- v2 project (has `tools/agent_sync/`): copied to `agent/skills/write-api-spec/`, then
  `python -m tools.agent_sync` generates `.claude/skills/write-api-spec/`, `.cursor/skills/write-api-spec/` and
  `.agents/skills/write-api-spec/`.
- v1 project: copied to `.claude/skills/fastddd/write-api-spec/` (+ `.claude/commands/fastddd/write-api-spec.md`),
  `.agents/skills/write-api-spec/` and `.cursor/skills/write-api-spec/`.

The catalog owns this skill and replaces it on the next install; to change it, copy it under a new name.
