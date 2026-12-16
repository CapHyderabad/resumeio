"""Public company research dossier management separating verified facts from assumptions."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from resumeio.opportunities.jd_intake import safe_fetch_https_text
from resumeio.opportunities.schemas import CompanyFact, CompanyResearchDossier
from resumeio.storage import WorkspacePaths, save_application_yaml


def build_company_dossier_from_file(yaml_path: Path) -> CompanyResearchDossier:
    """Load and strictly validate a structured company research YAML file."""
    raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    return CompanyResearchDossier.model_validate(raw)


def fetch_public_company_snapshot(
    company_name: str,
    website_url: str,
) -> tuple[CompanyResearchDossier, str]:
    """Fetch basic verified company text via safe HTTPS and mark unverified areas as unknowns."""
    outcome = safe_fetch_https_text(website_url)
    today = date.today().isoformat()
    if not outcome.succeeded:
        dossier = CompanyResearchDossier(
            company_name=company_name,
            website=website_url,
            unknowns=[
                f"Public site fetch blocked/unavailable ({outcome.blocked_reason}); "
                "add verified product, user, business model, and team context manually."
            ],
        )
        return dossier, outcome.blocked_reason

    lines = [ln.strip() for ln in outcome.text.splitlines() if len(ln.strip()) >= 25]
    summary_excerpt = " ".join(lines[:4])[:420]
    verified_facts: list[CompanyFact] = []
    if summary_excerpt:
        verified_facts.append(
            CompanyFact(
                category="product_or_service",
                statement=summary_excerpt,
                source_url=website_url,
                retrieved_at=today,
                excerpt=summary_excerpt,
            )
        )

    dossier = CompanyResearchDossier(
        company_name=company_name,
        website=website_url,
        products_and_services=[outcome.page_title] if outcome.page_title else [],
        verified_facts=verified_facts,
        unknowns=[
            "Confirm target customer segments, business model, and team structure from public sources.",
        ],
    )
    return dossier, ""


def record_company_research(
    paths: WorkspacePaths,
    *,
    slug: str,
    dossier: CompanyResearchDossier,
) -> Path:
    """Persist validated CompanyResearchDossier under applications/<slug>/company.yaml."""
    return save_application_yaml(paths, slug, "company.yaml", dossier)


def create_minimal_unverified_dossier(company_name: str, website: str = "") -> CompanyResearchDossier:
    """Create a placeholder dossier marking unverified areas as unknowns rather than assumptions."""
    return CompanyResearchDossier(
        company_name=company_name or "Unspecified Company",
        website=website,
        assumptions=[],
        unknowns=[
            "Company products/services not yet researched with primary source citations.",
            "Target users, business model, and team expectations not yet verified.",
        ],
    )
