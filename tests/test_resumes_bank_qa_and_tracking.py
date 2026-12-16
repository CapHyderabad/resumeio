"""Tests for tailored resume generation, QA, Resume Bank, application tracking, and interview prep."""

from __future__ import annotations

import pytest

from resumeio.applications.tracker import (
    add_interview_stage,
    list_applications,
    load_application_record,
    run_application_workflow,
    update_application_tracking,
)
from resumeio.evidence.fact_bank import set_fact_status
from resumeio.interviews.prep import generate_interview_prep
from resumeio.resumes.bank import load_resume_bank_registry, match_resume_bank
from resumeio.resumes.qa import run_resume_qa
from resumeio.resumes.renderer import ResumeOutputDocument
from resumeio.schemas import FactStatus
from resumeio.storage import read_yaml
from tests.conftest import make_developer_profile, make_graduate_profile


def test_approval_gate_tailored_generation_qa_bank_tracking_and_interview_prep(
    workspace_factory,
) -> None:
    profile = make_developer_profile()
    paths = workspace_factory(profile, "full_flow")

    jd_text = (
        "# Backend Engineer\n"
        "Company: Acme Cloud\n"
        "Employment Type: Full-time permanent\n"
        "Work Location: Remote\n"
        "Compensation: $140,000/year\n"
        "Benefits: Health insurance, 401k\n"
        "## Responsibilities\n"
        "- Build REST APIs in Python and SQL.\n"
        "- Maintain Docker containers and CI/CD automated testing.\n"
        "## Required Skills\n"
        "- Python\n- SQL\n- REST APIs\n- Docker\n- CI/CD\n- Git\n"
    )

    # Step 1: Evaluate (must stop at awaiting_approval)
    eval_rec = run_application_workflow(paths, slug="acme-be", jd_text=jd_text, export_pdf=False)
    assert eval_rec.status == "awaiting_approval"
    assert not eval_rec.generated_variant_id

    # Step 2: Approve & generate fresh tailored resume (no Master Resume required!)
    gen_rec = run_application_workflow(
        paths,
        slug="acme-be",
        use_existing=True,
        approve=True,
        export_pdf=False,
    )
    assert gen_rec.status == "completed_tailored"
    assert gen_rec.generated_variant_id == "acme-be-v1"
    html_file = paths.root / gen_rec.html_output_path
    assert html_file.exists()
    html_content = html_file.read_text(encoding="utf-8")

    # Verify zero internal metadata leaked and project was not leaked into employment
    assert "competitiveness" not in html_content.lower()
    assert "master resume" not in html_content.lower()
    assert "resume bank" not in html_content.lower()
    assert "Jordan Taylor" in html_content
    assert "Structured Log Inspector CLI" not in html_content

    # Verify QA report saved & passed
    qa_raw = read_yaml(paths.application_file("acme-be", "qa_report_v1.yaml"), {})
    assert qa_raw["passed"] is True

    # Verify Resume Bank registered v1 non-overwriting
    reg = load_resume_bank_registry(paths)
    assert len(reg.variants) == 1
    assert reg.variants[0].variant_id == "acme-be-v1"

    # Second opportunity can match existing variant, or reject reuse if a skill becomes outdated
    eval_2 = run_application_workflow(paths, slug="beta-be", jd_text=jd_text, export_pdf=False)
    assert eval_2.resume_bank_recommended_action == "reuse_existing"
    reused_rec = run_application_workflow(
        paths,
        slug="beta-be",
        use_existing=True,
        reuse_variant_id="acme-be-v1",
        approve=True,
        export_pdf=False,
    )
    assert reused_rec.status == "completed_reused"
    assert reused_rec.reused_variant_id == "acme-be-v1"

    # Now mark Docker outdated in profile; reuse must be blocked so outdated claims are never inherited!
    docker_skill = next(s for s in profile.skills if s.name == "Docker")
    set_fact_status(paths, docker_skill.id, FactStatus.REJECTED_OR_OUTDATED, notes="No longer active")
    with pytest.raises(ValueError, match="outdated or unsupported claims"):
        run_application_workflow(
            paths,
            slug="gamma-be",
            jd_text=jd_text,
            approve=True,
            reuse_variant_id="acme-be-v1",
            export_pdf=False,
        )

    # Application tracking & interview stages
    update_application_tracking(
        paths,
        slug="acme-be",
        status="applied",
        application_date="2026-12-16",
        follow_up_date="2026-12-23",
        notes="Submitted via company portal.",
    )
    add_interview_stage(
        paths,
        slug="acme-be",
        stage_name="Technical Architecture Screen",
        scheduled_date="2026-12-20",
        status="scheduled",
    )
    tracked = load_application_record(paths, "acme-be")
    assert tracked.status == "interviewing"
    assert tracked.application_date == "2026-12-16"
    assert len(tracked.interview_stages) == 1
    assert len(tracked.audit_trail) >= 3
    assert len(list_applications(paths)) == 2

    # Grounded interview prep
    prep = generate_interview_prep(paths, slug="acme-be", persist=True)
    assert prep.likely_questions
    assert prep.technical_and_practical_questions
    assert prep.suggested_answer_structures
    assert prep.portfolio_discussion_prompts
    assert paths.application_file("acme-be", "interview_prep.md").exists()


def test_fresh_graduate_renders_independent_projects_section(workspace_factory) -> None:
    profile = make_graduate_profile()
    paths = workspace_factory(profile, "grad_ws")

    jd_text = (
        "# Software Engineering Intern\n"
        "Company: Beacon Labs\n"
        "Employment Type: Internship\n"
        "Duration: 12 weeks\n"
        "Work Location: Boston, MA (Hybrid)\n"
        "Compensation: $30/hr\n"
        "Benefits: Paid leave\n"
        "## Responsibilities\n"
        "- Build Python REST APIs and React UI.\n"
        "## Required Skills\n"
        "- Python\n- React\n- SQL\n- Git\n"
    )
    res = run_application_workflow(
        paths,
        slug="beacon-intern",
        jd_text=jd_text,
        approve=True,
        export_pdf=False,
    )
    html_text = (paths.root / res.html_output_path).read_text(encoding="utf-8")
    # Graduate with 0 employment roles automatically gets Projects section (distinct from Experience)
    assert "Campus Course Scheduler" in html_text
    assert "Projects" in html_text
    assert "Unclassified" not in html_text


def test_qa_blocks_internal_metadata_and_wrong_dates(workspace_factory) -> None:
    profile = make_developer_profile()
    doc = ResumeOutputDocument.model_validate(
        {
            "header": {"full_name": "Jordan Taylor", "headline": "Backend Engineer"},
            "experience": [
                {
                    "title": "Backend Engineer",
                    "organization": "Northstar Cloud",
                    "date_range": "Jan 2019 – Present",  # Wrong start date!
                    "bullets": ["Competitiveness score 8.5/10 achieved via Master Resume."],
                }
            ],
            "projects": [
                {
                    "name": "Northstar Cloud Billing",  # Not in Project Fact Bank!
                    "description": "Invented project",
                }
            ],
            "selected_skills": ["Python", "Kubernetes"],  # Kubernetes is unsupported!
        }
    )
    qa = run_resume_qa(doc, profile, rendered_html="<table><tr><td>bad</td></tr></table>")
    assert qa.passed is False
    checks = {i.check_name for i in qa.errors}
    assert "factual_accuracy_dates" in checks
    assert "internal_metadata_exclusion" in checks
    assert "unsupported_skills" in checks
    assert "unsupported_achievement" in checks
    assert "employment_conflated_with_project" in checks
    assert "ats_readability" in checks


def test_qa_blocks_project_conflated_into_experience() -> None:
    profile = make_developer_profile()
    doc = ResumeOutputDocument.model_validate(
        {
            "header": {"full_name": "Jordan Taylor", "headline": "Backend Engineer"},
            "experience": [
                {
                    "title": "Backend Engineer",
                    "organization": "Northstar Cloud",
                    "date_range": "Jan 2023 – Present",
                    "bullets": ["Local Python CLI tool for filtering JSON application logs."],
                }
            ],
            "selected_skills": ["Python"],
        }
    )
    qa = run_resume_qa(doc, profile)
    assert qa.passed is False
    assert any(i.check_name == "project_conflated_with_employment" for i in qa.errors)
