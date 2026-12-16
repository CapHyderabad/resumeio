# Claude Code & Claude Desktop Setup

## Execution Modes

| Environment | Support Level | What Works |
| :--- | :--- | :--- |
| **Claude Code (Terminal / IDE)** | **Full local engine execution** | Runs `resumeio` CLI, reads/writes `~/.resumeio/workspace`, exports HTML/PDF |
| **Claude Desktop (Local Code / Computer Use with local shell)** | **Full local engine execution** *(when local shell + `~/.resumeio` access are enabled)* | Runs `resumeio` CLI locally; must still install the Python engine first |
| **Claude Web / Claude Desktop (Skill ZIP upload only, no local shell)** | **Skill-only conversational mode** | Drafts profile structure & reviews pasted JDs conversationally; **no** local Fact Bank storage, deterministic scoring, or PDF export |

> Uploading `resumeio-skill.zip` inside Claude does **not** install the `resumeio` Python engine.

---

## Option 1 — Claude Code (Full Local Engine)

1. Install the local engine and workspace:
   ```bash
   ./scripts/install.sh
   ```
   *(This automatically links `~/.claude/skills/resumeio` -> `~/.resumeio/skills/resumeio`.)*

2. Or link manually from a cloned repository:
   ```bash
   mkdir -p ~/.claude/skills
   ln -s /path/to/resumeio/.agents/skills/resumeio ~/.claude/skills/resumeio
   ```

3. Verify in Claude Code:
   - Confirm `ls -L ~/.claude/skills/resumeio/SKILL.md` resolves.
   - Confirm `resumeio --version` works in your terminal.
   - Invoke `/resumeio` in Claude Code.

---

## Option 2 — Claude Desktop Skill ZIP (Skill-Only or Local Code)

1. Build the standalone skill archive:
   ```bash
   python3 scripts/package_skill.py --output dist/resumeio-skill.zip
   ```
2. Upload `dist/resumeio-skill.zip` in Claude Desktop's **Skills** settings.
3. If your Claude Desktop session can execute local commands (Code environment), also install the Python engine (`./scripts/install.sh`) on your computer so the skill can run `resumeio`. If it cannot execute local commands, the skill automatically switches to conversational-only fallback and states that limitation clearly.
