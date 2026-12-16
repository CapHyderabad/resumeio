# Contributing to Resumeio

Thank you for your interest in contributing to Resumeio.

## Principles

1. **Zero fabrication:** Resumeio must never invent titles, dates, metrics, skills, proficiency levels, or credentials.
2. **Privacy first:** Never commit personal resumes, real candidate profiles, email addresses, phone numbers, or application logs. All tests and examples must use synthetic data.
3. **Profession-agnostic core:** Keep `resumeio/` modular and adaptable across industries, career stages, and engagement types.
4. **Canonical Agent Skill:** Update `.agents/skills/resumeio/` as the single source of truth for skill instructions rather than duplicating prompts across platform directories.

## Development Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

## Pull Request Checklist

- Add or update unit tests in `tests/` using synthetic fixtures only.
- Run the full test suite (`.venv/bin/pytest -q`) and verify all tests pass.
- Verify no personal data or private local paths appear in code, docs, or tests.
- Update `CHANGELOG.md` and relevant documentation under `docs/`.
