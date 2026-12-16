"""Transparent 1-10 weighted competitiveness scoring & eligibility-aware gate."""

from __future__ import annotations

from resumeio.eligibility.conditions import (
    CONSOLIDATED_DECISION_KEY,
    CONSOLIDATED_QUESTION,
    evaluate_opportunity_eligibility_detailed,
    identify_condition_questions,
    load_eligibility_decisions,
    normalize_clarification_answer,
)
from resumeio.opportunities.company_research import create_minimal_unverified_dossier
from resumeio.opportunities.schemas import (
    DEFAULT_MIN_COMPETITIVENESS_SCORE,
    HARD_GAP_SCORE_CAP,
    ClarificationResponseType,
    CompanyResearchDossier,
    CriterionScore,
    EligibilityAuditEntry,
    EngagementType,
    EvidenceMapReport,
    EvidenceTier,
    OpportunityConditionDecision,
    OpportunityEligibility,
    OpportunityEligibilityDecisions,
    OpportunityScorecard,
    ParsedJobDescription,
    RecommendationStatus,
    RequirementPriority,
    WorkArrangement,
)
from resumeio.opportunities.skills_matcher import build_evidence_map
from resumeio.opportunities.taxonomy import match_opportunity_role
from resumeio.schemas import CareerProfile, ScoringWeights
from resumeio.storage import (
    WorkspacePaths,
    append_audit_entry,
    load_career_profile,
    load_custom_taxonomy,
    read_yaml,
    save_application_text,
    save_application_yaml,
    save_career_profile,
)

_TIER_WEIGHTS: dict[EvidenceTier, float] = {
    EvidenceTier.DIRECT_EXPERIENCE: 1.0,
    EvidenceTier.SUPPORTING_PROJECT: 0.86,
    EvidenceTier.TRANSFERABLE_SKILL: 0.55,
    EvidenceTier.MISSING_EVIDENCE: 0.25,
    EvidenceTier.CONFIRMED_GAP: 0.0,
}


def _score_bucket(ratios: list[float], *, default_score: float = 6.5) -> float:
    if not ratios:
        return default_score
    avg = sum(ratios) / len(ratios)
    return round(max(1.0, min(10.0, 1.0 + 9.0 * avg)), 2)


def _score_arrangement_and_location(
    parsed_jd: ParsedJobDescription,
    profile: CareerProfile,
) -> tuple[float, str]:
    """Score arrangement, engagement, and location fit without penalizing missing employer info."""
    prefs = profile.preferences
    signals: list[float] = []
    notes: list[str] = []

    if parsed_jd.engagement_type != EngagementType.UNKNOWN:
        allowed_eng = {a.lower() for a in prefs.work_arrangements} if prefs else set()
        excluded_eng = " | ".join(prefs.excluded_employment_types).lower() if prefs else ""
        eng_val = parsed_jd.engagement_type.value
        eng_label = eng_val.replace("_", " ")
        if eng_val in excluded_eng or eng_label in excluded_eng:
            signals.append(0.1)
            notes.append(f"engagement '{eng_label}' excluded")
        elif not allowed_eng or eng_val in allowed_eng or any(eng_label in a for a in allowed_eng):
            signals.append(0.95)
            notes.append(f"engagement '{eng_label}' aligned")
        else:
            signals.append(0.45)
            notes.append(f"engagement '{eng_label}' outside preferred list")

    if parsed_jd.work_arrangement != WorkArrangement.UNKNOWN:
        allowed_modes = {m.lower() for m in prefs.work_modes} if (prefs and prefs.work_modes) else {"remote", "hybrid", "onsite"}
        mode_key = (
            "remote"
            if parsed_jd.work_arrangement
            in (
                WorkArrangement.REMOTE_DOMESTIC,
                WorkArrangement.REMOTE_INTERNATIONAL,
                WorkArrangement.REMOTE_UNSPECIFIED,
            )
            else parsed_jd.work_arrangement.value
        )
        if mode_key in allowed_modes:
            signals.append(0.95)
            notes.append(f"work mode '{mode_key}' aligned")
        else:
            signals.append(0.2)
            notes.append(f"work mode '{mode_key}' outside preference")

    if parsed_jd.relocation_required:
        signals.append(0.4)
        notes.append("relocation flagged")

    if not signals:
        # Missing employer arrangement/location info NEVER reduces competitiveness score.
        return 7.5, "Arrangement and location details not disclosed; neutral baseline applied without penalty."
    return round(max(1.0, min(10.0, 1.0 + 9.0 * (sum(signals) / len(signals)))), 2), "; ".join(notes) + "."


def inspect_resume_bank_readonly(paths: WorkspacePaths) -> list[str]:
    """Read-only scan of tailored Resume Bank artifacts."""
    variants_dir = paths.resume_bank_dir / "variants"
    found: list[str] = []
    if variants_dir.exists():
        for candidate in sorted(variants_dir.rglob("*")):
            if candidate.is_file() and candidate.suffix.lower() in (".pdf", ".html", ".yaml", ".md"):
                found.append(str(candidate.relative_to(paths.root)))
    registry_file = paths.resume_bank_dir / "registry.yaml"
    if registry_file.exists():
        found.append(str(registry_file.relative_to(paths.root)))
    return found


def score_opportunity(
    paths: WorkspacePaths,
    *,
    slug: str,
    parsed_jd: ParsedJobDescription,
    raw_jd_text: str,
    profile: CareerProfile,
    dossier: CompanyResearchDossier | None = None,
    target_role: str | None = None,
    persist: bool = True,
    decisions: OpportunityEligibilityDecisions | None = None,
) -> tuple[OpportunityScorecard, EvidenceMapReport]:
    """Compute transparent 1-10 competitiveness scorecard + eligibility & configurable threshold gate."""
    company_dossier = dossier or create_minimal_unverified_dossier(
        parsed_jd.company_name, parsed_jd.source_url
    )
    custom_taxonomy = load_custom_taxonomy(paths)
    role_match = match_opportunity_role(
        target_role or parsed_jd.role_title,
        raw_jd_text,
        profile,
        extra_groups=custom_taxonomy,
    )
    evidence_map = build_evidence_map(
        slug=slug,
        parsed_jd=parsed_jd,
        raw_jd_text=raw_jd_text,
        profile=profile,
        target_role=target_role,
    )

    active_decisions = decisions or load_eligibility_decisions(paths, slug)
    (
        eligibility,
        elig_reasons,
        excl_matches,
        ambig_items,
        pending_questions,
        conditions_review,
        resolved_decisions,
    ) = evaluate_opportunity_eligibility_detailed(
        parsed_jd,
        profile,
        raw_jd_text=raw_jd_text,
        role_match=role_match,
        decisions=active_decisions,
    )

    prefs = profile.preferences
    weights: ScoringWeights = prefs.scoring_weights if prefs else ScoringWeights()
    min_threshold: float = (
        prefs.min_competitiveness_score if prefs else DEFAULT_MIN_COMPETITIVENESS_SCORE
    )

    essential_mappings = [
        m for m in evidence_map.mappings if m.requirement.priority == RequirementPriority.ESSENTIAL
    ]
    preferred_mappings = [
        m for m in evidence_map.mappings if m.requirement.priority == RequirementPriority.PREFERRED
    ]

    # 1. Essential requirements and role fit (default 35%)
    ess_weights = [_TIER_WEIGHTS[m.evidence_tier] for m in essential_mappings]
    role_penalty = 0.0 if role_match.is_target_role else -2.0
    c1_raw = max(1.0, min(10.0, round(_score_bucket(ess_weights, default_score=5.5) + role_penalty, 2)))
    c1_ev = [ref.record_id for m in essential_mappings for ref in m.evidence][:8]

    # 2. Skills and tools (default 20%)
    skill_req_mappings = [
        m
        for m in evidence_map.mappings
        if m.requirement.statement.startswith(("Required skill/tool:", "Preferred skill/tool:"))
    ]
    if skill_req_mappings:
        skill_tier_scores: list[float] = []
        for m in skill_req_mappings:
            if m.evidence_tier == EvidenceTier.DIRECT_EXPERIENCE:
                skill_tier_scores.append(1.0)
            elif m.evidence_tier == EvidenceTier.SUPPORTING_PROJECT:
                skill_tier_scores.append(0.88)
            elif m.evidence_tier == EvidenceTier.TRANSFERABLE_SKILL:
                skill_tier_scores.append(0.60)
            else:
                skill_tier_scores.append(0.0)
        c2_raw = round(max(1.0, min(10.0, 1.0 + 9.0 * (sum(skill_tier_scores) / len(skill_tier_scores)))), 2)
        matched_skills = [
            m.requirement.statement
            for m in skill_req_mappings
            if m.evidence_tier != EvidenceTier.CONFIRMED_GAP
        ]
        req_skill_count = len(skill_req_mappings)
    else:
        req_skill_count = len(parsed_jd.required_skills)
        matched_skills = [
            s
            for s in parsed_jd.required_skills
            if s not in evidence_map.excluded_unsupported_skills
        ]
        c2_raw = 7.0 if len(evidence_map.supported_skills_selected) >= 6 else 5.5

    # 3. Scope, deliverables and experience depth (default 20%)
    scope_mappings = [
        m
        for m in evidence_map.mappings
        if m.requirement.statement.startswith(("Deliverable:", "Experience expectation:"))
        or not m.requirement.statement.startswith(("Required skill/tool:", "Preferred skill/tool:", "Optional skill/tool:"))
    ]
    c3_raw = _score_bucket([_TIER_WEIGHTS[m.evidence_tier] for m in scope_mappings], default_score=6.8)
    c3_ev = [ref.record_id for m in scope_mappings for ref in m.evidence][:8]

    # 4. Arrangement, engagement and location (default 15%)
    c4_raw, c4_note = _score_arrangement_and_location(parsed_jd, profile)

    # 5. Preferred requirements and company/role fit (default 10%) — ZERO prestige points
    pref_score = _score_bucket([_TIER_WEIGHTS[m.evidence_tier] for m in preferred_mappings], default_score=7.0)
    verified_fact_count = len(company_dossier.verified_facts)
    company_bonus = min(1.0, verified_fact_count * 0.25) if verified_fact_count > 0 else 0.0
    c5_raw = round(max(1.0, min(10.0, pref_score + company_bonus - (0.5 if verified_fact_count > 0 and pref_score > 9.0 else 0.0))), 2)

    criteria = [
        CriterionScore(
            criterion_id="essential_role_fit",
            name="Essential Requirements & Role Fit",
            weight=weights.essential_role_fit,
            raw_score=c1_raw,
            weighted_contribution=round(weights.essential_role_fit * c1_raw, 3),
            rationale=(
                f"{sum(1 for m in essential_mappings if m.evidence_tier in (EvidenceTier.DIRECT_EXPERIENCE, EvidenceTier.SUPPORTING_PROJECT))} "
                f"of {len(essential_mappings)} essential items backed by direct employment or project evidence."
            ),
            evidence_ids=c1_ev,
        ),
        CriterionScore(
            criterion_id="skills_tools",
            name="Skills & Tools",
            weight=weights.skills_tools,
            raw_score=c2_raw,
            weighted_contribution=round(weights.skills_tools * c2_raw, 3),
            rationale=(
                f"{len(matched_skills)}/{req_skill_count or len(evidence_map.supported_skills_selected)} "
                "skill requirements match approved profile inventory."
            ),
            evidence_ids=evidence_map.supported_skills_selected[:8],
        ),
        CriterionScore(
            criterion_id="scope_experience",
            name="Scope, Deliverables & Experience Depth",
            weight=weights.scope_experience,
            raw_score=c3_raw,
            weighted_contribution=round(weights.scope_experience * c3_raw, 3),
            rationale="Evaluates scope, deliverables, and experience depth against verified career records.",
            evidence_ids=c3_ev,
        ),
        CriterionScore(
            criterion_id="arrangement_location",
            name="Arrangement, Engagement & Location",
            weight=weights.arrangement_location,
            raw_score=c4_raw,
            weighted_contribution=round(weights.arrangement_location * c4_raw, 3),
            rationale=c4_note,
            evidence_ids=[],
        ),
        CriterionScore(
            criterion_id="preferred_company_fit",
            name="Preferred Requirements & Company/Role Fit",
            weight=weights.preferred_company_fit,
            raw_score=c5_raw,
            weighted_contribution=round(weights.preferred_company_fit * c5_raw, 3),
            rationale=(
                f"Evaluated across {len(preferred_mappings)} preferred items and {verified_fact_count} "
                f"source-verified company facts (0 points for prestige or {len(company_dossier.assumptions)} assumptions)."
            ),
            evidence_ids=[],
        ),
    ]

    unpenalized = round(max(1.0, min(10.0, sum(c.weighted_contribution for c in criteria))), 1)

    # Hard essential confirmed gap cap at 7.5 (missing_evidence never triggers this cap)
    hard_gaps = [
        m.requirement.statement
        for m in essential_mappings
        if m.requirement.hard_requirement and m.evidence_tier == EvidenceTier.CONFIRMED_GAP
    ]
    hard_gap_cap = bool(hard_gaps)
    final_score = min(unpenalized, HARD_GAP_SCORE_CAP) if hard_gap_cap else unpenalized
    final_score = round(max(1.0, min(10.0, final_score)), 1)

    gate_passed = (final_score >= min_threshold) and (eligibility == OpportunityEligibility.ELIGIBLE)

    if eligibility == OpportunityEligibility.EXCLUDED:
        recommendation = RecommendationStatus.DO_NOT_PURSUE
    elif eligibility == OpportunityEligibility.CLARIFY_FIRST:
        recommendation = RecommendationStatus.CLARIFY_FIRST
    elif gate_passed:
        recommendation = RecommendationStatus.PURSUE
    else:
        recommendation = RecommendationStatus.HOLD

    strengths = [
        f"{m.requirement.statement} ({m.evidence_tier.value}: {', '.join(r.label for r in m.evidence[:2])})"
        for m in evidence_map.mappings
        if m.evidence_tier in (EvidenceTier.DIRECT_EXPERIENCE, EvidenceTier.SUPPORTING_PROJECT)
    ][:6]
    missing_evidence = [
        m.requirement.statement
        for m in evidence_map.mappings
        if m.evidence_tier == EvidenceTier.MISSING_EVIDENCE
    ]
    confirmed_gaps = [
        m.requirement.statement
        for m in evidence_map.mappings
        if m.evidence_tier == EvidenceTier.CONFIRMED_GAP
    ]
    questions = [*ambig_items]
    for m in evidence_map.mappings:
        if m.clarification_needed and m.clarification_needed not in questions:
            questions.append(m.clarification_needed)

    risks: list[str] = []
    if excl_matches:
        risks.extend(excl_matches)
    if hard_gaps:
        risks.append(f"Confirmed hard requirement gaps capped score at {HARD_GAP_SCORE_CAP}: {', '.join(hard_gaps)}")
    if company_dossier.assumptions:
        risks.append(f"{len(company_dossier.assumptions)} unverified company assumptions documented separately.")
    if parsed_jd.missing_or_ambiguous:
        risks.extend(parsed_jd.missing_or_ambiguous)

    bank_variants = inspect_resume_bank_readonly(paths) if gate_passed else []

    reasoning_summary = (
        f"Competitiveness scored {final_score}/10.0 (threshold {min_threshold:.1f}; unpenalized {unpenalized}/10.0"
        f"{f', capped at {HARD_GAP_SCORE_CAP} due to hard confirmed gap' if hard_gap_cap else ''}); "
        f"opportunity eligibility is '{eligibility.value}'. "
        f"Resume-generation gate (>= {min_threshold:.1f} and eligible): {'PASSED' if gate_passed else 'BLOCKED'}."
    )

    scorecard = OpportunityScorecard(
        slug=slug,
        target_role_evaluated=evidence_map.target_role_evaluated,
        matched_role_title=role_match.canonical_role if role_match.is_target_role else "",
        role_priority_tier=role_match.priority_tier,
        role_match_source=role_match.match_source,
        matched_role_candidates=role_match.candidate_titles,
        competitiveness_score=final_score,
        min_threshold=min_threshold,
        unpenalized_weighted_score=unpenalized,
        hard_gap_cap_applied=hard_gap_cap,
        hard_gap_reasons=hard_gaps,
        criteria=criteria,
        opportunity_eligibility=eligibility,
        eligibility_reasons=elig_reasons,
        excluded_preference_matches=excl_matches,
        ambiguous_constraints=ambig_items,
        pending_conditions=pending_questions,
        conditions_review=conditions_review,
        resolved_conditions=resolved_decisions,
        gate_passed=gate_passed,
        recommendation=recommendation,
        strengths=strengths,
        missing_evidence_items=missing_evidence,
        confirmed_gaps=confirmed_gaps,
        risks=risks,
        clarifying_questions=questions,
        matching_resume_bank_variants=bank_variants,
        reasoning_summary=reasoning_summary,
    )

    if persist:
        save_application_yaml(paths, slug, "evidence_map.yaml", evidence_map)
        save_application_yaml(paths, slug, "score.yaml", scorecard)
        save_application_text(paths, slug, "gaps.md", _render_gaps_md(scorecard, company_dossier))
        save_application_text(paths, slug, "assessment.md", _render_assessment_md(parsed_jd, scorecard, company_dossier))

    return scorecard, evidence_map


def record_eligibility_answer(
    paths: WorkspacePaths,
    *,
    slug: str,
    answer: str,
    condition_key: str = CONSOLIDATED_DECISION_KEY,
    notes: str = "",
    save_global: bool = False,
) -> tuple[OpportunityEligibilityDecisions, OpportunityScorecard]:
    """Record a consolidated opportunity decision (never mutating global preferences unless requested)."""
    parsed_raw = read_yaml(paths.application_file(slug, "jd_parsed.yaml"), None)
    if not parsed_raw:
        raise FileNotFoundError(f"Missing jd_parsed.yaml for slug '{slug}'")
    parsed_jd = ParsedJobDescription.model_validate(parsed_raw)
    jd_path = paths.application_file(slug, "jd.md")
    raw_jd = jd_path.read_text(encoding="utf-8") if jd_path.exists() else ""

    company_raw = read_yaml(paths.application_file(slug, "company.yaml"), None)
    dossier = CompanyResearchDossier.model_validate(company_raw) if company_raw else None
    profile = load_career_profile(paths)

    response_type = normalize_clarification_answer(answer)
    conditions = identify_condition_questions(parsed_jd, profile)
    reviewed_keys = [c.condition_key for c in conditions if c.status != "explicitly_stated"]

    if condition_key != CONSOLIDATED_DECISION_KEY:
        matched_q = next((c for c in conditions if c.condition_key == condition_key), None)
        if matched_q is None:
            valid_keys = ", ".join(reviewed_keys) or "none"
            raise ValueError(
                f"Condition '{condition_key}' is not active for '{slug}'. Active keys: {valid_keys}"
            )
        label = matched_q.condition_label
        jd_summary = matched_q.jd_state
        cat = matched_q.category
    else:
        label = "Opportunity Conditions to Review"
        jd_summary = "; ".join(f"[{c.status}] {c.condition_label}: {c.jd_state}" for c in conditions)
        cat = "consolidated"

    existing = load_eligibility_decisions(paths, slug)
    prev = next((d for d in existing.decisions if d.condition_key == condition_key), None)
    scope: str = "global_preference" if save_global else "opportunity"

    is_duplicate = (
        prev is not None
        and prev.response == response_type
        and prev.notes.strip() == notes.strip()
        and prev.scope == scope
        and prev.reviewed_condition_keys == reviewed_keys
    )
    if not is_duplicate:
        new_dec = OpportunityConditionDecision(
            condition_key=condition_key,
            category=cat,
            condition_label=label,
            jd_state=jd_summary,
            question_asked=CONSOLIDATED_QUESTION,
            response=response_type,
            raw_answer=answer.strip(),
            notes=notes.strip(),
            reviewed_condition_keys=reviewed_keys,
            scope=scope,  # type: ignore[arg-type]
        )
        updated_decisions = [d for d in existing.decisions if d.condition_key != condition_key]
        updated_decisions.append(new_dec)
        existing.decisions = updated_decisions
        existing.audit_trail.append(
            EligibilityAuditEntry(
                condition_key=condition_key,
                response=response_type,
                raw_answer=answer.strip(),
                notes=notes.strip(),
                scope=scope,  # type: ignore[arg-type]
            )
        )
        save_application_yaml(paths, slug, "eligibility_decisions.yaml", existing)

    if save_global:
        if response_type not in (ClarificationResponseType.YES, ClarificationResponseType.NO):
            raise ValueError("Global preferences can only be saved for definitive 'Yes, proceed' or 'No, skip' answers.")
        if profile.preferences is None:
            raise ValueError("Career profile preferences not initialized.")
        target_keys = reviewed_keys if condition_key == CONSOLIDATED_DECISION_KEY else [condition_key]
        for k in target_keys:
            profile.preferences.confirmed_condition_preferences[k] = response_type.value
        save_career_profile(paths, profile)
        append_audit_entry(
            paths,
            {
                "action": "confirm_global_condition_preference",
                "condition_key": condition_key,
                "applied_keys": target_keys,
                "response": response_type.value,
                "source_slug": slug,
                "notes": notes.strip(),
            },
        )

    scorecard, _ = score_opportunity(
        paths,
        slug=slug,
        parsed_jd=parsed_jd,
        raw_jd_text=raw_jd,
        profile=profile,
        dossier=dossier,
        persist=True,
        decisions=existing,
    )
    return existing, scorecard


def _render_gaps_md(card: OpportunityScorecard, dossier: CompanyResearchDossier) -> str:
    lines = [
        f"# Gaps & Clarifications — `{card.slug}`",
        "",
        "## Confirmed Gaps (Outside Verified Profile)",
        *([f"- {g}" for g in card.confirmed_gaps] or ["- None identified."]),
        "",
        "## Missing Evidence (Requires Verification — Not Counted as Confirmed Gap)",
        *([f"- {m}" for m in card.missing_evidence_items] or ["- None."]),
        "",
        "## Clarifying Questions & Ambiguities",
        *([f"- {q}" for q in card.clarifying_questions] or ["- None."]),
        "",
        "## Opportunity Condition Decisions",
        *(
            [
                f"- `{d.condition_key}` ({d.condition_label}): **{d.response.value}**"
                + (f" — {d.notes}" if d.notes else "")
                for d in card.resolved_conditions
            ]
            or ["- None recorded yet."]
        ),
        "",
        "## Unverified Company Unknowns & Assumptions",
        *([f"- Unknown: {u}" for u in dossier.unknowns] or []),
        *([f"- Assumption ({a.category}): {a.statement}" for a in dossier.assumptions] or []),
    ]
    return "\n".join(lines).strip() + "\n"


def _render_assessment_md(
    parsed_jd: ParsedJobDescription,
    card: OpportunityScorecard,
    dossier: CompanyResearchDossier,
) -> str:
    lines = [
        f"# Opportunity Assessment — {parsed_jd.role_title or card.slug}",
        "",
        f"- **Company:** {dossier.company_name}",
        f"- **Target Role Evaluated:** {card.target_role_evaluated}",
        *(
            [
                f"- **Role Taxonomy Match:** {card.matched_role_title}"
                + (f" (Priority {card.role_priority_tier})" if card.role_priority_tier else "")
                + (f" via `{card.role_match_source}`" if card.role_match_source else "")
            ]
            if card.matched_role_title
            else []
        ),
        f"- **Competitiveness Score:** **{card.competitiveness_score} / 10.0** (threshold: {card.min_threshold:.1f})"
        + (
            f" *(capped at {HARD_GAP_SCORE_CAP} from {card.unpenalized_weighted_score} due to hard confirmed gap)*"
            if card.hard_gap_cap_applied
            else ""
        ),
        f"- **Opportunity Eligibility:** `{card.opportunity_eligibility.value}`",
        f"- **Resume-Generation Gate (`>= {card.min_threshold:.1f}` & `eligible`):** **{'PASSED' if card.gate_passed else 'BLOCKED'}**",
        f"- **Recommendation:** `{card.recommendation.value}`",
        *(
            [
                "",
                f"## {card.conditions_review.title}",
                *[
                    f"- **[{c.status}] {c.condition_label}:** {c.jd_state}"
                    for c in card.conditions_review.conditions
                ],
                "",
                f"**{card.conditions_review.question}**",
                "1. **Yes, proceed.** – Accepts listed conditions/uncertainties and allows eligibility evaluation to continue.",
                "2. **No, skip.** – Marks this opportunity as excluded.",
                "3. **I need more information.** – Retains a pending state and records your notes.",
            ]
            if card.conditions_review is not None
            else []
        ),
        "",
        "## Score Breakdown",
        "| Criterion | Weight | Raw (1–10) | Contribution | Rationale |",
        "| :--- | :---: | :---: | :---: | :--- |",
        *[
            f"| {c.name} | {int(c.weight * 100)}% | {c.raw_score} | {c.weighted_contribution} | {c.rationale} |"
            for c in card.criteria
        ],
        "",
        "## Verified Strengths & Supporting Evidence",
        *([f"- {s}" for s in card.strengths] or ["- None matched strongly."]),
        "",
        "## Eligibility & Risk Notes",
        *([f"- {r}" for r in card.risks] or ["- No major risks flagged."]),
        "",
        "## Resume Bank Check (Read-Only)",
        *(
            [f"- `{v}`" for v in card.matching_resume_bank_variants]
            if card.matching_resume_bank_variants
            else ["- No existing tailored Resume Bank variants matched (generate independently from verified profile after approval)."]
        ),
    ]
    return "\n".join(lines).strip() + "\n"
