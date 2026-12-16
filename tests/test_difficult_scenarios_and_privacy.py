"""Tests for difficult scenarios and privacy/sanitization checks."""

from __future__ import annotations

from pathlib import Path

from resumeio.applications.tracker import run_application_workflow
from resumeio.opportunities.schemas import EvidenceTier, OpportunityEligibility
from resumeio.scoring.scorer import score_opportunity
from resumeio.storage import read_yaml
from tests.conftest import make_developer_profile, make_graduate_profile


def test_strong_fit_with_missing_evidence_does_not_trigger_7_5_cap(workspace_factory) -> None:
    profile = make_developer_profile()
    paths = workspace_factory(profile, "missing_ev_ws")

    # Strong match overall, plus one unlogged domain responsibility without a missing-tool conflict
    jd_text = (
        "# Backend Engineer\n"
        "Company: ClearScale\n"
        "Employment Type: Full-time permanent\n"
        "Work Location: Remote\n"
        "Compensation: $145,000/year\n"
        "Benefits: Health insurance, PTO\n"
        "## Responsibilities\n"
        "- Build REST APIs in Python and SQL.\n"
        "- Maintain Docker containers and CI/CD automated testing.\n"
        "- Coordinate SOC2 compliance readiness reviews with external auditors.\n"
        "## Required Skills\n"
        "- Python\n- SQL\n- REST APIs\n- Docker\n"
    )
    audit = run_application_workflow(paths, slug="clearscale-be", jd_text=jd_text, export_pdf=False)
    score_raw = read_yaml(paths.application_file("clearscale-be", "score.yaml"), {})
    assert any("SOC2" in m for m in score_raw["missing_evidence_items"])
    assert score_raw["hard_gap_cap_applied"] is False
    assert audit.competitiveness_score >= 7.5


def test_unsupported_experience_years_triggers_confirmed_gap_and_7_5_cap(workspace_factory) -> None:
    profile = make_graduate_profile()
    paths = workspace_factory(profile, "exp_gap_ws")

    jd_text = (
        "# Software Developer\n"
        "Company: Enterprise Systems\n"
        "Employment Type: Full-time permanent\n"
        "Work Location: Remote\n"
        "Compensation: $160,000/year\n"
        "Benefits: Health insurance, 401k\n"
        "Experience: 6+ years of experience\n"
        "## Responsibilities\n"
        "- Build Python REST APIs and SQL services.\n"
        "## Required Skills\n"
        "- Python\n- SQL\n- REST APIs\n- Git\n"
    )
    audit = run_application_workflow(paths, slug="ent-dev", jd_text=jd_text, export_pdf=False)
    score_raw = read_yaml(paths.application_file("ent-dev", "score.yaml"), {})
    assert score_raw["hard_gap_cap_applied"] is True
    assert audit.competitiveness_score <= 7.5


def test_missing_salary_and_work_arrangement_never_reduce_competitiveness_score(
    workspace_factory,
) -> None:
    profile = make_developer_profile()
    paths = workspace_factory(profile, "neutral_missing_ws")

    jd_with_terms = (
        "# Backend Engineer\n"
        "Company: Alpha Corp\n"
        "Employment Type: Full-time permanent\n"
        "Work Location: Remote\n"
        "Compensation: $140,000/year\n"
        "Benefits: PTO\n"
        "## Responsibilities\n- Build Python REST APIs and SQL pipelines.\n"
        "## Required Skills\n- Python\n- SQL\n- REST APIs\n"
    )
    jd_missing_terms = (
        "# Backend Engineer\n"
        "Company: Alpha Corp\n"
        "## Responsibilities\n- Build Python REST APIs and SQL pipelines.\n"
        "## Required Skills\n- Python\n- SQL\n- REST APIs\n"
    )
    a1 = run_application_workflow(paths, slug="with-terms", jd_text=jd_with_terms, export_pdf=False)
    a2 = run_application_workflow(paths, slug="missing-terms", jd_text=jd_missing_terms, export_pdf=False)

    assert a2.opportunity_eligibility == OpportunityEligibility.CLARIFY_FIRST.value
    # Missing employer info must not penalize competitiveness score
    assert a2.competitiveness_score >= 7.0
    assert abs(a1.competitiveness_score - a2.competitiveness_score) <= 1.0


def test_overlapping_employment_dates_do_not_double_count_years() -> None:
    from resumeio.opportunities.skills_matcher import estimate_experience_years
    from resumeio.schemas import CareerProfile, EmploymentRole, RoleFactBank
    from tests.conftest import _base_meta

    profile = CareerProfile(
        fact_bank=RoleFactBank(
            roles=[
                EmploymentRole(id="r1", company="Co A", title="Dev", start_date="Jan 2023", end_date="Dec 2023", **_base_meta()),
                EmploymentRole(id="r2", company="Co B", title="Consultant", start_date="Mar 2023", end_date="Dec 2023", **_base_meta()),
            ]
        )
    )
    assert estimate_experience_years(profile) == 1.0


def test_conflicting_employer_conditions_surfaced_in_review(workspace_factory) -> None:
    profile = make_developer_profile()
    paths = workspace_factory(profile, "conf_emp_ws")
    jd_text = (
        "# Backend Engineer\n"
        "Company: SplitInfo Corp\n"
        "Employment Type: Full-time permanent\n"
        "Work Location: Remote\n"
        "Working Policy: Requires 5 days on-site in Chicago office.\n"
        "Compensation: $135,000/year\n"
        "Benefits: PTO\n"
        "## Responsibilities\n- Build Python REST APIs and SQL schemas.\n"
        "## Required Skills\n- Python\n- SQL\n"
    )
    audit = run_application_workflow(paths, slug="split-info", jd_text=jd_text, export_pdf=False)
    assert audit.opportunity_eligibility == OpportunityEligibility.CLARIFY_FIRST.value
    assert audit.conditions_review is not None
    assert any("conflicting" in c.jd_state.lower() for c in audit.conditions_review.conditions)


def test_path_traversal_rejected_on_slug_and_batch_id(workspace_factory) -> None:
    import pytest

    paths = workspace_factory(None, "sec_ws")
    with pytest.raises(ValueError, match="Invalid slug"):
        paths.application_dir("../../etc")
    with pytest.raises(ValueError, match="Invalid batch_id"):
        paths.batch_dir("../outside")


def test_public_repo_contains_no_private_paths_or_real_contacts() -> None:
    import re

    repo_root = Path(__file__).resolve().parents[1]
    email_re = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    abs_user_path_re = re.compile(r"/Users/[A-Za-z0-9._-]+/")
    scanned = 0
    private_repo_marker = "-".join(["career", "intelligence", "engine"])
    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".venv", "__pycache__", ".pytest_cache", ".git"} for part in path.parts):
            continue
        if path.suffix.lower() not in {".py", ".md", ".yaml", ".yml", ".json", ".j2", ".css", ".toml", ".txt"}:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        scanned += 1
        assert not abs_user_path_re.search(content), f"Hardcoded local user path found in {path}"
        assert private_repo_marker not in content.lower(), f"Private repo reference in {path}"
        for email in email_re.findall(content):
            assert email.lower().endswith("@example.com"), f"Non-synthetic email '{email}' found in {path}"
    assert scanned > 20
