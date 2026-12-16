"""Workspace path resolution and YAML persistence for Resumeio."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from resumeio.schemas import (
    AchievementRecord,
    CareerPreferences,
    CareerProfile,
    CertificationRecord,
    ContactInfo,
    EducationRecord,
    EmploymentRole,
    FreelanceExperienceRecord,
    LeadershipRecord,
    ProjectFactBank,
    ProjectRecord,
    RoleFactBank,
    RoleTaxonomyGroup,
    SkillRecord,
    StagingBatch,
    SummaryRecord,
    utc_now,
)


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _validate_safe_id(value: str, label: str) -> str:
    """Reject empty IDs, directory separators, and traversal segments."""
    cleaned = (value or "").strip()
    if not cleaned or cleaned in (".", "..") or ".." in cleaned or not _SAFE_ID_RE.match(cleaned):
        raise ValueError(f"Invalid {label} '{value}': must match [A-Za-z0-9._-] without path traversal.")
    return cleaned


def default_workspace_dir() -> Path:
    """Return isolated per-user workspace outside the installed package and repository."""
    env_ws = os.environ.get("RESUMEIO_WORKSPACE", "").strip()
    if env_ws:
        return Path(env_ws).expanduser()
    return Path.home() / ".resumeio" / "workspace"


@dataclass(frozen=True)
class WorkspacePaths:
    """Resolved directories and canonical YAML paths for a local Resumeio workspace."""

    root: Path

    @property
    def config_file(self) -> Path:
        return self.root / "config.yaml"

    @property
    def knowledge_base(self) -> Path:
        return self.root / "knowledge-base"

    @property
    def sources_dir(self) -> Path:
        return self.knowledge_base / "sources"

    @property
    def staging_dir(self) -> Path:
        return self.knowledge_base / "staging"

    @property
    def facts_dir(self) -> Path:
        return self.knowledge_base / "facts"

    @property
    def profile_file(self) -> Path:
        return self.knowledge_base / "profile.yaml"

    @property
    def custom_taxonomy_file(self) -> Path:
        return self.knowledge_base / "taxonomy.yaml"

    @property
    def roles_file(self) -> Path:
        return self.facts_dir / "roles.yaml"

    @property
    def achievements_file(self) -> Path:
        return self.facts_dir / "achievements.yaml"

    @property
    def projects_file(self) -> Path:
        return self.facts_dir / "projects.yaml"

    @property
    def education_file(self) -> Path:
        return self.facts_dir / "education.yaml"

    @property
    def skills_file(self) -> Path:
        return self.facts_dir / "skills.yaml"

    @property
    def certifications_file(self) -> Path:
        return self.facts_dir / "certifications.yaml"

    @property
    def leadership_file(self) -> Path:
        return self.facts_dir / "leadership.yaml"

    @property
    def extracurriculars_file(self) -> Path:
        return self.facts_dir / "extracurriculars.yaml"

    @property
    def freelance_file(self) -> Path:
        return self.facts_dir / "freelance.yaml"

    @property
    def approval_audit_file(self) -> Path:
        return self.knowledge_base / "approval_audit.yaml"

    @property
    def applications_dir(self) -> Path:
        return self.root / "applications"

    @property
    def resume_bank_dir(self) -> Path:
        return self.root / "resume-bank"

    def application_dir(self, slug: str) -> Path:
        safe_slug = _validate_safe_id(slug, "slug")
        target = (self.applications_dir / safe_slug).resolve()
        if not target.is_relative_to(self.applications_dir.resolve()):
            raise ValueError(f"Unsafe application path for slug '{slug}'")
        return self.applications_dir / safe_slug

    def application_file(self, slug: str, filename: str) -> Path:
        safe_name = _validate_safe_id(filename, "filename")
        return self.application_dir(slug) / safe_name

    def batch_dir(self, batch_id: str) -> Path:
        safe_batch = _validate_safe_id(batch_id, "batch_id")
        target = (self.staging_dir / safe_batch).resolve()
        if not target.is_relative_to(self.staging_dir.resolve()):
            raise ValueError(f"Unsafe staging path for batch_id '{batch_id}'")
        return self.staging_dir / safe_batch

    def batch_file(self, batch_id: str) -> Path:
        return self.batch_dir(batch_id) / "batch.yaml"

    def ensure_dirs(self) -> None:
        dirs = (
            self.root,
            self.knowledge_base,
            self.sources_dir,
            self.staging_dir,
            self.facts_dir,
            self.applications_dir,
            self.resume_bank_dir,
        )
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            for d in dirs:
                try:
                    os.chmod(d, 0o700)
                except OSError:
                    pass


def init_workspace(paths: WorkspacePaths) -> dict[str, Any]:
    """Initialize an isolated local Resumeio user workspace with config.yaml."""
    paths.ensure_dirs()
    if not paths.config_file.exists():
        cfg: dict[str, Any] = {
            "schema_version": "1.0",
            "created_at": utc_now().isoformat(),
            "workspace_root": str(paths.root),
            "default_min_competitiveness_score": 7.0,
        }
        write_yaml(paths.config_file, cfg)
    else:
        cfg = read_yaml(paths.config_file, {})
    return cfg


def read_yaml(path: Path, default: Any) -> Any:
    """Read a YAML file safely, returning `default` if it does not exist."""
    if not path.exists():
        return default
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return default if raw is None else raw


def write_yaml(path: Path, data: Any) -> None:
    """Write deterministic, human-readable YAML to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = yaml.safe_dump(
        data,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )
    path.write_text(rendered, encoding="utf-8")


def load_career_profile(paths: WorkspacePaths) -> CareerProfile:
    """Load and validate the canonical CareerProfile from disk."""
    profile_raw = read_yaml(paths.profile_file, {})
    roles_raw = read_yaml(paths.roles_file, [])
    achievements_raw = read_yaml(paths.achievements_file, [])
    projects_raw = read_yaml(paths.projects_file, [])
    education_raw = read_yaml(paths.education_file, [])
    skills_raw = read_yaml(paths.skills_file, [])
    certs_raw = read_yaml(paths.certifications_file, [])
    leadership_raw = read_yaml(paths.leadership_file, [])
    extracurriculars_raw = read_yaml(paths.extracurriculars_file, [])
    freelance_raw = read_yaml(paths.freelance_file, [])

    contact = (
        ContactInfo.model_validate(profile_raw["contact"])
        if profile_raw.get("contact")
        else None
    )
    preferences = (
        CareerPreferences.model_validate(profile_raw["preferences"])
        if profile_raw.get("preferences")
        else None
    )
    summary = (
        SummaryRecord.model_validate(profile_raw["summary"])
        if profile_raw.get("summary")
        else None
    )

    roles = [EmploymentRole.model_validate(r) for r in roles_raw]
    achievements = [AchievementRecord.model_validate(a) for a in achievements_raw]
    projects = [ProjectRecord.model_validate(p) for p in projects_raw]
    education = [EducationRecord.model_validate(e) for e in education_raw]
    skills = [SkillRecord.model_validate(s) for s in skills_raw]
    certifications = [CertificationRecord.model_validate(c) for c in certs_raw]
    leadership = [LeadershipRecord.model_validate(item) for item in leadership_raw]
    extracurriculars = [LeadershipRecord.model_validate(item) for item in extracurriculars_raw]
    freelance_experience = [
        FreelanceExperienceRecord.model_validate(item) for item in freelance_raw
    ]

    return CareerProfile(
        schema_version=profile_raw.get("schema_version", "1.0"),
        updated_at=profile_raw.get("updated_at", utc_now()),
        contact=contact,
        preferences=preferences,
        summary=summary,
        fact_bank=RoleFactBank(roles=roles, achievements=achievements),
        project_bank=ProjectFactBank(projects=projects),
        education=education,
        skills=skills,
        certifications=certifications,
        leadership=leadership,
        extracurriculars=extracurriculars,
        freelance_experience=freelance_experience,
    )


def save_career_profile(paths: WorkspacePaths, profile: CareerProfile) -> None:
    """Validate and persist CareerProfile into knowledge-base YAML files."""
    validated = CareerProfile.model_validate(profile.model_dump(mode="python"))
    paths.ensure_dirs()

    profile_payload: dict[str, Any] = {
        "schema_version": validated.schema_version,
        "updated_at": utc_now().isoformat(),
        "contact": validated.contact.model_dump(mode="json") if validated.contact else None,
        "preferences": (
            validated.preferences.model_dump(mode="json") if validated.preferences else None
        ),
        "summary": validated.summary.model_dump(mode="json") if validated.summary else None,
    }
    write_yaml(paths.profile_file, profile_payload)
    write_yaml(
        paths.roles_file,
        [r.model_dump(mode="json") for r in validated.fact_bank.roles],
    )
    write_yaml(
        paths.achievements_file,
        [a.model_dump(mode="json") for a in validated.fact_bank.achievements],
    )
    write_yaml(
        paths.projects_file,
        [p.model_dump(mode="json") for p in validated.project_bank.projects],
    )
    write_yaml(
        paths.education_file,
        [e.model_dump(mode="json") for e in validated.education],
    )
    write_yaml(
        paths.skills_file,
        [s.model_dump(mode="json") for s in validated.skills],
    )
    write_yaml(
        paths.certifications_file,
        [c.model_dump(mode="json") for c in validated.certifications],
    )
    write_yaml(
        paths.leadership_file,
        [item.model_dump(mode="json") for item in validated.leadership],
    )
    write_yaml(
        paths.extracurriculars_file,
        [item.model_dump(mode="json") for item in validated.extracurriculars],
    )
    write_yaml(
        paths.freelance_file,
        [item.model_dump(mode="json") for item in validated.freelance_experience],
    )


def load_custom_taxonomy(paths: WorkspacePaths) -> list[RoleTaxonomyGroup]:
    """Load optional user-defined role taxonomy groups from knowledge-base/taxonomy.yaml."""
    raw = read_yaml(paths.custom_taxonomy_file, [])
    if isinstance(raw, dict):
        raw = raw.get("groups", [])
    return [RoleTaxonomyGroup.model_validate(item) for item in (raw or [])]


def load_staging_batch(paths: WorkspacePaths, batch_id: str) -> StagingBatch:
    """Load and validate a staging batch."""
    batch_path = paths.batch_file(batch_id)
    if not batch_path.exists():
        raise FileNotFoundError(f"Staging batch not found: {batch_id}")
    raw = read_yaml(batch_path, {})
    return StagingBatch.model_validate(raw)


def save_staging_batch(paths: WorkspacePaths, batch: StagingBatch) -> Path:
    """Persist a staging batch to `knowledge-base/staging/<batch_id>/batch.yaml`."""
    batch_path = paths.batch_file(batch.batch_id)
    write_yaml(batch_path, batch.model_dump(mode="json"))
    return batch_path


def append_audit_entry(paths: WorkspacePaths, entry: dict[str, Any]) -> None:
    """Append an approval, conflict-resolution, or profile decision to approval_audit.yaml."""
    records = read_yaml(paths.approval_audit_file, [])
    records.append({"timestamp": utc_now().isoformat(), **entry})
    write_yaml(paths.approval_audit_file, records)


def save_application_yaml(
    paths: WorkspacePaths,
    slug: str,
    filename: str,
    model: Any,
) -> Path:
    """Persist a Pydantic model or dict under applications/<slug>/."""
    target = paths.application_file(slug, filename)
    payload = model.model_dump(mode="json") if hasattr(model, "model_dump") else model
    write_yaml(target, payload)
    return target


def save_application_text(
    paths: WorkspacePaths,
    slug: str,
    filename: str,
    content: str,
) -> Path:
    """Persist a Markdown or text artifact under applications/<slug>/."""
    target = paths.application_file(slug, filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
