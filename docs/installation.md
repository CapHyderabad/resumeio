# Installation Guide

Resumeio consists of two parts:
1. **The Python Engine (`resumeio`):** Runs locally for deterministic profile storage, JD parsing, scoring, QA, and HTML/PDF generation.
2. **The Agent Skill (`resumeio/SKILL.md`):** Teaches your AI assistant how to invoke the engine and follow Resumeio's verification rules.

> **Important:** Installing or uploading the Agent Skill ZIP alone does **not** install the Python engine. Both are needed for full local execution.

---

## Prerequisites

- **Python 3.11 or newer** (`3.11`, `3.12`, or `3.13` tested in CI matrix).
- **Optional (for PDF export):** Google Chrome or Chromium. If no browser is installed, Resumeio exports clean HTML resumes without failing.

---

## macOS & Linux (Recommended Script)

```bash
git clone https://github.com/CapHyderabad/resumeio.git resumeio
cd resumeio
./scripts/install.sh
```

What `install.sh` does:
1. Locates Python `>= 3.11` (or prints instructions if missing).
2. Creates an isolated virtual environment at `~/.resumeio/venv`.
3. Installs the `resumeio` package and creates `~/.local/bin/resumeio`.
4. Copies the canonical skill to `~/.resumeio/skills/resumeio` and symlinks it into `~/.claude/skills/`, `~/.gemini/skills/`, `~/.gemini/config/skills/`, and `~/.codex/skills/`.
5. Runs `resumeio init-workspace` to create your private workspace at `~/.resumeio/workspace` (`0o700` permissions).

Add `~/.local/bin` to your shell `PATH` if needed (`export PATH="$HOME/.local/bin:$PATH"`), then verify:

```bash
resumeio --version
resumeio --help
```

## Manual Virtual Environment Install (From Wheel or Repository)

```bash
python3 -m venv ~/.resumeio/venv
~/.resumeio/venv/bin/pip install /path/to/resumeio
~/.resumeio/venv/bin/resumeio init-workspace
```

You can invoke the engine either as `resumeio` or `python -m resumeio`.

---

## Windows Guidance & Limitations

Resumeio's Python core supports Python 3.11+ on Windows, with the following caveats:
- `scripts/install.sh` is a POSIX `bash` script for macOS/Linux. On Windows, run PowerShell commands directly or use **WSL2 (Ubuntu)** with `./scripts/install.sh`.
- **Native Windows PowerShell install:**
  ```powershell
  py -3.12 -m venv "$env:USERPROFILE\.resumeio\venv"
  & "$env:USERPROFILE\.resumeio\venv\Scripts\pip.exe" install C:\path\to\resumeio
  & "$env:USERPROFILE\.resumeio\venv\Scripts\resumeio.exe" init-workspace
  ```
- **Limitations on native Windows:**
  - Headless PDF browser auto-detection checks macOS/Linux Chrome paths first; on Windows, set `RESUMEIO_CHROME_BIN` to `C:\Program Files\Google\Chrome\Application\chrome.exe` for PDF export (HTML export works without configuration).
  - POSIX `0o700` directory chmod isolation is skipped on Windows; rely on your Windows user-profile ACLs under `%USERPROFILE%\.resumeio\workspace`.
  - Native Windows execution has **not** been tested directly in this release.
