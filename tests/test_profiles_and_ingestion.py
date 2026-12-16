"""Tests for onboarding, partial profiles, multi-format ingestion, 5-state Fact Bank, and conflict resolution."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from resumeio.evidence.fact_bank import (
    ingest_to_staging,
    resolve_conflict,
    review_pending_fact,
    set_fact_status,
)
from resumeio.profile.onboarding import initialize_or_update_profile, onboarding_summary
from resumeio.schemas import ConflictResolutionStatus, FactCategory, FactStatus
from resumeio.storage import load_career_profile
from tests.conftest import make_developer_profile


def test_partial_profile_onboarding_and_status(workspace_factory) -> None:
    paths = workspace_factory(None, "partial")
    profile = initialize_or_update_profile(
        paths,
        full_name="Alex Mercer",
        email="alex.mercer@example.com",
        profession="Data Analytics",
        target_roles=["Data Analyst"],
    )
    summary = onboarding_summary(profile)
    assert summary["is_partial"] is True
    assert summary["can_evaluate_jobs"] is True
    assert "employment_or_freelance_history" in summary["missing_sections"]
    assert summary["fact_status_counts"][FactStatus.USER_PROVIDED_UNVERIFIED.value] >= 2


def test_ingest_markdown_linkedin_csv_and_json_exports(workspace_factory, tmp_path: Path) -> None:
    paths = workspace_factory(None, "ingest_multi")

    md_file = tmp_path / "resume.md"
    md_file.write_text(
        "# Taylor Morgan\n"
        "taylor.morgan@example.com\n\n"
        "## Experience\n"
        "Software Engineer | Apex Tech | 2022 - Present\n"
        "- Built REST APIs in Python handling 10k requests per minute.\n\n"
        "## Projects\n"
        "- CLI Tool: Personal open-source log parser\n\n"
        "## Skills\n"
        "Python, SQL, Docker\n",
        encoding="utf-8",
    )

    csv_file = tmp_path / "Positions.csv"
    csv_file.write_text(
        "Company Name,Title,Started On,Finished On,Location,Description\n"
        "Beta Corp,Data Analyst,Jan 2020,Dec 2021,Remote,Built weekly SQL KPI reports\n",
        encoding="utf-8",
    )

    chat_json = tmp_path / "chatgpt_export.json"
    chat_json.write_text(
        json.dumps(
            {
                "title": "Career Notes",
                "mapping": {
                    "n1": {
                        "message": {
                            "author": {"role": "user"},
                            "create_time": 100,
                            "content": {"parts": ["Automated deployment scripts reducing release time by 30%."]},
                        }
                    },
                    "n2": {
                        "message": {
                            "author": {"role": "assistant"},
                            "create_time": 101,
                            "content": {"parts": ["You should highlight that leadership impact!"]},
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    batch = ingest_to_staging(paths, [md_file, csv_file, chat_json], batch_id="b1")
    assert len(batch.sources) == 3
    # Immutable copies must be read-only (0o444)
    for src in batch.sources:
        mode = Path(src.immutable_path).stat().st_mode & 0o777
        assert mode == 0o444

    # Employment vs Project separation preserved in staging categories
    cats = {pf.category for pf in batch.pending_facts}
    assert FactCategory.ROLE in cats
    assert FactCategory.ACHIEVEMENT in cats
    assert FactCategory.PROJECT in cats
    assert FactCategory.SKILL in cats
    # Assistant message must NOT be extracted as user claim
    assert not any("highlight that leadership" in str(pf.payload) for pf in batch.pending_facts)

    # Approve role & project, verify FactStatus transitions
    role_pf = next(pf for pf in batch.pending_facts if pf.category == FactCategory.ROLE)
    proj_pf = next(pf for pf in batch.pending_facts if pf.category == FactCategory.PROJECT)
    rid = review_pending_fact(paths, "b1", role_pf.pending_id, approve=True)
    pid = review_pending_fact(paths, "b1", proj_pf.pending_id, approve=True)

    loaded = load_career_profile(paths)
    assert any(r.id == rid and r.fact_status == FactStatus.VERIFIED for r in loaded.fact_bank.roles)
    assert any(p.id == pid and p.fact_status == FactStatus.VERIFIED for p in loaded.project_bank.projects)

    # Mark role outdated via 5-state lifecycle
    set_fact_status(paths, rid, FactStatus.REJECTED_OR_OUTDATED, notes="Superseded")
    loaded_after = load_career_profile(paths)
    assert loaded_after.fact_bank.roles[0].fact_status == FactStatus.REJECTED_OR_OUTDATED


def test_conflicting_employment_dates_block_approval_until_resolved(workspace_factory, tmp_path: Path) -> None:
    profile = make_developer_profile()
    paths = workspace_factory(profile, "conflicts")

    # Incoming resume claims different dates for Backend Engineer at Northstar Cloud
    incoming_md = tmp_path / "conflict_resume.md"
    incoming_md.write_text(
        "## Experience\n"
        "Backend Engineer | Northstar Cloud | San Francisco, CA | Mar 2022 - Present\n",
        encoding="utf-8",
    )
    batch = ingest_to_staging(paths, [incoming_md], batch_id="conf_b")
    assert len(batch.conflicts) == 1
    conf = batch.conflicts[0]
    assert conf.field_name == "dates"
    role_pf = next(pf for pf in batch.pending_facts if pf.category == FactCategory.ROLE)
    assert role_pf.fact_status == FactStatus.CONFLICTING

    # Must block approval while conflict is unresolved
    with pytest.raises(ValueError, match="unresolved conflicts"):
        review_pending_fact(paths, "conf_b", role_pf.pending_id, approve=True)

    # Resolve conflict explicitly, then approve or reject cleanly
    resolve_conflict(
        paths,
        "conf_b",
        conf.conflict_id,
        ConflictResolutionStatus.KEPT_EXISTING,
        notes="Verified Jan 2023 start date is accurate.",
    )
    review_pending_fact(paths, "conf_b", role_pf.pending_id, approve=False, notes="Duplicate after resolution.")
