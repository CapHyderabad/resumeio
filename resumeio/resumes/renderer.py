"""Deterministic HTML and optional cross-platform headless browser PDF renderer."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import jinja2
import pypdf
from pydantic import BaseModel, ConfigDict, Field

from resumeio.opportunities.schemas import OpportunityEligibility, OpportunityScorecard
from resumeio.resumes.humanize import HumanizeAuditReport, audit_resume_fields
from resumeio.schemas import CareerProfile, ResumeStyleConfig


def find_chrome_binary() -> Path | None:
    """Locate Chrome/Chromium cross-platform without failing if absent."""
    env_bin = os.environ.get("RESUMEIO_CHROME_BIN", "").strip()
    if env_bin and Path(env_bin).exists():
        return Path(env_bin)

    candidates = [
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/chromium"),
        Path("/usr/bin/chromium-browser"),
    ]
    for cand in candidates:
        if cand.exists():
            return cand

    for exe in ("google-chrome", "chromium", "chromium-browser"):
        resolved = shutil.which(exe)
        if resolved:
            return Path(resolved)
    return None


def authorize_tailored_generation(scorecard: OpportunityScorecard) -> None:
    """Enforce configurable competitiveness threshold AND eligible status before tailored generation."""
    if scorecard.opportunity_eligibility != OpportunityEligibility.ELIGIBLE:
        raise PermissionError(
            f"Tailored resume generation blocked: opportunity eligibility is "
            f"'{scorecard.opportunity_eligibility.value}'."
        )
    if scorecard.competitiveness_score < scorecard.min_threshold:
        raise PermissionError(
            f"Tailored resume generation blocked: competitiveness_score "
            f"{scorecard.competitiveness_score} is below {scorecard.min_threshold:.1f}."
        )
    if not scorecard.gate_passed:
        raise PermissionError("Tailored resume generation blocked: gate_passed is False.")


class ResumeHeaderModel(BaseModel):
    """Approved header and contact details for resume rendering."""

    model_config = ConfigDict(extra="forbid")

    full_name: str
    headline: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    website: str = ""
    linkedin: str = ""
    github: str = ""
    portfolio_url: str = ""


class ResumeExperienceItem(BaseModel):
    """Single verified employment or independent freelance entry."""

    model_config = ConfigDict(extra="forbid")

    title: str
    organization: str
    date_range: str
    location: str = ""
    summary: str = ""
    bullets: list[str] = Field(default_factory=list)


class ResumeProjectItem(BaseModel):
    """Independent/portfolio project rendered only when user enables project section."""

    model_config = ConfigDict(extra="forbid")

    name: str
    context: str = ""
    date_range: str = ""
    description: str
    outcomes: list[str] = Field(default_factory=list)


class ResumeEducationItem(BaseModel):
    """Academic credential record."""

    model_config = ConfigDict(extra="forbid")

    degree: str
    institution: str
    date_range: str = ""


class ResumeCertificationItem(BaseModel):
    """Verified certification or license entry."""

    model_config = ConfigDict(extra="forbid")

    name: str
    issuer: str = ""
    date_earned: str = ""


class ResumeActivityItem(BaseModel):
    """Leadership or extracurricular entry."""

    model_config = ConfigDict(extra="forbid")

    title: str
    organization: str = ""
    date_range: str = ""
    category_label: str = "Leadership"


class ResumeOutputDocument(BaseModel):
    """Canonical resume output schema containing strictly professional content (zero internal metadata)."""

    model_config = ConfigDict(extra="forbid")

    header: ResumeHeaderModel
    summary_narrative: str = ""
    experience: list[ResumeExperienceItem] = Field(default_factory=list)
    freelance: list[ResumeExperienceItem] = Field(default_factory=list)
    projects: list[ResumeProjectItem] = Field(default_factory=list)
    education: list[ResumeEducationItem] = Field(default_factory=list)
    certifications: list[ResumeCertificationItem] = Field(default_factory=list)
    leadership_and_extracurriculars: list[ResumeActivityItem] = Field(default_factory=list)
    selected_skills: list[str] = Field(default_factory=list)


def run_humanize_stage(doc: ResumeOutputDocument) -> HumanizeAuditReport:
    """Execute Humanize AI Writing audit across rendered resume prose fields."""
    fields: list[tuple[str, str]] = []
    if doc.header.headline:
        fields.append(("header.headline", doc.header.headline))
    if doc.summary_narrative:
        fields.append(("summary.narrative", doc.summary_narrative))
    for idx, role in enumerate(doc.experience):
        if role.summary:
            fields.append((f"experience[{idx}].summary", role.summary))
        for b_idx, bullet in enumerate(role.bullets):
            fields.append((f"experience[{idx}].bullet[{b_idx}]", bullet))
    for idx, fl in enumerate(doc.freelance):
        if fl.summary:
            fields.append((f"freelance[{idx}].summary", fl.summary))
        for b_idx, bullet in enumerate(fl.bullets):
            fields.append((f"freelance[{idx}].bullet[{b_idx}]", bullet))
    for idx, proj in enumerate(doc.projects):
        fields.append((f"projects[{idx}].description", proj.description))
    return audit_resume_fields(fields)


def render_document_to_outputs(
    package_root: Path | None = None,
    *,
    doc: ResumeOutputDocument,
    profile: CareerProfile,
    html_path: Path,
    pdf_path: Path | None = None,
    export_pdf: bool = True,
) -> tuple[Path, Path | None, int | None, str]:
    """Render ResumeOutputDocument to HTML and (when Chrome is present) PDF."""
    style: ResumeStyleConfig = (
        profile.preferences.resume_format if profile.preferences else ResumeStyleConfig()
    )
    pkg_dir = package_root or Path(__file__).resolve().parents[1]
    templates_dir = pkg_dir / "templates"
    if not templates_dir.exists():
        templates_dir = Path(__file__).resolve().parents[1] / "templates"
    template_file = f"{style.template_name}.html.j2"
    css_file = templates_dir / "styles" / f"{style.template_name}.css"
    if not (templates_dir / template_file).exists():
        template_file = "classic_clean.html.j2"
        css_file = templates_dir / "styles" / "classic_clean.css"

    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(templates_dir)),
        autoescape=jinja2.select_autoescape(["html", "j2"]),
    )
    template = env.get_template(template_file)
    inline_css = css_file.read_text(encoding="utf-8")
    rendered_html = template.render(doc=doc, style=style, inline_css=inline_css)

    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(rendered_html, encoding="utf-8")

    actual_pdf: Path | None = None
    page_count: int | None = None
    extracted_text = ""

    chrome = find_chrome_binary() if export_pdf else None
    if export_pdf and pdf_path is not None and chrome is not None:
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp_dir:
            cmd = [
                str(chrome),
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={tmp_dir}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.resolve().as_uri(),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if proc.returncode == 0 and pdf_path.exists():
                actual_pdf = pdf_path
                reader = pypdf.PdfReader(str(pdf_path))
                page_count = len(reader.pages)
                extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages)

    return html_path, actual_pdf, page_count, extracted_text
