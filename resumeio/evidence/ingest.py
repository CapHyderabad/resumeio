"""Immutable source ingestion, multi-format text extraction, and pending fact staging."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import uuid
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from pypdf import PdfReader

from resumeio.schemas import (
    ApprovalStatus,
    ConfidenceLevel,
    FactCategory,
    FactStatus,
    ParseDiagnostic,
    PendingFact,
    SourceRef,
    SourceType,
    VerificationStatus,
)

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "ft",
    "\ufb06": "st",
}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_-]+/?", re.I)

METRIC_RE = re.compile(
    r"(?:[~≈]?\s*\$?\d+(?:[.,]\d+)?(?:\s*[kKmMbB%xX+])?(?:\s*(?:ms|s|sec|seconds|min|minutes|hrs|hours|days|weeks|months|years|users|teams|services|rps|qps))?)"
)

MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
DATE_SPAN_RE = re.compile(
    rf"((?:{MONTHS}\s+\d{{4}}|\d{{4}})\s*(?:-|–|—|to)\s*(?:{MONTHS}\s+\d{{4}}|\d{{4}}|Present|Current))",
    re.I,
)


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file without modifying it."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sanitize_filename(name: str) -> str:
    """Sanitize filename for safe local storage."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "source_file"


def infer_source_type(path: Path, explicit: SourceType | None = None) -> SourceType:
    """Infer SourceType from file extension or JSON/CSV structure."""
    if explicit is not None:
        return explicit
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return SourceType.PDF
    if suffix == ".docx":
        return SourceType.DOCX
    if suffix in (".md", ".markdown"):
        return SourceType.MARKDOWN
    if suffix == ".txt":
        return SourceType.TEXT
    if suffix == ".csv":
        name_low = path.name.lower()
        if any(k in name_low for k in ("positions", "skills", "education", "certifications", "profile")):
            return SourceType.LINKEDIN_EXPORT
        return SourceType.CSV
    if suffix == ".json":
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return SourceType.JSON_CONVERSATION
        sample = payload[0] if isinstance(payload, list) and payload else payload
        if isinstance(sample, dict):
            if "mapping" in sample:
                return SourceType.CHATGPT_EXPORT
            if "chat_messages" in sample:
                return SourceType.CLAUDE_EXPORT
            if any(k in sample for k in ("turns", "contents", "candidates", "gemini")):
                return SourceType.GEMINI_EXPORT
            if any(k in sample for k in ("positions", "firstName", "headline", "educations")):
                return SourceType.LINKEDIN_EXPORT
        return SourceType.JSON_CONVERSATION
    raise ValueError(f"Unsupported file extension '{suffix}' for {path.name}")


def stage_immutable_source(
    input_path: Path,
    sources_dir: Path,
    explicit_type: SourceType | None = None,
) -> SourceRef:
    """Copy `input_path` into `sources_dir` read-only (0o444) without altering original."""
    if not input_path.exists() or not input_path.is_file():
        raise FileNotFoundError(f"Source file not found: {input_path}")

    sources_dir.mkdir(parents=True, exist_ok=True)
    source_type = infer_source_type(input_path, explicit_type)
    sha256 = compute_sha256(input_path)
    safe_name = sanitize_filename(input_path.name)
    immutable_name = f"{sha256[:12]}_{safe_name}"
    dest = sources_dir / immutable_name

    if dest.exists():
        existing_hash = compute_sha256(dest)
        if existing_hash != sha256:
            raise RuntimeError(
                f"Immutable source collision at {dest}: hash mismatch ({existing_hash} != {sha256})"
            )
    else:
        shutil.copy2(input_path, dest)
        os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)

    return SourceRef(
        source_id=f"src_{sha256[:12]}",
        source_type=source_type,
        original_filename=input_path.name,
        immutable_path=str(dest),
        sha256=sha256,
        location="full_document",
    )


def _replace_ligatures(text: str) -> tuple[str, int]:
    count = 0
    for lig, rep in LIGATURE_MAP.items():
        if lig in text:
            count += text.count(lig)
            text = text.replace(lig, rep)
    return text, count


def _extract_pdf(path: Path) -> tuple[str, int, bool, list[str]]:
    warnings: list[str] = []
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        warnings.append("PDF is encrypted; text extraction may be incomplete or empty.")
        return "", len(reader.pages), False, warnings

    pages_text: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = page.extract_text() or ""
        pages_text.append(f"--- Page {idx} ---\n{txt.strip()}")

    combined = "\n\n".join(pages_text).strip()
    combined, lig_count = _replace_ligatures(combined)
    if lig_count:
        warnings.append(f"Normalized {lig_count} PDF ligature glyph(s).")

    words = [w for w in combined.split() if not w.startswith("---") and w != "Page"]
    has_text = len(words) >= 5
    if not has_text:
        warnings.append(
            "PDF has minimal or no extractable text layer (possibly scanned/image-only)."
        )
    return combined, len(reader.pages), has_text, warnings


def _docx_para_text(paragraph_el: Any) -> str:
    parts: list[str] = []
    for el in paragraph_el.iter():
        if el.tag == W_NS + "t":
            parts.append(el.text or "")
        elif el.tag == W_NS + "tab":
            parts.append("\t")
        elif el.tag in (W_NS + "br", W_NS + "cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _extract_docx(path: Path) -> tuple[str, list[str]]:
    warnings: list[str] = []
    doc = DocxDocument(str(path))
    parts: list[str] = []

    headers_footers: list[str] = []
    for section in doc.sections:
        for hf in (section.header, section.footer, section.first_page_header):
            text = "\n".join(p.text.strip() for p in hf.paragraphs if p.text.strip())
            if text and text not in headers_footers:
                headers_footers.append(text)
    if headers_footers:
        warnings.append(
            "Recovered text from Word header/footer (ATS parsers frequently drop headers/footers)."
        )
        parts.extend(headers_footers)

    table_count = 0
    for child in doc.element.body.iterchildren():
        if child.tag == W_NS + "p":
            txt = _docx_para_text(child)
            if txt:
                parts.append(txt)
        elif child.tag == W_NS + "tbl":
            table_count += 1
            for row in child.findall(".//" + W_NS + "tr"):
                cells = []
                for cell in row.findall(".//" + W_NS + "tc"):
                    cell_text = " ".join(
                        _docx_para_text(p) for p in cell.findall(".//" + W_NS + "p")
                    ).strip()
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    parts.append(" | ".join(cells))

    if table_count:
        warnings.append(f"Flattened {table_count} DOCX table(s); tables can scramble ATS order.")

    combined, lig_count = _replace_ligatures("\n".join(parts))
    if lig_count:
        warnings.append(f"Normalized {lig_count} ligature glyph(s).")
    return combined, warnings


def _extract_conversation_json(path: Path, source_type: SourceType) -> tuple[str, list[str]]:
    warnings: list[str] = []
    raw = json.loads(path.read_text(encoding="utf-8"))

    if source_type == SourceType.LINKEDIN_EXPORT and isinstance(raw, dict):
        return json.dumps(raw, indent=2), ["Structured LinkedIn JSON export loaded for staging."]

    conversations = raw if isinstance(raw, list) else [raw]
    lines: list[str] = []

    for conv_idx, conv in enumerate(conversations, start=1):
        if not isinstance(conv, dict):
            continue
        title = conv.get("title") or conv.get("name") or f"Conversation {conv_idx}"
        lines.append(f"## {title}")

        if "mapping" in conv and isinstance(conv["mapping"], dict):
            msg_nodes = []
            for node_id, node in conv["mapping"].items():
                msg = (node or {}).get("message")
                if not isinstance(msg, dict):
                    continue
                role = (msg.get("author") or {}).get("role", "unknown")
                content = msg.get("content") or {}
                parts = content.get("parts") or []
                text = "\n".join(str(p) for p in parts if isinstance(p, str)).strip()
                if text:
                    create_time = msg.get("create_time") or 0
                    msg_nodes.append((create_time, node_id, role, text))
            msg_nodes.sort(key=lambda item: item[0])
            for idx, (_, _, role, text) in enumerate(msg_nodes, start=1):
                lines.append(f"[{role.upper()} #{idx}] {text}")
            continue

        if "chat_messages" in conv and isinstance(conv["chat_messages"], list):
            for idx, msg in enumerate(conv["chat_messages"], start=1):
                if not isinstance(msg, dict):
                    continue
                role = msg.get("sender") or msg.get("role") or "unknown"
                text = msg.get("text") or ""
                if not text and isinstance(msg.get("content"), list):
                    text = "\n".join(
                        c.get("text", "") for c in msg["content"] if isinstance(c, dict)
                    )
                if str(text).strip():
                    lines.append(f"[{str(role).upper()} #{idx}] {str(text).strip()}")
            continue

        for key in ("messages", "turns", "contents", "history"):
            if key in conv and isinstance(conv[key], list):
                for idx, msg in enumerate(conv[key], start=1):
                    if not isinstance(msg, dict):
                        continue
                    role = msg.get("role") or msg.get("author") or "unknown"
                    text = msg.get("text") or msg.get("content") or ""
                    if not text and isinstance(msg.get("parts"), list):
                        text = "\n".join(
                            p.get("text", str(p)) if isinstance(p, dict) else str(p)
                            for p in msg["parts"]
                        )
                    if str(text).strip():
                        lines.append(f"[{str(role).upper()} #{idx}] {str(text).strip()}")
                break

    if not lines:
        warnings.append(
            f"No conversation messages recognized in {source_type.value} JSON payload."
        )
    else:
        warnings.append(
            "Conversation export extracted; only user-authored claims should be approved after review."
        )
    return "\n\n".join(lines), warnings


def extract_text(
    immutable_path: Path,
    source_ref: SourceRef,
) -> tuple[str, ParseDiagnostic]:
    """Extract plain text and produce a quality diagnostic for a staged source."""
    stype = source_ref.source_type
    warnings: list[str] = []
    page_count: int | None = None
    has_text_layer = True

    if stype == SourceType.PDF or immutable_path.suffix.lower() == ".pdf":
        text, page_count, has_text_layer, warnings = _extract_pdf(immutable_path)
    elif stype == SourceType.DOCX or immutable_path.suffix.lower() == ".docx":
        text, warnings = _extract_docx(immutable_path)
    elif immutable_path.suffix.lower() == ".json":
        text, warnings = _extract_conversation_json(immutable_path, stype)
    else:
        try:
            text = immutable_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = immutable_path.read_text(encoding="latin-1")
            warnings.append("File was not UTF-8; decoded using latin-1 fallback.")
        text, lig_count = _replace_ligatures(text)
        if lig_count:
            warnings.append(f"Normalized {lig_count} ligature glyph(s).")

    diagnostic = ParseDiagnostic(
        source_id=source_ref.source_id,
        original_filename=source_ref.original_filename,
        source_type=stype,
        char_count=len(text),
        word_count=len(text.split()),
        page_count=page_count,
        has_text_layer=has_text_layer,
        warnings=warnings,
    )
    return text, diagnostic


def _new_pending_id(prefix: str) -> str:
    return f"pend_{prefix}_{uuid.uuid4().hex[:8]}"


def _extract_metrics_from_text(text: str) -> list[dict[str, Any]]:
    metrics: list[dict[str, Any]] = []
    for m in METRIC_RE.finditer(text):
        token = m.group(0).strip()
        if not any(ch.isdigit() for ch in token):
            continue
        if re.fullmatch(r"(?:19|20)\d{2}", token):
            continue
        metrics.append(
            {
                "name": "extracted_metric",
                "value": token,
                "unit": "",
                "baseline": "",
                "confidence": ConfidenceLevel.AS_WRITTEN.value,
                "notes": "Auto-detected numeric token; confirm unit and baseline.",
            }
        )
    return metrics


def _parse_role_header(header_line: str) -> dict[str, str] | None:
    clean = re.sub(r"^#{1,4}\s*", "", header_line).strip()
    if "|" in clean:
        parts = [p.strip() for p in clean.split("|") if p.strip()]
        if len(parts) >= 3:
            title = parts[0]
            company = parts[1]
            location = parts[2] if len(parts) >= 4 else ""
            dates = parts[-1]
            span = DATE_SPAN_RE.search(dates)
            start_date, end_date = (dates, "Present")
            if span:
                start_date, end_date = [
                    s.strip()
                    for s in re.split(r"\s*(?:-|–|—|\bto\b)\s*", span.group(1), maxsplit=1)
                ]
            return {
                "title": title,
                "company": company,
                "location": location,
                "start_date": start_date,
                "end_date": end_date,
            }

    span = DATE_SPAN_RE.search(clean)
    if span:
        prefix = clean[: span.start()].strip(" |-—–,")
        start_date, end_date = [
            s.strip() for s in re.split(r"\s*(?:-|–|—|\bto\b)\s*", span.group(1), maxsplit=1)
        ]
        for sep in (" at ", " — ", " - ", ", "):
            if sep in prefix:
                left, right = prefix.split(sep, 1)
                return {
                    "title": left.strip(),
                    "company": right.strip(),
                    "location": "",
                    "start_date": start_date,
                    "end_date": end_date,
                }
    return None


def _build_source_ref(base: SourceRef, location: str, excerpt: str) -> SourceRef:
    return base.model_copy(update={"location": location, "excerpt": excerpt[:240]})


def _extract_from_csv(text: str, base_source: SourceRef) -> list[PendingFact]:
    """Parse structured LinkedIn/CSV career exports without guessing missing fields."""
    pending: list[PendingFact] = []
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return pending
    lowered_cols = {c.lower().strip(): c for c in reader.fieldnames if c}

    for idx, row in enumerate(reader, start=1):
        norm_row = {k.lower().strip(): (v or "").strip() for k, v in row.items() if k}
        if "company name" in lowered_cols or "title" in lowered_cols:
            title = norm_row.get("title", "")
            company = norm_row.get("company name") or norm_row.get("company", "")
            start_date = norm_row.get("started on") or norm_row.get("start date", "")
            end_date = norm_row.get("finished on") or norm_row.get("end date") or "Present"
            loc = norm_row.get("location", "")
            desc = norm_row.get("description", "")
            if title and company and start_date:
                role_pid = _new_pending_id("role")
                pending.append(
                    PendingFact(
                        pending_id=role_pid,
                        category=FactCategory.ROLE,
                        payload={
                            "title": title,
                            "company": company,
                            "start_date": start_date,
                            "end_date": end_date,
                            "location": loc,
                            "is_current": end_date.lower() in ("present", "current", ""),
                        },
                        source=_build_source_ref(base_source, f"csv_row_{idx}", f"{title} at {company}"),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )
                if desc:
                    for b_idx, line in enumerate(desc.splitlines(), start=1):
                        clean_b = re.sub(r"^[-*•]\s+", "", line).strip()
                        if len(clean_b.split()) >= 3:
                            pending.append(
                                PendingFact(
                                    pending_id=_new_pending_id("ach"),
                                    category=FactCategory.ACHIEVEMENT,
                                    payload={
                                        "role_id": role_pid,
                                        "original_information": clean_b,
                                        "description": clean_b,
                                        "action": clean_b.split()[0].rstrip(",."),
                                        "result": "",
                                        "supporting_metrics": _extract_metrics_from_text(clean_b),
                                        "skills_involved": [],
                                        "role_categories": [],
                                    },
                                    source=_build_source_ref(base_source, f"csv_row_{idx}_item_{b_idx}", clean_b),
                                    fact_status=FactStatus.PENDING_CONFIRMATION,
                                )
                            )
        elif "school name" in lowered_cols or "degree name" in lowered_cols:
            inst = norm_row.get("school name") or norm_row.get("institution", "")
            deg = norm_row.get("degree name") or norm_row.get("degree", "")
            grad = norm_row.get("end date") or norm_row.get("graduation date", "")
            if inst or deg:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("edu"),
                        category=FactCategory.EDUCATION,
                        payload={
                            "degree": deg or inst,
                            "institution": inst or deg,
                            "start_date": norm_row.get("start date", ""),
                            "graduation_date": grad,
                        },
                        source=_build_source_ref(base_source, f"csv_row_{idx}", f"{deg} - {inst}"),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )
        elif "name" in lowered_cols and len(lowered_cols) <= 3:
            sk_name = norm_row.get("name", "")
            if sk_name:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("skill"),
                        category=FactCategory.SKILL,
                        payload={"name": sk_name, "category": "General"},
                        source=_build_source_ref(base_source, f"csv_row_{idx}", sk_name),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )
    return pending


def _extract_from_linkedin_json(text: str, base_source: SourceRef) -> list[PendingFact]:
    pending: list[PendingFact] = []
    try:
        data = json.loads(text)
    except Exception:
        return pending
    if not isinstance(data, dict):
        return pending

    if data.get("firstName") or data.get("fullName") or data.get("email"):
        full_name = data.get("fullName") or f"{data.get('firstName', '')} {data.get('lastName', '')}".strip()
        if full_name:
            pending.append(
                PendingFact(
                    pending_id=_new_pending_id("contact"),
                    category=FactCategory.CONTACT,
                    payload={
                        "full_name": full_name,
                        "email": data.get("email", ""),
                        "location": data.get("location", ""),
                        "linkedin": data.get("linkedin", ""),
                    },
                    source=_build_source_ref(base_source, "json_root", full_name),
                    fact_status=FactStatus.PENDING_CONFIRMATION,
                )
            )
    if data.get("headline") and data.get("summary"):
        pending.append(
            PendingFact(
                pending_id=_new_pending_id("sum"),
                category=FactCategory.SUMMARY,
                payload={"headline": str(data["headline"]), "narrative": str(data["summary"])},
                source=_build_source_ref(base_source, "json_summary", str(data["headline"])),
                fact_status=FactStatus.PENDING_CONFIRMATION,
            )
        )
    for idx, pos in enumerate(data.get("positions", []), start=1):
        if not isinstance(pos, dict):
            continue
        title = str(pos.get("title", "")).strip()
        company = str(pos.get("companyName") or pos.get("company", "")).strip()
        start_date = str(pos.get("startDate", "")).strip()
        end_date = str(pos.get("endDate") or "Present").strip()
        if title and company and start_date:
            role_pid = _new_pending_id("role")
            pending.append(
                PendingFact(
                    pending_id=role_pid,
                    category=FactCategory.ROLE,
                    payload={
                        "title": title,
                        "company": company,
                        "start_date": start_date,
                        "end_date": end_date,
                        "location": str(pos.get("location", "")),
                    },
                    source=_build_source_ref(base_source, f"positions[{idx}]", f"{title} at {company}"),
                    fact_status=FactStatus.PENDING_CONFIRMATION,
                )
            )
            desc = str(pos.get("description", "")).strip()
            if desc:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("ach"),
                        category=FactCategory.ACHIEVEMENT,
                        payload={
                            "role_id": role_pid,
                            "original_information": desc,
                            "description": desc,
                            "action": desc.split()[0].rstrip(",."),
                            "result": "",
                            "supporting_metrics": _extract_metrics_from_text(desc),
                            "skills_involved": [],
                            "role_categories": [],
                        },
                        source=_build_source_ref(base_source, f"positions[{idx}].description", desc),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )
    for idx, sk in enumerate(data.get("skills", []), start=1):
        name = sk if isinstance(sk, str) else str((sk or {}).get("name", ""))
        if name.strip():
            pending.append(
                PendingFact(
                    pending_id=_new_pending_id("skill"),
                    category=FactCategory.SKILL,
                    payload={"name": name.strip(), "category": "General"},
                    source=_build_source_ref(base_source, f"skills[{idx}]", name.strip()),
                    fact_status=FactStatus.PENDING_CONFIRMATION,
                )
            )
    return pending


def _extract_from_conversation_text(text: str, base_source: SourceRef) -> list[PendingFact]:
    pending: list[PendingFact] = []
    turn_re = re.compile(r"^\[(USER|HUMAN)\s+#(\d+)\]\s*(.+)$", re.I)
    action_hint = re.compile(
        r"\b(built|led|reduced|increased|migrated|designed|launched|created|improved|managed|automated|delivered|analyzed|coordinated)\b",
        re.I,
    )

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        m = turn_re.match(line)
        if not m:
            continue
        turn_num = m.group(2)
        body = m.group(3).strip()
        for sentence in re.split(r"(?<=[.!?])\s+", body):
            sent = sentence.strip()
            if len(sent.split()) < 5 or not action_hint.search(sent):
                continue
            first_word = sent.split()[0].rstrip(",.")
            pending.append(
                PendingFact(
                    pending_id=_new_pending_id("ach"),
                    category=FactCategory.ACHIEVEMENT,
                    payload={
                        "role_id": "independent",
                        "original_information": sent,
                        "description": sent,
                        "action": first_word,
                        "result": "",
                        "supporting_metrics": _extract_metrics_from_text(sent),
                        "skills_involved": [],
                        "role_categories": [],
                    },
                    source=_build_source_ref(
                        base_source,
                        f"user_turn_{turn_num}_line_{line_no}",
                        sent,
                    ),
                    fact_status=FactStatus.PENDING_CONFIRMATION,
                    verification_status=VerificationStatus.UNVERIFIED,
                    approval_status=ApprovalStatus.PENDING,
                    confidence=ConfidenceLevel.NEEDS_REVIEW,
                )
            )
    return pending


def extract_pending_facts(text: str, base_source: SourceRef) -> list[PendingFact]:
    """Extract candidate pending facts from extracted text without auto-promoting."""
    if base_source.original_filename.lower().endswith(".csv"):
        return _extract_from_csv(text, base_source)
    if base_source.source_type == SourceType.LINKEDIN_EXPORT and text.lstrip().startswith("{"):
        return _extract_from_linkedin_json(text, base_source)
    if base_source.source_type in (
        SourceType.CHATGPT_EXPORT,
        SourceType.CLAUDE_EXPORT,
        SourceType.GEMINI_EXPORT,
        SourceType.JSON_CONVERSATION,
    ):
        return _extract_from_conversation_text(text, base_source)

    pending: list[PendingFact] = []
    lines = [ln.rstrip() for ln in text.splitlines()]

    non_empty = [(idx + 1, ln.strip()) for idx, ln in enumerate(lines) if ln.strip()]
    top_lines = non_empty[:12]
    top_block = "\n".join(ln for _, ln in top_lines)
    emails = EMAIL_RE.findall(top_block)
    phones = PHONE_RE.findall(top_block)
    linkedins = LINKEDIN_RE.findall(top_block)
    githubs = GITHUB_RE.findall(top_block)

    if top_lines and (emails or phones or linkedins or githubs):
        first_line = re.sub(r"^#+\s*", "", top_lines[0][1]).strip()
        full_name = (
            first_line
            if 2 <= len(first_line.split()) <= 5 and "@" not in first_line
            else "Unknown Name"
        )
        pending.append(
            PendingFact(
                pending_id=_new_pending_id("contact"),
                category=FactCategory.CONTACT,
                payload={
                    "full_name": full_name,
                    "email": emails[0] if emails else "",
                    "phone": phones[0] if phones else "",
                    "location": "",
                    "linkedin": linkedins[0] if linkedins else "",
                    "github": githubs[0] if githubs else "",
                },
                source=_build_source_ref(base_source, "lines_1_12", top_block),
                fact_status=FactStatus.PENDING_CONFIRMATION,
                verification_status=VerificationStatus.UNVERIFIED,
                approval_status=ApprovalStatus.PENDING,
                confidence=ConfidenceLevel.AS_WRITTEN,
            )
        )

    section = "general"
    current_role_pending_id: str | None = None
    summary_lines: list[str] = []

    def _flush_summary() -> None:
        if summary_lines:
            first = summary_lines[0].strip()
            if len(summary_lines) >= 2 and len(first) <= 70 and len(first.split()) <= 9 and not first.endswith("."):
                headline = first
                narrative = " ".join(summary_lines[1:]).strip()
            else:
                headline = ""
                narrative = " ".join(summary_lines).strip()
            pending.append(
                PendingFact(
                    pending_id=_new_pending_id("sum"),
                    category=FactCategory.SUMMARY,
                    payload={"headline": headline, "narrative": narrative},
                    source=_build_source_ref(base_source, "summary_section", narrative),
                    fact_status=FactStatus.PENDING_CONFIRMATION,
                )
            )
            summary_lines.clear()

    for line_no, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("--- Page "):
            continue

        lowered = re.sub(r"^#+\s*", "", stripped).strip().lower().rstrip(":")
        if lowered in ("experience", "work experience", "professional experience", "employment"):
            _flush_summary()
            section = "experience"
            current_role_pending_id = None
            continue
        if lowered in ("projects", "selected projects", "open source", "portfolio projects"):
            _flush_summary()
            section = "projects"
            continue
        if lowered in ("education", "academic background"):
            _flush_summary()
            section = "education"
            continue
        if lowered in ("skills", "technical skills", "skills & tools", "core skills"):
            _flush_summary()
            section = "skills"
            continue
        if lowered in ("certifications", "licenses", "certificates", "licenses & certifications"):
            _flush_summary()
            section = "certifications"
            continue
        if lowered in ("summary", "professional summary", "profile", "about"):
            _flush_summary()
            section = "summary"
            continue
        if lowered in ("leadership", "extracurriculars", "leadership & extracurriculars", "volunteering"):
            _flush_summary()
            section = "leadership"
            continue

        is_bullet = bool(re.match(r"^[-*•]\s+", stripped))
        bullet_text = re.sub(r"^[-*•]\s+", "", stripped).strip() if is_bullet else ""

        if section == "summary":
            summary_lines.append(bullet_text or stripped)
            continue

        if section == "experience":
            if not is_bullet:
                parsed_role = _parse_role_header(stripped)
                if parsed_role:
                    role_pid = _new_pending_id("role")
                    current_role_pending_id = role_pid
                    pending.append(
                        PendingFact(
                            pending_id=role_pid,
                            category=FactCategory.ROLE,
                            payload={
                                **parsed_role,
                                "is_current": parsed_role["end_date"].lower() in ("present", "current"),
                            },
                            source=_build_source_ref(base_source, f"line_{line_no}", stripped),
                            fact_status=FactStatus.PENDING_CONFIRMATION,
                            verification_status=VerificationStatus.UNVERIFIED,
                            approval_status=ApprovalStatus.PENDING,
                            confidence=ConfidenceLevel.AS_WRITTEN,
                        )
                    )
                continue

            if bullet_text:
                first_word = bullet_text.split()[0].rstrip(",.")
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("ach"),
                        category=FactCategory.ACHIEVEMENT,
                        payload={
                            "role_id": current_role_pending_id or "independent",
                            "original_information": bullet_text,
                            "description": bullet_text,
                            "action": first_word,
                            "result": "",
                            "supporting_metrics": _extract_metrics_from_text(bullet_text),
                            "skills_involved": [],
                            "role_categories": [],
                        },
                        source=_build_source_ref(base_source, f"line_{line_no}", bullet_text),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                        verification_status=VerificationStatus.UNVERIFIED,
                        approval_status=ApprovalStatus.PENDING,
                        confidence=ConfidenceLevel.AS_WRITTEN,
                    )
                )

        elif section == "projects":
            clean_proj = bullet_text if is_bullet else re.sub(r"^#+\s*", "", stripped)
            if ":" in clean_proj:
                pname, pdesc = [x.strip() for x in clean_proj.split(":", 1)]
            elif "|" in clean_proj:
                pname, pdesc = [x.strip() for x in clean_proj.split("|", 1)]
            else:
                pname, pdesc = clean_proj[:60], clean_proj
            if pname and pdesc:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("proj"),
                        category=FactCategory.PROJECT,
                        payload={
                            "name": pname,
                            "description": pdesc,
                            "technologies": [],
                        },
                        source=_build_source_ref(base_source, f"line_{line_no}", clean_proj),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )

        elif section == "education":
            clean_edu = bullet_text if is_bullet else re.sub(r"^#+\s*", "", stripped)
            parts = [p.strip() for p in clean_edu.split("|") if p.strip()]
            if len(parts) >= 2:
                degree, institution = parts[0], parts[1]
                grad = parts[-1] if len(parts) >= 3 else ""
            elif " — " in clean_edu:
                degree, institution = [p.strip() for p in clean_edu.split(" — ", 1)]
                grad = ""
            else:
                degree, institution, grad = clean_edu, clean_edu, ""
            if clean_edu:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("edu"),
                        category=FactCategory.EDUCATION,
                        payload={
                            "degree": degree,
                            "institution": institution,
                            "graduation_date": grad,
                        },
                        source=_build_source_ref(base_source, f"line_{line_no}", clean_edu),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )

        elif section == "skills":
            clean_skill_line = bullet_text if is_bullet else stripped
            if ":" in clean_skill_line:
                cat, vals = clean_skill_line.split(":", 1)
                category_name = cat.strip()
                items = [v.strip() for v in vals.split(",") if v.strip()]
            else:
                category_name = "General"
                items = [v.strip() for v in clean_skill_line.split(",") if v.strip()]
            for item in items:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("skill"),
                        category=FactCategory.SKILL,
                        payload={"name": item, "category": category_name},
                        source=_build_source_ref(base_source, f"line_{line_no}", clean_skill_line),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )

        elif section == "certifications":
            clean_cert = bullet_text if is_bullet else stripped
            parts = [p.strip() for p in clean_cert.split("|") if p.strip()]
            if clean_cert:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("cert"),
                        category=FactCategory.CERTIFICATION,
                        payload={
                            "name": parts[0],
                            "issuer": parts[1] if len(parts) >= 2 else "",
                            "date_earned": parts[2] if len(parts) >= 3 else "",
                        },
                        source=_build_source_ref(base_source, f"line_{line_no}", clean_cert),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )

        elif section == "leadership":
            clean_lead = bullet_text if is_bullet else stripped
            parts = [p.strip() for p in clean_lead.split("|") if p.strip()]
            if clean_lead:
                pending.append(
                    PendingFact(
                        pending_id=_new_pending_id("lead"),
                        category=FactCategory.LEADERSHIP,
                        payload={
                            "title": parts[0],
                            "organization": parts[1] if len(parts) >= 2 else "",
                            "dates": parts[2] if len(parts) >= 3 else "",
                        },
                        source=_build_source_ref(base_source, f"line_{line_no}", clean_lead),
                        fact_status=FactStatus.PENDING_CONFIRMATION,
                    )
                )

    _flush_summary()
    return pending
