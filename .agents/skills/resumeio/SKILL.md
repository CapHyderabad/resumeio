---
name: resumeio
description: >-
  AI-powered career intelligence and resume management skill. Build and verify a
  structured career profile from resumes or exports, evaluate job descriptions and
  company fit, run consolidated opportunity-condition reviews, compute transparent
  1-10 competitiveness scores, generate approval-gated ATS-readable tailored resumes,
  manage a versioned Resume Bank, track applications, and prepare for interviews.
  Use when the user invokes /resumeio or asks to build a career profile, analyze a
  job description, score job fit, tailor a resume, track applications, or prep for interviews.
---

# Resumeio — Career Intelligence & Resume Management

Local-first, profession-independent career intelligence and resume workflow backed by the `resumeio` Python CLI (`resumeio` or `python -m resumeio`).

## Engine Preflight Check (Mandatory)

Before running any workflow command, check whether the `resumeio` Python engine is installed locally:

1. Try `resumeio --version`, `python3 -m resumeio --version`, or `"$HOME/.resumeio/venv/bin/resumeio" --version`.
2. Let `<CLI>` be the working command (`resumeio`, `python3 -m resumeio`, or `"$HOME/.resumeio/venv/bin/resumeio"`).
3. **If the engine is missing** (command not found or module unavailable):
   - Do **not** silently replace engine scoring or resume generation with ad-hoc manual guesses.
   - Tell the user the Resumeio Python engine is not installed yet and show how to install it:
     ```bash
     # From a cloned Resumeio repository:
     ./scripts/install.sh
     # Or via pip from a local checkout (or PyPI once published):
     python3 -m venv ~/.resumeio/venv
     ~/.resumeio/venv/bin/pip install /path/to/resumeio
     ~/.resumeio/venv/bin/resumeio init-workspace
     ```
4. **If your assistant environment has no shell / local command execution** (skill-only conversational mode):
   - State clearly upfront that deterministic Python scoring, local Fact Bank persistence, Resume QA, and HTML/PDF rendering are unavailable without local CLI access.
   - Offer conversational assistance only (structuring profile drafts, reviewing pasted JDs against the 5-state verification and **Opportunity Conditions to Review** rules) while explicitly noting that results are unpersisted drafts rather than verified engine outputs.

## Workspace Isolation

By default, `resumeio` stores all personal data outside the installed package and repository at `$RESUMEIO_WORKSPACE` or `~/.resumeio/workspace` (`knowledge-base/`, `applications/`, `resume-bank/`, `config.yaml`). Pass `--workspace <path>` only if the user specifies a custom directory.

## Non-Negotiable Principles

1. **Zero Fabrication:** Never invent job titles, employment dates, achievements, metrics, responsibilities, skills, proficiency levels, qualifications, or certifications. Ask for missing information instead of guessing.
2. **Fact Status & Provenance:** Every claim carries one of five explicit statuses (`verified`, `user_provided_unverified`, `pending_confirmation`, `conflicting`, `rejected_or_outdated`). Keep employment achievements strictly distinct from independent projects. Surface conflicts for user resolution.
3. **Partial Profile & Guided Onboarding:** Allow users to start with partial profiles. Explain what is missing conversationally without overwhelming them, and still allow job evaluation while noting limitations.
4. **No Access-Control Bypassing:** Never bypass login walls, CAPTCHAs, paywalls, or access controls. If a public HTTPS JD URL is blocked or JS-gated, ask the user to paste the JD text or provide a local file.
5. **Competitiveness vs. Eligibility Separation:** Score professional fit (`1.0–10.0`, default threshold `7.0`, configurable) separately from employment conditions. Missing employer info must never reduce the competitiveness score. Confirmed hard essential gaps cap the score at `7.5`.
6. **Consolidated Opportunity Conditions Review:** Collect all missing, ambiguous, or potentially restrictive conditions in one **Opportunity Conditions to Review** section and ask **one overall question** (*"Considering these conditions and the information currently available, are you still interested in pursuing this opportunity?"* -> `Yes, proceed.`, `No, skip.`, `I need more information.`). Never mutate global preferences silently.
7. **Approval-Gated, Metadata-Free Resumes:** Never generate final resumes without explicit user approval (`--approve`) and passing gate checks. Never require or derive from an archival Master Resume. Never leak internal metadata (scores, eligibility, selection counts, Resume Bank notes, generation instructions, audit notes, Master Profile references) into resume output.
8. **Privacy & Local Control:** Never transmit personal data externally without explicit user consent.

## Workflow Command Routing

| User Goal | Action |
| :--- | :--- |
| **Initialize user workspace** | Run `<CLI> init-workspace` |
| **Initialize or update profile** | Run `<CLI> init-profile ...` (partial updates supported) and `<CLI> status` |
| **Ingest resumes / LinkedIn / exports** | Run `<CLI> ingest <files...>`, inspect `staging-report <batch_id>`, resolve conflicts via `resolve-conflict`, and `approve` / `reject` on explicit confirmation |
| **Evaluate a job description** | Run `<CLI> apply --slug <slug> (--file <path> \| --url <https-url> \| --text "...") [--company-file <yaml>]` *(stops before resume generation)* |
| **Respond to opportunity conditions** | Show **Opportunity Conditions to Review**, ask the single consolidated question, and record via `<CLI> answer-eligibility --slug <slug> --answer "<Yes, proceed\|No, skip\|I need more information>" [--notes "..."]` |
| **Compare or explain score** | Run `<CLI> show-assessment --slug <slug>` and inspect `applications/<slug>/score.yaml`, `evidence_map.yaml`, `gaps.md` |
| **Check Resume Bank** | Run `<CLI> resume-bank-match --slug <slug>` |
| **Generate or reuse tailored resume** | Verify gate passed, obtain explicit user approval, then run `<CLI> apply --slug <slug> --use-existing --approve` (or `--reuse-variant <id> --approve`) |
| **Track applications & stages** | Run `<CLI> applications`, `<CLI> update-application --slug <slug> ...`, or `<CLI> add-interview-stage --slug <slug> ...` |
| **Prepare for an interview** | Run `<CLI> interview-prep --slug <slug>` and share `applications/<slug>/interview_prep.md` |

## Supporting References

- [Onboarding & Career Profile Setup](./references/onboarding-and-profile.md)
- [Fact Verification & Evidence Management](./references/fact-verification-and-evidence.md)
- [Job Description Evaluation & Scoring](./references/jd-evaluation-and-scoring.md)
- [Consolidated Opportunity Conditions Review](./references/opportunity-conditions-review.md)
- [Resume Generation, QA & Resume Bank](./references/resume-generation-and-qa.md)
- [Application Tracking & Interview Preparation](./references/applications-and-interviews.md)
