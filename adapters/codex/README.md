# OpenAI Codex Setup

OpenAI Codex discovers skills natively from `.agents/skills/` inside the repository or `~/.codex/skills/`.

## Native Repository Discovery

Run Codex inside the `resumeio` workspace—`.agents/skills/resumeio/SKILL.md` is loaded directly.

## User-Level Symlink

```bash
mkdir -p ~/.codex/skills
ln -s /path/to/resumeio/.agents/skills/resumeio ~/.codex/skills/resumeio
```
