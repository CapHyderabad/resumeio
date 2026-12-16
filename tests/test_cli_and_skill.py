"""CLI, JSON schema, PDF rendering, and Agent Skill structure tests."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from resumeio.cli import main
from resumeio.resumes.renderer import find_chrome_binary
from resumeio.schemas import CareerProfile
from resumeio.opportunities.schemas import OpportunityScorecard, ParsedJobDescription
from resumeio.applications.tracker import ApplicationRecord


def test_cli_init_ingest_apply_and_interview_prep(tmp_path: Path) -> None:
    ws = tmp_path / "cli_ws"
    ws.mkdir()

    assert (
        main(
            [
                "--workspace",
                str(ws),
                "init-profile",
                "--full-name",
                "Jordan Taylor",
                "--email",
                "jordan@example.com",
                "--profession",
                "Software Engineering",
                "--target-roles",
                "Backend Engineer,Software Developer",
                "--work-modes",
                "remote,hybrid",
                "--verified",
            ]
        )
        == 0
    )

    repo_root = Path(__file__).resolve().parents[1]
    sample_resume = repo_root / "examples" / "sample-resume-software.md"
    sample_jd = repo_root / "examples" / "sample-jd-software.md"

    assert main(["--workspace", str(ws), "ingest", str(sample_resume), "--batch-id", "b_cli"]) == 0
    assert main(["--workspace", str(ws), "staging-report", "b_cli"]) == 0
    assert main(["--workspace", str(ws), "status"]) == 0

    # Approve skills, roles, achievements from staging report
    from resumeio.evidence.fact_bank import review_pending_fact
    from resumeio.storage import WorkspacePaths, load_staging_batch

    paths = WorkspacePaths(root=ws)
    batch = load_staging_batch(paths, "b_cli")
    for pf in batch.pending_facts:
        if pf.category.value in ("role", "achievement", "skill", "education", "summary"):
            review_pending_fact(paths, "b_cli", pf.pending_id, approve=True)

    assert main(["--workspace", str(ws), "apply", "--slug", "acme-cli", "--file", str(sample_jd), "--no-pdf"]) == 0
    assert main(["--workspace", str(ws), "show-assessment", "--slug", "acme-cli"]) == 0
    assert (
        main(
            [
                "--workspace",
                str(ws),
                "apply",
                "--slug",
                "acme-cli",
                "--use-existing",
                "--approve",
                "--no-pdf",
            ]
        )
        == 0
    )
    assert main(["--workspace", str(ws), "interview-prep", "--slug", "acme-cli"]) == 0
    assert main(["--workspace", str(ws), "applications"]) == 0


def test_init_workspace_isolation_and_python_m_resumeio(tmp_path: Path, monkeypatch) -> None:
    import os

    iso_ws = tmp_path / "isolated_user_ws"
    monkeypatch.setenv("RESUMEIO_WORKSPACE", str(iso_ws))
    assert main(["init-workspace"]) == 0
    assert (iso_ws / "config.yaml").exists()
    assert (iso_ws / "knowledge-base").is_dir()
    assert (iso_ws / "applications").is_dir()
    assert (iso_ws / "resume-bank").is_dir()
    if os.name == "posix":
        assert (iso_ws.stat().st_mode & 0o777) == 0o700

    proc = subprocess.run(
        [sys.executable, "-m", "resumeio", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "resumeio" in proc.stdout.lower()


def test_optional_chrome_pdf_export_when_available(tmp_path: Path) -> None:
    chrome = find_chrome_binary()
    if chrome is None:
        return
    from resumeio.applications.tracker import run_application_workflow
    from tests.conftest import make_developer_profile
    from resumeio.storage import WorkspacePaths, save_career_profile
    import pypdf

    ws = tmp_path / "pdf_ws"
    ws.mkdir()
    paths = WorkspacePaths(root=ws)
    paths.ensure_dirs()
    save_career_profile(paths, make_developer_profile())
    repo_root = Path(__file__).resolve().parents[1]
    sample_jd = repo_root / "examples" / "sample-jd-software.md"
    rec = run_application_workflow(
        paths,
        slug="acme-pdf",
        jd_file=sample_jd,
        approve=True,
        export_pdf=True,
    )
    assert rec.pdf_output_path
    pdf_file = ws / rec.pdf_output_path
    assert pdf_file.exists()
    reader = pypdf.PdfReader(str(pdf_file))
    text = "\n".join(p.extract_text() or "" for p in reader.pages)
    assert "Jordan Taylor" in text
    assert "Backend Engineer" in text
    assert "file://" not in text.lower()


def test_agent_skill_and_antigravity_manifest_valid() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    skill_md = repo_root / ".agents" / "skills" / "resumeio" / "SKILL.md"
    assert skill_md.exists()
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    assert "name: resumeio" in text
    assert "Engine Preflight Check" in text
    assert "skill-only conversational mode" in text.lower()
    for ref in (
        "onboarding-and-profile.md",
        "fact-verification-and-evidence.md",
        "jd-evaluation-and-scoring.md",
        "opportunity-conditions-review.md",
        "resume-generation-and-qa.md",
        "applications-and-interviews.md",
    ):
        assert (repo_root / ".agents" / "skills" / "resumeio" / "references" / ref).exists()

    plugin_json = json.loads((repo_root / "adapters" / "antigravity" / "plugin.json").read_text(encoding="utf-8"))
    allowed_keys = {"name", "displayName", "version", "description", "logo", "suggestedPrompts", "author", "homepage", "repository", "disabled"}
    assert set(plugin_json.keys()).issubset(allowed_keys)
    assert plugin_json["name"] == "resumeio"


def test_schemas_dir_populated_and_valid() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    for schema_name, model in (
        ("career_profile.schema.json", CareerProfile),
        ("parsed_jd.schema.json", ParsedJobDescription),
        ("scorecard.schema.json", OpportunityScorecard),
        ("application_record.schema.json", ApplicationRecord),
    ):
        schema_file = repo_root / "schemas" / schema_name
        assert schema_file.exists(), f"Missing {schema_file}"
        loaded = json.loads(schema_file.read_text(encoding="utf-8"))
        assert loaded["title"] == model.__name__


def test_applications_package_importable_and_not_gitignored() -> None:
    import importlib
    import shutil
    import subprocess

    app_pkg = importlib.import_module("resumeio.applications")
    tracker_mod = importlib.import_module("resumeio.applications.tracker")
    assert hasattr(tracker_mod, "run_application_workflow")
    assert hasattr(tracker_mod, "list_applications")
    assert app_pkg.__file__ is not None

    repo_root = Path(__file__).resolve().parents[1]
    if (repo_root / ".git").exists() and shutil.which("git"):
        ignored = subprocess.run(
            ["git", "check-ignore", "resumeio/applications/__init__.py", "resumeio/applications/tracker.py"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        assert ignored.returncode == 1, f"Package files must not be gitignored: {ignored.stdout}"
