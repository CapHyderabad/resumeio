# Google Antigravity Setup

## Option A — User-Level Skill Link (Recommended for Personal Use)

1. Run the local installer from the `resumeio` directory:
   ```bash
   ./scripts/install.sh
   ```
   This installs the `resumeio` CLI into `~/.resumeio/venv`, initializes `~/.resumeio/workspace`, and links `~/.gemini/config/skills/resumeio` so `/resumeio` is available in any Antigravity session.

## Option B — Workspace Skill Discovery

Open the `resumeio` directory as your active workspace in Antigravity. `.agents/skills/resumeio/SKILL.md` is discovered automatically.

## Option C — Antigravity Plugin Bundle (Preview)

A ready-to-use `plugin.json` manifest is staged at `adapters/antigravity/plugin.json`. To manage Resumeio as a toggleable Antigravity plugin locally:

```bash
mkdir -p ~/.gemini/config/plugins/resumeio/skills
cp adapters/antigravity/plugin.json ~/.gemini/config/plugins/resumeio/plugin.json
ln -s /path/to/resumeio/.agents/skills/resumeio ~/.gemini/config/plugins/resumeio/skills/resumeio
```
