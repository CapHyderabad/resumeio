"""Gated, approval-enforced tailored resume generation from verified CareerProfile."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from resumeio.opportunities.schemas import OpportunityScorecard, ParsedJobDescription
from resumeio.opportunities.skills_matcher import select_role_skills
from resumeio.resumes.bank import (
    ResumeVariantEntry,
    next_non_overwriting_paths,
    register_tailored_variant,
)
from resumeio.resumes.qa import ResumeQAReport, run_resume_qa
from resumeio.resumes.renderer import (
    ResumeActivityItem,
    ResumeCertificationItem,
    ResumeEducationItem,
    ResumeExperienceItem,
    ResumeHeaderModel,
    ResumeOutputDocument,
    ResumeProjectItem,
    authorize_tailored_generation,
    render_document_to_outputs,
)
from resumeio.schemas import AchievementRecord, CareerProfile, FactStatus
from resumeio.storage import (
    WorkspacePaths,
    load_career_profile,
    save_application_yaml,
    write_yaml,
)

_ELIGIBLE_STATUSES = frozenset({FactStatus.VERIFIED, FactStatus.USER_PROVIDED_UNVERIFIED})

_MONTH_NUM = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_STOP = frozenset(
    {"and", "the", "for", "with", "from", "into", "that", "this", "using", "across", "work", "role", "team"}
)


@dataclass(frozen=True)
class TailoredResumeResult:
    """Artifacts and QA telemetry from generating an approved tailored resume."""

    slug: str
    variant_id: str
    target_role: str
    output_document: ResumeOutputDocument
    app_html_path: Path
    app_pdf_path: Path | None
    bank_variant_dir: Path
    page_count: int | None
    extracted_text: str
    qa_report: ResumeQAReport


def _date_sort_key(date_str: str) -> tuple[int, int]:
    text = (date_str or "").strip().lower()
    if "present" in text or "current" in text:
        return (9999, 12)
    years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", text)]
    year = max(years) if years else 0
    month = 0
    for token in re.findall(r"[a-z]+", text):
        if token in _MONTH_NUM:
            month = _MONTH_NUM[token]
    return (year, month)


def _rank_achievements_for_jd(
    achievements: list[AchievementRecord],
    jd_tokens: set[str],
    *,
    max_per_role: int = 4,
) -> list[str]:
    scored: list[tuple[int, int, str]] = []
    for idx, ach in enumerate(achievements):
        if ach.fact_status not in _ELIGIBLE_STATUSES:
            continue
        text_tokens = {
            tok
            for tok in re.findall(r"[a-z0-9]{3,}", ach.description.lower())
            if tok not in _STOP
        }
        overlap = len(jd_tokens & text_tokens)
        scored.append((-overlap, idx, ach.description))
    scored.sort()
    return [desc for _, _, desc in scored[:max_per_role]]


def _adapt_headline(profile: CareerProfile, target_role: str) -> str:
    """Adapt headline cleanly without inventing titles or duplicating summary prose."""
    base = profile.summary.headline.strip() if profile.summary else ""
    narrative = profile.summary.narrative.strip() if profile.summary else ""
    if not base or (narrative and (base.lower() == narrative.lower() or narrative.lower().startswith(base[:40].lower()))):
        return target_role
    if target_role.lower() in base.lower():
        return base
    return f"{base} | {target_role}" if len(base) + len(target_role) <= 95 else base


def build_tailored_output_document(
    profile: CareerProfile,
    *,
    parsed_jd: ParsedJobDescription,
    raw_jd_text: str,
    target_role: str,
) -> tuple[ResumeOutputDocument, list[str]]:
    """Build verified tailored ResumeOutputDocument independently from CareerProfile."""
    if profile.contact is None:
        raise ValueError("CareerProfile requires contact details before generating a resume.")

    skill_sel = select_role_skills(
        profile,
        target_role=target_role,
        job_description=raw_jd_text,
    )
    jd_tokens = {
        t
        for t in re.findall(r"[a-z0-9]{3,}", f"{target_role} {raw_jd_text}".lower())
        if t not in _STOP
    }

    ach_by_role: dict[str, list[AchievementRecord]] = {}
    for ach in profile.fact_bank.achievements:
        if ach.fact_status in _ELIGIBLE_STATUSES:
            ach_by_role.setdefault(ach.role_id, []).append(ach)

    eligible_roles = [r for r in profile.fact_bank.roles if r.fact_status in _ELIGIBLE_STATUSES]
    sorted_roles = sorted(
        eligible_roles,
        key=lambda r: (_date_sort_key(r.end_date), _date_sort_key(r.start_date)),
        reverse=True,
    )
    experience_items = [
        ResumeExperienceItem(
            title=role.title,
            organization=role.company,
            date_range=f"{role.start_date} – {role.end_date}",
            location=role.work_arrangement or role.location,
            summary=role.summary,
            bullets=_rank_achievements_for_jd(ach_by_role.get(role.id, []), jd_tokens, max_per_role=4),
        )
        for role in sorted_roles
    ]

    freelance_items = [
        ResumeExperienceItem(
            title=fl.title,
            organization=fl.client_or_context or "Independent Practice",
            date_range=fl.period,
            location=fl.location,
            summary=fl.summary,
            bullets=fl.highlights[:4],
        )
        for fl in profile.freelance_experience
        if fl.fact_status in _ELIGIBLE_STATUSES
    ]

    # Include independent Projects section only if user enabled it OR has no formal employment/freelance roles
    prefs = profile.preferences
    include_projects = (
        (prefs.resume_format.include_projects_section if prefs else False)
        or (not experience_items and not freelance_items)
    )
    project_items: list[ResumeProjectItem] = []
    if include_projects:
        eligible_projs = [p for p in profile.project_bank.projects if p.fact_status in _ELIGIBLE_STATUSES]
        scored_projs = sorted(
            eligible_projs,
            key=lambda p: -len(jd_tokens & set(re.findall(r"[a-z0-9]{3,}", f"{p.name} {p.description} {' '.join(p.technologies)}".lower()))),
        )
        for proj in scored_projs[:4]:
            proj_type_label = (
                ""
                if proj.project_type.value == "unclassified"
                else proj.project_type.value.replace("_", " ").title()
            )
            project_items.append(
                ResumeProjectItem(
                    name=proj.name,
                    context=proj.role_or_capacity or proj_type_label,
                    date_range=proj.date_range,
                    description=proj.description,
                    outcomes=proj.outcomes[:3],
                )
            )

    sorted_edu = sorted(
        [e for e in profile.education if e.fact_status in _ELIGIBLE_STATUSES],
        key=lambda e: (_date_sort_key(e.graduation_date), _date_sort_key(e.start_date)),
        reverse=True,
    )
    education_items = [
        ResumeEducationItem(
            degree=edu.degree,
            institution=edu.institution,
            date_range=(
                f"{edu.start_date} – {edu.graduation_date}"
                if edu.start_date and edu.graduation_date
                else (edu.graduation_date or edu.start_date)
            ),
        )
        for edu in sorted_edu
    ]

    cert_items: list[ResumeCertificationItem] = []
    if not prefs or prefs.resume_format.include_certifications_section:
        cert_items = [
            ResumeCertificationItem(name=c.name, issuer=c.issuer, date_earned=c.date_earned)
            for c in profile.certifications
            if c.fact_status in _ELIGIBLE_STATUSES
        ]

    activity_items: list[ResumeActivityItem] = []
    if not prefs or prefs.resume_format.include_leadership_section:
        for item in [*profile.leadership, *profile.extracurriculars]:
            if item.fact_status in _ELIGIBLE_STATUSES:
                activity_items.append(
                    ResumeActivityItem(
                        title=item.title,
                        organization=item.organization,
                        date_range=item.dates,
                        category_label=item.category.title(),
                    )
                )

    headline = _adapt_headline(profile, target_role)
    summary_narrative = profile.summary.narrative if profile.summary else ""

    doc = ResumeOutputDocument(
        header=ResumeHeaderModel(
            full_name=profile.contact.full_name,
            headline=headline,
            email=profile.contact.email,
            phone=profile.contact.phone,
            location=profile.contact.location,
            website=profile.contact.website,
            linkedin=profile.contact.linkedin,
            github=profile.contact.github,
            portfolio_url=profile.contact.portfolio_url,
        ),
        summary_narrative=summary_narrative,
        experience=experience_items,
        freelance=freelance_items,
        projects=project_items,
        education=education_items,
        certifications=cert_items,
        leadership_and_extracurriculars=activity_items,
        selected_skills=skill_sel.selected_names,
    )
    return doc, skill_sel.selected_names


def generate_tailored_resume(
    paths: WorkspacePaths,
    *,
    slug: str,
    parsed_jd: ParsedJobDescription,
    raw_jd_text: str,
    scorecard: OpportunityScorecard,
    approved: bool = False,
    parent_variant_id: str | None = None,
    export_pdf: bool = True,
    package_root: Path | None = None,
) -> TailoredResumeResult:
    """Generate an approved, gated, QA-verified tailored resume independently from CareerProfile."""
    authorize_tailored_generation(scorecard)
    if not approved:
        raise PermissionError(
            "Explicit user approval is required before generating a tailored application resume."
        )
    if parent_variant_id and "master" in parent_variant_id.lower():
        raise ValueError(
            "Tailored resumes must be generated from verified profile data, never derived from an archival Master Resume."
        )

    profile = load_career_profile(paths)
    doc, selected_skills = build_tailored_output_document(
        profile,
        parsed_jd=parsed_jd,
        raw_jd_text=raw_jd_text,
        target_role=scorecard.target_role_evaluated,
    )

    resolved_pkg_root = package_root or Path(__file__).resolve().parents[1]
    app_dir = paths.application_dir(slug)
    ver_tag, app_html_path, app_pdf_path = next_non_overwriting_paths(app_dir, f"resume-{slug}")
    variant_id = f"{slug}-{ver_tag}"

    html_out, pdf_out, page_count, extracted_text = render_document_to_outputs(
        resolved_pkg_root,
        doc=doc,
        profile=profile,
        html_path=app_html_path,
        pdf_path=app_pdf_path,
        export_pdf=export_pdf,
    )

    rendered_html = html_out.read_text(encoding="utf-8")
    qa_report = run_resume_qa(
        doc,
        profile,
        parsed_jd=parsed_jd,
        rendered_html=rendered_html,
        extracted_pdf_text=extracted_text,
        page_count=page_count,
    )
    save_application_yaml(paths, slug, f"qa_report_{ver_tag}.yaml", qa_report.to_dict())
    if not qa_report.passed:
        error_msgs = "; ".join(e.message for e in qa_report.errors)
        raise ValueError(f"Resume QA blocked delivery: {error_msgs}")

    bank_variant_dir = paths.resume_bank_dir / "variants" / variant_id
    bank_variant_dir.mkdir(parents=True, exist_ok=True)
    bank_html = bank_variant_dir / html_out.name
    shutil.copy2(html_out, bank_html)
    bank_pdf_rel = ""
    if pdf_out is not None and pdf_out.exists():
        bank_pdf = bank_variant_dir / pdf_out.name
        shutil.copy2(pdf_out, bank_pdf)
        bank_pdf_rel = str(bank_pdf.relative_to(paths.root))

    entry = ResumeVariantEntry(
        variant_id=variant_id,
        role_focus=scorecard.target_role_evaluated,
        kind="tailored",
        html_path=str(bank_html.relative_to(paths.root)),
        pdf_path=bank_pdf_rel,
        skills=selected_skills,
        source_slug=slug,
        approved_by_user=True,
        parent_variant_id=parent_variant_id,
        notes=f"Approved tailored generation for {slug}.",
    )
    register_tailored_variant(paths, entry)
    write_yaml(bank_variant_dir / "metadata.yaml", entry.model_dump(mode="json"))

    return TailoredResumeResult(
        slug=slug,
        variant_id=variant_id,
        target_role=scorecard.target_role_evaluated,
        output_document=doc,
        app_html_path=html_out,
        app_pdf_path=pdf_out,
        bank_variant_dir=bank_variant_dir,
        page_count=page_count,
        extracted_text=extracted_text,
        qa_report=qa_report,
    )
