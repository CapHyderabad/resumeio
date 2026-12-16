"""Modular, profession-independent role taxonomy and title/responsibility matching."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

from resumeio.schemas import CareerProfile, RoleTaxonomyGroup

BUILTIN_TAXONOMY_PACKS: dict[str, tuple[dict[str, object], ...]] = {
    "design": (
        {
            "priority_tier": 1,
            "tier_label": "Priority 1 — Core Design",
            "category": "Product and UX Design",
            "roles": [
                "Product Designer",
                "UX Designer",
                "UI Designer",
                "UI/UX Designer",
                "UX/UI Designer",
                "Interaction Designer",
                "Visual Designer",
                "Graphic Designer",
                "Brand Designer",
                "Communication Designer",
            ],
        },
        {
            "priority_tier": 2,
            "tier_label": "Priority 2 — Specialist Design",
            "category": "Design Systems and Editorial",
            "roles": [
                "Design Systems Designer",
                "Service Designer",
                "Information Architect",
                "Accessibility Designer",
                "Editorial Designer",
                "Motion Designer",
                "Data Visualisation Designer",
            ],
        },
    ),
    "software": (
        {
            "priority_tier": 1,
            "tier_label": "Priority 1 — Core Engineering",
            "category": "Software Engineering",
            "roles": [
                "Software Engineer",
                "Software Developer",
                "Backend Engineer",
                "Frontend Engineer",
                "Full Stack Engineer",
                "Mobile Engineer",
                "Platform Engineer",
                "Systems Engineer",
            ],
        },
        {
            "priority_tier": 2,
            "tier_label": "Priority 2 — Infrastructure & Applied",
            "category": "Cloud, DevOps & AI Engineering",
            "roles": [
                "DevOps Engineer",
                "Site Reliability Engineer",
                "Cloud Engineer",
                "Machine Learning Engineer",
                "AI Engineer",
                "QA Engineer",
                "Security Engineer",
            ],
        },
    ),
    "data": (
        {
            "priority_tier": 1,
            "tier_label": "Priority 1 — Core Data & Analytics",
            "category": "Analytics and BI",
            "roles": [
                "Data Analyst",
                "Business Analyst",
                "Analytics Engineer",
                "Business Intelligence Analyst",
                "Product Analyst",
                "Data Scientist",
                "Data Engineer",
            ],
        },
    ),
    "marketing": (
        {
            "priority_tier": 1,
            "tier_label": "Priority 1 — Core Marketing",
            "category": "Marketing and Growth",
            "roles": [
                "Marketing Manager",
                "Digital Marketing Specialist",
                "Growth Marketing Manager",
                "Content Marketing Manager",
                "Product Marketing Manager",
                "Brand Marketing Manager",
                "Performance Marketing Specialist",
                "Social Media Manager",
            ],
        },
    ),
    "product": (
        {
            "priority_tier": 1,
            "tier_label": "Priority 1 — Product & Operations",
            "category": "Product and Program Management",
            "roles": [
                "Product Manager",
                "Associate Product Manager",
                "Technical Product Manager",
                "Program Manager",
                "Project Manager",
                "Operations Analyst",
                "Operations Manager",
            ],
        },
    ),
    "general": (
        {
            "priority_tier": 1,
            "tier_label": "Priority 1 — Entry & Generalist",
            "category": "Graduate, Intern & Generalist",
            "roles": [
                "Software Engineering Intern",
                "Product Design Intern",
                "Data Analyst Intern",
                "Marketing Intern",
                "Graduate Trainee",
                "Associate Consultant",
                "Research Assistant",
            ],
        },
    ),
}

ROLE_TITLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "Product Designer": ("product design", "digital product designer", "product & ux designer"),
    "UX Designer": ("user experience designer", "ux specialist", "user experience"),
    "UI Designer": ("user interface designer", "interface designer"),
    "UI/UX Designer": ("ui ux designer", "ui-ux designer", "ux/ui designer", "ux ui designer"),
    "Visual Designer": ("visual design specialist", "visual systems designer", "visual & brand designer"),
    "Graphic Designer": ("graphic design specialist", "graphic artist"),
    "Brand Designer": ("branding designer", "brand identity designer", "visual identity designer"),
    "Software Engineer": ("swe", "software dev", "application developer", "software developer"),
    "Software Developer": ("software engineer", "application developer", "developer"),
    "Backend Engineer": ("backend developer", "back-end engineer", "back end developer", "api engineer"),
    "Frontend Engineer": ("frontend developer", "front-end engineer", "ui developer", "web developer"),
    "Full Stack Engineer": ("full-stack engineer", "fullstack developer", "full stack developer"),
    "Data Analyst": ("analytics specialist", "junior data analyst", "reporting analyst", "insights analyst"),
    "Business Analyst": ("business systems analyst", "ba", "operations & business analyst"),
    "Data Scientist": ("applied scientist", "ml scientist", "quantitative analyst"),
    "Data Engineer": ("etl engineer", "data pipeline engineer"),
    "Marketing Manager": ("marketing specialist", "marketing lead", "marketing generalist"),
    "Digital Marketing Specialist": ("digital marketer", "growth & digital marketer", "online marketing"),
    "Growth Marketing Manager": ("growth marketer", "growth manager", "acquisition manager"),
    "Content Marketing Manager": ("content strategist", "content lead", "editorial marketing"),
    "Product Marketing Manager": ("pmm", "product marketing specialist"),
    "Product Manager": ("pm", "digital product manager", "associate product manager"),
    "Program Manager": ("technical program manager", "tpm", "delivery manager"),
}

ROLE_RESPONSIBILITY_SIGNALS: dict[str, tuple[str, ...]] = {
    "Product Designer": ("wireframes", "user flows", "prototypes", "figma", "usability", "product discovery"),
    "Visual Designer": ("visual systems", "typography", "brand identity", "layout", "illustration"),
    "Software Engineer": ("code review", "unit tests", "api", "microservices", "git", "ci/cd", "backend", "frontend"),
    "Backend Engineer": ("rest api", "graphql", "postgresql", "sql", "microservices", "distributed systems"),
    "Frontend Engineer": ("react", "typescript", "javascript", "css", "html", "accessibility", "web performance"),
    "Full Stack Engineer": ("frontend", "backend", "api", "database", "react", "python", "node"),
    "Data Analyst": ("sql", "dashboards", "tableau", "power bi", "excel", "kpi", "reporting", "a/b testing"),
    "Business Analyst": ("requirements gathering", "stakeholder", "process mapping", "sql", "reporting"),
    "Marketing Manager": ("campaigns", "seo", "sem", "conversion", "funnel", "crm", "brand awareness"),
    "Digital Marketing Specialist": ("google ads", "meta ads", "seo", "analytics", "email marketing", "ctr", "roas"),
    "Growth Marketing Manager": ("acquisition", "retention", "a/b testing", "funnel", "lifecycle", "cac", "ltv"),
    "Product Manager": ("roadmap", "prd", "backlog", "stakeholders", "user stories", "kpis", "launch"),
}

_LEVEL_PREFIX_RE = re.compile(
    r"^(?:sr\.?|senior|jr\.?|junior|associate|entry[\s-]?level|mid[\s-]?level|lead|staff|principal|chief|head\s+of|graduate)\s+",
    re.I,
)


def get_taxonomy_pack(domain: str) -> list[RoleTaxonomyGroup]:
    """Return built-in RoleTaxonomyGroup list for a domain key or all packs if 'all'."""
    key = domain.strip().lower()
    if key == "all":
        groups: list[RoleTaxonomyGroup] = []
        for pack in BUILTIN_TAXONOMY_PACKS.values():
            groups.extend(RoleTaxonomyGroup.model_validate(item) for item in pack)
        return groups
    pack = BUILTIN_TAXONOMY_PACKS.get(key, ())
    return [RoleTaxonomyGroup.model_validate(item) for item in pack]


def _normalize_title(text: str) -> str:
    lowered = text.lower().strip()
    lowered = lowered.replace("visualisation", "visualization")
    lowered = re.sub(r"\s*&\s*", " and ", lowered)
    lowered = re.sub(r"\s*/\s*", "/", lowered)
    lowered = re.sub(r"\s+", " ", lowered)
    return lowered


def _strip_level_prefix(text: str) -> str:
    cur = text.strip()
    while True:
        nxt = _LEVEL_PREFIX_RE.sub("", cur).strip()
        if nxt == cur:
            return cur
        cur = nxt


@dataclass(frozen=True)
class MatchedRoleCandidate:
    """Single candidate role match with priority vs. evidence alignment."""

    role_title: str
    priority_tier: int
    tier_label: str
    category: str
    match_source: str
    evidence_alignment_score: float
    search_rank_score: float
    matched_signals: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RoleMatchResult:
    """Comprehensive title + responsibility role matching output."""

    is_target_role: bool
    canonical_role: str
    priority_tier: int | None
    tier_label: str
    category: str
    match_source: str
    candidates: list[MatchedRoleCandidate] = field(default_factory=list)

    @property
    def candidate_titles(self) -> list[str]:
        return [c.role_title for c in self.candidates]


def _profile_evidence_corpus(profile: CareerProfile) -> list[tuple[str, str, float]]:
    corpus: list[tuple[str, str, float]] = []
    role_map = {r.id: r for r in profile.fact_bank.roles}
    for role in profile.fact_bank.roles:
        corpus.append((role.id, f"{role.title} {role.summary} {' '.join(role.stack)}".lower(), 1.0))
    for ach in profile.fact_bank.achievements:
        r = role_map.get(ach.role_id)
        rtitle = r.title if r else ""
        corpus.append(
            (ach.id, f"{rtitle} {ach.description} {ach.original_information} {' '.join(ach.skills_involved)}".lower(), 1.0)
        )
    for fl in profile.freelance_experience:
        corpus.append((fl.id, f"{fl.title} {fl.summary}".lower(), 0.95))
    for proj in profile.project_bank.projects:
        corpus.append(
            (proj.id, f"{proj.name} {proj.description} {' '.join(proj.technologies)} {' '.join(proj.outcomes)}".lower(), 0.75)
        )
    for sk in profile.skills:
        corpus.append((sk.id, f"{sk.name} {' '.join(sk.aliases)} {sk.category}".lower(), 0.45))
    return corpus


def _effective_taxonomy_entries(
    profile: CareerProfile,
    extra_groups: Iterable[RoleTaxonomyGroup] = (),
) -> tuple[list[tuple[str, int, str, str]], bool]:
    """Return (taxonomy_entries, has_explicit_user_targets)."""
    entries: list[tuple[str, int, str, str]] = []
    seen: set[str] = set()

    def _add_group(grp: RoleTaxonomyGroup) -> None:
        for role in grp.roles:
            key = role.strip().lower()
            if key and key not in seen:
                seen.add(key)
                entries.append((role.strip(), grp.priority_tier, grp.tier_label, grp.category))

    prefs = profile.preferences
    has_explicit = bool(prefs and (prefs.target_roles or prefs.role_taxonomy))

    if prefs:
        for grp in prefs.role_taxonomy:
            _add_group(grp)
        for role in prefs.target_roles:
            key = role.strip().lower()
            if key and key not in seen:
                seen.add(key)
                entries.append((role.strip(), 1, "Priority 1 — Target Role", prefs.profession or "Target"))

    for grp in extra_groups:
        _add_group(grp)

    if not has_explicit:
        # Partial profile or unconfigured taxonomy: load all built-in domain packs so any profession works.
        for grp in get_taxonomy_pack("all"):
            _add_group(grp)
    elif prefs and prefs.profession:
        # Also include matching built-in domain pack as Tier 2/3 fallback only if user didn't supply custom taxonomy
        if not prefs.role_taxonomy:
            prof_low = prefs.profession.lower()
            for domain_key in BUILTIN_TAXONOMY_PACKS:
                if domain_key in prof_low:
                    for grp in get_taxonomy_pack(domain_key):
                        _add_group(grp)

    return entries, has_explicit


def match_opportunity_role(
    role_title: str,
    raw_jd_text: str,
    profile: CareerProfile,
    extra_groups: Iterable[RoleTaxonomyGroup] = (),
) -> RoleMatchResult:
    """Match a JD title and text against user target roles or modular domain taxonomies."""
    entries, has_explicit = _effective_taxonomy_entries(profile, extra_groups)
    corpus = _profile_evidence_corpus(profile)
    norm_title = _normalize_title(role_title)
    stripped_title = _normalize_title(_strip_level_prefix(role_title))
    # Remove parenthetical notes like "(Remote)" or "(React / Python)"
    base_title = re.sub(r"\([^)]*\)", "", stripped_title).strip()
    norm_jd = _normalize_title(raw_jd_text)

    candidates: list[MatchedRoleCandidate] = []
    for canonical, tier, tier_label, category in entries:
        canon_norm = _normalize_title(canonical)
        canon_base = _normalize_title(_strip_level_prefix(canonical))
        synonyms = [_normalize_title(s) for s in ROLE_TITLE_SYNONYMS.get(canonical, ())]

        match_source = ""
        title_score = 0.0
        matched_signals: list[str] = []

        if norm_title and (
            norm_title == canon_norm
            or stripped_title == canon_norm
            or base_title == canon_norm
            or base_title == canon_base
        ):
            match_source = "title_exact"
            title_score = 1.0
            matched_signals.append(role_title.strip())
        elif norm_title and any(
            re.search(rf"(?<![a-z0-9]){re.escape(syn)}(?![a-z0-9])", base_title)
            for syn in synonyms
        ):
            match_source = "title_synonym"
            title_score = 0.92
            matched_signals.append(role_title.strip())
        elif norm_title and (
            re.search(rf"(?<![a-z0-9]){re.escape(canon_base)}(?![a-z0-9])", base_title)
            or (len(base_title) >= 5 and base_title in canon_norm)
        ):
            match_source = "title_partial"
            title_score = 0.80
            matched_signals.append(role_title.strip())
        else:
            # Responsibility cue matching when title is vague or different
            signals = ROLE_RESPONSIBILITY_SIGNALS.get(canonical, ())
            hit_sigs = [
                sig
                for sig in signals
                if re.search(rf"(?<![a-z0-9]){re.escape(sig.lower())}(?![a-z0-9])", norm_jd)
            ]
            if len(hit_sigs) >= 2 and not has_explicit:
                match_source = "responsibility_inferred"
                title_score = 0.65
                matched_signals.extend(hit_sigs[:5])

        if not match_source:
            continue

        # Evidence alignment against user's verified profile corpus
        ev_tokens = set(re.findall(r"[a-z0-9]{3,}", f"{canon_base} {' '.join(matched_signals)}"))
        ev_ids: list[str] = []
        ev_weight = 0.0
        for rec_id, rec_text, w in corpus:
            if any(tok in rec_text for tok in ev_tokens):
                ev_ids.append(rec_id)
                ev_weight += w
        ev_align = round(min(1.0, 0.35 + 0.15 * min(ev_weight, 4.0)), 3) if corpus else 0.5
        tier_bonus = {1: 0.25, 2: 0.12, 3: 0.05}.get(tier, 0.0)
        rank = round(title_score * 0.6 + ev_align * 0.25 + tier_bonus, 3)

        candidates.append(
            MatchedRoleCandidate(
                role_title=canonical,
                priority_tier=tier,
                tier_label=tier_label,
                category=category,
                match_source=match_source,
                evidence_alignment_score=ev_align,
                search_rank_score=rank,
                matched_signals=matched_signals,
                evidence_ids=ev_ids[:8],
            )
        )

    candidates.sort(key=lambda c: (-c.search_rank_score, c.priority_tier, c.role_title))
    if candidates:
        top = candidates[0]
        return RoleMatchResult(
            is_target_role=True,
            canonical_role=top.role_title,
            priority_tier=top.priority_tier,
            tier_label=top.tier_label,
            category=top.category,
            match_source=top.match_source,
            candidates=candidates[:5],
        )

    # If user has no explicit target_roles yet, allow any role title cleanly rather than rejecting
    if not has_explicit:
        return RoleMatchResult(
            is_target_role=True,
            canonical_role=role_title.strip() or "General Role",
            priority_tier=None,
            tier_label="Open (Profile Targets Unset)",
            category="General",
            match_source="open_partial_profile",
            candidates=[],
        )

    return RoleMatchResult(
        is_target_role=False,
        canonical_role="",
        priority_tier=None,
        tier_label="",
        category="",
        match_source="unmatched",
        candidates=[],
    )
