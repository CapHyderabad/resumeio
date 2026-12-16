"""Guided onboarding and partial-profile management without fabricating missing fields."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from resumeio.schemas import (
    ApprovalDecision,
    ApprovalStatus,
    CareerPreferences,
    CareerProfile,
    ConfidenceLevel,
    ContactInfo,
    FactStatus,
    ResumeStyleConfig,
    ScoringWeights,
    SourceRef,
    SourceType,
    SummaryRecord,
    VerificationStatus,
)
from resumeio.storage import (
    WorkspacePaths,
    append_audit_entry,
    load_career_profile,
    save_career_profile,
)


def make_user_input_source(label: str, excerpt: str = "") -> SourceRef:
    """Create a deterministic SourceRef for directly entered user profile information."""
    digest = hashlib.sha256(f"{label}:{excerpt}".encode("utf-8")).hexdigest()
    return SourceRef(
        source_id=f"usr_{digest[:12]}",
        source_type=SourceType.USER_INPUT,
        original_filename=label,
        immutable_path=f"user_input://{label}",
        sha256=digest,
        location="interactive_onboarding",
        excerpt=excerpt[:240],
    )


def initialize_or_update_profile(
    paths: WorkspacePaths,
    *,
    full_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    location: str | None = None,
    website: str | None = None,
    linkedin: str | None = None,
    github: str | None = None,
    portfolio_url: str | None = None,
    headline: str | None = None,
    summary_narrative: str | None = None,
    industry: str | None = None,
    profession: str | None = None,
    career_stage: str | None = None,
    experience_years: float | None = None,
    target_roles: list[str] | None = None,
    target_levels: list[str] | None = None,
    preferred_locations: list[str] | None = None,
    remote_preference: str | None = None,
    work_modes: list[str] | None = None,
    work_arrangements: list[str] | None = None,
    excluded_employment_types: list[str] | None = None,
    compensation_preference: str | None = None,
    min_competitiveness_score: float | None = None,
    career_goals: str | None = None,
    verified: bool = False,
) -> CareerProfile:
    """Create or update a CareerProfile incrementally, supporting partial profiles."""
    profile = load_career_profile(paths)
    fact_status = FactStatus.VERIFIED if verified else FactStatus.USER_PROVIDED_UNVERIFIED
    ver_status = (
        VerificationStatus.USER_VERIFIED if verified else VerificationStatus.UNVERIFIED
    )
    decision = ApprovalDecision(
        status=ApprovalStatus.APPROVED,
        fact_status=fact_status,
        reviewer="user",
        notes="Updated via profile onboarding/configuration.",
    )

    # Contact update (only when provided; never invent missing fields)
    if any(
        val is not None
        for val in (full_name, email, phone, location, website, linkedin, github, portfolio_url)
    ):
        existing_c = profile.contact
        resolved_name = (
            full_name.strip()
            if full_name and full_name.strip()
            else (existing_c.full_name if existing_c else "")
        )
        if not resolved_name:
            raise ValueError("full_name is required when initializing contact details.")
        src = make_user_input_source("profile_contact", resolved_name)
        profile.contact = ContactInfo(
            id=existing_c.id if existing_c else f"contact_{uuid.uuid4().hex[:8]}",
            source=src,
            fact_status=fact_status,
            verification_status=ver_status,
            approval_status=ApprovalStatus.APPROVED,
            confidence=ConfidenceLevel.AS_WRITTEN,
            approval_log=[*(existing_c.approval_log if existing_c else []), decision],
            full_name=resolved_name,
            email=email.strip() if email is not None else (existing_c.email if existing_c else ""),
            phone=phone.strip() if phone is not None else (existing_c.phone if existing_c else ""),
            location=(
                location.strip()
                if location is not None
                else (existing_c.location if existing_c else "")
            ),
            website=(
                website.strip()
                if website is not None
                else (existing_c.website if existing_c else "")
            ),
            linkedin=(
                linkedin.strip()
                if linkedin is not None
                else (existing_c.linkedin if existing_c else "")
            ),
            github=(
                github.strip()
                if github is not None
                else (existing_c.github if existing_c else "")
            ),
            portfolio_url=(
                portfolio_url.strip()
                if portfolio_url is not None
                else (existing_c.portfolio_url if existing_c else "")
            ),
        )

    # Summary update
    if headline is not None or summary_narrative is not None:
        existing_s = profile.summary
        resolved_headline = (
            headline.strip()
            if headline is not None
            else (existing_s.headline if existing_s else "")
        )
        resolved_narrative = (
            summary_narrative.strip()
            if summary_narrative is not None
            else (existing_s.narrative if existing_s else "")
        )
        if not resolved_headline or not resolved_narrative:
            raise ValueError("Both headline and summary_narrative are required to save a summary.")
        src = make_user_input_source("profile_summary", resolved_headline)
        profile.summary = SummaryRecord(
            id=existing_s.id if existing_s else f"sum_{uuid.uuid4().hex[:8]}",
            source=src,
            fact_status=fact_status,
            verification_status=ver_status,
            approval_status=ApprovalStatus.APPROVED,
            confidence=ConfidenceLevel.AS_WRITTEN,
            approval_log=[*(existing_s.approval_log if existing_s else []), decision],
            headline=resolved_headline,
            narrative=resolved_narrative,
        )

    # Preferences update
    if any(
        val is not None
        for val in (
            industry,
            profession,
            career_stage,
            experience_years,
            target_roles,
            target_levels,
            preferred_locations,
            remote_preference,
            work_modes,
            work_arrangements,
            excluded_employment_types,
            compensation_preference,
            min_competitiveness_score,
            career_goals,
        )
    ):
        existing_p = profile.preferences
        src = make_user_input_source("profile_preferences", profession or industry or "preferences")
        base_kwargs: dict[str, Any] = (
            existing_p.model_dump(
                exclude={"id", "source", "fact_status", "verification_status", "approval_status", "approval_log"}
            )
            if existing_p
            else {}
        )
        updates: dict[str, Any] = {
            "industry": industry,
            "profession": profession,
            "career_stage": career_stage,
            "experience_years": experience_years,
            "target_roles": target_roles,
            "target_levels": target_levels,
            "preferred_locations": preferred_locations,
            "remote_preference": remote_preference,
            "work_modes": work_modes,
            "work_arrangements": work_arrangements,
            "excluded_employment_types": excluded_employment_types,
            "compensation_preference": compensation_preference,
            "min_competitiveness_score": min_competitiveness_score,
            "career_goals": career_goals,
        }
        for key, value in updates.items():
            if value is not None:
                base_kwargs[key] = value

        profile.preferences = CareerPreferences(
            id=existing_p.id if existing_p else f"pref_{uuid.uuid4().hex[:8]}",
            source=src,
            fact_status=fact_status,
            verification_status=ver_status,
            approval_status=ApprovalStatus.APPROVED,
            approval_log=[*(existing_p.approval_log if existing_p else []), decision],
            **base_kwargs,
        )

    save_career_profile(paths, profile)
    append_audit_entry(
        paths,
        {
            "action": "update_profile",
            "fact_status": fact_status.value,
            "missing_sections": profile.missing_sections(),
        },
    )
    return profile


def update_resume_style(
    paths: WorkspacePaths,
    *,
    template_name: str | None = None,
    paper_size: str | None = None,
    accent_color: str | None = None,
    background_color: str | None = None,
    include_projects_section: bool | None = None,
    max_skills: int | None = None,
    scoring_weights: ScoringWeights | None = None,
) -> CareerProfile:
    """Update user-configurable resume formatting or scoring weights."""
    profile = load_career_profile(paths)
    if profile.preferences is None:
        profile.preferences = CareerPreferences(
            id=f"pref_{uuid.uuid4().hex[:8]}",
            source=make_user_input_source("profile_style", "resume_format"),
            fact_status=FactStatus.USER_PROVIDED_UNVERIFIED,
            approval_status=ApprovalStatus.APPROVED,
        )
    style_data = profile.preferences.resume_format.model_dump()
    if template_name is not None:
        style_data["template_name"] = template_name
    if paper_size is not None:
        style_data["paper_size"] = paper_size
    if accent_color is not None:
        style_data["accent_color"] = accent_color
    if background_color is not None:
        style_data["background_color"] = background_color
    if include_projects_section is not None:
        style_data["include_projects_section"] = include_projects_section
    if max_skills is not None:
        style_data["max_skills"] = max_skills

    profile.preferences.resume_format = ResumeStyleConfig.model_validate(style_data)
    if scoring_weights is not None:
        profile.preferences.scoring_weights = scoring_weights
    save_career_profile(paths, profile)
    return profile


def onboarding_summary(profile: CareerProfile) -> dict[str, Any]:
    """Return structured status showing verified counts, unverified counts, and missing sections."""
    records = [
        *( [profile.contact] if profile.contact else [] ),
        *( [profile.preferences] if profile.preferences else [] ),
        *( [profile.summary] if profile.summary else [] ),
        *profile.fact_bank.roles,
        *profile.fact_bank.achievements,
        *profile.project_bank.projects,
        *profile.education,
        *profile.skills,
        *profile.certifications,
        *profile.leadership,
        *profile.extracurriculars,
        *profile.freelance_experience,
    ]
    status_counts = {status.value: 0 for status in FactStatus}
    for rec in records:
        status_counts[rec.fact_status.value] = status_counts.get(rec.fact_status.value, 0) + 1

    missing = profile.missing_sections()
    prompts: list[str] = []
    if "contact" in missing:
        prompts.append("Provide your name, email, and preferred location (only what you want on resumes).")
    if "preferences_and_target_roles" in missing:
        prompts.append("Share your target roles, industry/profession, and work arrangement preferences.")
    if "summary" in missing:
        prompts.append("Share a professional headline and short summary (or upload an existing resume to extract one).")
    if "employment_or_freelance_history" in missing and "projects" in missing:
        prompts.append("Upload a resume/LinkedIn export or describe your roles, internships, or independent projects.")
    if "skills" in missing:
        prompts.append("List your verified skills and tools (proficiency stays unrated unless you specify it).")

    return {
        "is_partial": profile.is_partial(),
        "can_evaluate_jobs": True,
        "limitations_note": (
            "Profile is partial; job evaluation can proceed, but missing sections may yield 'missing_evidence' flags rather than verified matches."
            if profile.is_partial()
            else "Core career profile sections are populated."
        ),
        "missing_sections": missing,
        "recommended_next_prompts": prompts,
        "fact_status_counts": status_counts,
        "counts": {
            "roles": len(profile.fact_bank.roles),
            "achievements": len(profile.fact_bank.achievements),
            "projects": len(profile.project_bank.projects),
            "education": len(profile.education),
            "skills": len(profile.skills),
            "certifications": len(profile.certifications),
            "leadership": len(profile.leadership),
            "extracurriculars": len(profile.extracurriculars),
            "freelance": len(profile.freelance_experience),
        },
    }
