"""Pydantic v2 schemas for Resumeio Career Profile, Fact Bank, and Staging."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class FactStatus(str, Enum):
    """Canonical verification lifecycle status for any career claim."""

    VERIFIED = "verified"
    USER_PROVIDED_UNVERIFIED = "user_provided_unverified"
    PENDING_CONFIRMATION = "pending_confirmation"
    CONFLICTING = "conflicting"
    REJECTED_OR_OUTDATED = "rejected_or_outdated"


class ApprovalStatus(str, Enum):
    """Review approval state for extracted or canonical facts."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class VerificationStatus(str, Enum):
    """Verification provenance level."""

    UNVERIFIED = "unverified"
    SOURCE_VERIFIED = "source_verified"
    USER_VERIFIED = "user_verified"


class ConfidenceLevel(str, Enum):
    """Confidence classification for quantitative and qualitative claims."""

    EXACT = "exact"
    APPROX = "approx"
    AS_WRITTEN = "as_written"
    NEEDS_REVIEW = "needs_review"


class SourceType(str, Enum):
    """Supported input document and export types."""

    PDF = "pdf"
    DOCX = "docx"
    MARKDOWN = "markdown"
    TEXT = "text"
    CSV = "csv"
    CHATGPT_EXPORT = "chatgpt_export"
    CLAUDE_EXPORT = "claude_export"
    GEMINI_EXPORT = "gemini_export"
    JSON_CONVERSATION = "json_conversation"
    PORTFOLIO_WEB = "portfolio_web"
    LINKEDIN_EXPORT = "linkedin_export"
    USER_INPUT = "user_input"


class ProjectClassification(str, Enum):
    """Classification of independent or portfolio projects (kept distinct from employment)."""

    UNCLASSIFIED = "unclassified"
    FREELANCE = "freelance"
    INDEPENDENT_CONSULTING = "independent_consulting"
    PERSONAL = "personal"
    ACADEMIC = "academic"
    OPEN_SOURCE = "open_source"
    HACKATHON = "hackathon"
    CASE_STUDY = "case_study"
    CLIENT_PROJECT = "client_project"


class SkillDepth(str, Enum):
    """Verified proficiency depth (never assumed without explicit user/source confirmation)."""

    EXPERT = "expert"
    ADVANCED = "advanced"
    INTERMEDIATE = "intermediate"
    FOUNDATIONAL = "foundational"
    UNKNOWN = "unknown"


class ConflictResolutionStatus(str, Enum):
    """Resolution state for conflicting facts detected during ingestion."""

    UNRESOLVED = "unresolved"
    KEPT_EXISTING = "kept_existing"
    ACCEPTED_INCOMING = "accepted_incoming"
    KEPT_BOTH = "kept_both"
    REJECTED = "rejected"


class FactCategory(str, Enum):
    """Discriminator for pending facts entering staging."""

    CONTACT = "contact"
    PREFERENCES = "preferences"
    ROLE = "role"
    ACHIEVEMENT = "achievement"
    PROJECT = "project"
    EDUCATION = "education"
    SKILL = "skill"
    CERTIFICATION = "certification"
    LEADERSHIP = "leadership"
    EXTRACURRICULAR = "extracurricular"
    SUMMARY = "summary"
    FREELANCE = "freelance"


class SourceRef(BaseModel):
    """Traceable provenance pointer back to an immutable source artifact."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    source_type: SourceType
    original_filename: str = Field(min_length=1)
    immutable_path: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    extracted_text_path: str | None = None
    location: str = Field(default="unspecified")
    excerpt: str = Field(default="")
    imported_at: datetime = Field(default_factory=utc_now)

    @field_validator("sha256")
    @classmethod
    def validate_sha256_hex(cls, value: str) -> str:
        lowered = value.lower()
        if any(ch not in "0123456789abcdef" for ch in lowered):
            raise ValueError("sha256 must be a 64-character hex digest")
        return lowered


class ApprovalDecision(BaseModel):
    """Audit log entry recording an explicit human review action."""

    model_config = ConfigDict(extra="forbid")

    status: ApprovalStatus
    fact_status: FactStatus = FactStatus.PENDING_CONFIRMATION
    reviewed_at: datetime = Field(default_factory=utc_now)
    reviewer: str = Field(default="user", min_length=1)
    notes: str = Field(default="")


class SourceValueHistory(BaseModel):
    """Preserves competing or superseded values observed in original sources."""

    model_config = ConfigDict(extra="forbid")

    field_name: str = Field(min_length=1)
    value: str
    source_id: str = Field(min_length=1)
    original_filename: str = Field(min_length=1)
    recorded_at: datetime = Field(default_factory=utc_now)
    notes: str = Field(default="")


class FactRecordBase(BaseModel):
    """Common provenance, verification status, and approval metadata on every career claim."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    source: SourceRef
    fact_status: FactStatus = FactStatus.PENDING_CONFIRMATION
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    confidence: ConfidenceLevel = ConfidenceLevel.AS_WRITTEN
    approval_log: list[ApprovalDecision] = Field(default_factory=list)
    source_history: list[SourceValueHistory] = Field(default_factory=list)
    verified_fields: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def sync_statuses(self) -> "FactRecordBase":
        if self.fact_status == FactStatus.VERIFIED and self.approval_status == ApprovalStatus.PENDING:
            self.approval_status = ApprovalStatus.APPROVED
        elif self.approval_status == ApprovalStatus.REJECTED:
            self.fact_status = FactStatus.REJECTED_OR_OUTDATED
        elif (
            self.fact_status == FactStatus.PENDING_CONFIRMATION
            and self.approval_status == ApprovalStatus.APPROVED
        ):
            self.fact_status = (
                FactStatus.VERIFIED
                if self.verification_status != VerificationStatus.UNVERIFIED
                else FactStatus.USER_PROVIDED_UNVERIFIED
            )
        return self


class ContactInfo(FactRecordBase):
    """User personal and contact details."""

    full_name: str = Field(min_length=1)
    name_variants: list[str] = Field(default_factory=list)
    email: str = Field(default="")
    alternate_emails: list[str] = Field(default_factory=list)
    phone: str = Field(default="")
    alternate_phones: list[str] = Field(default_factory=list)
    location: str = Field(default="")
    linkedin: str = Field(default="")
    github: str = Field(default="")
    portfolio_url: str = Field(default="")
    website: str = Field(default="")
    other_links: list[str] = Field(default_factory=list)


class RoleTaxonomyGroup(BaseModel):
    """Modular, extendable role preference group with priority tier."""

    model_config = ConfigDict(extra="forbid")

    priority_tier: Literal[1, 2, 3] = 1
    tier_label: str = Field(min_length=1)
    category: str = Field(min_length=1)
    roles: list[str] = Field(default_factory=list)


class ScoringWeights(BaseModel):
    """Configurable weighted competitiveness scoring model (defaults to 35/20/20/15/10)."""

    model_config = ConfigDict(extra="forbid")

    essential_role_fit: float = Field(default=0.35, gt=0.0, le=1.0)
    skills_tools: float = Field(default=0.20, gt=0.0, le=1.0)
    scope_experience: float = Field(default=0.20, gt=0.0, le=1.0)
    arrangement_location: float = Field(default=0.15, gt=0.0, le=1.0)
    preferred_company_fit: float = Field(default=0.10, gt=0.0, le=1.0)

    @model_validator(mode="after")
    def check_sum_to_one(self) -> "ScoringWeights":
        total = round(
            self.essential_role_fit
            + self.skills_tools
            + self.scope_experience
            + self.arrangement_location
            + self.preferred_company_fit,
            4,
        )
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"Scoring weights must sum to 1.0 (got {total})")
        return self


class ResumeStyleConfig(BaseModel):
    """User-configurable visual style and resume format settings."""

    model_config = ConfigDict(extra="forbid")

    template_name: Literal["classic_clean", "modern_editorial"] = "classic_clean"
    paper_size: Literal["A4", "Letter"] = "A4"
    accent_color: str = Field(default="#1E3A5F")
    background_color: str = Field(default="#FFFFFF")
    font_heading: str = Field(default="Inter, -apple-system, BlinkMacSystemFont, sans-serif")
    font_body: str = Field(default="Inter, -apple-system, BlinkMacSystemFont, sans-serif")
    max_skills: int = Field(default=15, ge=5, le=25)
    include_projects_section: bool = False
    include_certifications_section: bool = True
    include_leadership_section: bool = True


class CareerPreferences(FactRecordBase):
    """Profession-agnostic career preferences, evaluation thresholds, and resume formatting."""

    industry: str = Field(default="")
    profession: str = Field(default="")
    career_stage: str = Field(
        default="experienced",
        description="student | fresh_graduate | intern | early_career | experienced | consultant | freelancer",
    )
    experience_years: float | None = Field(default=None, ge=0.0)
    target_roles: list[str] = Field(default_factory=list)
    role_taxonomy: list[RoleTaxonomyGroup] = Field(default_factory=list)
    target_levels: list[str] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list)
    remote_preference: str = Field(default="flexible")
    work_authorization: str = Field(default="")
    work_arrangements: list[str] = Field(
        default_factory=lambda: [
            "full_time_permanent",
            "part_time_employee",
            "internship",
            "freelance",
            "independent_contract",
            "project_based",
            "retainer",
        ]
    )
    work_modes: list[str] = Field(default_factory=lambda: ["remote", "hybrid", "onsite"])
    excluded_employment_types: list[str] = Field(default_factory=list)
    strict_exclusions: bool = True
    compensation_preference: str = Field(default="")
    min_competitiveness_score: float = Field(default=7.0, ge=1.0, le=10.0)
    scoring_weights: ScoringWeights = Field(default_factory=ScoringWeights)
    resume_format: ResumeStyleConfig = Field(default_factory=ResumeStyleConfig)
    career_goals: str = Field(default="")
    confirmed_condition_preferences: dict[str, str] = Field(default_factory=dict)
    excluded_terms: list[str] = Field(default_factory=list)
    writing_rules: list[str] = Field(default_factory=list)

    def all_target_roles(self) -> list[str]:
        """Return deduplicated target roles across target_roles and role_taxonomy."""
        ordered: list[str] = []
        seen: set[str] = set()
        for item in [
            *self.target_roles,
            *(role for grp in self.role_taxonomy for role in grp.roles),
        ]:
            key = item.strip().lower()
            if item.strip() and key not in seen:
                seen.add(key)
                ordered.append(item.strip())
        return ordered

    def role_priority_map(self) -> dict[str, int]:
        """Map lowercased canonical role names to priority tiers (1 highest, 3 exploratory)."""
        mapping: dict[str, int] = {}
        for grp in self.role_taxonomy:
            for role in grp.roles:
                key = role.strip().lower()
                if key and (key not in mapping or grp.priority_tier < mapping[key]):
                    mapping[key] = grp.priority_tier
        for role in self.target_roles:
            key = role.strip().lower()
            if key and key not in mapping:
                mapping[key] = 1
        return mapping


class EmploymentRole(FactRecordBase):
    """Canonical employment history record."""

    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    start_date: str = Field(min_length=1)
    end_date: str = Field(default="Present")
    is_current: bool = False
    location: str = Field(default="")
    work_arrangement: str = Field(default="")
    company_context: str = Field(default="")
    summary: str = Field(default="")
    stack: list[str] = Field(default_factory=list)


class MetricValue(BaseModel):
    """Quantified or bounded supporting metric for an achievement."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    value: str = Field(min_length=1)
    unit: str = Field(default="")
    baseline: str = Field(default="")
    confidence: ConfidenceLevel = ConfidenceLevel.AS_WRITTEN
    notes: str = Field(default="")


class AchievementVersion(BaseModel):
    """Alternate phrasing of an achievement tied to the same underlying verified fact."""

    model_config = ConfigDict(extra="forbid")

    version_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    description: str = Field(min_length=1)
    action: str = Field(default="")
    result: str = Field(default="")
    metrics: list[MetricValue] = Field(default_factory=list)
    skills_involved: list[str] = Field(default_factory=list)
    role_categories: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    notes: str = Field(default="")


class AchievementRecord(FactRecordBase):
    """Atomic employment achievement preserving original meaning across tailored versions."""

    role_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    original_information: str = Field(min_length=1)
    action: str = Field(default="")
    result: str = Field(default="")
    supporting_metrics: list[MetricValue] = Field(default_factory=list)
    skills_involved: list[str] = Field(default_factory=list)
    role_categories: list[str] = Field(default_factory=list)
    versions: list[AchievementVersion] = Field(default_factory=list)


class ProjectRecord(FactRecordBase):
    """Independent/portfolio/academic project kept strictly distinct from employment history."""

    name: str = Field(min_length=1)
    project_type: ProjectClassification = ProjectClassification.UNCLASSIFIED
    date_range: str = Field(default="")
    role_or_capacity: str = Field(default="")
    description: str = Field(min_length=1)
    action: str = Field(default="")
    result: str = Field(default="")
    technologies: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    url: str = Field(default="")


class EducationRecord(FactRecordBase):
    """Academic degree or training record."""

    institution: str = Field(min_length=1)
    degree: str = Field(min_length=1)
    field_of_study: str = Field(default="")
    start_date: str = Field(default="")
    graduation_date: str = Field(default="")
    location: str = Field(default="")
    highlights: list[str] = Field(default_factory=list)


class SkillRecord(FactRecordBase):
    """Canonical skill or tool record without unverified proficiency inflation."""

    name: str = Field(min_length=1)
    category: str = Field(default="general")
    kind: Literal["skill", "tool", "domain", "language", "methodology"] = "skill"
    depth: SkillDepth = SkillDepth.UNKNOWN
    aliases: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class CertificationRecord(FactRecordBase):
    """Verified credential or license."""

    name: str = Field(min_length=1)
    issuer: str = Field(default="")
    date_earned: str = Field(default="")
    expiry_date: str = Field(default="")
    credential_id: str = Field(default="")


class LeadershipRecord(FactRecordBase):
    """Leadership, volunteering, or extracurricular record."""

    title: str = Field(min_length=1)
    organization: str = Field(default="")
    dates: str = Field(default="")
    category: Literal["leadership", "extracurricular", "volunteering"] = "leadership"
    highlights: list[str] = Field(default_factory=list)


class FreelanceExperienceRecord(FactRecordBase):
    """Verified independent consulting or freelance engagement."""

    title: str = Field(min_length=1)
    client_or_context: str = Field(default="Independent Practice")
    period: str = Field(default="")
    location: str = Field(default="")
    summary: str = Field(default="")
    highlights: list[str] = Field(default_factory=list)


class SummaryRecord(FactRecordBase):
    """Professional headline and summary."""

    headline: str = Field(default="")
    narrative: str = Field(min_length=1)


class RoleFactBank(BaseModel):
    """Verified employment roles and their atomic achievements."""

    model_config = ConfigDict(extra="forbid")

    roles: list[EmploymentRole] = Field(default_factory=list)
    achievements: list[AchievementRecord] = Field(default_factory=list)


class ProjectFactBank(BaseModel):
    """Independent/portfolio projects separated from employment achievements."""

    model_config = ConfigDict(extra="forbid")

    projects: list[ProjectRecord] = Field(default_factory=list)


class DuplicateMatch(BaseModel):
    """Detected duplicate or near-duplicate candidate during ingestion."""

    model_config = ConfigDict(extra="forbid")

    incoming_pending_id: str = Field(min_length=1)
    existing_id: str = Field(min_length=1)
    existing_scope: Literal["master", "staging"]
    similarity: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


class ConflictRecord(BaseModel):
    """Contradiction detected between incoming source and existing record."""

    model_config = ConfigDict(extra="forbid")

    conflict_id: str = Field(min_length=1)
    category: FactCategory
    field_name: str = Field(min_length=1)
    existing_id: str = Field(min_length=1)
    existing_value: str
    incoming_pending_id: str = Field(min_length=1)
    incoming_value: str
    reason: str = Field(min_length=1)
    resolution_status: ConflictResolutionStatus = ConflictResolutionStatus.UNRESOLVED
    resolution_notes: str = Field(default="")
    resolved_at: datetime | None = None


class PendingFact(BaseModel):
    """Unapproved extracted item awaiting explicit user verification."""

    model_config = ConfigDict(extra="forbid")

    pending_id: str = Field(min_length=1)
    category: FactCategory
    payload: dict[str, Any]
    source: SourceRef
    fact_status: FactStatus = FactStatus.PENDING_CONFIRMATION
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    confidence: ConfidenceLevel = ConfidenceLevel.AS_WRITTEN
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    promoted_id: str | None = None
    duplicate_of: list[DuplicateMatch] = Field(default_factory=list)
    conflict_ids: list[str] = Field(default_factory=list)
    review_notes: str = Field(default="")


class ParseDiagnostic(BaseModel):
    """Telemetry and extraction warnings for a single ingested file."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    original_filename: str = Field(min_length=1)
    source_type: SourceType
    char_count: int = Field(ge=0)
    word_count: int = Field(ge=0)
    page_count: int | None = None
    has_text_layer: bool = True
    warnings: list[str] = Field(default_factory=list)


class StagingBatch(BaseModel):
    """Complete staging manifest for one ingestion run."""

    model_config = ConfigDict(extra="forbid")

    batch_id: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=utc_now)
    sources: list[SourceRef] = Field(default_factory=list)
    diagnostics: list[ParseDiagnostic] = Field(default_factory=list)
    pending_facts: list[PendingFact] = Field(default_factory=list)
    duplicates: list[DuplicateMatch] = Field(default_factory=list)
    conflicts: list[ConflictRecord] = Field(default_factory=list)


class CareerProfile(BaseModel):
    """Canonical Career Profile and Fact Bank persisted locally for a Resumeio user."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    updated_at: datetime = Field(default_factory=utc_now)
    contact: ContactInfo | None = None
    preferences: CareerPreferences | None = None
    summary: SummaryRecord | None = None
    fact_bank: RoleFactBank = Field(default_factory=RoleFactBank)
    project_bank: ProjectFactBank = Field(default_factory=ProjectFactBank)
    education: list[EducationRecord] = Field(default_factory=list)
    skills: list[SkillRecord] = Field(default_factory=list)
    certifications: list[CertificationRecord] = Field(default_factory=list)
    leadership: list[LeadershipRecord] = Field(default_factory=list)
    extracurriculars: list[LeadershipRecord] = Field(default_factory=list)
    freelance_experience: list[FreelanceExperienceRecord] = Field(default_factory=list)

    def missing_sections(self) -> list[str]:
        """Return list of profile sections not yet populated (supports partial profiles)."""
        missing: list[str] = []
        if self.contact is None:
            missing.append("contact")
        if self.summary is None:
            missing.append("summary")
        if self.preferences is None or not self.preferences.all_target_roles():
            missing.append("preferences_and_target_roles")
        if not self.fact_bank.roles and not self.freelance_experience:
            missing.append("employment_or_freelance_history")
        if not self.fact_bank.achievements:
            missing.append("achievements")
        if not self.project_bank.projects:
            missing.append("projects")
        if not self.education:
            missing.append("education")
        if not self.skills:
            missing.append("skills")
        return missing

    def is_partial(self) -> bool:
        """True if core sections required for full evaluation/resume are incomplete."""
        core_missing = [
            s
            for s in self.missing_sections()
            if s in {"contact", "summary", "preferences_and_target_roles", "skills"}
        ]
        return bool(core_missing) or (
            not self.fact_bank.roles
            and not self.freelance_experience
            and not self.project_bank.projects
        )
