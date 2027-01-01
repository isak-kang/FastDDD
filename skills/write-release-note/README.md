# write-release-note

See `SKILL.md` for the workflow definition.

## Install

FastDDD catalog shared skill. Install it into a project with `scripts/bootstrap.sh <project>`
(or `scripts/create.sh ... --with-shared-skills` for a new project):

- v2 project (has `tools/agent_sync/`): copied to `agent/skills/write-release-note/`, then
  `python -m tools.agent_sync` generates `.claude/skills/write-release-note/`, `.cursor/skills/write-release-note/` and
  `.agents/skills/write-release-note/`.
- v1 project: copied to `.claude/skills/fastddd/write-release-note/` (+ `.claude/commands/fastddd/write-release-note.md`),
  `.agents/skills/write-release-note/` and `.cursor/skills/write-release-note/`.

The catalog owns this skill and replaces it on the next install; to change it, copy it under a new name.
