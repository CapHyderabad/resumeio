"""Comprehensive Resume Quality Assurance (QA) checker."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from resumeio.opportunities.schemas import ParsedJobDescription
from resumeio.resumes.humanize import HumanizeAuditReport
from resumeio.resumes.renderer import ResumeOutputDocument, run_humanize_stage
from resumeio.schemas import CareerProfile, FactStatus

_FORBIDDEN_INTERNAL_PATTERNS = re.compile(
    r"(?i)\b(?:competitiveness\s+score|opportunity\s+eligibility|gate_passed|"
    r"skill\s+selection\s+count|internal\s+selection\s+notes|resume\s+bank|"
    r"generation\s+instructions|audit\s+notes|humanize_audit|"
    r"master\s+profile(?:\s+resume)?|master\s+resume|tailored\s+from)\b"
)

_ELIGIBLE_STATUSES = frozenset({FactStatus.VERIFIED, FactStatus.USER_PROVIDED_UNVERIFIED})


@dataclass(frozen=True)
class QAIssue:
    """Single QA check failure or warning."""

    check_name: str
    severity: str  # "error" | "warning"
    message: str


@dataclass
class ResumeQAReport:
    """Full 10-point Resume Quality Assurance report."""

    passed: bool
    word_count: int
    page_count: int | None
    jd_keyword_overlap_ratio: float
    humanize_report: HumanizeAuditReport
    issues: list[QAIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[QAIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[QAIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    def to_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "word_count": self.word_count,
            "page_count": self.page_count,
            "jd_keyword_overlap_ratio": self.jd_keyword_overlap_ratio,
            "humanize": self.humanize_report.to_dict(),
            "issues": [
                {"check_name": i.check_name, "severity": i.severity, "message": i.message}
                for i in self.issues
            ],
        }


def _doc_visible_text(doc: ResumeOutputDocument) -> str:
    parts: list[str] = [
        doc.header.full_name,
        doc.header.headline,
        doc.header.email,
        doc.header.location,
        doc.summary_narrative,
    ]
    for exp in [*doc.experience, *doc.freelance]:
        parts.extend([exp.title, exp.organization, exp.date_range, exp.summary, *exp.bullets])
    for proj in doc.projects:
        parts.extend([proj.name, proj.context, proj.description, *proj.outcomes])
    for edu in doc.education:
        parts.extend([edu.degree, edu.institution, edu.date_range])
    for cert in doc.certifications:
        parts.extend([cert.name, cert.issuer, cert.date_earned])
    for act in doc.leadership_and_extracurriculars:
        parts.extend([act.title, act.organization, act.date_range])
    parts.extend(doc.selected_skills)
    return "\n".join(p for p in parts if p)


def run_resume_qa(
    doc: ResumeOutputDocument,
    profile: CareerProfile,
    *,
    parsed_jd: ParsedJobDescription | None = None,
    rendered_html: str = "",
    extracted_pdf_text: str = "",
    page_count: int | None = None,
) -> ResumeQAReport:
    """Run all Resume QA checks: accuracy, unsupported claims, dates/titles, relevance, readability, repetition, ATS, sections, length."""
    issues: list[QAIssue] = []
    visible_text = _doc_visible_text(doc)
    word_count = len(visible_text.split())

    # 1. Internal system metadata exclusion check (strict error)
    visible_html = re.sub(r"<style\b[^>]*>.*?</style>", " ", rendered_html, flags=re.I | re.S)
    for source_label, text_to_scan in (
        ("document_fields", visible_text),
        ("rendered_html", visible_html),
        ("extracted_pdf", extracted_pdf_text),
    ):
        if text_to_scan and _FORBIDDEN_INTERNAL_PATTERNS.search(text_to_scan):
            m = _FORBIDDEN_INTERNAL_PATTERNS.search(text_to_scan)
            issues.append(
                QAIssue(
                    check_name="internal_metadata_exclusion",
                    severity="error",
                    message=f"Internal system reference '{m.group(0)}' leaked into {source_label}.",
                )
            )

    # 2. Factual accuracy & date/title verification against CareerProfile
    valid_roles = {
        (r.title.lower(), r.company.lower()): f"{r.start_date} – {r.end_date}"
        for r in profile.fact_bank.roles
        if r.fact_status in _ELIGIBLE_STATUSES
    }
    valid_bullets = {
        b.strip().lower()
        for ach in profile.fact_bank.achievements
        if ach.fact_status in _ELIGIBLE_STATUSES
        for b in [ach.description, ach.original_information, *(v.description for v in ach.versions)]
        if b.strip()
    }
    valid_project_texts = {
        p.description.strip().lower(): p.name
        for p in profile.project_bank.projects
        if p.fact_status in _ELIGIBLE_STATUSES
    }
    valid_project_names = {
        p.name.strip().lower()
        for p in profile.project_bank.projects
        if p.fact_status in _ELIGIBLE_STATUSES
    }
    for exp in doc.experience:
        key = (exp.title.lower(), exp.organization.lower())
        if key not in valid_roles:
            issues.append(
                QAIssue(
                    check_name="factual_accuracy_titles",
                    severity="error",
                    message=f"Role '{exp.title} @ {exp.organization}' is not in verified/approved roles.",
                )
            )
        elif exp.date_range != valid_roles[key]:
            issues.append(
                QAIssue(
                    check_name="factual_accuracy_dates",
                    severity="error",
                    message=f"Date range '{exp.date_range}' for '{exp.title}' differs from profile '{valid_roles[key]}'.",
                )
            )
        for bullet in exp.bullets:
            b_low = bullet.strip().lower()
            if b_low in valid_project_texts and b_low not in valid_bullets:
                issues.append(
                    QAIssue(
                        check_name="project_conflated_with_employment",
                        severity="error",
                        message=f"Independent project '{valid_project_texts[b_low]}' placed inside Experience.",
                    )
                )
            elif b_low not in valid_bullets:
                issues.append(
                    QAIssue(
                        check_name="unsupported_achievement",
                        severity="error",
                        message=f"Experience bullet '{bullet[:60]}' cannot be traced to an approved achievement.",
                    )
                )

    for proj in doc.projects:
        if proj.name.strip().lower() not in valid_project_names:
            issues.append(
                QAIssue(
                    check_name="employment_conflated_with_project",
                    severity="error",
                    message=f"Project entry '{proj.name}' is not in approved Project Fact Bank.",
                )
            )

    # Check unsupported/rejected skills
    valid_skill_names = {
        s.name.lower() for s in profile.skills if s.fact_status in _ELIGIBLE_STATUSES
    }
    for sk in doc.selected_skills:
        if sk.lower() not in valid_skill_names:
            issues.append(
                QAIssue(
                    check_name="unsupported_skills",
                    severity="error",
                    message=f"Skill '{sk}' is not present in verified/approved skills.",
                )
            )

    # Check rejected/outdated claims did not slip in
    for rec in [*profile.fact_bank.roles, *profile.fact_bank.achievements, *profile.skills]:
        if rec.fact_status == FactStatus.REJECTED_OR_OUTDATED:
            needle = getattr(rec, "description", None) or getattr(rec, "name", None) or getattr(rec, "title", "")
            if needle and len(needle) > 6 and needle.lower() in visible_text.lower():
                issues.append(
                    QAIssue(
                        check_name="rejected_or_outdated_claim",
                        severity="error",
                        message=f"Rejected/outdated claim '{needle[:60]}' appeared in resume output.",
                    )
                )

    # 3. Grammar, readability, and Humanize AI-writing audit
    humanize_report = run_humanize_stage(doc)
    if humanize_report.has_high_signal_clusters:
        issues.append(
            QAIssue(
                check_name="humanize_readability",
                severity="error",
                message=f"Humanize audit found {humanize_report.finding_count} AI-writing tells (high-signal cluster).",
            )
        )
    elif humanize_report.finding_count > 0:
        issues.append(
            QAIssue(
                check_name="humanize_readability",
                severity="warning",
                message=f"Humanize audit noted {humanize_report.finding_count} minor phrasing tell(s).",
            )
        )

    # 4. Repetition check (duplicate bullets or repeated leading action verbs)
    all_bullets = [b.strip().lower() for exp in [*doc.experience, *doc.freelance] for b in exp.bullets if b.strip()]
    if len(all_bullets) != len(set(all_bullets)):
        issues.append(
            QAIssue(
                check_name="repetition",
                severity="error",
                message="Duplicate achievement bullet(s) detected in resume.",
            )
        )
    opener_counts: dict[str, int] = {}
    for b in all_bullets:
        first = b.split()[0].rstrip(",.") if b.split() else ""
        if first:
            opener_counts[first] = opener_counts.get(first, 0) + 1
    repeated_openers = [k for k, v in opener_counts.items() if v >= 4]
    if repeated_openers:
        issues.append(
            QAIssue(
                check_name="repetition",
                severity="warning",
                message=f"Repeated bullet opener verb(s) >= 4 times: {', '.join(repeated_openers)}.",
            )
        )

    # 5. Relevance to JD
    overlap_ratio = 1.0
    if parsed_jd is not None:
        jd_terms = [*parsed_jd.required_skills, *parsed_jd.preferred_skills]
        if jd_terms:
            low_vis = visible_text.lower()
            hits = sum(1 for t in jd_terms if t.lower() in low_vis)
            overlap_ratio = round(hits / len(jd_terms), 2)
            if overlap_ratio < 0.25:
                issues.append(
                    QAIssue(
                        check_name="jd_relevance",
                        severity="warning",
                        message=f"Low JD keyword overlap ({overlap_ratio:.0%}); verify relevant achievements/skills are highlighted.",
                    )
                )

    # 6. Formatting & ATS readability check
    if rendered_html and "<table" in rendered_html.lower():
        issues.append(
            QAIssue(
                check_name="ats_readability",
                severity="error",
                message="HTML template contains <table> layout which breaks ATS linear reading order.",
            )
        )
    if extracted_pdf_text:
        if doc.header.full_name.lower() not in extracted_pdf_text.lower():
            issues.append(
                QAIssue(
                    check_name="ats_readability",
                    severity="error",
                    message="Candidate name missing from extracted PDF text layer.",
                )
            )
        if not extracted_pdf_text.strip():
            issues.append(
                QAIssue(
                    check_name="ats_readability",
                    severity="error",
                    message="Exported PDF has no selectable text layer.",
                )
            )

    # 7. Missing or unnecessary sections & length check
    if not doc.header.full_name.strip():
        issues.append(QAIssue("missing_sections", "error", "Candidate name is missing."))
    if not doc.experience and not doc.freelance and not doc.projects:
        issues.append(
            QAIssue(
                "missing_sections",
                "warning",
                "Resume has no Experience, Freelance, or Projects entries.",
            )
        )
    if word_count > 950:
        issues.append(
            QAIssue(
                "appropriate_length",
                "warning",
                f"Resume word count ({word_count}) is long; consider trimming bullets for 1–2 pages.",
            )
        )
    if page_count is not None and page_count > 2:
        issues.append(
            QAIssue(
                "appropriate_length",
                "warning",
                f"PDF spans {page_count} pages (recommended 1–2 pages).",
            )
        )

    passed = not any(i.severity == "error" for i in issues)
    return ResumeQAReport(
        passed=passed,
        word_count=word_count,
        page_count=page_count,
        jd_keyword_overlap_ratio=overlap_ratio,
        humanize_report=humanize_report,
        issues=issues,
    )
