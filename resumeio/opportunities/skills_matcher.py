"""Profession-agnostic skill selection and evidence tier mapping."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from resumeio.opportunities.jd_intake import CROSS_PROFESSION_SKILLS
from resumeio.opportunities.schemas import (
    EvidenceMapReport,
    EvidenceReference,
    EvidenceTier,
    ParsedJobDescription,
    RequirementEvidenceMapping,
    RequirementItem,
    RequirementPriority,
    RequirementSourceKind,
)
from resumeio.opportunities.taxonomy import match_opportunity_role
from resumeio.schemas import CareerProfile, FactStatus, SkillRecord

DEFAULT_MAX_SELECTED_SKILLS = 15

_ELIGIBLE_FACT_STATUSES = frozenset(
    {FactStatus.VERIFIED, FactStatus.USER_PROVIDED_UNVERIFIED}
)

_STOP = frozenset(
    {
        "and",
        "the",
        "for",
        "with",
        "from",
        "into",
        "that",
        "this",
        "your",
        "will",
        "work",
        "team",
        "across",
        "using",
        "use",
        "only",
        "need",
        "build",
        "role",
        "ability",
        "skills",
        "strong",
        "good",
        "experience",
        "including",
        "support",
    }
)

_SENIOR_TITLE_RE = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|director|head\s+of|vp\s+of|lead\s+manager|architect)\b",
    re.I,
)
_YEARS_RE = re.compile(r"\b(\d+)\s*\+?\s*(?:-\s*(\d+))?\s*years?\b", re.I)
_DEALBREAKER_TERMS = re.compile(
    r"\b(?:full[\s-]?time|permanent|on[\s-]?site|onsite|relocat(?:e|ion)|internship|intern)\b",
    re.I,
)
_HARD_REQ_PHRASES = re.compile(
    r"\b(?:must|required|mandatory|minimum|at least|essential|strictly)\b",
    re.I,
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _extract_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in _STOP}


def _match_skills_in_text(text: str, profile: CareerProfile | None = None) -> list[str]:
    lowered = text.lower()
    matched: list[str] = []
    candidates: dict[str, tuple[str, ...]] = dict(CROSS_PROFESSION_SKILLS)
    if profile is not None:
        for sk in profile.skills:
            if sk.fact_status in _ELIGIBLE_FACT_STATUSES and sk.name not in candidates:
                candidates[sk.name] = tuple(a.lower() for a in sk.aliases)

    for name, aliases in candidates.items():
        phrases = [name.lower(), *aliases]
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", lowered)
            for p in phrases
            if p
        ):
            if name not in matched:
                matched.append(name)
    return matched


@dataclass(frozen=True)
class ProjectEvidenceMatch:
    """Internal Project Fact Bank match supporting opportunity scoring/skills."""

    project_id: str
    project_name: str
    project_type: str
    matched_terms: list[str]
    relevance_score: float


@dataclass(frozen=True)
class SelectedSkill:
    """Single selected skill or tool backed by CareerProfile evidence."""

    skill_id: str
    name: str
    kind: str
    category: str
    depth: str
    fact_status: str
    relevance_score: float
    matched_terms: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SkillSelectionResult:
    """Role-specific skills selection bundle."""

    target_role: str
    selected: list[SelectedSkill]
    excluded_unsupported_terms: list[str]
    supporting_projects: list[ProjectEvidenceMatch]

    @property
    def selected_names(self) -> list[str]:
        return [item.name for item in self.selected]


_MONTH_INDEX = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _parse_year_month(text: str, *, default_month: int, current_date: date) -> int | None:
    low = (text or "").strip().lower()
    if "present" in low or "current" in low:
        return current_date.year * 12 + current_date.month
    years = re.findall(r"\b(19\d{2}|20\d{2})\b", low)
    if not years:
        return None
    year = int(years[-1])
    month = default_month
    for tok in re.findall(r"[a-z]+", low):
        if tok in _MONTH_INDEX:
            month = _MONTH_INDEX[tok]
            break
    return year * 12 + month


def estimate_experience_years(profile: CareerProfile) -> float | None:
    """Compute non-overlapping professional years from preferences or verified employment dates."""
    if profile.preferences and profile.preferences.experience_years is not None:
        return profile.preferences.experience_years

    roles = [r for r in profile.fact_bank.roles if r.fact_status in _ELIGIBLE_FACT_STATUSES]
    if not roles:
        if profile.preferences and profile.preferences.career_stage in ("student", "fresh_graduate", "intern"):
            return 0.0
        return None

    today = date.today()
    intervals: list[tuple[int, int]] = []
    for role in roles:
        start_idx = _parse_year_month(role.start_date, default_month=1, current_date=today)
        if start_idx is None:
            continue
        if role.is_current:
            end_idx = today.year * 12 + today.month
        else:
            end_idx = _parse_year_month(role.end_date, default_month=12, current_date=today)
            if end_idx is None:
                end_idx = start_idx + 5
        intervals.append((min(start_idx, end_idx), max(start_idx, end_idx)))

    if not intervals:
        return None

    # Merge overlapping intervals so concurrent roles are never double-counted
    intervals.sort()
    merged: list[tuple[int, int]] = [intervals[0]]
    for s, e in intervals[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e + 1:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))

    total_months = sum((e - s + 1) for s, e in merged)
    return round(total_months / 12.0, 1)


def _evidence_for_skill(
    skill: SkillRecord,
    profile: CareerProfile,
) -> tuple[list[str], int, int]:
    terms = [skill.name.lower(), *(a.lower() for a in skill.aliases)]
    terms.extend(CROSS_PROFESSION_SKILLS.get(skill.name, ()))
    unique_terms = [t for t in dict.fromkeys(terms) if len(t) >= 2]

    emp_ids: list[str] = []
    for ach in profile.fact_bank.achievements:
        if ach.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        haystack = " ".join([ach.description, ach.original_information, *ach.skills_involved]).lower()
        if any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", haystack) for t in unique_terms):
            emp_ids.append(ach.id)

    for fl in profile.freelance_experience:
        if fl.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        if any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", fl.summary.lower()) for t in unique_terms):
            emp_ids.append(fl.id)

    proj_ids: list[str] = []
    for proj in profile.project_bank.projects:
        if proj.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        haystack = " ".join(
            [proj.name, proj.description, proj.action, proj.result, *proj.technologies, *proj.outcomes]
        ).lower()
        if any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", haystack) for t in unique_terms):
            proj_ids.append(proj.id)

    evidence = [*emp_ids, *proj_ids]
    if not evidence:
        evidence = [skill.id]
    return evidence, len(emp_ids), len(proj_ids)


def retrieve_relevant_projects(
    job_description: str,
    profile: CareerProfile,
    *,
    target_role: str = "",
) -> list[ProjectEvidenceMatch]:
    """Query Project Fact Bank for opportunity scoring and evidence support."""
    jd_norm = _normalize(f"{target_role} {job_description}")
    jd_tokens = _extract_tokens(jd_norm)
    matches: list[ProjectEvidenceMatch] = []

    for proj in profile.project_bank.projects:
        if proj.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        proj_text = _normalize(
            " ".join([proj.name, proj.description, *proj.technologies, *proj.outcomes])
        )
        proj_tokens = _extract_tokens(proj_text)
        overlap = sorted(jd_tokens & proj_tokens)
        if not overlap:
            continue
        score = round(len(overlap) * 1.0 + (0.5 if proj.outcomes else 0.0), 2)
        matches.append(
            ProjectEvidenceMatch(
                project_id=proj.id,
                project_name=proj.name,
                project_type=proj.project_type.value,
                matched_terms=overlap[:8],
                relevance_score=score,
            )
        )

    matches.sort(key=lambda m: (-m.relevance_score, m.project_name))
    return matches


def select_role_skills(
    profile: CareerProfile,
    *,
    target_role: str,
    job_description: str = "",
    max_skills: int | None = None,
) -> SkillSelectionResult:
    """Select verified skills/tools relevant to the target role and JD without inventing claims."""
    limit = max_skills or (
        profile.preferences.resume_format.max_skills
        if profile.preferences
        else DEFAULT_MAX_SELECTED_SKILLS
    )
    approved_skills = [
        s for s in profile.skills if s.fact_status in _ELIGIBLE_FACT_STATUSES
    ]
    jd_norm = _normalize(f"{target_role} {job_description}")
    jd_tokens = _extract_tokens(jd_norm)

    # Detect JD skills not present in user's approved skills
    known_flat = " | ".join(
        term.lower() for s in approved_skills for term in [s.name, *s.aliases]
    )
    jd_mentioned = _match_skills_in_text(job_description, profile)
    unsupported = [
        term
        for term in jd_mentioned
        if not re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", known_flat)
    ]

    supporting_projects = retrieve_relevant_projects(
        job_description, profile, target_role=target_role
    )

    scored: list[SelectedSkill] = []
    for sk in approved_skills:
        phrases = [sk.name.lower(), *(a.lower() for a in sk.aliases)]
        phrases.extend(CROSS_PROFESSION_SKILLS.get(sk.name, ()))
        matched_terms = [
            p
            for p in dict.fromkeys(phrases)
            if p and re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", jd_norm)
        ]
        ev_ids, emp_count, proj_count = _evidence_for_skill(sk, profile)
        skill_tokens = _extract_tokens(f"{sk.name} {sk.category}")
        tok_overlap = len(jd_tokens & skill_tokens)

        score = (
            len(matched_terms) * 3.0
            + tok_overlap * 1.2
            + min(emp_count, 3) * 1.1
            + min(proj_count, 2) * 0.6
            + (0.4 if sk.fact_status == FactStatus.VERIFIED else 0.1)
        )
        scored.append(
            SelectedSkill(
                skill_id=sk.id,
                name=sk.name,
                kind=sk.kind,
                category=sk.category,
                depth=sk.depth.value,
                fact_status=sk.fact_status.value,
                relevance_score=round(score, 2),
                matched_terms=matched_terms[:5],
                evidence_ids=ev_ids[:6],
            )
        )

    scored.sort(key=lambda s: (-s.relevance_score, s.name))
    return SkillSelectionResult(
        target_role=target_role,
        selected=scored[:limit],
        excluded_unsupported_terms=unsupported,
        supporting_projects=supporting_projects,
    )


def extract_categorized_requirements(
    parsed_jd: ParsedJobDescription,
    raw_jd_text: str,
    profile: CareerProfile | None = None,
) -> list[RequirementItem]:
    """Categorize JD requirements into essential/preferred/optional and explicit/implied."""
    items: list[RequirementItem] = []
    seen_statements: set[str] = set()

    def add_req(
        statement: str,
        *,
        priority: RequirementPriority,
        source_kind: RequirementSourceKind,
        hard: bool = False,
        dealbreaker: bool = False,
        dealbreaker_reason: str = "",
    ) -> None:
        clean = statement.strip()
        key = clean.lower()
        if not clean or key in seen_statements:
            return
        seen_statements.add(key)
        is_hard = hard or bool(_HARD_REQ_PHRASES.search(clean))
        is_db = dealbreaker or bool(_DEALBREAKER_TERMS.search(clean))
        db_reason = dealbreaker_reason
        if is_db and not db_reason:
            m = _DEALBREAKER_TERMS.search(clean)
            if m:
                db_reason = f"Condition check: '{m.group(0)}'"
        items.append(
            RequirementItem(
                req_id=f"req_{len(items) + 1:02d}",
                statement=clean,
                priority=priority,
                source_kind=source_kind,
                hard_requirement=is_hard,
                potential_dealbreaker=is_db,
                dealbreaker_reason=db_reason,
                extracted_keywords=_match_skills_in_text(clean, profile),
            )
        )

    for resp in parsed_jd.responsibilities:
        add_req(
            resp,
            priority=RequirementPriority.ESSENTIAL,
            source_kind=RequirementSourceKind.EXPLICIT,
            hard=True,
        )

    for deliv in parsed_jd.deliverables:
        add_req(
            f"Deliverable: {deliv}",
            priority=RequirementPriority.ESSENTIAL,
            source_kind=RequirementSourceKind.EXPLICIT,
            hard=True,
        )

    for skill in parsed_jd.required_skills:
        add_req(
            f"Required skill/tool: {skill}",
            priority=RequirementPriority.ESSENTIAL,
            source_kind=RequirementSourceKind.EXPLICIT,
            hard=True,
        )

    for skill in parsed_jd.preferred_skills:
        add_req(
            f"Preferred skill/tool: {skill}",
            priority=RequirementPriority.PREFERRED,
            source_kind=RequirementSourceKind.EXPLICIT,
            hard=False,
        )

    for skill in parsed_jd.optional_skills:
        add_req(
            f"Optional skill/tool: {skill}",
            priority=RequirementPriority.OPTIONAL,
            source_kind=RequirementSourceKind.EXPLICIT,
            hard=False,
        )

    if parsed_jd.experience_expectations:
        add_req(
            f"Experience expectation: {parsed_jd.experience_expectations}",
            priority=RequirementPriority.ESSENTIAL,
            source_kind=RequirementSourceKind.EXPLICIT,
            hard=True,
        )

    if parsed_jd.engagement_type.value in ("freelance", "independent_contract", "project_based", "retainer"):
        add_req(
            "Self-directed client communication, scoping, and independent milestone delivery",
            priority=RequirementPriority.ESSENTIAL,
            source_kind=RequirementSourceKind.IMPLIED,
            hard=False,
        )

    if not items and raw_jd_text.strip():
        for skill in _match_skills_in_text(raw_jd_text, profile):
            add_req(
                f"Required skill/tool: {skill}",
                priority=RequirementPriority.ESSENTIAL,
                source_kind=RequirementSourceKind.EXPLICIT,
                hard=True,
            )

    return items


def _find_evidence_for_requirement(
    req: RequirementItem,
    profile: CareerProfile,
) -> tuple[EvidenceTier, list[EvidenceReference], str, str]:
    """Map a single requirement honestly without inferring proficiency or treating missing evidence as a gap."""
    excluded_terms = {t.lower() for t in (profile.preferences.excluded_terms if profile.preferences else [])}

    # 1. Dynamic Experience / Seniority check
    if req.statement.startswith("Experience expectation:"):
        years_match = _YEARS_RE.search(req.statement)
        est_years = estimate_experience_years(profile)
        is_senior_jd = bool(_SENIOR_TITLE_RE.search(req.statement))
        user_stage = profile.preferences.career_stage if profile.preferences else ""

        if years_match and est_years is not None:
            min_req_years = float(years_match.group(1))
            if est_years + 0.5 < min_req_years:
                return (
                    EvidenceTier.CONFIRMED_GAP,
                    [],
                    f"Estimated verified experience (~{est_years} years) is below the JD requirement ({int(min_req_years)}+ years).",
                    "",
                )
            return (
                EvidenceTier.DIRECT_EXPERIENCE,
                [
                    EvidenceReference(
                        source_kind="employment_role",
                        record_id=r.id,
                        label=f"{r.title} @ {r.company}",
                        excerpt=f"{r.start_date} – {r.end_date}",
                    )
                    for r in profile.fact_bank.roles[:3]
                    if r.fact_status in _ELIGIBLE_FACT_STATUSES
                ],
                f"Estimated verified experience (~{est_years} years) aligns with {int(min_req_years)}+ years requirement.",
                "",
            )
        if is_senior_jd and user_stage in ("student", "fresh_graduate", "intern"):
            return (
                EvidenceTier.CONFIRMED_GAP,
                [],
                f"Career stage '{user_stage}' does not meet senior/staff level expectation.",
                "",
            )
        if est_years is None:
            return (
                EvidenceTier.MISSING_EVIDENCE,
                [],
                "Experience duration not yet established in profile; add role dates or years of experience.",
                f"Confirm your total relevant years of experience for: {req.statement}",
            )

    # 2. Match skills and check profile records
    req_skills = req.extracted_keywords or _match_skills_in_text(req.statement, profile)
    eligible_skills = [s for s in profile.skills if s.fact_status in _ELIGIBLE_FACT_STATUSES]
    known_skill_by_lower: dict[str, SkillRecord] = {}
    for sk in eligible_skills:
        known_skill_by_lower[sk.name.lower()] = sk
        for al in sk.aliases:
            known_skill_by_lower[al.lower()] = sk

    for kw in req_skills:
        kw_low = kw.lower()
        if kw_low in excluded_terms and kw_low not in known_skill_by_lower:
            return (
                EvidenceTier.CONFIRMED_GAP,
                [],
                f"Confirmed gap: '{kw}' is in excluded_terms and absent from approved skills.",
                "",
            )

    req_tokens = _extract_tokens(req.statement)
    search_phrases = [kw.lower() for kw in req_skills]
    for kw in req_skills:
        search_phrases.extend(CROSS_PROFESSION_SKILLS.get(kw, ()))

    evidence_refs: list[EvidenceReference] = []
    has_direct_emp = False
    has_project = False
    has_skill_or_edu = False

    role_lookup = {r.id: r for r in profile.fact_bank.roles if r.fact_status in _ELIGIBLE_FACT_STATUSES}
    for ach in profile.fact_bank.achievements:
        if ach.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        hay = " ".join([ach.description, ach.original_information, *ach.skills_involved]).lower()
        phrase_hit = any(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", hay) for p in search_phrases if p)
        token_hits = len(req_tokens & _extract_tokens(hay))
        if phrase_hit or token_hits >= 2:
            role = role_lookup.get(ach.role_id)
            role_label = f"{role.title} @ {role.company}" if role else ach.role_id
            evidence_refs.append(
                EvidenceReference(
                    source_kind="achievement",
                    record_id=ach.id,
                    label=role_label,
                    excerpt=ach.description[:180],
                )
            )
            has_direct_emp = True

    for role in role_lookup.values():
        hay = " ".join([role.title, role.summary, *role.stack]).lower()
        phrase_hit = any(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", hay) for p in search_phrases if p)
        token_hits = len(req_tokens & _extract_tokens(hay))
        if phrase_hit or token_hits >= 2:
            evidence_refs.append(
                EvidenceReference(
                    source_kind="employment_role",
                    record_id=role.id,
                    label=f"{role.title} @ {role.company}",
                    excerpt=role.summary[:180],
                )
            )
            has_direct_emp = True

    for fl in profile.freelance_experience:
        if fl.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        hay = f"{fl.title} {fl.summary} {' '.join(fl.highlights)}".lower()
        if any(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", hay) for p in search_phrases if p) or len(req_tokens & _extract_tokens(hay)) >= 2:
            evidence_refs.append(
                EvidenceReference(
                    source_kind="freelance",
                    record_id=fl.id,
                    label=f"{fl.title} ({fl.client_or_context})",
                    excerpt=fl.summary[:180],
                )
            )
            has_direct_emp = True

    for proj in profile.project_bank.projects:
        if proj.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        hay = " ".join([proj.name, proj.description, *proj.technologies, *proj.outcomes]).lower()
        phrase_hit = any(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", hay) for p in search_phrases if p)
        token_hits = len(req_tokens & _extract_tokens(hay))
        if phrase_hit or token_hits >= 2:
            evidence_refs.append(
                EvidenceReference(
                    source_kind="project_internal",
                    record_id=proj.id,
                    label=f"Project: {proj.name}",
                    excerpt=proj.description[:180],
                    project_classification=proj.project_type.value,
                )
            )
            has_project = True

    for kw in req_skills:
        sk = known_skill_by_lower.get(kw.lower())
        if sk is not None:
            evidence_refs.append(
                EvidenceReference(
                    source_kind="skill",
                    record_id=sk.id,
                    label=f"Skill ({sk.kind}, {sk.fact_status.value}): {sk.name}",
                    excerpt=f"Category: {sk.category}; proficiency={sk.depth.value}",
                )
            )
            has_skill_or_edu = True

    for edu in profile.education:
        if edu.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        hay = f"{edu.degree} {edu.field_of_study} {edu.institution}".lower()
        if len(req_tokens & _extract_tokens(hay)) >= 1 and any(
            k in req.statement.lower() for k in ("degree", "bachelor", "master", "phd", "diploma", "computer", "design", "marketing", "analytics", "statistics")
        ):
            evidence_refs.append(
                EvidenceReference(
                    source_kind="education",
                    record_id=edu.id,
                    label=f"{edu.degree} — {edu.institution}",
                )
            )
            has_skill_or_edu = True

    for cert in profile.certifications:
        if cert.fact_status not in _ELIGIBLE_FACT_STATUSES:
            continue
        hay = f"{cert.name} {cert.issuer}".lower()
        if len(req_tokens & _extract_tokens(hay)) >= 1:
            evidence_refs.append(
                EvidenceReference(
                    source_kind="certification",
                    record_id=cert.id,
                    label=f"{cert.name} ({cert.issuer})",
                )
            )
            has_skill_or_edu = True

    if has_direct_emp:
        return (
            EvidenceTier.DIRECT_EXPERIENCE,
            evidence_refs[:6],
            "Backed by verified employment or independent freelance achievement(s).",
            "",
        )
    if has_project:
        return (
            EvidenceTier.SUPPORTING_PROJECT,
            evidence_refs[:6],
            "Backed by independent Project Fact Bank evidence (distinct from employment).",
            "",
        )
    if has_skill_or_edu:
        return (
            EvidenceTier.TRANSFERABLE_SKILL,
            evidence_refs[:6],
            "Present in skills/education/certifications without a specific linked work achievement yet.",
            f"Confirm specific work examples or outcomes demonstrating: {req.statement}",
        )

    # Explicit missing required concrete skill when user already maintains a populated skill bank -> Confirmed Gap
    if (
        req.statement.startswith("Required skill/tool:")
        and req_skills
        and len(eligible_skills) >= 3
        and not any(kw.lower() in known_skill_by_lower for kw in req_skills)
    ):
        return (
            EvidenceTier.CONFIRMED_GAP,
            [],
            f"Confirmed gap: required skill/tool '{', '.join(req_skills)}' is not in your verified skills or experience.",
            "",
        )

    return (
        EvidenceTier.MISSING_EVIDENCE,
        [],
        "No logged evidence in your profile yet; confirm whether unlogged experience supports this requirement.",
        f"Do you have verified examples or experience for: {req.statement}?",
    )


def build_evidence_map(
    *,
    slug: str,
    parsed_jd: ParsedJobDescription,
    raw_jd_text: str,
    profile: CareerProfile,
    target_role: str | None = None,
) -> EvidenceMapReport:
    """Analyze JD requirements and map them against verified profile records."""
    resolved_role = (
        target_role
        or parsed_jd.role_title
        or (profile.preferences.target_roles[0] if profile.preferences and profile.preferences.target_roles else "Target Role")
    )
    role_match = match_opportunity_role(resolved_role, raw_jd_text, profile)
    skill_role = (
        role_match.canonical_role
        if (not target_role and role_match.is_target_role and role_match.canonical_role)
        else resolved_role
    )
    requirements = extract_categorized_requirements(parsed_jd, raw_jd_text, profile)

    mappings: list[RequirementEvidenceMapping] = []
    project_ids: list[str] = []
    for req in requirements:
        tier, refs, note, clarif = _find_evidence_for_requirement(req, profile)
        for ref in refs:
            if ref.source_kind == "project_internal" and ref.record_id not in project_ids:
                project_ids.append(ref.record_id)
        mappings.append(
            RequirementEvidenceMapping(
                requirement=req,
                evidence_tier=tier,
                confidence_note=note,
                evidence=refs,
                clarification_needed=clarif,
            )
        )

    skill_sel = select_role_skills(
        profile,
        target_role=skill_role,
        job_description=raw_jd_text,
    )
    return EvidenceMapReport(
        slug=slug,
        target_role_evaluated=skill_role,
        mappings=mappings,
        supported_skills_selected=skill_sel.selected_names,
        excluded_unsupported_skills=skill_sel.excluded_unsupported_terms,
        internal_project_evidence_ids=project_ids,
    )
