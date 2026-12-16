# Configuration Reference

## Profile & Evaluation Settings (`knowledge-base/profile.yaml`)

Key configurable fields under `preferences`:

| Field | Default | Description |
| :--- | :--- | :--- |
| `industry` | `""` | Target industry (e.g. Software, Healthcare, Design, Finance) |
| `profession` | `""` | Primary discipline |
| `career_stage` | `"experienced"` | `student`, `fresh_graduate`, `intern`, `early_career`, `experienced`, `consultant`, `freelancer` |
| `experience_years` | `null` | Optional explicit years of experience (otherwise inferred from role dates) |
| `target_roles` | `[]` | List of target job titles |
| `preferred_locations` | `[]` | Accepted cities, regions, or `"Anywhere"` |
| `work_modes` | `["remote", "hybrid", "onsite"]` | Accepted work modes |
| `work_arrangements` | all standard types | Allowed engagement types (`full_time_permanent`, `internship`, `freelance`, `independent_contract`, `project_based`, `retainer`, `part_time_employee`) |
| `excluded_employment_types` | `[]` | Hard-excluded employment types when `strict_exclusions` is `true` |
| `min_competitiveness_score` | `7.0` | Minimum 1–10 threshold required to pass the resume-generation gate |
| `scoring_weights` | `35/20/20/15/10` | Weights for the 5 scoring criteria (must sum to `1.0`) |

## Resume Formatting (`preferences.resume_format`)

| Field | Default | Options / Notes |
| :--- | :--- | :--- |
| `template_name` | `"classic_clean"` | `"classic_clean"` or `"modern_editorial"` |
| `paper_size` | `"A4"` | `"A4"` or `"Letter"` |
| `accent_color` | `"#1E3A5F"` | Any valid CSS hex color |
| `background_color` | `"#FFFFFF"` | Page background hex color |
| `max_skills` | `15` | `5`–`25` selected skills |
| `include_projects_section` | `false` | Set `true` to render independent projects on resumes (auto-enabled if no employment/freelance roles exist) |

## Extending Role Taxonomies

Add custom role groups in `knowledge-base/taxonomy.yaml` using the `RoleTaxonomyGroup` schema (`priority_tier`, `tier_label`, `category`, `roles`).
