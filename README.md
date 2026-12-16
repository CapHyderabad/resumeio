# Resumeio

**Resumeio** is a free, local-first AI career intelligence and resume management system. It combines a standalone Python CLI engine (`resumeio`) with a portable Agent Skill (`SKILL.md`) so you can build a verified career profile, evaluate job descriptions, generate tailored ATS-readable resumes, track applications, and prepare for interviews on your own computer.

## Why Use Resumeio

- **No invented experience:** Every career claim is tracked with one of five explicit statuses (`verified`, `user_provided_unverified`, `pending_confirmation`, `conflicting`, `rejected_or_outdated`), and Resume QA blocks unsupported claims.
- **Fit vs. conditions kept separate:** Professional match (`1.0–10.0`, default threshold `7.0`) is scored separately from employment conditions. Missing, ambiguous, or restrictive conditions are reviewed together in one prompt (**Opportunity Conditions to Review**).
- **Private and local-first:** Your profile, documents, applications, and generated resumes live in an isolated user workspace (`~/.resumeio/workspace`), completely outside the installed package and repository.

## Quick Start (macOS & Linux)

### 1. Install Resumeio

```bash
git clone https://github.com/CapHyderabad/resumeio.git resumeio
cd resumeio
./scripts/install.sh
```

This checks for Python `3.11+`, creates an isolated virtual environment at `~/.resumeio/venv`, installs the `resumeio` CLI, links the canonical Agent Skill for supported assistants, and initializes `~/.resumeio/workspace` with `0o700` permissions.

*(Once published to PyPI or installed via wheel, users can also run `pip install resumeio` inside a virtual environment and run `resumeio init-workspace`.)*

### 2. Verify Installation

```bash
resumeio --help
resumeio status
```

### 3. Build Your Profile & Evaluate a Job

```bash
# Quick setup (or ingest an existing PDF/DOCX/Markdown/LinkedIn CSV export)
resumeio init-profile --full-name "Jordan Taylor" --email "jordan.taylor@example.com" --profession "Software Engineering" --target-roles "Backend Engineer,Software Developer"
resumeio ingest examples/sample-resume-software.md

# Evaluate a job description (stops before generating a resume)
resumeio apply --slug acme-backend --file examples/sample-jd-software.md
resumeio show-assessment --slug acme-backend

# Approve and generate a tailored resume after the gate passes
resumeio apply --slug acme-backend --use-existing --approve
```

## Supported AI Assistants

Resumeio distributes one canonical Agent Skill at `.agents/skills/resumeio/` (or packaged via `python scripts/package_skill.py` into `dist/resumeio-skill.zip`):

- **Full local engine execution:** Google Antigravity, Claude Code, Google Gemini CLI, OpenAI Codex, Cursor (when run locally with terminal access).
- **Skill-only conversational mode:** Assistants without local shell execution (e.g., uploading `resumeio-skill.zip` to a hosted chat session without a local runtime). Uploading the skill ZIP installs only instructions—it does **not** install the Python engine.

See [Supported Platforms](docs/supported-platforms.md) for verified vs. convention-documented status.

## Documentation

- [Installation Guide (macOS, Linux, Windows)](docs/installation.md)
- [First-Time Onboarding Guide](docs/first-time-onboarding.md)
- [CLI Reference](docs/cli-reference.md)
- [Claude Code & Claude Desktop Setup](docs/claude-setup.md)
- [Gemini CLI Setup](docs/gemini-setup.md)
- [Google Antigravity Setup](docs/antigravity-setup.md)
- [Supported Platforms & Limitations](docs/supported-platforms.md)
- [Configuration Reference](docs/configuration.md)
- [Privacy & Data Handling](docs/privacy-and-data-handling.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Contributing](CONTRIBUTING.md)
- [Release Checklist](docs/release-checklist.md)

## License

MIT License — see [LICENSE](LICENSE).
