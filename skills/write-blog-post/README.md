# write-blog-post

See `SKILL.md` for the workflow definition.

## Install

FastDDD catalog shared skill. Install it into a project with `scripts/bootstrap.sh <project>`
(or `scripts/create.sh ... --with-shared-skills` for a new project):

- v2 project (has `tools/agent_sync/`): copied to `agent/skills/write-blog-post/`, then
  `python -m tools.agent_sync` generates `.claude/skills/write-blog-post/`, `.cursor/skills/write-blog-post/` and
  `.agents/skills/write-blog-post/`.
- v1 project: copied to `.claude/skills/fastddd/write-blog-post/` (+ `.claude/commands/fastddd/write-blog-post.md`),
  `.agents/skills/write-blog-post/` and `.cursor/skills/write-blog-post/`.

The catalog owns this skill and replaces it on the next install; to change it, copy it under a new name.
