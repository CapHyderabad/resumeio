# Supported Platforms & Limitations

Resumeio separates **deterministic local execution** (`resumeio` Python CLI) from **Agent Skill guidance** (`.agents/skills/resumeio/SKILL.md`).

| Platform | Support Mode | Setup Guide | Verification Status |
| :--- | :--- | :--- | :--- |
| **Google Antigravity** | Full local engine execution | [antigravity-setup.md](antigravity-setup.md) | Skill metadata, manifest, and local engine execution verified |
| **Claude Code** | Full local engine execution | [claude-setup.md](claude-setup.md) | Skill format & symlink convention verified; external CLI binary not live-run here |
| **Claude Desktop (Code / Computer Use)** | Full local engine execution *(when local shell enabled)* or Skill-only | [claude-setup.md](claude-setup.md) | Documented convention; uploading `resumeio-skill.zip` alone does **not** install Python engine |
| **Google Gemini CLI** | Full local engine execution | [gemini-setup.md](gemini-setup.md) | Documented convention; external CLI binary not live-run here |
| **OpenAI Codex** | Full local engine execution | [adapters/codex/README.md](../adapters/codex/README.md) | Documented convention (`.agents/skills/` / `~/.codex/skills/`) |
| **Cursor** | Full local engine execution | [adapters/cursor/README.md](../adapters/cursor/README.md) | Documented convention (`.cursor/skills/`) |
| **Hosted Chat / Non-Skill Assistants** | Skill-only conversational mode | [adapters/portable/PORTABLE_INSTRUCTIONS.md](../adapters/portable/PORTABLE_INSTRUCTIONS.md) | Conversational guidance only; no local Fact Bank persistence or PDF export |
