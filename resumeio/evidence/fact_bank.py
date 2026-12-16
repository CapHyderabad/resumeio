"""Staging orchestration, duplicate/conflict detection, and 5-state Fact Bank verification."""

from __future__ import annotations

import re
import uuid
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from resumeio.evidence.ingest import extract_pending_facts, extract_text, stage_immutable_source
from resumeio.schemas import (
    AchievementRecord,
    AchievementVersion,
    ApprovalDecision,
    ApprovalStatus,
    CareerPreferences,
    CareerProfile,
    CertificationRecord,
    ConflictRecord,
    ConflictResolutionStatus,
    ContactInfo,
    DuplicateMatch,
    EducationRecord,
    EmploymentRole,
    FactCategory,
    FactStatus,
    FreelanceExperienceRecord,
    LeadershipRecord,
    MetricValue,
    PendingFact,
    ProjectRecord,
    SkillRecord,
    StagingBatch,
    SummaryRecord,
    VerificationStatus,
    utc_now,
)
from resumeio.storage import (
    WorkspacePaths,
    append_audit_entry,
    load_career_profile,
    load_staging_batch,
    save_career_profile,
    save_staging_batch,
)

NUM_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)?%?")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def _similarity(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    tokens_a, tokens_b = set(na.split()), set(nb.split())
    jaccard = len(tokens_a & tokens_b) / max(1, len(tokens_a | tokens_b))
    seq = SequenceMatcher(None, na, nb).ratio()
    return round(0.5 * jaccard + 0.5 * seq, 3)


def _strip_numbers(text: str) -> str:
    return _norm(NUM_TOKEN_RE.sub("", text))


def _extract_numbers(text: str) -> list[str]:
    return NUM_TOKEN_RE.findall(text)


def _canonical_text_for_pending(fact: PendingFact) -> str:
    p = fact.payload
    if fact.category == FactCategory.ACHIEVEMENT:
        return str(p.get("original_information") or p.get("description") or "")
    if fact.category == FactCategory.ROLE:
        return f"{p.get('title', '')} {p.get('company', '')} {p.get('start_date', '')} {p.get('end_date', '')}"
    if fact.category == FactCategory.SKILL:
        return str(p.get("name", ""))
    if fact.category == FactCategory.EDUCATION:
        return f"{p.get('degree', '')} {p.get('institution', '')}"
    if fact.category == FactCategory.PROJECT:
        return f"{p.get('name', '')} {p.get('description', '')}"
    if fact.category == FactCategory.CERTIFICATION:
        return f"{p.get('name', '')} {p.get('issuer', '')}"
    if fact.category == FactCategory.CONTACT:
        return f"{p.get('full_name', '')} {p.get('email', '')}"
    return str(p)


def detect_duplicates_and_conflicts(
    pending_facts: list[PendingFact],
    profile: CareerProfile,
) -> tuple[list[DuplicateMatch], list[ConflictRecord]]:
    """Compare incoming pending facts against approved profile records and same-batch peers."""
    duplicates: list[DuplicateMatch] = []
    conflicts: list[ConflictRecord] = []

    def add_conflict(
        category: FactCategory,
        field_name: str,
        existing_id: str,
        existing_value: str,
        incoming: PendingFact,
        incoming_value: str,
        reason: str,
    ) -> None:
        cid = f"conf_{uuid.uuid4().hex[:8]}"
        conflicts.append(
            ConflictRecord(
                conflict_id=cid,
                category=category,
                field_name=field_name,
                existing_id=existing_id,
                existing_value=existing_value,
                incoming_pending_id=incoming.pending_id,
                incoming_value=incoming_value,
                reason=reason,
            )
        )
        incoming.conflict_ids.append(cid)
        incoming.fact_status = FactStatus.CONFLICTING

    # 1. Compare against existing profile records
    for fact in pending_facts:
        p = fact.payload
        if fact.category == FactCategory.CONTACT and profile.contact is not None:
            for field_name in ("email", "phone", "full_name"):
                existing_val = getattr(profile.contact, field_name, "")
                incoming_val = str(p.get(field_name, ""))
                if existing_val and incoming_val and _norm(existing_val) != _norm(incoming_val):
                    add_conflict(
                        FactCategory.CONTACT,
                        field_name,
                        profile.contact.id,
                        existing_val,
                        fact,
                        incoming_val,
                        f"Incoming contact {field_name} differs from existing profile.",
                    )

        elif fact.category == FactCategory.ROLE:
            inc_company = _norm(str(p.get("company", "")))
            inc_title = _norm(str(p.get("title", "")))
            inc_dates = f"{p.get('start_date', '')} - {p.get('end_date', '')}"
            for role in profile.fact_bank.roles:
                sim = _similarity(
                    f"{role.title} {role.company} {role.start_date} {role.end_date}",
                    _canonical_text_for_pending(fact),
                )
                if sim >= 0.85:
                    dup = DuplicateMatch(
                        incoming_pending_id=fact.pending_id,
                        existing_id=role.id,
                        existing_scope="master",
                        similarity=sim,
                        reason="Matches existing approved employment role.",
                    )
                    duplicates.append(dup)
                    fact.duplicate_of.append(dup)
                elif _norm(role.company) == inc_company and inc_company:
                    if _norm(role.title) == inc_title and (
                        _norm(role.start_date) != _norm(str(p.get("start_date", "")))
                        or _norm(role.end_date) != _norm(str(p.get("end_date", "")))
                    ):
                        add_conflict(
                            FactCategory.ROLE,
                            "dates",
                            role.id,
                            f"{role.start_date} - {role.end_date}",
                            fact,
                            inc_dates,
                            f"Same company & title ({role.company} / {role.title}) with differing dates.",
                        )
                    elif (
                        _norm(role.start_date) == _norm(str(p.get("start_date", "")))
                        and _norm(role.title) != inc_title
                    ):
                        add_conflict(
                            FactCategory.ROLE,
                            "title",
                            role.id,
                            role.title,
                            fact,
                            str(p.get("title", "")),
                            f"Same company & start date ({role.company}) with differing title.",
                        )

        elif fact.category == FactCategory.ACHIEVEMENT:
            inc_desc = str(p.get("original_information") or p.get("description") or "")
            inc_nums = _extract_numbers(inc_desc)
            inc_stem = _strip_numbers(inc_desc)
            for ach in profile.fact_bank.achievements:
                ach_nums = _extract_numbers(ach.original_information)
                stem_sim = _similarity(_strip_numbers(ach.original_information), inc_stem)
                if stem_sim >= 0.80 and inc_nums and ach_nums and inc_nums != ach_nums:
                    add_conflict(
                        FactCategory.ACHIEVEMENT,
                        "supporting_metrics",
                        ach.id,
                        ach.original_information,
                        fact,
                        inc_desc,
                        f"Similar achievement with conflicting metrics ({ach_nums} vs {inc_nums}).",
                    )
                    continue
                sim = _similarity(ach.original_information, inc_desc)
                if sim >= 0.82:
                    dup = DuplicateMatch(
                        incoming_pending_id=fact.pending_id,
                        existing_id=ach.id,
                        existing_scope="master",
                        similarity=sim,
                        reason="Matches existing approved achievement.",
                    )
                    duplicates.append(dup)
                    fact.duplicate_of.append(dup)

        elif fact.category == FactCategory.EDUCATION:
            inc_inst = _norm(str(p.get("institution", "")))
            inc_deg = _norm(str(p.get("degree", "")))
            for edu in profile.education:
                if _norm(edu.institution) == inc_inst and _norm(edu.degree) == inc_deg:
                    inc_grad = str(p.get("graduation_date", ""))
                    if edu.graduation_date and inc_grad and _norm(edu.graduation_date) != _norm(inc_grad):
                        add_conflict(
                            FactCategory.EDUCATION,
                            "graduation_date",
                            edu.id,
                            edu.graduation_date,
                            fact,
                            inc_grad,
                            "Same institution & degree with differing graduation date.",
                        )
                    else:
                        dup = DuplicateMatch(
                            incoming_pending_id=fact.pending_id,
                            existing_id=edu.id,
                            existing_scope="master",
                            similarity=1.0,
                            reason="Matches existing approved education record.",
                        )
                        duplicates.append(dup)
                        fact.duplicate_of.append(dup)

        elif fact.category == FactCategory.SKILL:
            inc_name = _norm(str(p.get("name", "")))
            for sk in profile.skills:
                if _norm(sk.name) == inc_name and inc_name:
                    dup = DuplicateMatch(
                        incoming_pending_id=fact.pending_id,
                        existing_id=sk.id,
                        existing_scope="master",
                        similarity=1.0,
                        reason="Skill already exists in profile inventory.",
                    )
                    duplicates.append(dup)
                    fact.duplicate_of.append(dup)

    # 2. Within-batch duplicate & conflict detection
    for idx, left in enumerate(pending_facts):
        for right in pending_facts[idx + 1 :]:
            if left.category != right.category:
                continue
            left_txt = _canonical_text_for_pending(left)
            right_txt = _canonical_text_for_pending(right)
            if left.category == FactCategory.ACHIEVEMENT:
                l_nums, r_nums = _extract_numbers(left_txt), _extract_numbers(right_txt)
                stem_sim = _similarity(_strip_numbers(left_txt), _strip_numbers(right_txt))
                if stem_sim >= 0.80 and l_nums and r_nums and l_nums != r_nums:
                    add_conflict(
                        FactCategory.ACHIEVEMENT,
                        "supporting_metrics",
                        left.pending_id,
                        left_txt,
                        right,
                        right_txt,
                        f"Conflicting metrics within staging batch ({l_nums} vs {r_nums}).",
                    )
                    continue
            sim = _similarity(left_txt, right_txt)
            if sim >= 0.85:
                dup = DuplicateMatch(
                    incoming_pending_id=right.pending_id,
                    existing_id=left.pending_id,
                    existing_scope="staging",
                    similarity=sim,
                    reason="Duplicate or near-duplicate within same staging batch.",
                )
                duplicates.append(dup)
                right.duplicate_of.append(dup)

    return duplicates, conflicts


def format_staging_report(batch: StagingBatch) -> str:
    """Render a human-readable Markdown staging report."""
    lines: list[str] = [
        f"# Staging Report: `{batch.batch_id}`",
        "",
        f"- **Created:** {batch.created_at.isoformat()}",
        f"- **Sources staged:** {len(batch.sources)}",
        f"- **Pending facts:** {len(batch.pending_facts)}",
        f"- **Duplicates flagged:** {len(batch.duplicates)}",
        f"- **Conflicts flagged:** {len(batch.conflicts)}",
        "",
        "## Source Diagnostics",
    ]
    for src, diag in zip(batch.sources, batch.diagnostics):
        lines.append(
            f"- `{src.source_id}` (`{src.original_filename}`, `{src.source_type.value}`, "
            f"`sha256:{src.sha256[:12]}`): {diag.word_count} words, "
            f"text_layer={diag.has_text_layer}"
        )
        for w in diag.warnings:
            lines.append(f"  - WARN: {w}")

    lines.append("")
    lines.append("## Pending Facts (Awaiting User Review)")
    for pf in batch.pending_facts:
        summary = _canonical_text_for_pending(pf)
        flags = []
        if pf.duplicate_of:
            flags.append(f"dup:{len(pf.duplicate_of)}")
        if pf.conflict_ids:
            flags.append(f"conflict:{','.join(pf.conflict_ids)}")
        flag_str = f" [{' | '.join(flags)}]" if flags else ""
        lines.append(
            f"- `{pf.pending_id}` ({pf.category.value} | {pf.fact_status.value} | "
            f"src:{pf.source.source_id}@{pf.source.location}){flag_str}: {summary}"
        )

    if batch.conflicts:
        lines.append("")
        lines.append("## Conflicts Requiring Resolution")
        for conf in batch.conflicts:
            lines.append(
                f"- `{conf.conflict_id}` [{conf.resolution_status.value}] ({conf.category.value}.{conf.field_name}): "
                f"{conf.reason} | existing=`{conf.existing_value}` vs incoming=`{conf.incoming_value}`"
            )

    return "\n".join(lines) + "\n"


def ingest_to_staging(
    paths: WorkspacePaths,
    input_files: list[Path],
    batch_id: str | None = None,
) -> StagingBatch:
    """Ingest documents into immutable sources + isolated staging without auto-promoting."""
    paths.ensure_dirs()
    resolved_batch_id = batch_id or f"batch_{utc_now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    batch_dir = paths.batch_dir(resolved_batch_id)
    extracted_dir = batch_dir / "extracted"
    extracted_dir.mkdir(parents=True, exist_ok=True)

    sources = []
    diagnostics = []
    all_pending: list[PendingFact] = []

    for file_path in input_files:
        src_ref = stage_immutable_source(file_path, paths.sources_dir)
        text, diag = extract_text(Path(src_ref.immutable_path), src_ref)
        ext_path = extracted_dir / f"{src_ref.source_id}.txt"
        ext_path.write_text(text, encoding="utf-8")
        src_ref = src_ref.model_copy(update={"extracted_text_path": str(ext_path)})

        sources.append(src_ref)
        diagnostics.append(diag)
        all_pending.extend(extract_pending_facts(text, src_ref))

    profile = load_career_profile(paths)
    duplicates, conflicts = detect_duplicates_and_conflicts(all_pending, profile)

    batch = StagingBatch(
        batch_id=resolved_batch_id,
        sources=sources,
        diagnostics=diagnostics,
        pending_facts=all_pending,
        duplicates=duplicates,
        conflicts=conflicts,
    )
    save_staging_batch(paths, batch)
    (batch_dir / "report.md").write_text(format_staging_report(batch), encoding="utf-8")
    return batch


def resolve_conflict(
    paths: WorkspacePaths,
    batch_id: str,
    conflict_id: str,
    resolution: ConflictResolutionStatus,
    notes: str = "",
) -> ConflictRecord:
    """Explicitly resolve a flagged staging conflict."""
    if resolution == ConflictResolutionStatus.UNRESOLVED:
        raise ValueError("Resolution cannot be UNRESOLVED")
    batch = load_staging_batch(paths, batch_id)
    target = next((c for c in batch.conflicts if c.conflict_id == conflict_id), None)
    if target is None:
        raise KeyError(f"Conflict not found: {conflict_id}")
    target.resolution_status = resolution
    target.resolved_at = utc_now()
    target.resolution_notes = notes

    # Update attached pending fact status when all its conflicts are resolved
    pending = next((pf for pf in batch.pending_facts if pf.pending_id == target.incoming_pending_id), None)
    if pending is not None:
        conflict_lookup = {c.conflict_id: c for c in batch.conflicts}
        still_open = any(
            conflict_lookup[cid].resolution_status == ConflictResolutionStatus.UNRESOLVED
            for cid in pending.conflict_ids
            if cid in conflict_lookup
        )
        if not still_open:
            pending.fact_status = (
                FactStatus.REJECTED_OR_OUTDATED
                if resolution in (ConflictResolutionStatus.KEPT_EXISTING, ConflictResolutionStatus.REJECTED)
                else FactStatus.PENDING_CONFIRMATION
            )

    save_staging_batch(paths, batch)
    append_audit_entry(
        paths,
        {
            "action": "resolve_conflict",
            "batch_id": batch_id,
            "conflict_id": conflict_id,
            "resolution": resolution.value,
            "notes": notes,
        },
    )
    return target


def _promote_fact(
    profile: CareerProfile,
    fact: PendingFact,
    payload: dict[str, Any],
    decision: ApprovalDecision,
    verification_status: VerificationStatus,
    fact_status: FactStatus,
    role_id_map: dict[str, str],
) -> str:
    common = {
        "source": fact.source,
        "fact_status": fact_status,
        "verification_status": verification_status,
        "approval_status": ApprovalStatus.APPROVED,
        "confidence": fact.confidence,
        "approval_log": [decision],
        "verified_fields": [],
    }

    if fact.category == FactCategory.CONTACT:
        cid = payload.get("id") or f"contact_{uuid.uuid4().hex[:8]}"
        profile.contact = ContactInfo(id=cid, **payload, **common)
        return cid

    if fact.category == FactCategory.PREFERENCES:
        pid = payload.get("id") or f"pref_{uuid.uuid4().hex[:8]}"
        profile.preferences = CareerPreferences(id=pid, **payload, **common)
        return pid

    if fact.category == FactCategory.ROLE:
        rid = payload.get("id") or f"role_{uuid.uuid4().hex[:8]}"
        role_id_map[fact.pending_id] = rid
        profile.fact_bank.roles.append(EmploymentRole(id=rid, **payload, **common))
        return rid

    if fact.category == FactCategory.ACHIEVEMENT:
        aid = payload.get("id") or f"ach_{uuid.uuid4().hex[:8]}"
        raw_role_id = str(payload.get("role_id", "independent"))
        resolved_role_id = role_id_map.get(raw_role_id, raw_role_id)
        known_roles = {r.id for r in profile.fact_bank.roles} | {"independent"}
        if resolved_role_id not in known_roles:
            resolved_role_id = "independent"

        original_info = str(
            fact.payload.get("original_information") or payload.get("original_information") or ""
        )
        metrics = [
            MetricValue.model_validate(m) for m in payload.get("supporting_metrics", [])
        ]
        versions = [
            AchievementVersion(
                version_id="v1",
                label="original",
                description=original_info,
                action=str(payload.get("action", "")),
                result=str(payload.get("result", "")),
                metrics=metrics,
                skills_involved=list(payload.get("skills_involved", [])),
                role_categories=list(payload.get("role_categories", [])),
            )
        ]
        profile.fact_bank.achievements.append(
            AchievementRecord(
                id=aid,
                role_id=resolved_role_id,
                original_information=original_info,
                description=str(payload.get("description", original_info)),
                action=str(payload.get("action", "")),
                result=str(payload.get("result", "")),
                supporting_metrics=metrics,
                skills_involved=list(payload.get("skills_involved", [])),
                role_categories=list(payload.get("role_categories", [])),
                versions=versions,
                **common,
            )
        )
        return aid

    if fact.category == FactCategory.PROJECT:
        proj_id = payload.get("id") or f"proj_{uuid.uuid4().hex[:8]}"
        profile.project_bank.projects.append(ProjectRecord(id=proj_id, **payload, **common))
        return proj_id

    if fact.category == FactCategory.EDUCATION:
        edu_id = payload.get("id") or f"edu_{uuid.uuid4().hex[:8]}"
        profile.education.append(EducationRecord(id=edu_id, **payload, **common))
        return edu_id

    if fact.category == FactCategory.SKILL:
        sk_id = payload.get("id") or f"skill_{uuid.uuid4().hex[:8]}"
        profile.skills.append(SkillRecord(id=sk_id, **payload, **common))
        return sk_id

    if fact.category == FactCategory.CERTIFICATION:
        cert_id = payload.get("id") or f"cert_{uuid.uuid4().hex[:8]}"
        profile.certifications.append(CertificationRecord(id=cert_id, **payload, **common))
        return cert_id

    if fact.category == FactCategory.LEADERSHIP:
        lead_id = payload.get("id") or f"lead_{uuid.uuid4().hex[:8]}"
        profile.leadership.append(LeadershipRecord(id=lead_id, **payload, **common))
        return lead_id

    if fact.category == FactCategory.EXTRACURRICULAR:
        ext_id = payload.get("id") or f"extra_{uuid.uuid4().hex[:8]}"
        profile.extracurriculars.append(LeadershipRecord(id=ext_id, **payload, **common))
        return ext_id

    if fact.category == FactCategory.FREELANCE:
        fl_id = payload.get("id") or f"freelance_{uuid.uuid4().hex[:8]}"
        profile.freelance_experience.append(FreelanceExperienceRecord(id=fl_id, **payload, **common))
        return fl_id

    if fact.category == FactCategory.SUMMARY:
        sum_id = payload.get("id") or f"sum_{uuid.uuid4().hex[:8]}"
        profile.summary = SummaryRecord(id=sum_id, **payload, **common)
        return sum_id

    raise ValueError(f"Unsupported fact category: {fact.category}")


def review_pending_fact(
    paths: WorkspacePaths,
    batch_id: str,
    pending_id: str,
    approve: bool,
    edits: dict[str, Any] | None = None,
    verification_status: VerificationStatus = VerificationStatus.USER_VERIFIED,
    fact_status: FactStatus | None = None,
    notes: str = "",
    role_id_map: dict[str, str] | None = None,
) -> str | None:
    """Explicitly approve (promoting to CareerProfile) or reject a staged PendingFact."""
    batch = load_staging_batch(paths, batch_id)
    fact = next((pf for pf in batch.pending_facts if pf.pending_id == pending_id), None)
    if fact is None:
        raise KeyError(f"Pending fact not found: {pending_id}")
    if fact.approval_status != ApprovalStatus.PENDING:
        raise ValueError(
            f"Pending fact '{pending_id}' already reviewed ({fact.approval_status.value})"
        )

    if not approve:
        decision = ApprovalDecision(
            status=ApprovalStatus.REJECTED,
            fact_status=FactStatus.REJECTED_OR_OUTDATED,
            reviewer="user",
            notes=notes or "Rejected during staging review.",
        )
        fact.approval_status = ApprovalStatus.REJECTED
        fact.fact_status = FactStatus.REJECTED_OR_OUTDATED
        save_staging_batch(paths, batch)
        append_audit_entry(
            paths,
            {
                "action": "reject_fact",
                "batch_id": batch_id,
                "pending_id": pending_id,
                "category": fact.category.value,
                "source_id": fact.source.source_id,
                "notes": decision.notes,
            },
        )
        return None

    conflict_lookup = {c.conflict_id: c for c in batch.conflicts}
    unresolved = [
        cid
        for cid in fact.conflict_ids
        if cid in conflict_lookup
        and conflict_lookup[cid].resolution_status == ConflictResolutionStatus.UNRESOLVED
    ]
    if unresolved:
        raise ValueError(
            f"Cannot approve '{pending_id}' with unresolved conflicts: {unresolved}"
        )

    merged_payload = {**fact.payload, **(edits or {})}
    if fact.category == FactCategory.ACHIEVEMENT and "original_information" in fact.payload:
        merged_payload["original_information"] = fact.payload["original_information"]

    persisted_role_map = {
        pf.pending_id: pf.promoted_id
        for pf in batch.pending_facts
        if pf.category == FactCategory.ROLE and pf.promoted_id
    }
    if role_id_map:
        persisted_role_map.update(role_id_map)

    resolved_fact_status = fact_status or (
        FactStatus.VERIFIED
        if verification_status != VerificationStatus.UNVERIFIED
        else FactStatus.USER_PROVIDED_UNVERIFIED
    )
    decision = ApprovalDecision(
        status=ApprovalStatus.APPROVED,
        fact_status=resolved_fact_status,
        reviewer="user",
        notes=notes or "Approved by user.",
    )

    profile = load_career_profile(paths)
    promoted_id = _promote_fact(
        profile=profile,
        fact=fact,
        payload=merged_payload,
        decision=decision,
        verification_status=verification_status,
        fact_status=resolved_fact_status,
        role_id_map=persisted_role_map,
    )
    save_career_profile(paths, profile)

    if role_id_map is not None and fact.category == FactCategory.ROLE:
        role_id_map[fact.pending_id] = promoted_id

    fact.approval_status = ApprovalStatus.APPROVED
    fact.fact_status = resolved_fact_status
    fact.verification_status = verification_status
    fact.promoted_id = promoted_id
    save_staging_batch(paths, batch)
    append_audit_entry(
        paths,
        {
            "action": "approve_fact",
            "batch_id": batch_id,
            "pending_id": pending_id,
            "promoted_id": promoted_id,
            "category": fact.category.value,
            "fact_status": resolved_fact_status.value,
            "source_id": fact.source.source_id,
            "notes": decision.notes,
        },
    )
    return promoted_id


def set_fact_status(
    paths: WorkspacePaths,
    record_id: str,
    new_status: FactStatus,
    notes: str = "",
) -> FactStatus:
    """Update the verification/fact status of an existing CareerProfile record by ID."""
    profile = load_career_profile(paths)
    all_records = [
        *( [profile.contact] if profile.contact else [] ),
        *( [profile.preferences] if profile.preferences else [] ),
        *( [profile.summary] if profile.summary else [] ),
        *profile.fact_bank.roles,
        *profile.fact_bank.achievements,
        *profile.project_bank.projects,
        *profile.education,
        *profile.skills,
        *profile.certifications,
        *profile.leadership,
        *profile.extracurriculars,
        *profile.freelance_experience,
    ]
    target = next((rec for rec in all_records if rec.id == record_id), None)
    if target is None:
        raise KeyError(f"Profile record not found: {record_id}")

    target.fact_status = new_status
    if new_status == FactStatus.VERIFIED:
        target.verification_status = VerificationStatus.USER_VERIFIED
        target.approval_status = ApprovalStatus.APPROVED
    elif new_status == FactStatus.REJECTED_OR_OUTDATED:
        target.approval_status = ApprovalStatus.REJECTED
    elif new_status == FactStatus.PENDING_CONFIRMATION:
        target.approval_status = ApprovalStatus.PENDING
    target.approval_log.append(
        ApprovalDecision(
            status=target.approval_status,
            fact_status=new_status,
            reviewer="user",
            notes=notes or f"Status updated to {new_status.value}.",
        )
    )
    save_career_profile(paths, profile)
    append_audit_entry(
        paths,
        {
            "action": "set_fact_status",
            "record_id": record_id,
            "new_status": new_status.value,
            "notes": notes,
        },
    )
    return new_status


def add_achievement_version(
    paths: WorkspacePaths,
    achievement_id: str,
    label: str,
    description: str,
    action: str = "",
    result: str = "",
    metrics: list[MetricValue] | None = None,
    skills_involved: list[str] | None = None,
    role_categories: list[str] | None = None,
    notes: str = "",
) -> AchievementRecord:
    """Append a tailored phrasing version while keeping original_information immutable."""
    profile = load_career_profile(paths)
    ach = next((a for a in profile.fact_bank.achievements if a.id == achievement_id), None)
    if ach is None:
        raise KeyError(f"Achievement not found: {achievement_id}")

    next_num = len(ach.versions) + 1
    version = AchievementVersion(
        version_id=f"v{next_num}",
        label=label,
        description=description,
        action=action or ach.action,
        result=result or ach.result,
        metrics=metrics if metrics is not None else ach.supporting_metrics,
        skills_involved=skills_involved if skills_involved is not None else ach.skills_involved,
        role_categories=role_categories if role_categories is not None else ach.role_categories,
        notes=notes,
    )
    ach.versions.append(version)
    save_career_profile(paths, profile)
    return ach
