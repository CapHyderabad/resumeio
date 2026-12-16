"""Grounded interview preparation generator (zero fabrication)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from resumeio.opportunities.schemas import (
    CompanyResearchDossier,
    EvidenceMapReport,
    OpportunityScorecard,
    ParsedJobDescription,
)
from resumeio.schemas import CareerProfile, FactStatus
from resumeio.storage import (
    WorkspacePaths,
    load_career_profile,
    read_yaml,
    save_application_text,
    save_application_yaml,
)

_ELIGIBLE = frozenset({FactStatus.VERIFIED, FactStatus.USER_PROVIDED_UNVERIFIED})


class AnswerStructure(BaseModel):
    """STAR/CAR answer scaffold populated strictly from verified facts."""

    model_config = ConfigDict(extra="forbid")

    question: str
    grounding_record_id: str
    situation_or_context: str
    action_taken: str
    verified_outcome: str
    user_reflection_prompt: str


class InterviewPrepPackage(BaseModel):
    """Complete interview preparation kit for a single opportunity."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    company: str
    role_title: str
    likely_questions: list[str] = Field(default_factory=list)
    technical_and_practical_questions: list[str] = Field(default_factory=list)
    experience_based_questions: list[str] = Field(default_factory=list)
    suggested_answer_structures: list[AnswerStructure] = Field(default_factory=list)
    portfolio_discussion_prompts: list[str] = Field(default_factory=list)
    skill_gaps_to_prepare: list[str] = Field(default_factory=list)
    questions_for_employer: list[str] = Field(default_factory=list)


def generate_interview_prep(
    paths: WorkspacePaths,
    *,
    slug: str,
    persist: bool = True,
) -> InterviewPrepPackage:
    """Build interview prep strictly from JD, evidence map, company research, and verified profile."""
    jd_raw = read_yaml(paths.application_file(slug, "jd_parsed.yaml"), None)
    if not jd_raw:
        raise FileNotFoundError(f"Missing jd_parsed.yaml for '{slug}'. Run opportunity evaluation first.")
    parsed_jd = ParsedJobDescription.model_validate(jd_raw)

    score_raw = read_yaml(paths.application_file(slug, "score.yaml"), None)
    scorecard = OpportunityScorecard.model_validate(score_raw) if score_raw else None

    ev_raw = read_yaml(paths.application_file(slug, "evidence_map.yaml"), None)
    evidence_map = EvidenceMapReport.model_validate(ev_raw) if ev_raw else None

    comp_raw = read_yaml(paths.application_file(slug, "company.yaml"), None)
    dossier = CompanyResearchDossier.model_validate(comp_raw) if comp_raw else None

    profile: CareerProfile = load_career_profile(paths)
    company = (dossier.company_name if dossier else parsed_jd.company_name) or "the organization"
    role = parsed_jd.role_title or (scorecard.target_role_evaluated if scorecard else "this role")

    likely_questions = [
        f"Why are you interested in the {role} role at {company}?",
        f"Walk me through your background and how it prepares you for {role}.",
        "Describe a challenging cross-functional problem you solved and how you aligned stakeholders.",
    ]
    if dossier and dossier.products_and_services:
        likely_questions.append(
            f"What interests you about {company}'s work on {', '.join(dossier.products_and_services[:2])}?"
        )

    tech_questions: list[str] = []
    for sk in [*parsed_jd.required_skills[:5], *parsed_jd.preferred_skills[:3]]:
        tech_questions.append(
            f"How have you applied {sk} in your past work, and what trade-offs did you navigate?"
        )
    for resp in parsed_jd.responsibilities[:3]:
        tech_questions.append(f"How would you approach this responsibility: '{resp}'?")
    for deliv in parsed_jd.deliverables[:2]:
        tech_questions.append(f"Walk through how you plan, scope, and deliver: '{deliv}'.")

    exp_questions: list[str] = []
    answer_structures: list[AnswerStructure] = []

    eligible_roles = {r.id: r for r in profile.fact_bank.roles if r.fact_status in _ELIGIBLE}
    for role_rec in list(eligible_roles.values())[:3]:
        exp_questions.append(
            f"Tell me about your time as {role_rec.title} at {role_rec.company} ({role_rec.start_date} – {role_rec.end_date})."
        )

    for ach in [a for a in profile.fact_bank.achievements if a.fact_status in _ELIGIBLE][:4]:
        r_obj = eligible_roles.get(ach.role_id)
        ctx = f"{r_obj.title} at {r_obj.company}" if r_obj else "verified experience"
        q_text = f"Describe an achievement from your {ctx}: '{ach.description[:100]}'"
        exp_questions.append(q_text)
        answer_structures.append(
            AnswerStructure(
                question=q_text,
                grounding_record_id=ach.id,
                situation_or_context=f"Role context: {ctx} ({r_obj.start_date} – {r_obj.end_date})." if r_obj else "Verified experience context.",
                action_taken=ach.action or ach.description,
                verified_outcome=(
                    ach.result
                    or (", ".join(f"{m.name}: {m.value} {m.unit}".strip() for m in ach.supporting_metrics) or "State only outcomes directly observed in this achievement.")
                ),
                user_reflection_prompt="Add specific constraints, alternatives considered, and lessons learned from your real work (do not invent unrecorded metrics).",
            )
        )

    portfolio_prompts: list[str] = []
    for proj in [p for p in profile.project_bank.projects if p.fact_status in _ELIGIBLE][:4]:
        portfolio_prompts.append(
            f"Project '{proj.name}' ({proj.project_type.value}): explain the problem, your role ({proj.role_or_capacity or 'contributor'}), tools ({', '.join(proj.technologies[:4]) or 'as used'}), and actual outcomes."
        )
    for fl in [f for f in profile.freelance_experience if f.fact_status in _ELIGIBLE][:2]:
        portfolio_prompts.append(
            f"Independent work '{fl.title}' ({fl.client_or_context}): explain client scoping, constraints, and delivery."
        )

    gaps_to_prepare: list[str] = []
    if scorecard:
        for gap in scorecard.confirmed_gaps:
            gaps_to_prepare.append(
                f"Confirmed gap ({gap}): prepare an honest explanation of transferable fundamentals and how you ramp up quickly."
            )
        for miss in scorecard.missing_evidence_items[:4]:
            gaps_to_prepare.append(
                f"Unlogged evidence ({miss}): gather real work examples before the interview if you have relevant experience."
            )
    elif evidence_map:
        for sk in evidence_map.excluded_unsupported_skills[:4]:
            gaps_to_prepare.append(
                f"Unmatched JD skill ({sk}): clarify familiarity vs. production experience honestly."
            )

    employer_questions: list[str] = [
        f"What does success look like in the first 90 days for the {role} role?",
        "How does this team collaborate with adjacent functions and make key decisions?",
    ]
    if scorecard and scorecard.conditions_review:
        for cond in scorecard.conditions_review.conditions:
            if cond.status in ("missing", "ambiguous", "potentially_restrictive"):
                employer_questions.append(
                    f"Condition clarification ({cond.condition_label}): could you confirm expectations regarding {cond.condition_label.lower()}?"
                )
    if dossier and dossier.unknowns:
        for unk in dossier.unknowns[:2]:
            employer_questions.append(f"Company/team context: {unk}")

    pkg = InterviewPrepPackage(
        slug=slug,
        company=company,
        role_title=role,
        likely_questions=likely_questions,
        technical_and_practical_questions=tech_questions,
        experience_based_questions=exp_questions,
        suggested_answer_structures=answer_structures,
        portfolio_discussion_prompts=portfolio_prompts,
        skill_gaps_to_prepare=gaps_to_prepare,
        questions_for_employer=employer_questions,
    )

    if persist:
        save_application_yaml(paths, slug, "interview_prep.yaml", pkg)
        save_application_text(paths, slug, "interview_prep.md", _render_prep_md(pkg))
    return pkg


def _render_prep_md(pkg: InterviewPrepPackage) -> str:
    lines = [
        f"# Interview Preparation — {pkg.role_title} @ {pkg.company}",
        "",
        "## Likely General & Motivation Questions",
        *([f"- {q}" for q in pkg.likely_questions] or ["- None."]),
        "",
        "## Role-Specific Technical & Practical Questions",
        *([f"- {q}" for q in pkg.technical_and_practical_questions] or ["- None."]),
        "",
        "## Questions Based on Your Verified Experience",
        *([f"- {q}" for q in pkg.experience_based_questions] or ["- Add employment/project records to generate tailored experience questions."]),
        "",
        "## Suggested Answer Structures (Verified Facts Only)",
    ]
    if pkg.suggested_answer_structures:
        for idx, ans in enumerate(pkg.suggested_answer_structures, start=1):
            lines.extend(
                [
                    f"### {idx}. {ans.question}",
                    f"- **Source Record:** `{ans.grounding_record_id}`",
                    f"- **Context:** {ans.situation_or_context}",
                    f"- **Action:** {ans.action_taken}",
                    f"- **Verified Outcome:** {ans.verified_outcome}",
                    f"- **Your Reflection:** {ans.user_reflection_prompt}",
                    "",
                ]
            )
    else:
        lines.append("- No verified achievements logged yet; add verified bullets before practicing STAR responses.\n")

    lines.extend(
        [
            "## Portfolio & Project Discussion Prompts",
            *([f"- {p}" for p in pkg.portfolio_discussion_prompts] or ["- None logged."]),
            "",
            "## Potential Skill Gaps & Missing Evidence to Prepare For",
            *([f"- {g}" for g in pkg.skill_gaps_to_prepare] or ["- No major gaps identified."]),
            "",
            "## Questions You Can Ask the Employer",
            *([f"- {q}" for q in pkg.questions_for_employer] or ["- None."]),
        ]
    )
    return "\n".join(lines).strip() + "\n"
