# Consolidated Opportunity Conditions Review

Never ask the user one condition question at a time.

## Workflow

1. After parsing a JD, inspect all 14 condition areas:
   - Employment type
   - Work mode
   - Work location
   - Compensation or stipend
   - Contract or internship duration
   - Relocation
   - International location
   - Rotational or night shifts
   - Six-day workweek
   - Weekend or extended working hours
   - Travel
   - Notice period and joining expectations
   - Benefits
   - Other relevant conditions
2. Present all relevant `explicitly_stated`, `missing`, `ambiguous`, and `potentially_restrictive` conditions together under one heading:
   **Opportunity Conditions to Review**
3. Ask one overall question:
   *"Considering these conditions and the information currently available, are you still interested in pursuing this opportunity?"*
   - `1. Yes, proceed.` — Accepts listed uncertainties for this opportunity; allows eligibility evaluation to pass.
   - `2. No, skip.` — Excludes the opportunity (`do_not_pursue`).
   - `3. I need more information.` — Keeps `clarify_first` pending state and stores notes.
4. Persist decisions per opportunity (`applications/<slug>/eligibility_decisions.yaml`). Never silently overwrite global career preferences.
