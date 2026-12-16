"""Tests for JD intake, company research, 5-profession scoring, and consolidated condition review."""

from __future__ import annotations

from pathlib import Path

from resumeio.opportunities.jd_intake import safe_fetch_https_text
from resumeio.opportunities.schemas import (
    CompanyAssumption,
    CompanyFact,
    CompanyResearchDossier,
    OpportunityEligibility,
)
from resumeio.scoring.scorer import record_eligibility_answer
from resumeio.applications.tracker import run_application_workflow
from resumeio.storage import load_career_profile
from tests.conftest import (
    make_analyst_profile,
    make_designer_profile,
    make_developer_profile,
    make_graduate_profile,
    make_marketing_profile,
)


def test_five_synthetic_professions_evaluate_end_to_end(workspace_factory) -> None:
    cases = [
        (
            "designer",
            make_designer_profile(),
            "# Product Designer\nCompany: Orbit Systems\nEmployment Type: Full-time permanent\nWork Location: Remote\nCompensation: $115,000/year\nBenefits: Health insurance, PTO\n## Responsibilities\n- Design onboarding flows and maintain Figma design systems.\n## Required Skills\n- Product Design\n- UX Design\n- Figma\n- Design Systems\n- Prototyping\n",
        ),
        (
            "developer",
            make_developer_profile(),
            "# Backend Engineer\nCompany: CloudPeak\nEmployment Type: Full-time permanent\nWork Location: Remote\nCompensation: $140,000/year\nBenefits: Health insurance, 401k\n## Responsibilities\n- Build Python REST APIs and containerized Docker services.\n## Required Skills\n- Python\n- SQL\n- REST APIs\n- Docker\n- CI/CD\n",
        ),
        (
            "marketing",
            make_marketing_profile(),
            "# Growth Marketing Manager\nCompany: Horizon SaaS\nEmployment Type: Full-time permanent\nWork Location: Remote\nCompensation: $110,000/year\nBenefits: PTO, health insurance\n## Responsibilities\n- Scale SEO, paid search, and HubSpot lifecycle email campaigns.\n## Required Skills\n- SEO\n- SEM / Paid Search\n- HubSpot\n- Google Analytics\n- Email Marketing\n",
        ),
        (
            "analyst",
            make_analyst_profile(),
            "# Data Analyst\nCompany: Northwind Retail\nEmployment Type: Full-time permanent\nWork Location: Remote\nCompensation: $95,000/year\nBenefits: PTO, health insurance\n## Responsibilities\n- Build SQL models and Tableau dashboards for retention and A/B testing.\n## Required Skills\n- SQL\n- Tableau\n- Python\n- Data Analysis\n- A/B Testing\n",
        ),
        (
            "graduate",
            make_graduate_profile(),
            "# Software Engineering Intern\nCompany: Beacon Labs\nEmployment Type: Internship\nDuration: 12 weeks\nWork Location: Boston, MA (Hybrid)\nCompensation: $32/hour\nBenefits: Paid leave\n## Responsibilities\n- Build Python REST APIs and React UI components with automated tests.\n## Required Skills\n- Python\n- React\n- SQL\n- Git\n",
        ),
    ]

    for slug, profile, jd_text in cases:
        paths = workspace_factory(profile, f"ws_{slug}")
        audit = run_application_workflow(
            paths,
            slug=f"opp-{slug}",
            jd_text=jd_text,
            export_pdf=False,
        )
        assert audit.competitiveness_score >= 7.0, f"{slug} scored {audit.competitiveness_score}"
        assert audit.opportunity_eligibility == OpportunityEligibility.ELIGIBLE.value
        assert audit.gate_passed is True
        assert audit.status == "awaiting_approval"


def test_ssrf_and_non_https_blocked_cleanly() -> None:
    for bad_url in (
        "http://example.com/job",
        "https://127.0.0.1/admin",
        "https://localhost/secret",
        "https://169.254.169.254/latest/meta-data/",
    ):
        outcome = safe_fetch_https_text(bad_url)
        assert outcome.succeeded is False
        assert outcome.blocked_reason


def test_consolidated_conditions_review_all_three_choices_without_mutating_global_prefs(
    workspace_factory,
) -> None:
    profile = make_developer_profile()
    paths = workspace_factory(profile, "cond_ws")

    # JD omits compensation, work mode, benefits, and has night shift + 6-day workweek
    ambiguous_restrictive_jd = (
        "# Backend Engineer\n"
        "Company: Nocturne Systems\n"
        "Employment Type: Full-time permanent\n"
        "Working Conditions: Rotational night shifts, 6-day workweek, immediate joiner within 15 days.\n"
        "## Responsibilities\n"
        "- Build Python REST APIs and SQL schemas.\n"
        "## Required Skills\n"
        "- Python\n- SQL\n- REST APIs\n- Docker\n"
    )
    audit = run_application_workflow(paths, slug="nocturne-be", jd_text=ambiguous_restrictive_jd, export_pdf=False)
    assert audit.opportunity_eligibility == OpportunityEligibility.CLARIFY_FIRST.value
    assert audit.conditions_review is not None
    assert audit.conditions_review.title == "Opportunity Conditions to Review"
    assert audit.conditions_review.question == (
        "Considering these conditions and the information currently available, "
        "are you still interested in pursuing this opportunity?"
    )
    keys = {c.condition_key for c in audit.conditions_review.conditions}
    assert "location_and_work_mode:work_mode_missing" in keys
    assert "compensation_and_terms:compensation_missing" in keys
    assert "working_conditions:rotational_night_shifts" in keys
    assert "working_conditions:six_day_workweek" in keys
    assert "working_conditions:joining_notice" in keys

    # Choice 3: I need more information -> stays clarify_first, records notes
    _, sc_info = record_eligibility_answer(
        paths,
        slug="nocturne-be",
        answer="I need more information",
        notes="Asked recruiter about night shift frequency and salary band.",
    )
    assert sc_info.opportunity_eligibility == OpportunityEligibility.CLARIFY_FIRST
    assert sc_info.gate_passed is False

    # Choice 1: Yes, proceed -> eligible for THIS opportunity, global prefs untouched
    _, sc_yes = record_eligibility_answer(paths, slug="nocturne-be", answer="Yes, proceed")
    assert sc_yes.opportunity_eligibility == OpportunityEligibility.ELIGIBLE
    assert sc_yes.gate_passed is True
    assert load_career_profile(paths).preferences.confirmed_condition_preferences == {}

    # Choice 2: No, skip -> excluded
    _, sc_no = record_eligibility_answer(paths, slug="nocturne-be", answer="No, skip")
    assert sc_no.opportunity_eligibility == OpportunityEligibility.EXCLUDED
    assert sc_no.recommendation.value == "do_not_pursue"


def test_configurable_scoring_weights_and_threshold(workspace_factory) -> None:
    profile = make_analyst_profile()
    profile.preferences.min_competitiveness_score = 9.8  # Very high user threshold
    paths = workspace_factory(profile, "custom_thresh")

    jd_text = (
        "# Data Analyst\nCompany: MetricCo\nEmployment Type: Full-time permanent\nWork Location: Remote\n"
        "Compensation: $95,000/year\nBenefits: PTO\n"
        "## Responsibilities\n- Build SQL and Tableau dashboards.\n"
        "## Required Skills\n- SQL\n- Tableau\n"
    )
    audit = run_application_workflow(paths, slug="metric-da", jd_text=jd_text, export_pdf=False)
    assert audit.min_threshold == 9.8
    assert audit.gate_passed is False
    assert audit.status == "blocked_by_gate"


def test_company_prestige_and_assumptions_award_zero_points(workspace_factory) -> None:
    profile = make_designer_profile()
    paths = workspace_factory(profile, "prestige_ws")

    # Completely mismatched non-design role at a prestigious company with assumptions
    weak_jd = (
        "# Principal Embedded C++ Firmware Engineer\n"
        "Company: Prestigious MegaCorp\n"
        "Employment Type: Full-time permanent\n"
        "Work Location: Remote\n"
        "Compensation: $200,000/year\n"
        "Benefits: Equity, health insurance\n"
        "Experience: 10+ years\n"
        "## Responsibilities\n"
        "- Write bare-metal C++ firmware and Kubernetes device drivers.\n"
        "## Required Skills\n"
        "- C++\n- Kubernetes\n- Rust\n"
    )
    comp_yaml = paths.root / "company_input.yaml"
    dossier = CompanyResearchDossier(
        company_name="Prestigious MegaCorp",
        verified_facts=[
            CompanyFact(
                category="product_or_service",
                statement="Builds consumer hardware devices.",
                source_url="https://example.com/about",
                retrieved_at="2026-12-16",
                excerpt="Builds consumer hardware devices.",
            )
        ],
        assumptions=[
            CompanyAssumption(
                category="prestige",
                statement="Top-tier employer brand boosts resume prestige.",
            )
        ],
    )
    import yaml

    comp_yaml.write_text(yaml.safe_dump(dossier.model_dump(mode="json")), encoding="utf-8")

    audit = run_application_workflow(
        paths,
        slug="megacorp-cpp",
        jd_text=weak_jd,
        company_file=comp_yaml,
        export_pdf=False,
    )
    assert audit.competitiveness_score < 7.0
    assert audit.gate_passed is False
