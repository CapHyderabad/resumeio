"""Deterministic Humanize AI Writing audit stage for natural resume language."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable


@dataclass(frozen=True)
class HumanizeFinding:
    """Single detected AI-writing pattern instance within a resume field."""

    field_path: str
    category: str
    pattern_name: str
    matched_text: str
    guidance: str


@dataclass
class HumanizeAuditReport:
    """Structured audit report produced by the Humanize AI Writing check."""

    stage_executed: bool = True
    checked_fields: int = 0
    findings: list[HumanizeFinding] = field(default_factory=list)

    @property
    def finding_count(self) -> int:
        return len(self.findings)

    @property
    def has_high_signal_clusters(self) -> bool:
        if any(f.category == "chatbot_artifact" for f in self.findings):
            return True
        return len(self.findings) >= 3

    def to_dict(self) -> dict[str, object]:
        return {
            "stage": "humanize-lint",
            "stage_executed": self.stage_executed,
            "checked_fields": self.checked_fields,
            "finding_count": self.finding_count,
            "has_high_signal_clusters": self.has_high_signal_clusters,
            "findings": [
                {
                    "field_path": f.field_path,
                    "category": f.category,
                    "pattern_name": f.pattern_name,
                    "matched_text": f.matched_text,
                    "guidance": f.guidance,
                }
                for f in self.findings
            ],
        }


_PATTERN_SPECS: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (
        "inflated_symbolism",
        "Inflated importance / cliché framing",
        re.compile(
            r"\b(?:serves as a testament|plays a pivotal role|underscores? its importance|"
            r"watershed moment|evolving landscape|indelible mark|groundbreaking|"
            r"transformative impact)\b",
            re.IGNORECASE,
        ),
        "State the concrete action or measurable outcome directly instead of grand framing.",
    ),
    (
        "promotional_language",
        "Brochure-like / vague promotional adjectives",
        re.compile(
            r"\b(?:breathtaking|must-visit|rich cultural tapestry|enduring legacy|"
            r"compelling visual|seamless (?:user )?(?:experience|journey|execution)|"
            r"high-impact|cutting-edge|best-in-class|world-class)\b",
            re.IGNORECASE,
        ),
        "Replace subjective adjectives with specific, verified evidence.",
    ),
    (
        "trailing_ing_clause",
        "Trailing present-participle commentary",
        re.compile(
            r",\s*(?:highlighting|ensuring|reflecting|enhancing|demonstrating|fostering|"
            r"driving|enabling)\b[^.;]{0,80}",
            re.IGNORECASE,
        ),
        "Explain the concrete mechanism directly or trim the trailing commentary clause.",
    ),
    (
        "vague_attribution",
        "Vague attribution / weasel phrasing",
        re.compile(
            r"\b(?:experts say|studies show|observers have noted|some critics argue|"
            r"widely recognized as)\b",
            re.IGNORECASE,
        ),
        "State direct verified facts rather than vague attribution.",
    ),
    (
        "editorializing",
        "Editorializing / meta-commentary",
        re.compile(
            r"\b(?:it is important to note|it is worth remembering|"
            r"no discussion would be complete without)\b",
            re.IGNORECASE,
        ),
        "Delete editorializing filler and lead with concrete facts.",
    ),
    (
        "formulaic_conclusion",
        "Formulaic wrap-up phrasing",
        re.compile(r"^(?:overall|in summary|in conclusion)\b", re.IGNORECASE | re.MULTILINE),
        "Remove compulsive summary openers; end on concrete facts.",
    ),
    (
        "overused_ai_vocabulary",
        "Overused AI vocabulary",
        re.compile(
            r"\b(?:delve|multifaceted|testament|tapestry|underscore[sd]?|quietly|"
            r"foster(?:ing|ed|s)?|leverag(?:e|ed|ing)|utiliz(?:e|ed|ing))\b",
            re.IGNORECASE,
        ),
        "Swap buzzwords for plain, direct verbs (e.g., 'use', 'apply', 'build').",
    ),
    (
        "negative_parallelism",
        "Negative parallelism template",
        re.compile(
            r"\b(?:it is not just\b.{1,60}\bit is\b|not only\b.{1,60}\bbut also\b)",
            re.IGNORECASE,
        ),
        "State the point directly without 'not only ... but also' rhetoric.",
    ),
    (
        "mechanical_transition",
        "Heavy mechanical transition",
        re.compile(r"\b(?:moreover|furthermore|in addition)\b,", re.IGNORECASE),
        "Trim heavy conjunctive transitions.",
    ),
    (
        "chatbot_artifact",
        "Unedited LLM/chatbot artifact",
        re.compile(
            r"(?:\bcertainly!|\bi hope this helps!?|\bas an ai\b|\[insert [^\]]+\])",
            re.IGNORECASE,
        ),
        "Remove leftover conversational filler or placeholders immediately.",
    ),
)

_EM_DASH_RE = re.compile(r"—")


def audit_text(text: str, *, field_path: str = "text") -> list[HumanizeFinding]:
    """Scan a single string for AI-writing patterns."""
    cleaned = text.strip()
    if not cleaned:
        return []

    findings: list[HumanizeFinding] = []
    for category, pattern_name, regex, guidance in _PATTERN_SPECS:
        for match in regex.finditer(cleaned):
            findings.append(
                HumanizeFinding(
                    field_path=field_path,
                    category=category,
                    pattern_name=pattern_name,
                    matched_text=match.group(0).strip(),
                    guidance=guidance,
                )
            )

    em_dashes = _EM_DASH_RE.findall(cleaned)
    if len(em_dashes) >= 3:
        findings.append(
            HumanizeFinding(
                field_path=field_path,
                category="em_dash_overuse",
                pattern_name="Excessive em-dashes in single block",
                matched_text=f"{len(em_dashes)} em-dashes",
                guidance="Replace clustered em-dashes with commas, colons, or separate sentences.",
            )
        )
    return findings


def audit_resume_fields(fields: Iterable[tuple[str, str]]) -> HumanizeAuditReport:
    """Run the Humanize AI Writing audit across labeled resume text fields."""
    report = HumanizeAuditReport(stage_executed=True)
    for field_path, text in fields:
        report.checked_fields += 1
        report.findings.extend(audit_text(text, field_path=field_path))
    return report
