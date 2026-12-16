# Privacy & Data Handling

Resumeio is **local-first** and stores zero data on external servers.

## User Data Isolation

All personal career records live outside the installed Python package and outside the public code repository at `$RESUMEIO_WORKSPACE` (default: `~/.resumeio/workspace`), created with `0o700` user-only permissions on macOS and Linux.

| Path inside Workspace | Contents |
| :--- | :--- |
| `config.yaml` | Workspace schema version and local settings |
| `knowledge-base/profile.yaml` | Contact details, preferences, professional summary |
| `knowledge-base/facts/*.yaml` | Roles, achievements, projects, education, skills, certifications, leadership, freelance |
| `knowledge-base/sources/` | Read-only (`0o444`) copies of imported documents with SHA-256 hashes |
| `knowledge-base/staging/` | Extracted text and pending unapproved facts |
| `knowledge-base/approval_audit.yaml` | Audit log of approvals, conflict resolutions, and status updates |
| `applications/<slug>/` | JD text, parsed JD, company research, evidence map, scorecards, eligibility decisions, QA reports, interview prep, generated resumes |
| `resume-bank/variants/` & `registry.yaml` | Versioned tailored resume outputs and lineage metadata |

## Network & Access Control Guarantees

- Resumeio has **no** analytics, telemetry, hosted accounts, or background network sync.
- Network requests occur **only** when you explicitly provide a public `https://` URL to `apply`, `evaluate-intake`, or `record-company`.
- Fetches validate public DNS/IPs (blocking loopback and private networks) and refuse to bypass login walls, CAPTCHAs, or paywalls.
