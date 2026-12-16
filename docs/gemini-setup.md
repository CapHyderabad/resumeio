# Google Gemini CLI Setup

Gemini CLI supports full local execution of Resumeio when linked to the canonical Agent Skill and paired with the installed `resumeio` Python engine.

## Setup

1. Install the Python engine and initialize your workspace:
   ```bash
   ./scripts/install.sh
   ```
   *(This links `~/.gemini/skills/resumeio` -> `~/.resumeio/skills/resumeio` automatically.)*

2. Or link manually from the repository:
   ```bash
   mkdir -p ~/.gemini/skills
   ln -s /path/to/resumeio/.agents/skills/resumeio ~/.gemini/skills/resumeio
   ```

3. Verify that `resumeio --version` runs in your terminal, then launch `gemini` and ask it to run your Resumeio workflow (e.g., *"Use the resumeio skill to check my profile status"*).

*(Note: Gemini CLI integration follows Gemini CLI's documented `.gemini/skills/` convention and has not been live-tested inside the external `gemini` CLI binary in this environment.)*
