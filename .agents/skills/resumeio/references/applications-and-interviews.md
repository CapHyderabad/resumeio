# Application Tracking & Interview Preparation

## Application Tracking (`applications/<slug>/application_record.yaml`)

- Stores company, role, JD path, competitiveness score, eligibility decision, tailored resume reference, status (`blocked_by_gate`, `awaiting_approval`, `completed_tailored`, `completed_reused`, `applied`, `interviewing`, `offer`, `rejected`, `withdrawn`, `skipped`), `application_date`, `follow_up_date`, `interview_stages`, `outcome`, `notes`, and `audit_trail`.
- Update via:
  - `resumeio update-application --slug <slug> --status applied --applied-date 2026-12-16 --follow-up-date 2026-12-23`
  - `resumeio add-interview-stage --slug <slug> --stage "Technical Screen" --date 2026-12-20 --status scheduled`
  - `resumeio applications`

## Interview Preparation (`interview-prep --slug <slug>`)

Generates `applications/<slug>/interview_prep.md` and `.yaml` strictly from verified profile facts and the JD:
- Likely general & motivation questions
- Role-specific technical & practical questions
- Questions anchored to the user's actual roles and achievements
- STAR/CAR answer structures containing only verified facts + prompts for user reflection (zero invented metrics)
- Portfolio/project discussion prompts
- Potential skill gaps & missing evidence to prepare for
- Questions to ask the employer (including open JD conditions or company unknowns)
