"""Opportunity-specific application tracking, audit trail, and end-to-end workflow."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from resumeio.opportunities.company_research import (
    build_company_dossier_from_file,
    create_minimal_unverified_dossier,
    fetch_public_company_snapshot,
    record_company_research,
)
from resumeio.opportunities.jd_intake import intake_opportunity
from resumeio.opportunities.schemas import (
    CompanyResearchDossier,
    ConsolidatedConditionReview,
    ParsedJobDescription,
)
from resumeio.resumes.bank import (
    ResumeBankMatchReport,
    discover_resume_variants,
    match_resume_bank,
    verify_variant_claims_against_profile,
)
from resumeio.resumes.tailor import generate_tailored_resume
from resumeio.schemas import utc_now
from resumeio.scoring.scorer import score_opportunity
from resumeio.storage import WorkspacePaths, load_career_profile, read_yaml, save_application_yaml


class ResumeApprovalRecord(BaseModel):
    """Explicit user approval checkpoint record before reuse or tailored generation."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    decision: Literal["approved_generate_new", "approved_reuse_existing"]
    approved_at: datetime = Field(default_factory=utc_now)
    reviewer: str = "user"
    reused_variant_id: str | None = None
    notes: str = ""


class InterviewStageRecord(BaseModel):
    """Single interview stage logged against an application."""

    model_config = ConfigDict(extra="forbid")

    stage_name: str = Field(min_length=1)
    scheduled_date: str = ""
    status: Literal["scheduled", "completed", "passed", "rejected", "cancelled"] = "scheduled"
    notes: str = ""
    logged_at: datetime = Field(default_factory=utc_now)


class ApplicationAuditEvent(BaseModel):
    """Immutable audit trail entry for application status and decisions."""

    model_config = ConfigDict(extra="forbid")

    timestamp: datetime = Field(default_factory=utc_now)
    action: str = Field(min_length=1)
    summary: str = Field(min_length=1)


ApplicationStatusType = Literal[
    "blocked_by_gate",
    "awaiting_approval",
    "completed_tailored",
    "completed_reused",
    "applied",
    "interviewing",
    "offer",
    "rejected",
    "withdrawn",
    "skipped",
]


class ApplicationRecord(BaseModel):
    """Persisted opportunity-specific application record with full tracking & audit trail."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    company: str = ""
    role_title: str = ""
    status: ApplicationStatusType
    updated_at: datetime = Field(default_factory=utc_now)
    target_role: str
    competitiveness_score: float
    min_threshold: float = 7.0
    opportunity_eligibility: str
    gate_passed: bool
    recommendation: str
    jd_path: str = ""
    resume_bank_recommended_action: str = ""
    closest_variant_id: str | None = None
    generated_variant_id: str | None = None
    reused_variant_id: str | None = None
    html_output_path: str = ""
    pdf_output_path: str = ""
    page_count: int | None = None
    pending_condition_count: int = 0
    conditions_review: ConsolidatedConditionReview | None = None
    application_date: str = ""
    follow_up_date: str = ""
    interview_stages: list[InterviewStageRecord] = Field(default_factory=list)
    outcome: str = ""
    notes: str = ""
    audit_trail: list[ApplicationAuditEvent] = Field(default_factory=list)


def load_application_record(paths: WorkspacePaths, slug: str) -> ApplicationRecord:
    """Load persisted ApplicationRecord for a slug."""
    raw = read_yaml(paths.application_file(slug, "application_record.yaml"), None)
    if not raw:
        raise FileNotFoundError(f"No application_record.yaml found for '{slug}'")
    return ApplicationRecord.model_validate(raw)


def list_applications(paths: WorkspacePaths) -> list[ApplicationRecord]:
    """List all tracked applications under applications/."""
    if not paths.applications_dir.exists():
        return []
    records: list[ApplicationRecord] = []
    for app_dir in sorted(paths.applications_dir.iterdir()):
        if not app_dir.is_dir():
            continue
        rec_file = app_dir / "application_record.yaml"
        if rec_file.exists():
            raw = read_yaml(rec_file, None)
            if raw:
                records.append(ApplicationRecord.model_validate(raw))
    return records


def update_application_tracking(
    paths: WorkspacePaths,
    *,
    slug: str,
    status: ApplicationStatusType | None = None,
    application_date: str | None = None,
    follow_up_date: str | None = None,
    outcome: str | None = None,
    notes: str | None = None,
) -> ApplicationRecord:
    """Update tracking fields (status, dates, outcome, notes) and append audit trail."""
    rec = load_application_record(paths, slug)
    changes: list[str] = []
    if status is not None and status != rec.status:
        changes.append(f"status: {rec.status} -> {status}")
        rec.status = status
    if application_date is not None:
        changes.append(f"application_date={application_date}")
        rec.application_date = application_date
    if follow_up_date is not None:
        changes.append(f"follow_up_date={follow_up_date}")
        rec.follow_up_date = follow_up_date
    if outcome is not None:
        changes.append(f"outcome={outcome}")
        rec.outcome = outcome
    if notes is not None:
        rec.notes = notes
        changes.append("notes updated")

    rec.updated_at = utc_now()
    rec.audit_trail.append(
        ApplicationAuditEvent(
            action="update_tracking",
            summary="; ".join(changes) or "No-op tracking check",
        )
    )
    save_application_yaml(paths, slug, "application_record.yaml", rec)
    return rec


def add_interview_stage(
    paths: WorkspacePaths,
    *,
    slug: str,
    stage_name: str,
    scheduled_date: str = "",
    status: Literal["scheduled", "completed", "passed", "rejected", "cancelled"] = "scheduled",
    notes: str = "",
) -> ApplicationRecord:
    """Record an interview stage and update application status if appropriate."""
    rec = load_application_record(paths, slug)
    stage = InterviewStageRecord(
        stage_name=stage_name,
        scheduled_date=scheduled_date,
        status=status,
        notes=notes,
    )
    rec.interview_stages.append(stage)
    if rec.status in ("completed_tailored", "completed_reused", "applied", "awaiting_approval"):
        rec.status = "interviewing"
    rec.updated_at = utc_now()
    rec.audit_trail.append(
        ApplicationAuditEvent(
            action="add_interview_stage",
            summary=f"Stage '{stage_name}' ({status})" + (f" on {scheduled_date}" if scheduled_date else ""),
        )
    )
    save_application_yaml(paths, slug, "application_record.yaml", rec)
    return rec


def run_application_workflow(
    paths: WorkspacePaths,
    *,
    slug: str,
    jd_text: str = "",
    jd_file: Path | None = None,
    jd_url: str = "",
    company_file: Path | None = None,
    company_name: str = "",
    company_url: str = "",
    target_role: str | None = None,
    use_existing: bool = False,
    approve: bool = False,
    reuse_variant_id: str | None = None,
    export_pdf: bool = True,
    package_root: Path | None = None,
) -> ApplicationRecord:
    """Execute the complete opportunity evaluation and approval-gated resume workflow."""
    app_dir = paths.application_dir(slug)
    existing_jd_path = paths.application_file(slug, "jd_parsed.yaml")

    if existing_jd_path.exists() and not use_existing:
        raise FileExistsError(
            f"Application '{slug}' already exists under {app_dir}. "
            "Use a new --slug or pass --use-existing to continue without overwriting existing records."
        )

    profile = load_career_profile(paths)
    known_skill_names = [s.name for s in profile.skills]

    # 1. JD Intake
    if use_existing and existing_jd_path.exists():
        parsed_jd = ParsedJobDescription.model_validate(read_yaml(existing_jd_path, {}))
        jd_md_path = paths.application_file(slug, "jd.md")
        raw_jd = jd_md_path.read_text(encoding="utf-8") if jd_md_path.exists() else ""
    else:
        parsed_jd = intake_opportunity(
            paths,
            slug=slug,
            text=jd_text,
            file_path=jd_file,
            source_url=jd_url,
            role_title=target_role or "",
            company_name=company_name,
            extra_known_skills=known_skill_names,
        )
        raw_jd = paths.application_file(slug, "jd.md").read_text(encoding="utf-8")

    # 2. Company Research
    company_yaml_path = paths.application_file(slug, "company.yaml")
    if company_file is not None:
        dossier = build_company_dossier_from_file(company_file)
        record_company_research(paths, slug=slug, dossier=dossier)
    elif use_existing and company_yaml_path.exists():
        dossier = CompanyResearchDossier.model_validate(read_yaml(company_yaml_path, {}))
    elif company_url:
        dossier, _ = fetch_public_company_snapshot(
            company_name or parsed_jd.company_name or slug,
            company_url,
        )
        record_company_research(paths, slug=slug, dossier=dossier)
    else:
        dossier = create_minimal_unverified_dossier(
            company_name or parsed_jd.company_name or slug,
            jd_url,
        )
        record_company_research(paths, slug=slug, dossier=dossier)

    # Preserve prior audit trail if continuing
    prior_audit: list[ApplicationAuditEvent] = []
    if use_existing and paths.application_file(slug, "application_record.yaml").exists():
        prior_audit = load_application_record(paths, slug).audit_trail

    # 3-7. Scoring & Consolidated Condition Review
    scorecard, evidence_map = score_opportunity(
        paths,
        slug=slug,
        parsed_jd=parsed_jd,
        raw_jd_text=raw_jd,
        profile=profile,
        dossier=dossier,
        target_role=target_role,
        persist=True,
    )

    # 8. Resume Bank Intelligence
    bank_report: ResumeBankMatchReport = match_resume_bank(
        paths,
        slug=slug,
        parsed_jd=parsed_jd,
        target_role=scorecard.target_role_evaluated,
        selected_skills=evidence_map.supported_skills_selected,
        profile=profile,
        persist=True,
    )

    jd_rel = str(paths.application_file(slug, "jd.md").relative_to(paths.root))
    base_fields = {
        "slug": slug,
        "company": dossier.company_name,
        "role_title": parsed_jd.role_title or scorecard.target_role_evaluated,
        "target_role": scorecard.target_role_evaluated,
        "competitiveness_score": scorecard.competitiveness_score,
        "min_threshold": scorecard.min_threshold,
        "opportunity_eligibility": scorecard.opportunity_eligibility.value,
        "gate_passed": scorecard.gate_passed,
        "recommendation": scorecard.recommendation.value,
        "jd_path": jd_rel,
        "resume_bank_recommended_action": bank_report.recommended_action,
        "closest_variant_id": bank_report.closest_match.variant_id if bank_report.closest_match else None,
        "pending_condition_count": len(scorecard.pending_conditions),
        "conditions_review": scorecard.conditions_review,
    }

    if not scorecard.gate_passed:
        note = (
            f"Consolidated review ready ({len(scorecard.conditions_review.conditions)} conditions): "
            f"{scorecard.conditions_review.question}"
            if scorecard.conditions_review is not None
            else f"Blocked by strict gate (requires competitiveness_score >= {scorecard.min_threshold:.1f} and eligibility == eligible)."
        )
        audit = ApplicationRecord(
            **base_fields,
            status="blocked_by_gate",
            notes=note,
            audit_trail=[
                *prior_audit,
                ApplicationAuditEvent(
                    action="evaluate_opportunity",
                    summary=f"score={scorecard.competitiveness_score}, eligibility={scorecard.opportunity_eligibility.value}, gate=BLOCKED",
                ),
            ],
        )
        save_application_yaml(paths, slug, "application_record.yaml", audit)
        return audit

    if not approve:
        audit = ApplicationRecord(
            **base_fields,
            status="awaiting_approval",
            notes=(
                f"Passed >= {scorecard.min_threshold:.1f} & eligible gate. Re-run with --use-existing --approve "
                "(or --reuse-variant <id> --approve) to authorize resume output."
            ),
            audit_trail=[
                *prior_audit,
                ApplicationAuditEvent(
                    action="awaiting_resume_approval",
                    summary=f"score={scorecard.competitiveness_score}, eligibility=eligible, gate=PASSED",
                ),
            ],
        )
        save_application_yaml(paths, slug, "application_record.yaml", audit)
        return audit

    if reuse_variant_id:
        variants = {v.variant_id: v for v in discover_resume_variants(paths)}
        if reuse_variant_id not in variants:
            raise ValueError(
                f"Requested reuse variant '{reuse_variant_id}' not found among tailored Resume Bank variants."
            )
        chosen = variants[reuse_variant_id]
        claim_warnings = verify_variant_claims_against_profile(paths, chosen, profile)
        if claim_warnings:
            raise ValueError(
                f"Cannot reuse variant '{reuse_variant_id}' because it contains outdated or unsupported claims: "
                + "; ".join(claim_warnings)
            )
        approval_rec = ResumeApprovalRecord(
            slug=slug,
            decision="approved_reuse_existing",
            reused_variant_id=chosen.variant_id,
            notes="User explicitly approved reusing existing Resume Bank variant.",
        )
        save_application_yaml(paths, slug, "approval.yaml", approval_rec)
        audit = ApplicationRecord(
            **base_fields,
            status="completed_reused",
            reused_variant_id=chosen.variant_id,
            html_output_path=chosen.html_path,
            pdf_output_path=chosen.pdf_path,
            notes="Reused approved existing Resume Bank variant.",
            audit_trail=[
                *prior_audit,
                ApplicationAuditEvent(
                    action="reuse_resume_variant",
                    summary=f"Reused verified variant '{chosen.variant_id}'.",
                ),
            ],
        )
        save_application_yaml(paths, slug, "application_record.yaml", audit)
        return audit

    approval_rec = ResumeApprovalRecord(
        slug=slug,
        decision="approved_generate_new",
        notes="User explicitly approved fresh tailored resume generation.",
    )
    save_application_yaml(paths, slug, "approval.yaml", approval_rec)

    gen_res = generate_tailored_resume(
        paths,
        slug=slug,
        parsed_jd=parsed_jd,
        raw_jd_text=raw_jd,
        scorecard=scorecard,
        approved=True,
        parent_variant_id=None,
        export_pdf=export_pdf,
        package_root=package_root,
    )

    audit = ApplicationRecord(
        **base_fields,
        status="completed_tailored",
        generated_variant_id=gen_res.variant_id,
        html_output_path=str(gen_res.app_html_path.relative_to(paths.root)),
        pdf_output_path=str(gen_res.app_pdf_path.relative_to(paths.root)) if gen_res.app_pdf_path else "",
        page_count=gen_res.page_count,
        notes=f"Generated fresh tailored resume '{gen_res.variant_id}' from verified profile.",
        audit_trail=[
            *prior_audit,
            ApplicationAuditEvent(
                action="generate_tailored_resume",
                summary=f"Generated '{gen_res.variant_id}' (QA passed).",
            ),
        ],
    )
    save_application_yaml(paths, slug, "application_record.yaml", audit)
    return audit
