# Troubleshooting Guide

## `resumeio: command not found`
Ensure `~/.local/bin` (where `scripts/install.sh` links `resumeio`) is in your shell `PATH`, or invoke `~/.resumeio/venv/bin/resumeio` (or `python3 -m resumeio`) directly.

## "Unable to fetch JD from https://..."
The site returned HTTP 403/401, a login wall, a CAPTCHA/anti-bot page, or JS-rendered empty HTML. Resumeio never bypasses access controls—copy the job description text and pass `--text` or save it to a `.md`/`.txt` file and pass `--file`.

## PDF file was not generated (only `.html` created)
Resumeio uses headless Google Chrome or Chromium for PDF rendering. Verify Chrome is installed or set `RESUMEIO_CHROME_BIN=/path/to/chrome`. HTML output is still generated and printable from any browser.

## "Cannot approve pending fact with unresolved conflicts"
Run `resumeio staging-report <batch_id>` to see the `conflict_id`, resolve it with `resumeio resolve-conflict <batch_id> <conflict_id> <resolution>`, and then approve or reject the pending fact.

## "Tailored resume generation blocked: opportunity eligibility is 'clarify_first'"
Review **Opportunity Conditions to Review** in `applications/<slug>/assessment.md` and record your decision via `resumeio answer-eligibility --slug <slug> --answer "Yes, proceed"`.

## "Application '<slug>' already exists"
Resumeio refuses to silently overwrite existing applications. Choose a new `--slug` for a new posting, or pass `--use-existing` to continue working on the existing application.
