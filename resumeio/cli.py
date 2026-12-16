"""Unified CLI entrypoint for Resumeio."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from resumeio.applications.tracker import (
    add_interview_stage,
    list_applications,
    run_application_workflow,
    update_application_tracking,
)
from resumeio.eligibility.conditions import CONSOLIDATED_DECISION_KEY
from resumeio.evidence.fact_bank import (
    format_staging_report,
    ingest_to_staging,
    resolve_conflict,
    review_pending_fact,
    set_fact_status,
)
from resumeio.interviews.prep import generate_interview_prep
from resumeio.opportunities.company_research import (
    build_company_dossier_from_file,
    fetch_public_company_snapshot,
    record_company_research,
)
from resumeio.opportunities.jd_intake import intake_opportunity
from resumeio.opportunities.schemas import (
    CompanyResearchDossier,
    EvidenceMapReport,
    OpportunityScorecard,
    ParsedJobDescription,
)
from resumeio.profile.onboarding import (
    initialize_or_update_profile,
    onboarding_summary,
    update_resume_style,
)
from resumeio.resumes.bank import match_resume_bank
from resumeio.resumes.tailor import generate_tailored_resume
from resumeio.schemas import ConflictResolutionStatus, FactStatus, VerificationStatus
from resumeio.scoring.scorer import record_eligibility_answer, score_opportunity
from resumeio import __version__
from resumeio.storage import (
    WorkspacePaths,
    default_workspace_dir,
    init_workspace,
    load_career_profile,
    load_staging_batch,
    read_yaml,
)


def _split_csv_arg(val: str | None) -> list[str] | None:
    if val is None:
        return None
    return [item.strip() for item in val.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resumeio",
        description="Resumeio — Local-First AI Career Intelligence & Resume Management CLI",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Workspace root directory (default: $RESUMEIO_WORKSPACE or ~/.resumeio/workspace)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-workspace", help="Create an isolated local Resumeio workspace")

    # Onboarding & profile
    p_init = sub.add_parser("init-profile", help="Initialize or update a career profile (supports partial profiles)")
    p_init.add_argument("--full-name", default=None)
    p_init.add_argument("--email", default=None)
    p_init.add_argument("--phone", default=None)
    p_init.add_argument("--location", default=None)
    p_init.add_argument("--website", default=None)
    p_init.add_argument("--linkedin", default=None)
    p_init.add_argument("--github", default=None)
    p_init.add_argument("--portfolio-url", default=None)
    p_init.add_argument("--headline", default=None)
    p_init.add_argument("--summary", default=None)
    p_init.add_argument("--industry", default=None)
    p_init.add_argument("--profession", default=None)
    p_init.add_argument("--career-stage", default=None)
    p_init.add_argument("--experience-years", type=float, default=None)
    p_init.add_argument("--target-roles", default=None, help="Comma-separated target roles")
    p_init.add_argument("--preferred-locations", default=None, help="Comma-separated locations")
    p_init.add_argument("--work-modes", default=None, help="Comma-separated: remote,hybrid,onsite")
    p_init.add_argument("--work-arrangements", default=None, help="Comma-separated allowed engagement types")
    p_init.add_argument("--excluded-employment-types", default=None, help="Comma-separated excluded employment types")
    p_init.add_argument("--min-score", type=float, default=None, help="Minimum competitiveness threshold (default 7.0)")
    p_init.add_argument("--career-goals", default=None)
    p_init.add_argument("--verified", action="store_true", help="Mark provided profile details as verified")

    p_style = sub.add_parser("configure-style", help="Configure resume visual style and sections")
    p_style.add_argument("--template", choices=["classic_clean", "modern_editorial"], default=None)
    p_style.add_argument("--paper-size", choices=["A4", "Letter"], default=None)
    p_style.add_argument("--accent-color", default=None)
    p_style.add_argument("--background-color", default=None)
    p_style.add_argument("--include-projects", choices=["true", "false"], default=None)
    p_style.add_argument("--max-skills", type=int, default=None)

    # Ingestion & Fact Bank
    p_ingest = sub.add_parser("ingest", help="Stage source documents into immutable sources + staging")
    p_ingest.add_argument("files", nargs="+", type=Path, help="Files to ingest")
    p_ingest.add_argument("--batch-id", help="Optional custom batch ID")

    p_report = sub.add_parser("staging-report", help="Display staging report for a batch")
    p_report.add_argument("batch_id")

    p_approve = sub.add_parser("approve", help="Approve a pending fact into the career profile")
    p_approve.add_argument("batch_id")
    p_approve.add_argument("pending_id")
    p_approve.add_argument("--notes", default="")
    p_approve.add_argument("--edits-json", default=None, help="JSON object of field edits")
    p_approve.add_argument(
        "--unverified",
        action="store_true",
        help="Approve as user_provided_unverified instead of verified",
    )

    p_reject = sub.add_parser("reject", help="Reject a pending fact")
    p_reject.add_argument("batch_id")
    p_reject.add_argument("pending_id")
    p_reject.add_argument("--notes", default="")

    p_conf = sub.add_parser("resolve-conflict", help="Resolve a conflict in staging")
    p_conf.add_argument("batch_id")
    p_conf.add_argument("conflict_id")
    p_conf.add_argument(
        "resolution",
        choices=[c.value for c in ConflictResolutionStatus if c != ConflictResolutionStatus.UNRESOLVED],
    )
    p_conf.add_argument("--notes", default="")

    p_fstat = sub.add_parser("set-fact-status", help="Update FactStatus on an existing career profile record")
    p_fstat.add_argument("record_id")
    p_fstat.add_argument("status", choices=[s.value for s in FactStatus])
    p_fstat.add_argument("--notes", default="")

    sub.add_parser("status", help="Show profile completeness, missing sections, and fact status counts")

    # Opportunities & Scoring
    p_jd = sub.add_parser("evaluate-intake", help="Capture and parse a job description under applications/<slug>/")
    p_jd.add_argument("--slug", required=True)
    p_jd.add_argument("--file", type=Path, default=None)
    p_jd.add_argument("--url", default="")
    p_jd.add_argument("--text", default="")
    p_jd.add_argument("--role-title", default="")
    p_jd.add_argument("--company-name", default="")

    p_co = sub.add_parser("record-company", help="Save or fetch public HTTPS company research")
    p_co.add_argument("--slug", required=True)
    p_co.add_argument("--file", type=Path, default=None)
    p_co.add_argument("--company-name", default="")
    p_co.add_argument("--fetch-url", default="")

    p_score = sub.add_parser("score-opportunity", help="Evaluate requirements, evidence, 1-10 score, and gate")
    p_score.add_argument("--slug", required=True)
    p_score.add_argument("--target-role", default=None)

    p_ans = sub.add_parser("answer-eligibility", help="Record consolidated opportunity condition decision")
    p_ans.add_argument("--slug", required=True)
    p_ans.add_argument("--condition", default=CONSOLIDATED_DECISION_KEY)
    p_ans.add_argument("--answer", required=True, help="Yes, proceed | No, skip | I need more information")
    p_ans.add_argument("--notes", default="")
    p_ans.add_argument("--save-global", action="store_true")

    p_show = sub.add_parser("show-assessment", help="Display persisted assessment report for an opportunity")
    p_show.add_argument("--slug", required=True)

    # Resumes & Bank
    p_bank = sub.add_parser("resume-bank-match", help="Compare evaluated opportunity against Resume Bank variants")
    p_bank.add_argument("--slug", required=True)

    p_tailored = sub.add_parser("generate-tailored", help="Generate an approved tailored resume")
    p_tailored.add_argument("--slug", required=True)
    p_tailored.add_argument("--approve", action="store_true")
    p_tailored.add_argument("--no-pdf", action="store_true")

    p_apply = sub.add_parser("apply", help="Run end-to-end evaluation and approval-gated resume workflow")
    p_apply.add_argument("--slug", required=True)
    p_apply.add_argument("--file", type=Path, default=None)
    p_apply.add_argument("--url", default="")
    p_apply.add_argument("--text", default="")
    p_apply.add_argument("--company-file", type=Path, default=None)
    p_apply.add_argument("--company-name", default="")
    p_apply.add_argument("--company-url", default="")
    p_apply.add_argument("--target-role", default=None)
    p_apply.add_argument("--use-existing", action="store_true")
    p_apply.add_argument("--approve", action="store_true")
    p_apply.add_argument("--reuse-variant", default=None)
    p_apply.add_argument("--no-pdf", action="store_true")

    # Application Tracking & Interviews
    sub.add_parser("applications", help="List tracked job applications and statuses")

    p_upd = sub.add_parser("update-application", help="Update application status, dates, outcome, or notes")
    p_upd.add_argument("--slug", required=True)
    p_upd.add_argument("--status", default=None)
    p_upd.add_argument("--applied-date", default=None)
    p_upd.add_argument("--follow-up-date", default=None)
    p_upd.add_argument("--outcome", default=None)
    p_upd.add_argument("--notes", default=None)

    p_stage = sub.add_parser("add-interview-stage", help="Log an interview stage for an application")
    p_stage.add_argument("--slug", required=True)
    p_stage.add_argument("--stage", required=True)
    p_stage.add_argument("--date", default="")
    p_stage.add_argument("--status", choices=["scheduled", "completed", "passed", "rejected", "cancelled"], default="scheduled")
    p_stage.add_argument("--notes", default="")

    p_prep = sub.add_parser("interview-prep", help="Generate grounded interview preparation material")
    p_prep.add_argument("--slug", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ws_root = (args.workspace if args.workspace is not None else default_workspace_dir()).expanduser().resolve()
    paths = WorkspacePaths(root=ws_root)

    if args.command == "init-workspace":
        cfg = init_workspace(paths)
        print(json.dumps({"workspace": str(paths.root), "config": cfg}, indent=2))
        return 0

    if args.command == "init-profile":
        profile = initialize_or_update_profile(
            paths,
            full_name=args.full_name,
            email=args.email,
            phone=args.phone,
            location=args.location,
            website=args.website,
            linkedin=args.linkedin,
            github=args.github,
            portfolio_url=args.portfolio_url,
            headline=args.headline,
            summary_narrative=args.summary,
            industry=args.industry,
            profession=args.profession,
            career_stage=args.career_stage,
            experience_years=args.experience_years,
            target_roles=_split_csv_arg(args.target_roles),
            preferred_locations=_split_csv_arg(args.preferred_locations),
            work_modes=_split_csv_arg(args.work_modes),
            work_arrangements=_split_csv_arg(args.work_arrangements),
            excluded_employment_types=_split_csv_arg(args.excluded_employment_types),
            min_competitiveness_score=args.min_score,
            career_goals=args.career_goals,
            verified=args.verified,
        )
        print(json.dumps(onboarding_summary(profile), indent=2))
        return 0

    if args.command == "configure-style":
        inc_proj = None
        if args.include_projects is not None:
            inc_proj = args.include_projects == "true"
        profile = update_resume_style(
            paths,
            template_name=args.template,
            paper_size=args.paper_size,
            accent_color=args.accent_color,
            background_color=args.background_color,
            include_projects_section=inc_proj,
            max_skills=args.max_skills,
        )
        print(json.dumps(profile.preferences.resume_format.model_dump(mode="json") if profile.preferences else {}, indent=2))
        return 0

    if args.command == "ingest":
        batch = ingest_to_staging(paths, args.files, batch_id=args.batch_id)
        print(format_staging_report(batch))
        return 0

    if args.command == "staging-report":
        batch = load_staging_batch(paths, args.batch_id)
        print(format_staging_report(batch))
        return 0

    if args.command == "approve":
        edits = json.loads(args.edits_json) if args.edits_json else None
        ver = VerificationStatus.UNVERIFIED if args.unverified else VerificationStatus.USER_VERIFIED
        fstat = FactStatus.USER_PROVIDED_UNVERIFIED if args.unverified else FactStatus.VERIFIED
        promoted_id = review_pending_fact(
            paths,
            args.batch_id,
            args.pending_id,
            approve=True,
            edits=edits,
            verification_status=ver,
            fact_status=fstat,
            notes=args.notes,
        )
        print(f"Approved {args.pending_id} -> {promoted_id} ({fstat.value})")
        return 0

    if args.command == "reject":
        review_pending_fact(paths, args.batch_id, args.pending_id, approve=False, notes=args.notes)
        print(f"Rejected {args.pending_id}")
        return 0

    if args.command == "resolve-conflict":
        rec = resolve_conflict(
            paths,
            args.batch_id,
            args.conflict_id,
            ConflictResolutionStatus(args.resolution),
            notes=args.notes,
        )
        print(f"Resolved {rec.conflict_id} -> {rec.resolution_status.value}")
        return 0

    if args.command == "set-fact-status":
        new_stat = set_fact_status(paths, args.record_id, FactStatus(args.status), notes=args.notes)
        print(f"Updated {args.record_id} -> {new_stat.value}")
        return 0

    if args.command == "status":
        profile = load_career_profile(paths)
        print(json.dumps(onboarding_summary(profile), indent=2))
        return 0

    if args.command == "evaluate-intake":
        profile = load_career_profile(paths)
        parsed = intake_opportunity(
            paths,
            slug=args.slug,
            text=args.text,
            file_path=args.file,
            source_url=args.url,
            role_title=args.role_title,
            company_name=args.company_name,
            extra_known_skills=[s.name for s in profile.skills],
        )
        print(json.dumps(parsed.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "record-company":
        if args.file is not None:
            dossier = build_company_dossier_from_file(args.file)
        elif args.fetch_url:
            dossier, warn = fetch_public_company_snapshot(args.company_name or args.slug, args.fetch_url)
            if warn:
                print(f"WARN: {warn}")
        else:
            raise ValueError("Provide --file or --fetch-url for record-company")
        out = record_company_research(paths, slug=args.slug, dossier=dossier)
        print(f"Saved company research -> {out}")
        return 0

    if args.command == "score-opportunity":
        parsed_raw = read_yaml(paths.application_file(args.slug, "jd_parsed.yaml"), None)
        if not parsed_raw:
            raise FileNotFoundError(f"Missing jd_parsed.yaml for '{args.slug}'")
        parsed = ParsedJobDescription.model_validate(parsed_raw)
        jd_path = paths.application_file(args.slug, "jd.md")
        raw_jd = jd_path.read_text(encoding="utf-8") if jd_path.exists() else ""
        comp_raw = read_yaml(paths.application_file(args.slug, "company.yaml"), None)
        dossier = CompanyResearchDossier.model_validate(comp_raw) if comp_raw else None
        profile = load_career_profile(paths)
        card, _ = score_opportunity(
            paths,
            slug=args.slug,
            parsed_jd=parsed,
            raw_jd_text=raw_jd,
            profile=profile,
            dossier=dossier,
            target_role=args.target_role,
            persist=True,
        )
        print(json.dumps(card.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "answer-eligibility":
        _, scorecard = record_eligibility_answer(
            paths,
            slug=args.slug,
            answer=args.answer,
            condition_key=args.condition,
            notes=args.notes,
            save_global=args.save_global,
        )
        print(json.dumps(scorecard.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "show-assessment":
        assess_path = paths.application_file(args.slug, "assessment.md")
        if not assess_path.exists():
            raise FileNotFoundError(f"No assessment.md found for '{args.slug}'")
        print(assess_path.read_text(encoding="utf-8"))
        return 0

    if args.command == "resume-bank-match":
        parsed_raw = read_yaml(paths.application_file(args.slug, "jd_parsed.yaml"), None)
        score_raw = read_yaml(paths.application_file(args.slug, "score.yaml"), None)
        ev_raw = read_yaml(paths.application_file(args.slug, "evidence_map.yaml"), None)
        if not parsed_raw or not score_raw or not ev_raw:
            raise FileNotFoundError(f"Run score-opportunity for '{args.slug}' first")
        parsed = ParsedJobDescription.model_validate(parsed_raw)
        scorecard = OpportunityScorecard.model_validate(score_raw)
        ev = EvidenceMapReport.model_validate(ev_raw)
        profile = load_career_profile(paths)
        report = match_resume_bank(
            paths,
            slug=args.slug,
            parsed_jd=parsed,
            target_role=scorecard.target_role_evaluated,
            selected_skills=ev.supported_skills_selected,
            profile=profile,
            persist=True,
        )
        print(json.dumps(report.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "generate-tailored":
        parsed_raw = read_yaml(paths.application_file(args.slug, "jd_parsed.yaml"), None)
        score_raw = read_yaml(paths.application_file(args.slug, "score.yaml"), None)
        if not parsed_raw or not score_raw:
            raise FileNotFoundError(f"Run score-opportunity for '{args.slug}' first")
        parsed = ParsedJobDescription.model_validate(parsed_raw)
        scorecard = OpportunityScorecard.model_validate(score_raw)
        jd_path = paths.application_file(args.slug, "jd.md")
        raw_jd = jd_path.read_text(encoding="utf-8") if jd_path.exists() else ""
        res = generate_tailored_resume(
            paths,
            slug=args.slug,
            parsed_jd=parsed,
            raw_jd_text=raw_jd,
            scorecard=scorecard,
            approved=args.approve,
            export_pdf=not args.no_pdf,
        )
        print(
            json.dumps(
                {
                    "variant_id": res.variant_id,
                    "html_path": str(res.app_html_path),
                    "pdf_path": str(res.app_pdf_path) if res.app_pdf_path else None,
                    "page_count": res.page_count,
                    "qa_passed": res.qa_report.passed,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "apply":
        audit = run_application_workflow(
            paths,
            slug=args.slug,
            jd_text=args.text,
            jd_file=args.file,
            jd_url=args.url,
            company_file=args.company_file,
            company_name=args.company_name,
            company_url=args.company_url,
            target_role=args.target_role,
            use_existing=args.use_existing,
            approve=args.approve,
            reuse_variant_id=args.reuse_variant,
            export_pdf=not args.no_pdf,
        )
        print(json.dumps(audit.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "applications":
        recs = list_applications(paths)
        print(json.dumps([r.model_dump(mode="json") for r in recs], indent=2))
        return 0

    if args.command == "update-application":
        rec = update_application_tracking(
            paths,
            slug=args.slug,
            status=args.status,
            application_date=args.applied_date,
            follow_up_date=args.follow_up_date,
            outcome=args.outcome,
            notes=args.notes,
        )
        print(json.dumps(rec.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "add-interview-stage":
        rec = add_interview_stage(
            paths,
            slug=args.slug,
            stage_name=args.stage,
            scheduled_date=args.date,
            status=args.status,
            notes=args.notes,
        )
        print(json.dumps(rec.model_dump(mode="json"), indent=2))
        return 0

    if args.command == "interview-prep":
        pkg = generate_interview_prep(paths, slug=args.slug, persist=True)
        print(json.dumps(pkg.model_dump(mode="json"), indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
