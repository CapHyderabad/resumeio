"""Pydantic v2 schemas for JD Intake, Company Research, Matching, Scoring, and Eligibility."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from resumeio.schemas import utc_now

DEFAULT_MIN_COMPETITIVENESS_SCORE = 7.0
HARD_GAP_SCORE_CAP = 7.5


class EngagementType(str, Enum):
    """Normalized engagement/employment classification."""

    FREELANCE = "freelance"
    INDEPENDENT_CONTRACT = "independent_contract"
    PROJECT_BASED = "project_based"
    RETAINER = "retainer"
    FULL_TIME_PERMANENT = "full_time_permanent"
    PART_TIME_EMPLOYEE = "part_time_employee"
    INTERNSHIP = "internship"
    TEMPORARY_FIXED_TERM = "temporary_fixed_term"
    UNKNOWN = "unknown"


class WorkArrangement(str, Enum):
    """Normalized working location arrangement."""

    REMOTE_DOMESTIC = "remote_domestic"
    REMOTE_INTERNATIONAL = "remote_international"
    REMOTE_UNSPECIFIED = "remote_unspecified"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class OpportunityEligibility(str, Enum):
    """Distinct eligibility status against user CareerPreferences."""

    ELIGIBLE = "eligible"
    CLARIFY_FIRST = "clarify_first"
    EXCLUDED = "excluded"


class RequirementPriority(str, Enum):
    """Importance tier of an extracted JD requirement."""

    ESSENTIAL = "essential"
    PREFERRED = "preferred"
    OPTIONAL = "optional"


class RequirementSourceKind(str, Enum):
    """Whether a requirement is explicitly stated in JD or implied."""

    EXPLICIT = "explicit"
    IMPLIED = "implied"


class EvidenceTier(str, Enum):
    """Evidence type matching without inventing skill proficiency."""

    DIRECT_EXPERIENCE = "direct_experience"
    SUPPORTING_PROJECT = "supporting_project"
    TRANSFERABLE_SKILL = "transferable_skill"
    MISSING_EVIDENCE = "missing_evidence"
    CONFIRMED_GAP = "confirmed_gap"


class RecommendationStatus(str, Enum):
    """Actionable pursue recommendation."""

    PURSUE = "pursue"
    CLARIFY_FIRST = "clarify_first"
    HOLD = "hold"
    DO_NOT_PURSUE = "do_not_pursue"


class ClarificationResponseType(str, Enum):
    """Supported user responses to consolidated opportunity condition review."""

    YES = "yes"
    NO = "no"
    NEED_MORE_INFO = "need_more_info"


ConditionStatus = Literal["missing", "ambiguous", "potentially_restrictive", "explicitly_stated"]


class ConditionQuestion(BaseModel):
    """Single identified condition inside the consolidated Opportunity Conditions to Review."""

    model_config = ConfigDict(extra="forbid")

    condition_key: str = Field(min_length=1)
    category: Literal[
        "employment_arrangement",
        "location_and_work_mode",
        "working_conditions",
        "compensation_and_terms",
    ]
    condition_label: str = Field(min_length=1)
    status: ConditionStatus = "missing"
    jd_state: str = Field(min_length=1)


class ConsolidatedConditionReview(BaseModel):
    """Single consolidated review presenting all conditions together with one overall question."""

    model_config = ConfigDict(extra="forbid")

    title: str = "Opportunity Conditions to Review"
    conditions: list[ConditionQuestion] = Field(default_factory=list)
    question: str = (
        "Considering these conditions and the information currently available, "
        "are you still interested in pursuing this opportunity?"
    )
    options: list[str] = Field(
        default_factory=lambda: [
            "Yes, proceed",
            "No, skip",
            "I need more information",
        ]
    )


class OpportunityConditionDecision(BaseModel):
    """Persisted user decision on an opportunity's consolidated conditions."""

    model_config = ConfigDict(extra="forbid")

    condition_key: str = Field(min_length=1)
    category: str = Field(min_length=1)
    condition_label: str = Field(min_length=1)
    jd_state: str = ""
    question_asked: str = Field(min_length=1)
    response: ClarificationResponseType
    raw_answer: str = ""
    notes: str = ""
    reviewed_condition_keys: list[str] = Field(default_factory=list)
    scope: Literal["opportunity", "global_preference"] = "opportunity"
    answered_at: datetime = Field(default_factory=utc_now)


class EligibilityAuditEntry(BaseModel):
    """Immutable audit trail entry for an opportunity condition decision."""

    model_config = ConfigDict(extra="forbid")

    timestamp: datetime = Field(default_factory=utc_now)
    condition_key: str = Field(min_length=1)
    response: ClarificationResponseType
    raw_answer: str = ""
    notes: str = ""
    scope: Literal["opportunity", "global_preference"] = "opportunity"


class OpportunityEligibilityDecisions(BaseModel):
    """Opportunity-scoped persisted eligibility decisions and audit trail."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1)
    decisions: list[OpportunityConditionDecision] = Field(default_factory=list)
    audit_trail: list[EligibilityAuditEntry] = Field(default_factory=list)


class JDFetchStatus(BaseModel):
    """Telemetry from optional safe HTTPS intake fetch."""

    model_config = ConfigDict(extra="forbid")

    attempted: bool = False
    source_url: str = ""
    succeeded: bool = False
    fallback_used: bool = False
    blocked_reason: str = ""
    fetched_at: datetime | None = None


class ParsedJobDescription(BaseModel):
    """Structured JD intake output separating extracted facts from ambiguities."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1)
    captured_at: datetime = Field(default_factory=utc_now)
    source_url: str = ""
    fetch_status: JDFetchStatus = Field(default_factory=JDFetchStatus)
    role_title: str = ""
    company_name: str = ""
    engagement_type: EngagementType = EngagementType.UNKNOWN
    engagement_evidence_excerpt: str = ""
    work_arrangement: WorkArrangement = WorkArrangement.UNKNOWN
    location_text: str = ""
    compensation_or_budget: str = ""
    compensation_ambiguous_excerpt: str = ""
    contract_duration: str = ""
    benefits_or_terms: str = ""
    relocation_required: bool = False
    relocation_evidence: str = ""
    international_location: bool = False
    travel_requirement: str = ""
    shift_requirement: str = ""
    shift_evidence_excerpt: str = ""
    six_day_workweek: bool = False
    weekend_work: bool = False
    extended_hours: bool = False
    notice_period_requirement: str = ""
    other_conditions: list[str] = Field(default_factory=list)
    conflicting_conditions: list[str] = Field(default_factory=list)
    experience_expectations: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    deliverables: list[str] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    optional_skills: list[str] = Field(default_factory=list)
    missing_or_ambiguous: list[str] = Field(default_factory=list)
    raw_word_count: int = Field(default=0, ge=0)


class CompanyFact(BaseModel):
    """Source-grounded verified company research claim."""

    model_config = ConfigDict(extra="forbid")

    category: Literal[
        "product_or_service",
        "target_users",
        "business_model",
        "industry",
        "role_expectations",
        "team_context",
        "engagement_context",
    ]
    statement: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    retrieved_at: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)

    @field_validator("source_url")
    @classmethod
    def require_http_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            raise ValueError("CompanyFact.source_url must be a valid http(s) URL")
        return cleaned


class CompanyAssumption(BaseModel):
    """Explicitly tagged unverified assumption (never awarded verified fit points)."""

    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    rationale: str = Field(default="")


class CompanyResearchDossier(BaseModel):
    """Structured company research separating verified facts from assumptions and unknowns."""

    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1)
    website: str = ""
    industry: str = ""
    products_and_services: list[str] = Field(default_factory=list)
    target_users: list[str] = Field(default_factory=list)
    business_model: str = ""
    team_context_notes: str = ""
    role_expectations: list[str] = Field(default_factory=list)
    verified_facts: list[CompanyFact] = Field(default_factory=list)
    assumptions: list[CompanyAssumption] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    researched_at: datetime = Field(default_factory=utc_now)


class EvidenceReference(BaseModel):
    """Typed pointer to verified profile evidence without conflating projects with roles."""

    model_config = ConfigDict(extra="forbid")

    source_kind: Literal[
        "employment_role",
        "achievement",
        "freelance",
        "project_internal",
        "skill",
        "education",
        "certification",
        "leadership",
    ]
    record_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    excerpt: str = ""
    project_classification: str = ""


class RequirementItem(BaseModel):
    """Single categorized JD requirement with explicit/implied and dealbreaker flags."""

    model_config = ConfigDict(extra="forbid")

    req_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    priority: RequirementPriority
    source_kind: RequirementSourceKind
    hard_requirement: bool = False
    potential_dealbreaker: bool = False
    dealbreaker_reason: str = ""
    extracted_keywords: list[str] = Field(default_factory=list)


class RequirementEvidenceMapping(BaseModel):
    """Requirement mapped to honest evidence tier without inferring skill proficiency."""

    model_config = ConfigDict(extra="forbid")

    requirement: RequirementItem
    evidence_tier: EvidenceTier
    confidence_note: str = ""
    evidence: list[EvidenceReference] = Field(default_factory=list)
    clarification_needed: str = ""


class EvidenceMapReport(BaseModel):
    """Complete requirement analysis and evidence mapping persisted per opportunity."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1)
    generated_at: datetime = Field(default_factory=utc_now)
    target_role_evaluated: str = Field(min_length=1)
    mappings: list[RequirementEvidenceMapping] = Field(default_factory=list)
    supported_skills_selected: list[str] = Field(default_factory=list)
    excluded_unsupported_skills: list[str] = Field(default_factory=list)
    internal_project_evidence_ids: list[str] = Field(default_factory=list)


class CriterionScore(BaseModel):
    """Single weighted criterion in the transparent 1-10 competitiveness model."""

    model_config = ConfigDict(extra="forbid")

    criterion_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    weight: float = Field(gt=0.0, le=1.0)
    raw_score: float = Field(ge=1.0, le=10.0)
    weighted_contribution: float = Field(ge=0.0, le=10.0)
    rationale: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class OpportunityScorecard(BaseModel):
    """Scorecard keeping competitiveness distinct from opportunity eligibility."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1)
    scored_at: datetime = Field(default_factory=utc_now)
    target_role_evaluated: str = Field(min_length=1)
    matched_role_title: str = ""
    role_priority_tier: int | None = None
    role_match_source: str = ""
    matched_role_candidates: list[str] = Field(default_factory=list)
    competitiveness_score: float = Field(ge=1.0, le=10.0)
    min_threshold: float = Field(default=DEFAULT_MIN_COMPETITIVENESS_SCORE, ge=1.0, le=10.0)
    unpenalized_weighted_score: float = Field(ge=1.0, le=10.0)
    hard_gap_cap_applied: bool = False
    hard_gap_reasons: list[str] = Field(default_factory=list)
    criteria: list[CriterionScore] = Field(default_factory=list)
    opportunity_eligibility: OpportunityEligibility
    eligibility_reasons: list[str] = Field(default_factory=list)
    excluded_preference_matches: list[str] = Field(default_factory=list)
    ambiguous_constraints: list[str] = Field(default_factory=list)
    pending_conditions: list[ConditionQuestion] = Field(default_factory=list)
    conditions_review: ConsolidatedConditionReview | None = None
    resolved_conditions: list[OpportunityConditionDecision] = Field(default_factory=list)
    gate_passed: bool
    gate_rule: str = "competitiveness_score >= min_threshold and opportunity_eligibility == 'eligible'"
    recommendation: RecommendationStatus
    strengths: list[str] = Field(default_factory=list)
    missing_evidence_items: list[str] = Field(default_factory=list)
    confirmed_gaps: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    matching_resume_bank_variants: list[str] = Field(default_factory=list)
    reasoning_summary: str = Field(min_length=1)

    @model_validator(mode="after")
    def enforce_strict_gate_invariant(self) -> "OpportunityScorecard":
        rounded_score = round(self.competitiveness_score, 1)
        expected_gate = (
            rounded_score >= self.min_threshold
            and self.competitiveness_score >= self.min_threshold
            and self.opportunity_eligibility == OpportunityEligibility.ELIGIBLE
        )
        if self.gate_passed != expected_gate:
            raise ValueError(
                f"Gate invariant violated: score={self.competitiveness_score}, "
                f"threshold={self.min_threshold}, eligibility={self.opportunity_eligibility.value}, "
                f"gate_passed={self.gate_passed}"
            )
        if (
            self.opportunity_eligibility == OpportunityEligibility.EXCLUDED
            and self.recommendation != RecommendationStatus.DO_NOT_PURSUE
        ):
            raise ValueError("Excluded opportunity must carry recommendation='do_not_pursue'")
        return self
