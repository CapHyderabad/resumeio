# Cursor Setup

Cursor can consume Resumeio either via `.agents/skills/` symlinked into `.cursor/skills/` or via a concise `.cursor/rules/resumeio.mdc` pointer that references `.agents/skills/resumeio/SKILL.md`.

```bash
cd /path/to/resumeio
mkdir -p .cursor/skills
ln -s ../../.agents/skills/resumeio .cursor/skills/resumeio
```

If using Cursor Rules instead, point your rule to read `.agents/skills/resumeio/SKILL.md` and run `resumeio` (or `python -m resumeio`) for all evaluations and resume generation.
