# Onboarding & Career Profile Setup

Resumeio works across any industry, profession, and career stage (students, fresh graduates, interns, experienced professionals, independent consultants, and freelancers).

## First-Use Flow

1. Briefly explain that Resumeio stores everything locally under `knowledge-base/`, `applications/`, and `resume-bank/`, and never invents unverified career facts.
2. Check existing state with `resumeio status`.
3. Offer the user two easy ways to start:
   - **Upload existing documents:** resumes (`.pdf`, `.docx`, `.md`, `.txt`), LinkedIn CSV/JSON exports, portfolio notes, or AI conversation exports via `resumeio ingest <files>`.
   - **Conversational setup:** ask only for essential missing basics first (name, contact info they want on resumes, profession/industry, target roles, and work preferences) via `resumeio init-profile`.
4. **Partial profiles are valid:** never force a long questionnaire. Clearly list `missing_sections` from `resumeio status` and allow job description evaluation right away while explaining where `missing_evidence` may appear.

## Configurable Preferences

Users can update at any time via `init-profile` or `configure-style`:
- Industry, profession, career stage, years of experience
- Target roles and modular role taxonomy (`knowledge-base/taxonomy.yaml`)
- Preferred locations, work modes (`remote`, `hybrid`, `onsite`), allowed engagement types, and exclusions
- Compensation preferences and career goals
- Minimum competitiveness threshold (default `7.0` / `10.0`) and scoring weights (`35% / 20% / 20% / 15% / 10%`)
- Resume template (`classic_clean`, `modern_editorial`), paper size (`A4`, `Letter`), accent color, and whether to display an independent Projects section
