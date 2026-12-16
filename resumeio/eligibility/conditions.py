"""Consolidated Opportunity Conditions to Review and eligibility state machine."""

from __future__ import annotations

import re

from resumeio.opportunities.schemas import (
    ClarificationResponseType,
    ConditionQuestion,
    ConsolidatedConditionReview,
    EngagementType,
    OpportunityConditionDecision,
    OpportunityEligibility,
    OpportunityEligibilityDecisions,
    ParsedJobDescription,
    WorkArrangement,
)
from resumeio.opportunities.taxonomy import RoleMatchResult, match_opportunity_role
from resumeio.schemas import CareerProfile
from resumeio.storage import WorkspacePaths, read_yaml

CONSOLIDATED_DECISION_KEY = "consolidated_conditions"
CONSOLIDATED_QUESTION = (
    "Considering these conditions and the information currently available, "
    "are you still interested in pursuing this opportunity?"
)


def normalize_clarification_answer(answer: str) -> ClarificationResponseType:
    """Normalize user response text into one of the 3 consolidated decision options."""
    low = re.sub(r"\s+", " ", answer.strip().lower()).rstrip(".!")
    if low in ("1", "yes", "yes, proceed", "yes proceed", "y", "ok", "okay", "accept", "comfortable", "proceed"):
        return ClarificationResponseType.YES
    if low in ("2", "no", "no, skip", "no skip", "n", "decline", "reject", "skip", "pass", "not interested"):
        return ClarificationResponseType.NO
    if low in (
        "3",
        "i need more information",
        "need more information",
        "need more info",
        "more info",
        "more information",
        "unclear",
    ):
        return ClarificationResponseType.NEED_MORE_INFO
    raise ValueError(
        f"Unsupported decision '{answer}'. "
        "Use one of: 'Yes, proceed', 'No, skip', or 'I need more information'."
    )


def load_eligibility_decisions(
    paths: WorkspacePaths,
    slug: str,
) -> OpportunityEligibilityDecisions:
    """Load persisted opportunity-scoped condition decisions from applications/<slug>/."""
    raw = read_yaml(paths.application_file(slug, "eligibility_decisions.yaml"), None)
    if not raw:
        return OpportunityEligibilityDecisions(slug=slug)
    return OpportunityEligibilityDecisions.model_validate(raw)


def _location_matches_preferences(
    jd_location: str,
    preferred_locations: list[str],
    contact_location: str,
) -> bool:
    """Check whether JD location aligns with user's configured preferred/home locations."""
    if not preferred_locations:
        return True
    prefs_lower = [p.strip().lower() for p in preferred_locations if p.strip()]
    if any(p in ("anywhere", "any", "global", "worldwide", "remote") for p in prefs_lower):
        return True
    jd_low = jd_location.lower()
    if any(p in jd_low or jd_low in p for p in prefs_lower):
        return True
    if contact_location and (contact_location.lower() in jd_low or jd_low in contact_location.lower()):
        return True
    # Also allow "anywhere in <country>" style matches by checking significant tokens
    jd_tokens = {t for t in re.findall(r"[a-z]{3,}", jd_low)}
    for pref in prefs_lower:
        pref_tokens = {t for t in re.findall(r"[a-z]{3,}", pref) if t not in {"anywhere", "any"}}
        if pref_tokens and (pref_tokens & jd_tokens):
            return True
    return False


def identify_condition_questions(
    parsed_jd: ParsedJobDescription,
    profile: CareerProfile,
) -> list[ConditionQuestion]:
    """Collect all employment, work mode, location, compensation, duration, working-condition, and benefit items."""
    actionable: list[ConditionQuestion] = []
    explicit_context: list[ConditionQuestion] = []

    prefs = profile.preferences
    allowed_arrangements = {a.lower().strip() for a in prefs.work_arrangements} if prefs else set()
    preferred_locs = prefs.preferred_locations if prefs else []
    contact_loc = profile.contact.location if profile.contact else ""

    # 1. Employment type
    if parsed_jd.engagement_type == EngagementType.UNKNOWN:
        actionable.append(
            ConditionQuestion(
                condition_key="employment_arrangement:unspecified",
                category="employment_arrangement",
                condition_label="Employment type",
                status="missing",
                jd_state="Employment or engagement type is not specified in the JD.",
            )
        )
    elif (
        allowed_arrangements
        and parsed_jd.engagement_type.value not in allowed_arrangements
        and parsed_jd.engagement_type in (EngagementType.TEMPORARY_FIXED_TERM, EngagementType.PART_TIME_EMPLOYEE)
    ):
        eng_phrase = parsed_jd.engagement_type.value.replace("_", " ")
        actionable.append(
            ConditionQuestion(
                condition_key=f"employment_arrangement:{parsed_jd.engagement_type.value}",
                category="employment_arrangement",
                condition_label="Employment type",
                status="potentially_restrictive",
                jd_state=f"JD states '{parsed_jd.engagement_evidence_excerpt or eng_phrase}' (outside configured arrangements).",
            )
        )
    else:
        explicit_context.append(
            ConditionQuestion(
                condition_key=f"employment_arrangement:{parsed_jd.engagement_type.value}",
                category="employment_arrangement",
                condition_label="Employment type",
                status="explicitly_stated",
                jd_state=f"JD states: {parsed_jd.engagement_evidence_excerpt or parsed_jd.engagement_type.value.replace('_', ' ')}.",
            )
        )

    # 2. Work mode & Work location
    if parsed_jd.work_arrangement == WorkArrangement.UNKNOWN:
        actionable.append(
            ConditionQuestion(
                condition_key="location_and_work_mode:work_mode_missing",
                category="location_and_work_mode",
                condition_label="Work mode",
                status="missing",
                jd_state="Not specified in JD (remote, hybrid, or on-site not stated).",
            )
        )
    else:
        explicit_context.append(
            ConditionQuestion(
                condition_key=f"location_and_work_mode:{parsed_jd.work_arrangement.value}",
                category="location_and_work_mode",
                condition_label="Work mode",
                status="explicitly_stated",
                jd_state=f"JD states: {parsed_jd.work_arrangement.value.replace('_', ' ')}.",
            )
        )

    if parsed_jd.work_arrangement in (
        WorkArrangement.ONSITE,
        WorkArrangement.HYBRID,
        WorkArrangement.UNKNOWN,
    ) and not parsed_jd.location_text.strip():
        actionable.append(
            ConditionQuestion(
                condition_key="location_and_work_mode:location_missing",
                category="location_and_work_mode",
                condition_label="Work location",
                status="missing",
                jd_state="City, region, or country is not specified in the JD.",
            )
        )
    elif parsed_jd.location_text.strip():
        loc_text = parsed_jd.location_text.strip()
        if (
            parsed_jd.work_arrangement in (WorkArrangement.ONSITE, WorkArrangement.HYBRID)
            and preferred_locs
            and not _location_matches_preferences(loc_text, preferred_locs, contact_loc)
        ):
            loc_key = re.sub(r"[^a-z0-9]+", "_", loc_text.lower()).strip("_")[:32]
            actionable.append(
                ConditionQuestion(
                    condition_key=f"location_and_work_mode:location:{loc_key}",
                    category="location_and_work_mode",
                    condition_label="Work location",
                    status="potentially_restrictive",
                    jd_state=f"JD states {parsed_jd.work_arrangement.value} in {loc_text} (outside configured preferred locations).",
                )
            )
        elif not parsed_jd.international_location:
            explicit_context.append(
                ConditionQuestion(
                    condition_key="location_and_work_mode:location_stated",
                    category="location_and_work_mode",
                    condition_label="Work location",
                    status="explicitly_stated",
                    jd_state=f"JD states: {loc_text}.",
                )
            )

    if parsed_jd.relocation_required:
        actionable.append(
            ConditionQuestion(
                condition_key="location_and_work_mode:relocation_required",
                category="location_and_work_mode",
                condition_label="Relocation",
                status="potentially_restrictive",
                jd_state=f"JD states: '{parsed_jd.relocation_evidence or 'relocation required'}'.",
            )
        )

    if parsed_jd.international_location:
        actionable.append(
            ConditionQuestion(
                condition_key="location_and_work_mode:international_location",
                category="location_and_work_mode",
                condition_label="International location / work authorization",
                status="potentially_restrictive",
                jd_state=f"JD references international location or authorization terms ({parsed_jd.location_text or 'international'}).",
            )
        )

    # 3. Working conditions
    if parsed_jd.shift_requirement in ("rotational_night_shifts", "night_shifts"):
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:rotational_night_shifts",
                category="working_conditions",
                condition_label="Rotational or night shifts",
                status="potentially_restrictive",
                jd_state=f"JD states: '{parsed_jd.shift_evidence_excerpt or 'night shifts'}'.",
            )
        )
    elif parsed_jd.shift_requirement == "rotational_shifts_unclear":
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:shift_details_unclear",
                category="working_conditions",
                condition_label="Rotational shifts",
                status="ambiguous",
                jd_state=f"JD mentions '{parsed_jd.shift_evidence_excerpt or 'rotational shifts'}' without clarifying night shift expectations.",
            )
        )

    if parsed_jd.six_day_workweek:
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:six_day_workweek",
                category="working_conditions",
                condition_label="Six-day workweek",
                status="potentially_restrictive",
                jd_state="JD specifies a 6-day workweek or working Saturdays.",
            )
        )
    elif parsed_jd.weekend_work:
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:weekend_work",
                category="working_conditions",
                condition_label="Weekend working hours",
                status="potentially_restrictive",
                jd_state="JD mentions weekend work or weekend shifts.",
            )
        )

    if parsed_jd.extended_hours:
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:extended_hours",
                category="working_conditions",
                condition_label="Extended working hours",
                status="potentially_restrictive",
                jd_state="JD mentions extended working hours or overtime.",
            )
        )

    if parsed_jd.travel_requirement:
        is_ambig_travel = "occasional" in parsed_jd.travel_requirement.lower() and "%" not in parsed_jd.travel_requirement
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:travel_required",
                category="working_conditions",
                condition_label="Travel",
                status="ambiguous" if is_ambig_travel else "potentially_restrictive",
                jd_state=f"JD states: '{parsed_jd.travel_requirement}'.",
            )
        )

    if parsed_jd.notice_period_requirement:
        actionable.append(
            ConditionQuestion(
                condition_key="working_conditions:joining_notice",
                category="working_conditions",
                condition_label="Notice period and joining expectations",
                status="potentially_restrictive",
                jd_state=f"JD states: '{parsed_jd.notice_period_requirement}'.",
            )
        )

    for idx, other in enumerate(parsed_jd.other_conditions, start=1):
        actionable.append(
            ConditionQuestion(
                condition_key=f"working_conditions:other_{idx}",
                category="working_conditions",
                condition_label="Other condition",
                status="potentially_restrictive",
                jd_state=other,
            )
        )

    for idx, conflict in enumerate(parsed_jd.conflicting_conditions, start=1):
        actionable.append(
            ConditionQuestion(
                condition_key=f"employment_arrangement:conflict_{idx}",
                category="employment_arrangement",
                condition_label="Conflicting employer details",
                status="ambiguous",
                jd_state=conflict,
            )
        )

    # 4. Compensation, duration & benefits
    if parsed_jd.compensation_ambiguous_excerpt.strip():
        actionable.append(
            ConditionQuestion(
                condition_key="compensation_and_terms:compensation_ambiguous",
                category="compensation_and_terms",
                condition_label="Compensation or stipend",
                status="ambiguous",
                jd_state=f"JD states '{parsed_jd.compensation_ambiguous_excerpt}' without a numeric range.",
            )
        )
    elif not parsed_jd.compensation_or_budget.strip():
        comp_kind = (
            "internship stipend"
            if parsed_jd.engagement_type == EngagementType.INTERNSHIP
            else "freelance/contract rate"
            if parsed_jd.engagement_type
            in (
                EngagementType.FREELANCE,
                EngagementType.INDEPENDENT_CONTRACT,
                EngagementType.PROJECT_BASED,
                EngagementType.RETAINER,
            )
            else "salary or compensation"
        )
        actionable.append(
            ConditionQuestion(
                condition_key="compensation_and_terms:compensation_missing",
                category="compensation_and_terms",
                condition_label="Compensation or stipend",
                status="missing",
                jd_state=f"Not disclosed in JD ({comp_kind} omitted).",
            )
        )
    else:
        explicit_context.append(
            ConditionQuestion(
                condition_key="compensation_and_terms:compensation_stated",
                category="compensation_and_terms",
                condition_label="Compensation or stipend",
                status="explicitly_stated",
                jd_state=f"JD states: {parsed_jd.compensation_or_budget}.",
            )
        )

    if parsed_jd.engagement_type in (
        EngagementType.FREELANCE,
        EngagementType.INDEPENDENT_CONTRACT,
        EngagementType.PROJECT_BASED,
        EngagementType.TEMPORARY_FIXED_TERM,
        EngagementType.INTERNSHIP,
    ):
        if not parsed_jd.contract_duration.strip():
            actionable.append(
                ConditionQuestion(
                    condition_key="compensation_and_terms:contract_duration_missing",
                    category="compensation_and_terms",
                    condition_label="Contract or internship duration",
                    status="missing",
                    jd_state="Not specified in JD.",
                )
            )
        else:
            explicit_context.append(
                ConditionQuestion(
                    condition_key="compensation_and_terms:contract_duration_stated",
                    category="compensation_and_terms",
                    condition_label="Contract or internship duration",
                    status="explicitly_stated",
                    jd_state=f"JD states: {parsed_jd.contract_duration}.",
                )
            )

    if parsed_jd.engagement_type in (
        EngagementType.FULL_TIME_PERMANENT,
        EngagementType.PART_TIME_EMPLOYEE,
        EngagementType.TEMPORARY_FIXED_TERM,
        EngagementType.INTERNSHIP,
    ):
        if not parsed_jd.benefits_or_terms.strip():
            actionable.append(
                ConditionQuestion(
                    condition_key="compensation_and_terms:benefits_missing",
                    category="compensation_and_terms",
                    condition_label="Benefits",
                    status="missing",
                    jd_state="Benefits or employment terms are not specified in JD.",
                )
            )
        else:
            explicit_context.append(
                ConditionQuestion(
                    condition_key="compensation_and_terms:benefits_stated",
                    category="compensation_and_terms",
                    condition_label="Benefits",
                    status="explicitly_stated",
                    jd_state=f"JD states: {parsed_jd.benefits_or_terms}.",
                )
            )

    if not actionable:
        return []
    return [*actionable, *explicit_context]


def evaluate_opportunity_eligibility_detailed(
    parsed_jd: ParsedJobDescription,
    profile: CareerProfile,
    raw_jd_text: str = "",
    role_match: RoleMatchResult | None = None,
    decisions: OpportunityEligibilityDecisions | None = None,
) -> tuple[
    OpportunityEligibility,
    list[str],
    list[str],
    list[str],
    list[ConditionQuestion],
    ConsolidatedConditionReview | None,
    list[OpportunityConditionDecision],
]:
    """Evaluate consolidated interactive eligibility separately from competitiveness fit."""
    reasons: list[str] = []
    excluded_matches: list[str] = []
    ambiguities: list[str] = []

    role_text = parsed_jd.role_title.strip()
    resolved_match = role_match or match_opportunity_role(role_text, raw_jd_text, profile)
    if (role_text or raw_jd_text.strip()) and not resolved_match.is_target_role:
        excluded_matches.append(
            f"Role title '{role_text or 'unspecified'}' is outside configured target roles."
        )

    prefs = profile.preferences
    strict = prefs.strict_exclusions if prefs else True
    excluded_text = " | ".join(prefs.excluded_employment_types).lower() if (prefs and strict) else ""
    allowed_modes = {m.lower().strip() for m in prefs.work_modes} if (prefs and prefs.work_modes) else {"remote", "hybrid", "onsite"}
    allowed_engs = {a.lower().strip() for a in prefs.work_arrangements} if (prefs and prefs.work_arrangements) else set()

    if parsed_jd.engagement_type != EngagementType.UNKNOWN:
        eng_val = parsed_jd.engagement_type.value
        eng_label = eng_val.replace("_", " ")
        if strict and (eng_val in excluded_text or eng_label in excluded_text):
            excluded_matches.append(
                f"Excluded employment type detected ({eng_label}: '{parsed_jd.engagement_evidence_excerpt or eng_val}')."
            )
        elif allowed_engs and strict and eng_val not in allowed_engs:
            # Check loose keyword match in allowed_engs
            if not any(eng_label in a or a in eng_label for a in allowed_engs):
                excluded_matches.append(
                    f"Employment type '{eng_label}' is outside configured work_arrangements."
                )

    if parsed_jd.work_arrangement == WorkArrangement.ONSITE and "onsite" not in allowed_modes and "on-site" not in allowed_modes:
        excluded_matches.append("On-site work mode conflicts with user work_modes preference.")
    elif parsed_jd.work_arrangement == WorkArrangement.HYBRID and "hybrid" not in allowed_modes:
        excluded_matches.append("Hybrid work mode conflicts with user work_modes preference.")
    elif parsed_jd.work_arrangement in (
        WorkArrangement.REMOTE_DOMESTIC,
        WorkArrangement.REMOTE_INTERNATIONAL,
        WorkArrangement.REMOTE_UNSPECIFIED,
    ) and "remote" not in allowed_modes:
        excluded_matches.append("Remote work mode conflicts with user work_modes preference.")

    all_conditions = identify_condition_questions(parsed_jd, profile)
    opp_decision_map: dict[str, OpportunityConditionDecision] = {
        d.condition_key: d for d in (decisions.decisions if decisions else [])
    }
    global_cond_map = prefs.confirmed_condition_preferences if prefs else {}
    resolved_decisions: list[OpportunityConditionDecision] = list(opp_decision_map.values())

    if excluded_matches:
        reasons.extend(excluded_matches)
        return (
            OpportunityEligibility.EXCLUDED,
            reasons,
            excluded_matches,
            ambiguities,
            [],
            None,
            resolved_decisions,
        )

    unresolved_actionable: list[ConditionQuestion] = []
    for cond in all_conditions:
        if cond.status == "explicitly_stated":
            continue
        g_val = global_cond_map.get(cond.condition_key, "").strip().lower()
        if g_val == ClarificationResponseType.YES.value:
            reasons.append(f"Confirmed by global preference: {cond.condition_label}.")
            continue
        if g_val == ClarificationResponseType.NO.value:
            excluded_matches.append(f"Declined per confirmed global preference ('{cond.condition_label}').")
            continue
        unresolved_actionable.append(cond)

    if excluded_matches:
        reasons.extend(excluded_matches)
        return (
            OpportunityEligibility.EXCLUDED,
            reasons,
            excluded_matches,
            ambiguities,
            [],
            None,
            resolved_decisions,
        )

    consolidated_dec = opp_decision_map.get(CONSOLIDATED_DECISION_KEY)
    if unresolved_actionable:
        if consolidated_dec is not None:
            if consolidated_dec.response == ClarificationResponseType.YES:
                reasons.append("User confirmed interest to proceed after reviewing opportunity conditions.")
                if resolved_match.is_target_role and resolved_match.canonical_role:
                    reasons.append(f"Matched target role '{resolved_match.canonical_role}'.")
                return (
                    OpportunityEligibility.ELIGIBLE,
                    reasons,
                    excluded_matches,
                    ambiguities,
                    [],
                    None,
                    resolved_decisions,
                )
            if consolidated_dec.response == ClarificationResponseType.NO:
                excluded_matches.append("User declined opportunity after reviewing listed conditions.")
                reasons.extend(excluded_matches)
                return (
                    OpportunityEligibility.EXCLUDED,
                    reasons,
                    excluded_matches,
                    ambiguities,
                    [],
                    None,
                    resolved_decisions,
                )

        review_items = [
            c for c in all_conditions if c.status == "explicitly_stated" or c in unresolved_actionable
        ]
        for c in unresolved_actionable:
            ambiguities.append(f"[{c.status}] {c.condition_label}: {c.jd_state}")
        if consolidated_dec is not None and consolidated_dec.response == ClarificationResponseType.NEED_MORE_INFO:
            note_text = f" Notes: {consolidated_dec.notes}" if consolidated_dec.notes else ""
            reasons.append(f"Pending more information per user decision.{note_text}")
        else:
            reasons.extend(ambiguities)
        review = ConsolidatedConditionReview(conditions=review_items)
        return (
            OpportunityEligibility.CLARIFY_FIRST,
            reasons,
            excluded_matches,
            ambiguities,
            review_items,
            review,
            resolved_decisions,
        )

    if resolved_match.is_target_role and resolved_match.canonical_role:
        reasons.append(f"Matched target role '{resolved_match.canonical_role}'.")
    if parsed_jd.engagement_type != EngagementType.UNKNOWN:
        reasons.append(f"Compatible employment type confirmed ({parsed_jd.engagement_type.value}).")
    if parsed_jd.work_arrangement != WorkArrangement.UNKNOWN:
        reasons.append(f"Compatible work arrangement confirmed ({parsed_jd.work_arrangement.value}).")

    return (
        OpportunityEligibility.ELIGIBLE,
        reasons,
        excluded_matches,
        ambiguities,
        [],
        None,
        resolved_decisions,
    )
