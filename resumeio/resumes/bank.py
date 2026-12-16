"""Resume Bank discovery, claim verification, reuse vs. tailor matching, and versioned registry."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Literal

import pypdf
from lxml import html as lxml_html
from pydantic import BaseModel, ConfigDict, Field

from resumeio.opportunities.schemas import ParsedJobDescription
from resumeio.schemas import CareerProfile, FactStatus, utc_now
from resumeio.storage import WorkspacePaths, read_yaml, save_application_yaml, write_yaml


class ResumeVariantEntry(BaseModel):
    """Metadata record for a previously generated tailored resume in resume-bank/."""

    model_config = ConfigDict(extra="forbid")

    variant_id: str = Field(min_length=1)
    role_focus: str = Field(min_length=1)
    kind: Literal["master", "tailored"] = "tailored"
    html_path: str = ""
    pdf_path: str = ""
    skills: list[str] = Field(default_factory=list)
    source_slug: str = ""
    created_at: datetime = Field(default_factory=utc_now)
    approved_by_user: bool = False
    parent_variant_id: str | None = None
    notes: str = ""


class ResumeBankRegistry(BaseModel):
    """Tracked non-overwriting index of Resume Bank variants."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    variants: list[ResumeVariantEntry] = Field(default_factory=list)


class ResumeVariantMatch(BaseModel):
    """Comparison result between an existing tailored resume variant and a target JD."""

    model_config = ConfigDict(extra="forbid")

    variant_id: str
    role_focus: str
    kind: Literal["master", "tailored"]
    pdf_path: str = ""
    html_path: str = ""
    match_score: float = Field(ge=0.0, le=1.0)
    covered_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)
    safe_to_reuse: bool = True
    claim_warnings: list[str] = Field(default_factory=list)
    rationale: str = ""


class ResumeBankMatchReport(BaseModel):
    """Resume Bank matching summary guiding reuse vs. fresh tailoring."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1)
    target_role: str = Field(min_length=1)
    evaluated_at: datetime = Field(default_factory=utc_now)
    variants_scanned: int = Field(ge=0)
    closest_match: ResumeVariantMatch | None = None
    all_matches: list[ResumeVariantMatch] = Field(default_factory=list)
    recommended_action: Literal["reuse_existing", "tailor_new", "no_existing_match"]
    recommendation_reason: str = Field(min_length=1)
    requires_user_approval: bool = True


def load_resume_bank_registry(paths: WorkspacePaths) -> ResumeBankRegistry:
    """Load `resume-bank/registry.yaml` safely."""
    raw = read_yaml(paths.resume_bank_dir / "registry.yaml", {})
    if not raw:
        return ResumeBankRegistry()
    return ResumeBankRegistry.model_validate(raw)


def _extract_variant_text(paths: WorkspacePaths, entry: ResumeVariantEntry) -> str:
    chunks: list[str] = [entry.role_focus, *entry.skills]
    if entry.html_path:
        p = paths.root / entry.html_path
        if p.exists():
            try:
                doc = lxml_html.fromstring(p.read_text(encoding="utf-8"))
                chunks.append(doc.text_content())
            except Exception:
                pass
    if entry.pdf_path and len(chunks) <= 2:
        p = paths.root / entry.pdf_path
        if p.exists():
            try:
                reader = pypdf.PdfReader(str(p))
                chunks.append("\n".join(page.extract_text() or "" for page in reader.pages))
            except Exception:
                pass
    return "\n".join(chunks).lower()


def verify_variant_claims_against_profile(
    paths: WorkspacePaths,
    entry: ResumeVariantEntry,
    profile: CareerProfile | None,
) -> list[str]:
    """Ensure a reusable variant does not contain rejected, outdated, or unsupported claims."""
    if profile is None:
        return []
    warnings: list[str] = []
    eligible_skills = {
        s.name.lower()
        for s in profile.skills
        if s.fact_status in (FactStatus.VERIFIED, FactStatus.USER_PROVIDED_UNVERIFIED)
    }
    for sk in entry.skills:
        if eligible_skills and sk.lower() not in eligible_skills:
            warnings.append(f"Skill '{sk}' in variant is no longer verified/active in profile.")

    text = _extract_variant_text(paths, entry)
    for rec in [*profile.fact_bank.roles, *profile.fact_bank.achievements, *profile.skills]:
        if rec.fact_status == FactStatus.REJECTED_OR_OUTDATED:
            needle = getattr(rec, "description", None) or getattr(rec, "name", None) or getattr(rec, "title", "")
            if needle and len(needle) > 6 and needle.lower() in text:
                warnings.append(f"Variant contains rejected/outdated claim: '{needle[:60]}'.")
    return warnings


def discover_resume_variants(paths: WorkspacePaths) -> list[ResumeVariantEntry]:
    """Discover previously generated tailored variants (never archival Master Resumes)."""
    reg = load_resume_bank_registry(paths)
    return [
        v
        for v in reg.variants
        if v.kind == "tailored"
        and not v.pdf_path.startswith("resume-bank/master/")
        and not v.html_path.startswith("resume-bank/master/")
    ]


def match_resume_bank(
    paths: WorkspacePaths,
    *,
    slug: str,
    parsed_jd: ParsedJobDescription,
    target_role: str,
    selected_skills: list[str],
    profile: CareerProfile | None = None,
    persist: bool = True,
) -> ResumeBankMatchReport:
    """Compare existing tailored variants against the target JD and recommend reuse or fresh generation."""
    variants = discover_resume_variants(paths)
    target_keywords = list(
        dict.fromkeys([*parsed_jd.required_skills, *parsed_jd.preferred_skills, *selected_skills])
    )
    if not target_keywords and target_role:
        target_keywords = [target_role]

    matches: list[ResumeVariantMatch] = []
    for entry in variants:
        text = _extract_variant_text(paths, entry)
        covered: list[str] = []
        missing: list[str] = []
        for kw in target_keywords:
            pat = rf"(?<![a-z0-9]){re.escape(kw.lower())}(?![a-z0-9])"
            if re.search(pat, text):
                covered.append(kw)
            else:
                missing.append(kw)

        keyword_ratio = len(covered) / max(1, len(target_keywords))
        role_bonus = 0.1 if target_role.lower() in entry.role_focus.lower() else 0.0
        req_missing = [s for s in parsed_jd.required_skills if s in missing]
        score = round(max(0.0, min(1.0, keyword_ratio + role_bonus - 0.05 * len(req_missing))), 3)
        claim_warnings = verify_variant_claims_against_profile(paths, entry, profile)

        matches.append(
            ResumeVariantMatch(
                variant_id=entry.variant_id,
                role_focus=entry.role_focus,
                kind=entry.kind,
                pdf_path=entry.pdf_path,
                html_path=entry.html_path,
                match_score=score,
                covered_keywords=covered,
                missing_keywords=missing,
                safe_to_reuse=not claim_warnings,
                claim_warnings=claim_warnings,
                rationale=(
                    f"Covers {len(covered)}/{len(target_keywords)} target terms"
                    + (f"; missing {len(missing)} terms ({', '.join(missing[:4])})" if missing else "; complete keyword coverage")
                    + ("; warning: contains outdated/unsupported claims" if claim_warnings else "")
                    + "."
                ),
            )
        )

    matches.sort(key=lambda m: (-int(m.safe_to_reuse), -m.match_score, m.variant_id))
    closest = matches[0] if matches else None

    if closest is None:
        action: Literal["reuse_existing", "tailor_new", "no_existing_match"] = "no_existing_match"
        reason = (
            "No existing tailored resumes found in resume-bank/; "
            "generate a fresh tailored resume from your verified profile after approval."
        )
    elif (
        closest.safe_to_reuse
        and closest.kind == "tailored"
        and closest.match_score >= 0.85
        and not any(s in closest.missing_keywords for s in parsed_jd.required_skills)
    ):
        action = "reuse_existing"
        reason = (
            f"Existing tailored variant '{closest.variant_id}' matches {closest.match_score:.0%} "
            "with all required JD terms covered and verified claims intact. Recommend reusing after approval."
        )
    else:
        action = "tailor_new"
        reason = (
            f"Closest variant '{closest.variant_id}' (score {closest.match_score:.0%}) "
            + ("carries outdated/unsupported claim warnings; " if not closest.safe_to_reuse else f"misses {len(closest.missing_keywords)} target terms; ")
            + "recommend generating a fresh tailored resume from your verified profile after approval."
        )

    report = ResumeBankMatchReport(
        slug=slug,
        target_role=target_role,
        variants_scanned=len(variants),
        closest_match=closest,
        all_matches=matches,
        recommended_action=action,
        recommendation_reason=reason,
        requires_user_approval=True,
    )
    if persist:
        save_application_yaml(paths, slug, "resume_bank_match.yaml", report)
    return report


def next_non_overwriting_paths(directory: Path, base_stem: str) -> tuple[str, Path, Path]:
    """Allocate a strictly fresh version suffix (v1, v2, ...) without overwriting existing files."""
    directory.mkdir(parents=True, exist_ok=True)
    version = 1
    while True:
        ver_tag = f"v{version}"
        html_path = directory / f"{base_stem}-{ver_tag}.html"
        pdf_path = directory / f"{base_stem}-{ver_tag}.pdf"
        if not html_path.exists() and not pdf_path.exists():
            return ver_tag, html_path, pdf_path
        version += 1


def register_tailored_variant(paths: WorkspacePaths, entry: ResumeVariantEntry) -> Path:
    """Append a new variant entry to `resume-bank/registry.yaml` without mutating prior entries."""
    reg = load_resume_bank_registry(paths)
    existing_ids = {v.variant_id for v in reg.variants}
    if entry.variant_id in existing_ids:
        raise ValueError(f"Variant '{entry.variant_id}' already exists; refusing to overwrite")
    reg.variants.append(entry)
    registry_path = paths.resume_bank_dir / "registry.yaml"
    write_yaml(registry_path, reg.model_dump(mode="json"))
    return registry_path
