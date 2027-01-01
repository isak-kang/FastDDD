# publish-docs

See `SKILL.md` for the workflow definition.

## Install

FastDDD catalog shared skill. Install it into a project with `scripts/bootstrap.sh <project>`
(or `scripts/create.sh ... --with-shared-skills` for a new project):

- v2 project (has `tools/agent_sync/`): copied to `agent/skills/publish-docs/`, then
  `python -m tools.agent_sync` generates `.claude/skills/publish-docs/`, `.cursor/skills/publish-docs/` and
  `.agents/skills/publish-docs/`.
- v1 project: copied to `.claude/skills/fastddd/publish-docs/` (+ `.claude/commands/fastddd/publish-docs.md`),
  `.agents/skills/publish-docs/` and `.cursor/skills/publish-docs/`.

The catalog owns this skill and replaces it on the next install; to change it, copy it under a new name.
