"""Job Description Intake and Safe Public HTTPS Retrieval (zero bypass)."""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from lxml import html as lxml_html

from resumeio.evidence.ingest import _extract_docx, _extract_pdf
from resumeio.opportunities.schemas import (
    EngagementType,
    JDFetchStatus,
    ParsedJobDescription,
    WorkArrangement,
)
from resumeio.schemas import utc_now
from resumeio.storage import WorkspacePaths, save_application_text, save_application_yaml

MAX_FETCH_BYTES = 1_500_000
FETCH_TIMEOUT_SECONDS = 10

_ACCESS_GATE_MARKERS: tuple[str, ...] = (
    "verify you are human",
    "cf-turnstile",
    "g-recaptcha",
    "hcaptcha",
    "sign in to view",
    "log in to continue",
    "subscribe to continue reading",
    "attention required! | cloudflare",
    "just a moment...",
)

# Cross-profession skill & tool lexicon + aliases for JD extraction
CROSS_PROFESSION_SKILLS: dict[str, tuple[str, ...]] = {
    # Software & Cloud
    "Python": ("python",),
    "JavaScript": ("javascript", "js"),
    "TypeScript": ("typescript", "ts"),
    "React": ("react", "reactjs", "react.js"),
    "Next.js": ("next.js", "nextjs"),
    "Node.js": ("node.js", "nodejs"),
    "Java": ("java",),
    "Go": ("golang", "go language"),
    "Rust": ("rust",),
    "C++": ("c++",),
    "SQL": ("sql", "postgresql", "postgres", "mysql", "sqlite"),
    "NoSQL": ("nosql", "mongodb", "dynamodb", "redis"),
    "REST APIs": ("rest api", "rest apis", "restful", "api design"),
    "GraphQL": ("graphql",),
    "Docker": ("docker", "containers"),
    "Kubernetes": ("kubernetes", "k8s"),
    "AWS": ("aws", "amazon web services"),
    "GCP": ("gcp", "google cloud"),
    "Azure": ("azure", "microsoft azure"),
    "CI/CD": ("ci/cd", "github actions", "gitlab ci", "jenkins"),
    "Git": ("git", "github", "gitlab"),
    "Automated Testing": ("unit test", "unit testing", "pytest", "jest", "playwright", "integration testing"),
    # Data & Analytics
    "Data Analysis": ("data analysis", "analytics", "exploratory data analysis", "eda"),
    "Data Visualization": ("data visualization", "data visualisation", "dashboards", "charts"),
    "Tableau": ("tableau",),
    "Power BI": ("power bi",),
    "Excel": ("excel", "microsoft excel", "spreadsheets"),
    "R": ("r programming", "rstudio"),
    "dbt": ("dbt",),
    "Airflow": ("airflow", "apache airflow"),
    "A/B Testing": ("a/b testing", "ab testing", "experimentation", "hypothesis testing"),
    "Statistics": ("statistics", "statistical analysis", "regression"),
    "Machine Learning": ("machine learning", "scikit-learn", "pytorch", "tensorflow"),
    # Product & Design
    "Product Design": ("product design", "end-to-end product"),
    "UX Design": ("ux design", "user experience", "usability"),
    "UI Design": ("ui design", "user interface", "visual interface"),
    "Interaction Design": ("interaction design", "micro-interactions"),
    "User Research": ("user research", "ux research", "usability testing", "user interviews"),
    "Information Architecture": ("information architecture", "sitemap", "user flows"),
    "Prototyping": ("prototyping", "wireframing", "wireframes", "clickable prototypes"),
    "Design Systems": ("design system", "design systems", "component library", "design tokens"),
    "Visual Design": ("visual design", "visual systems", "visual hierarchy"),
    "Brand Identity": ("brand identity", "brand guidelines", "visual identity"),
    "Typography": ("typography", "type hierarchy"),
    "Custom Illustration": ("illustration", "vector illustration"),
    "Graphic Design": ("graphic design", "print collateral", "layout"),
    "Motion Graphics": ("motion graphics", "motion design", "animation"),
    "Figma": ("figma", "figjam"),
    "Adobe Illustrator": ("illustrator", "adobe illustrator"),
    "Adobe Photoshop": ("photoshop", "adobe photoshop"),
    "After Effects": ("after effects",),
    "Product Management": ("product roadmap", "prd", "product strategy", "backlog"),
    "Agile / Scrum": ("agile", "scrum", "kanban", "sprint planning"),
    # Marketing & Growth
    "SEO": ("seo", "search engine optimization"),
    "SEM / Paid Search": ("sem", "google ads", "paid search", "ppc"),
    "Paid Social": ("meta ads", "facebook ads", "linkedin ads", "paid social"),
    "Content Marketing": ("content marketing", "content strategy", "copywriting", "editorial calendar"),
    "Email Marketing": ("email marketing", "lifecycle marketing", "drip campaigns"),
    "HubSpot": ("hubspot",),
    "Salesforce": ("salesforce",),
    "Google Analytics": ("google analytics", "ga4"),
    "Conversion Rate Optimization": ("cro", "conversion optimization", "funnel optimization"),
    # Core Professional
    "Stakeholder Management": ("stakeholder management", "stakeholders", "executive alignment"),
    "Cross-Functional Collaboration": ("cross-functional", "cross functional"),
    "Project Management": ("project management", "program management", "milestone delivery"),
    "Communication": ("written communication", "presentation", "articulation"),
}


@dataclass(frozen=True)
class SafeFetchOutcome:
    """Result of an SSRF-guarded, non-bypassing HTTPS fetch attempt."""

    succeeded: bool
    text: str = ""
    page_title: str = ""
    blocked_reason: str = ""


def _validate_public_https_url(url: str) -> urllib.parse.ParseResult:
    """Validate strict HTTPS scheme, default port, no credentials, and public resolved IP."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError(f"Only public https:// URLs are allowed: {url}")
    if parsed.username or parsed.password:
        raise ValueError("Embedded URL credentials are not allowed")
    if parsed.port not in (None, 443):
        raise ValueError(f"Non-standard HTTPS port blocked: {parsed.port}")

    try:
        addr_infos = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"DNS resolution failed for {parsed.hostname}: {exc}") from exc

    if not addr_infos:
        raise ValueError(f"No IP addresses resolved for {parsed.hostname}")

    for info in addr_infos:
        ip_str = info[4][0].split("%", 1)[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"Blocked non-public target IP {ip_obj} for {parsed.hostname}")
    return parsed


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Ensure HTTP redirects never jump to private IPs or non-HTTPS schemes."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_public_https_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _html_to_clean_text(raw_html: str) -> tuple[str, str]:
    """Extract clean visible text and title from HTML via lxml."""
    doc = lxml_html.fromstring(raw_html)
    title_nodes = doc.xpath("//title/text()")
    title = " ".join(title_nodes).strip()
    for bad in doc.xpath("//script|//style|//noscript|//svg"):
        parent = bad.getparent()
        if parent is not None:
            parent.remove(bad)
    raw_text = doc.text_content()
    lines = [re.sub(r"\s+", " ", line).strip() for line in raw_text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned, title


def safe_fetch_https_text(url: str) -> SafeFetchOutcome:
    """Safely fetch public HTTPS page text without bypassing auth, paywalls, or anti-bot walls."""
    try:
        _validate_public_https_url(url)
    except ValueError as exc:
        return SafeFetchOutcome(succeeded=False, blocked_reason=str(exc))

    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Resumeio/0.1 (local-research; +non-bypass)",
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1",
        },
    )
    try:
        with opener.open(req, timeout=FETCH_TIMEOUT_SECONDS) as resp:
            raw_bytes = resp.read(MAX_FETCH_BYTES + 1)
            if len(raw_bytes) > MAX_FETCH_BYTES:
                return SafeFetchOutcome(
                    succeeded=False,
                    blocked_reason="Response exceeded 1.5 MB safety limit",
                )
            charset = resp.headers.get_content_charset() or "utf-8"
            body = raw_bytes.decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        return SafeFetchOutcome(
            succeeded=False,
            blocked_reason=f"Access restricted or unavailable (HTTP {exc.code}); ask user to paste JD text",
        )
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return SafeFetchOutcome(
            succeeded=False,
            blocked_reason=f"Fetch failed ({exc}); ask user to paste JD text",
        )

    lowered = body.lower()
    for marker in _ACCESS_GATE_MARKERS:
        if marker in lowered:
            return SafeFetchOutcome(
                succeeded=False,
                blocked_reason=(
                    f"Page appears gated by login, paywall, or bot check ('{marker}'); "
                    "never bypass access controls—ask user to paste JD text"
                ),
            )

    if "<html" in lowered or "<body" in lowered:
        text, title = _html_to_clean_text(body)
    else:
        text, title = body.strip(), ""

    if len(text.split()) < 15:
        return SafeFetchOutcome(
            succeeded=False,
            blocked_reason="Fetched page yielded too little readable text (likely JS-rendered); ask user to paste JD text",
        )
    return SafeFetchOutcome(succeeded=True, text=text, page_title=title)


def _detect_engagement_type(text: str) -> tuple[EngagementType, str]:
    patterns: tuple[tuple[EngagementType, re.Pattern[str]], ...] = (
        (
            EngagementType.INTERNSHIP,
            re.compile(r"\b(?:internship|summer intern|winter intern|intern\b|co-op)\b", re.I),
        ),
        (
            EngagementType.FULL_TIME_PERMANENT,
            re.compile(
                r"\b(?:full[\s-]?time|permanent\s+(?:role|position|employment)|"
                r"regular\s+employee|full[\s-]?time\s+employee|w-?2\s+employee|annual\s+(?:salary|ctc))\b",
                re.I,
            ),
        ),
        (
            EngagementType.RETAINER,
            re.compile(r"\b(?:monthly\s+retainer|ongoing\s+retainer|retainer)\b", re.I),
        ),
        (
            EngagementType.PROJECT_BASED,
            re.compile(
                r"\b(?:project[\s-]?based|fixed[\s-]?scope|fixed[\s-]?price\s+project|"
                r"milestone[\s-]?based\s+project)\b",
                re.I,
            ),
        ),
        (
            EngagementType.INDEPENDENT_CONTRACT,
            re.compile(
                r"\b(?:independent\s+contractor?|contract\s+(?:role|engagement|basis)|"
                r"1099|consulting\s+engagement|consultant\s+role)\b",
                re.I,
            ),
        ),
        (
            EngagementType.FREELANCE,
            re.compile(r"\b(?:freelance|freelancer)\b", re.I),
        ),
        (
            EngagementType.TEMPORARY_FIXED_TERM,
            re.compile(r"\b(?:fixed[\s-]?term|temporary\s+(?:role|position|employment|contract))\b", re.I),
        ),
        (
            EngagementType.PART_TIME_EMPLOYEE,
            re.compile(r"\b(?:part[\s-]?time)\b", re.I),
        ),
    )
    for etype, pat in patterns:
        match = pat.search(text)
        if match:
            start = max(0, match.start() - 35)
            end = min(len(text), match.end() + 45)
            return etype, text[start:end].strip()
    return EngagementType.UNKNOWN, ""


def _detect_work_arrangement(text: str) -> tuple[WorkArrangement, str]:
    lowered = text.lower()
    loc_match = re.search(
        r"(?:work\s+location|location|based in|office|city|timezone)\s*:\s*([^\n]+)",
        text,
        re.I,
    )
    loc_text = loc_match.group(1).strip() if loc_match else ""
    if not loc_text:
        city_match = re.search(
            r"\b(New York|San Francisco|Seattle|Austin|Boston|Chicago|London|Berlin|Amsterdam|"
            r"Toronto|Vancouver|Sydney|Melbourne|Singapore|Dubai|Tokyo|"
            r"Bengaluru|Bangalore|Hyderabad|Mumbai|Pune|Delhi|New Delhi|Chennai)\b",
            text,
        )
        if city_match:
            loc_text = city_match.group(1)

    has_hybrid = bool(re.search(r"\b(?:hybrid|days?\s+in\s+office|in-office\s+days)\b", lowered))
    has_onsite = bool(re.search(r"\b(?:on[\s-]?site|onsite|in[\s-]?person\s+only|work\s+from\s+office|wfo)\b", lowered))
    has_remote = bool(re.search(r"\bremote\b", lowered))

    if (has_remote and has_onsite) or (has_hybrid and has_onsite):
        return WorkArrangement.UNKNOWN, loc_text
    if has_hybrid:
        return WorkArrangement.HYBRID, loc_text
    if has_onsite:
        return WorkArrangement.ONSITE, loc_text
    if has_remote:
        if re.search(r"\b(?:global|worldwide|anywhere|international|async)\b", lowered):
            return WorkArrangement.REMOTE_INTERNATIONAL, loc_text or "Remote (International)"
        if loc_text:
            return WorkArrangement.REMOTE_DOMESTIC, loc_text
        return WorkArrangement.REMOTE_UNSPECIFIED, "Remote"
    return WorkArrangement.UNKNOWN, loc_text


_NON_DISCLOSED_VALUES = frozenset({"not disclosed", "undisclosed", "tbd", "n/a", "unspecified"})
_AMBIGUOUS_COMP_VALUES = frozenset(
    {"competitive", "negotiable", "as per industry standards", "market rate", "doe", "commensurate with experience"}
)


def _extract_labeled_field(text: str, labels: tuple[str, ...]) -> str:
    for label in labels:
        m = re.search(rf"(?im)^\s*(?:#+\s*)?{re.escape(label)}\s*:\s*(.+)$", text)
        if m:
            return m.group(1).strip()
    return ""


def _extract_compensation(text: str) -> tuple[str, str]:
    raw = _extract_labeled_field(
        text,
        ("Budget", "Rate", "Compensation", "Salary", "Stipend", "Fee", "Pay", "CTC", "Package"),
    )
    if raw:
        low = raw.strip().lower()
        if low in _NON_DISCLOSED_VALUES:
            return "", ""
        if any(tok in low for tok in _AMBIGUOUS_COMP_VALUES) or "industry standard" in low:
            return "", raw.strip()
        return raw, ""
    inline = re.search(
        r"(?:₹|INR|Rs\.?|\$|USD|EUR|€|GBP|£|CAD|AUD)\s*\d[\d,]*(?:\.\d+)?(?:\s*-\s*(?:₹|\$|USD|EUR|€|GBP|£)?\s*\d[\d,]*(?:\.\d+)?)?\s*(?:/\s*(?:hr|hour|day|wk|week|mo|month|yr|year)|k|K|LPA|lakhs?)?"
        r"|\b\d+(?:\.\d+)?\s*(?:-\s*\d+(?:\.\d+)?)?\s*(?:LPA|lakhs?\s+per\s+annum)\b",
        text,
        re.I,
    )
    if inline:
        return inline.group(0).strip(), ""
    ambig_inline = re.search(
        r"\b(?:competitive\s+(?:compensation|salary|package|pay|stipend)|compensation\s+negotiable|commensurate\s+with\s+experience)\b",
        text,
        re.I,
    )
    if ambig_inline:
        return "", ambig_inline.group(0).strip()
    return "", ""


def _extract_contract_duration(text: str) -> str:
    labeled = _extract_labeled_field(
        text, ("Duration", "Contract Duration", "Engagement Duration", "Engagement Length", "Term", "Internship Duration")
    )
    if labeled and labeled.strip().lower() not in _NON_DISCLOSED_VALUES:
        return labeled
    inline = re.search(
        r"\b(\d+(?:\s*-\s*\d+)?[\s-]*(?:weeks?|months?|years?)\s*(?:contract|engagement|project|internship|duration|term)?|"
        r"ongoing\s+retainer)\b",
        text,
        re.I,
    )
    if inline:
        return inline.group(1).strip()
    return ""


def _detect_working_conditions(text: str, loc_text: str) -> dict[str, object]:
    lowered = text.lower()
    reloc_match = re.search(
        r"\b(?:relocat(?:e|ion)(?:\s+(?:required|mandatory|to\s+[^\n,.]+))?|willing\s+to\s+relocate)\b",
        text,
        re.I,
    )
    relocation_required = bool(reloc_match)
    relocation_evidence = reloc_match.group(0).strip() if reloc_match else ""

    intl_match = re.search(
        r"\b(?:international\s+(?:relocation|office|onsite)|visa\s+sponsorship\s+not\s+available|must\s+be\s+authorized\s+to\s+work\s+in\s+[A-Za-z ]+)\b",
        f"{loc_text} {text}",
        re.I,
    )
    international_location = bool(intl_match) or bool(
        re.search(r"\b(?:remote\s*\(?(?:international|global|worldwide)\)?)\b", lowered)
    )

    travel_match = re.search(
        r"\b(?:up\s+to\s+\d+%\s+travel|frequent\s+travel|travel\s+(?:required|up\s+to\s+\d+%)|willing\s+to\s+travel|occasional\s+travel)\b",
        text,
        re.I,
    )
    travel_requirement = travel_match.group(0).strip() if travel_match else ""

    shift_requirement = ""
    shift_excerpt = ""
    rot_night = re.search(r"\b(?:rotational\s+night\s+shifts?|rotating\s+night\s+shifts?)\b", text, re.I)
    night_only = re.search(r"\b(?:night\s+shifts?|graveyard\s+shifts?|overnight\s+shifts?)\b", text, re.I)
    rot_only = re.search(r"\b(?:rotational\s+shifts?|rotating\s+shifts?|shift[\s-]?based|working\s+in\s+shifts)\b", text, re.I)
    if rot_night:
        shift_requirement = "rotational_night_shifts"
        shift_excerpt = rot_night.group(0).strip()
    elif night_only:
        shift_requirement = "night_shifts"
        shift_excerpt = night_only.group(0).strip()
    elif rot_only:
        shift_requirement = "rotational_shifts_unclear"
        shift_excerpt = rot_only.group(0).strip()

    six_day = bool(
        re.search(
            r"\b(?:6[\s-]?days?\s*(?:a\s*week|work\s*week|working)|six[\s-]?day\s*work\s*week|"
            r"(?:1st|2nd|3rd|4th|alternate|every)\s+saturdays?\s+(?:being\s+|are\s+)?working)\b",
            lowered,
        )
    )
    weekend = bool(re.search(r"\b(?:weekend\s+(?:work|shifts?|availability)|work(?:ing)?\s+on\s+weekends?)\b", lowered))
    extended = bool(re.search(r"\b(?:extended\s+(?:working\s+)?hours|long\s+hours|overtime\s+required)\b", lowered))
    notice_match = re.search(
        r"\b(?:immediate\s+join(?:er|ing)|immediate\s+start|join\s+within\s+\d+\s+(?:days|weeks)|"
        r"notice\s+period\s*(?:of|:)\s*[^\n,.]+)\b",
        text,
        re.I,
    )
    notice_req = notice_match.group(0).strip() if notice_match else ""
    benefits = _extract_labeled_field(text, ("Benefits", "Perks"))
    if not benefits:
        ben_hits = re.findall(
            r"\b(?:health insurance|medical insurance|401k|pension|equity|esops?|paid leave|pto|parental leave|flexible hours|learning stipend)\b",
            text,
            re.I,
        )
        if ben_hits:
            benefits = ", ".join(dict.fromkeys(h.strip() for h in ben_hits))

    other_conditions: list[str] = []
    for label, pat in (
        ("On-call rotation mentioned", r"\bon[\s-]?call\b"),
        ("Security clearance / background check requirement", r"\b(?:security clearance|background check)\b"),
        ("Unpaid trial / test assignment requirement", r"\b(?:unpaid\s+(?:trial|assignment|task)|unpaid\s+internship)\b"),
        ("Non-compete / exclusivity clause mentioned", r"\b(?:non[\s-]?compete|exclusivity)\b"),
    ):
        if re.search(pat, lowered):
            other_conditions.append(label)

    return {
        "relocation_required": relocation_required,
        "relocation_evidence": relocation_evidence,
        "international_location": international_location,
        "travel_requirement": travel_requirement,
        "shift_requirement": shift_requirement,
        "shift_evidence_excerpt": shift_excerpt,
        "six_day_workweek": six_day,
        "weekend_work": weekend,
        "extended_hours": extended,
        "notice_period_requirement": notice_req,
        "benefits_or_terms": benefits,
        "other_conditions": other_conditions,
    }


def _extract_section_bullets(text: str, section_headers: tuple[str, ...]) -> list[str]:
    lines = text.splitlines()
    items: list[str] = []
    capturing = False
    header_pat = re.compile(
        r"^(?:#{1,4}\s*)?(?:[*_]{2})?("
        + "|".join(re.escape(h) for h in section_headers)
        + r")(?:[*_]{2})?\s*:?\s*$",
        re.I,
    )
    any_heading_pat = re.compile(r"^(?:#{1,4}\s+.+|[A-Z][A-Za-z &/]{2,36}:)\s*$")

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if header_pat.match(stripped):
            capturing = True
            continue
        if capturing and any_heading_pat.match(stripped):
            break
        if capturing:
            cleaned = re.sub(r"^(?:[-*•●◦]|\d+[.)])\s+", "", stripped).strip()
            if len(cleaned) >= 3:
                items.append(cleaned)
    return items


def _extract_skill_mentions(text: str, extra_skills: Iterable[str] = ()) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    for skill_name, aliases in CROSS_PROFESSION_SKILLS.items():
        phrases = [skill_name.lower(), *aliases]
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", lowered)
            for p in phrases
            if p
        ):
            if skill_name not in found:
                found.append(skill_name)
    for sk in extra_skills:
        sk_clean = sk.strip()
        if sk_clean and sk_clean not in found:
            if re.search(rf"(?<![a-z0-9]){re.escape(sk_clean.lower())}(?![a-z0-9])", lowered):
                found.append(sk_clean)
    return found


def parse_job_description(
    raw_text: str,
    *,
    slug: str,
    source_url: str = "",
    fetch_status: JDFetchStatus | None = None,
    role_title_override: str = "",
    company_name_override: str = "",
    extra_known_skills: Iterable[str] = (),
) -> ParsedJobDescription:
    """Parse raw JD text into structured fields while flagging missing/ambiguous details."""
    text = raw_text.strip()
    role_title = role_title_override or _extract_labeled_field(
        text, ("Role", "Role Title", "Job Title", "Title", "Position")
    )
    company_name = company_name_override or _extract_labeled_field(
        text, ("Company", "Organization", "Client", "Employer")
    )

    if not role_title:
        for line in text.splitlines():
            clean = line.strip().lstrip("#").strip()
            if clean and ":" not in clean[:25]:
                role_title = clean[:120]
                break

    engagement_type, engagement_excerpt = _detect_engagement_type(text)
    work_arrangement, location_text = _detect_work_arrangement(text)
    budget, budget_ambiguous = _extract_compensation(text)
    contract_duration = _extract_contract_duration(text)
    conds = _detect_working_conditions(text, location_text)
    experience_exp = _extract_labeled_field(
        text, ("Experience", "Experience Level", "Years of Experience")
    )
    if not experience_exp:
        m_exp = re.search(r"\b(\d+\+?\s*(?:to|-|–)?\s*\d*\s*years?(?:\s+of\s+experience)?)\b", text, re.I)
        if m_exp:
            experience_exp = m_exp.group(1).strip()

    responsibilities = _extract_section_bullets(
        text, ("Responsibilities", "What You Will Do", "Key Responsibilities", "Scope of Work", "The Role")
    )
    deliverables = _extract_section_bullets(
        text, ("Deliverables", "Expected Deliverables", "Outputs", "Key Deliverables")
    )
    req_lines = _extract_section_bullets(
        text, ("Requirements", "Required Skills", "Must Have", "Qualifications", "Essential Requirements")
    )
    pref_lines = _extract_section_bullets(
        text, ("Preferred", "Preferred Skills", "Nice to Have", "Bonus", "Good to Have")
    )
    opt_lines = _extract_section_bullets(text, ("Optional", "Optional Skills"))

    required_skills = _extract_skill_mentions("\n".join(req_lines), extra_known_skills) or _extract_skill_mentions(
        text, extra_known_skills
    )
    preferred_skills = [
        s for s in _extract_skill_mentions("\n".join(pref_lines), extra_known_skills) if s not in required_skills
    ]
    optional_skills = [
        s
        for s in _extract_skill_mentions("\n".join(opt_lines), extra_known_skills)
        if s not in required_skills and s not in preferred_skills
    ]

    ambiguities: list[str] = []
    conflicting_conditions: list[str] = []

    lowered_text = text.lower()
    has_remote_cue = bool(re.search(r"\bremote\b", lowered_text))
    has_onsite_cue = bool(re.search(r"\b(?:on[\s-]?site|onsite|in[\s-]?person\s+only|work\s+from\s+office|wfo)\b", lowered_text))
    has_hybrid_cue = bool(re.search(r"\b(?:hybrid|days?\s+in\s+office|in-office\s+days)\b", lowered_text))
    if (has_remote_cue and has_onsite_cue) or (has_hybrid_cue and has_onsite_cue):
        msg = "JD contains conflicting work-mode signals (e.g., both remote/hybrid and on-site)."
        conflicting_conditions.append(msg)
        ambiguities.append(msg)

    has_ft = bool(re.search(r"\b(?:full[\s-]?time|permanent\s+(?:role|position|employment))\b", lowered_text))
    has_contract = bool(re.search(r"\b(?:freelance|independent\s+contractor?|1099|internship)\b", lowered_text))
    if has_ft and has_contract:
        msg = "JD contains conflicting employment-type signals (e.g., both full-time and contract/freelance/internship)."
        conflicting_conditions.append(msg)
        ambiguities.append(msg)

    if engagement_type == EngagementType.UNKNOWN:
        ambiguities.append("Engagement or employment type is not specified in the job description.")
    if work_arrangement == WorkArrangement.UNKNOWN:
        ambiguities.append("Working arrangement (remote, hybrid, or on-site) is not clearly specified.")
    if not budget:
        ambiguities.append("Compensation, salary, stipend, or rate is omitted or ambiguous.")
    if (
        engagement_type
        in (
            EngagementType.FREELANCE,
            EngagementType.INDEPENDENT_CONTRACT,
            EngagementType.PROJECT_BASED,
            EngagementType.TEMPORARY_FIXED_TERM,
            EngagementType.INTERNSHIP,
        )
        and not contract_duration
    ):
        ambiguities.append("Contract or internship duration is not specified.")
    if conds["shift_requirement"] == "rotational_shifts_unclear":
        ambiguities.append("Rotational shifts mentioned without clarifying night shift expectations.")
    if not deliverables and not responsibilities:
        ambiguities.append("Concrete responsibilities or deliverables are under-specified.")
    if not company_name:
        ambiguities.append("Company or organization name is missing from the job description.")

    return ParsedJobDescription(
        slug=slug,
        source_url=source_url,
        fetch_status=fetch_status or JDFetchStatus(),
        role_title=role_title,
        company_name=company_name,
        engagement_type=engagement_type,
        engagement_evidence_excerpt=engagement_excerpt,
        work_arrangement=work_arrangement,
        location_text=location_text,
        compensation_or_budget=budget,
        compensation_ambiguous_excerpt=budget_ambiguous,
        contract_duration=contract_duration,
        benefits_or_terms=str(conds["benefits_or_terms"]),
        relocation_required=bool(conds["relocation_required"]),
        relocation_evidence=str(conds["relocation_evidence"]),
        international_location=bool(conds["international_location"]),
        travel_requirement=str(conds["travel_requirement"]),
        shift_requirement=str(conds["shift_requirement"]),
        shift_evidence_excerpt=str(conds["shift_evidence_excerpt"]),
        six_day_workweek=bool(conds["six_day_workweek"]),
        weekend_work=bool(conds["weekend_work"]),
        extended_hours=bool(conds["extended_hours"]),
        notice_period_requirement=str(conds["notice_period_requirement"]),
        other_conditions=list(conds["other_conditions"]),  # type: ignore[arg-type]
        conflicting_conditions=conflicting_conditions,
        experience_expectations=experience_exp,
        responsibilities=responsibilities,
        deliverables=deliverables,
        required_skills=required_skills,
        preferred_skills=preferred_skills,
        optional_skills=optional_skills,
        missing_or_ambiguous=ambiguities,
        raw_word_count=len(text.split()),
    )


def _read_jd_file(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        text, _, _, _ = _extract_pdf(file_path)
        return text.strip()
    if suffix == ".docx":
        text, _ = _extract_docx(file_path)
        return text.strip()
    return file_path.read_text(encoding="utf-8").strip()


def intake_opportunity(
    paths: WorkspacePaths,
    *,
    slug: str,
    text: str = "",
    file_path: Path | None = None,
    source_url: str = "",
    role_title: str = "",
    company_name: str = "",
    extra_known_skills: Iterable[str] = (),
) -> ParsedJobDescription:
    """Ingest a pasted/file/URL JD and persist `jd.md` and `jd_parsed.yaml`."""
    raw_text = text.strip()
    if file_path is not None:
        raw_text = _read_jd_file(file_path)

    fetch_status = JDFetchStatus(attempted=bool(source_url), source_url=source_url)
    if source_url and not raw_text:
        outcome = safe_fetch_https_text(source_url)
        fetch_status = JDFetchStatus(
            attempted=True,
            source_url=source_url,
            succeeded=outcome.succeeded,
            fallback_used=not outcome.succeeded,
            blocked_reason=outcome.blocked_reason,
            fetched_at=utc_now() if outcome.succeeded else None,
        )
        if outcome.succeeded:
            raw_text = outcome.text
        else:
            raise ValueError(
                f"Unable to fetch JD from {source_url}: {outcome.blocked_reason}. "
                "Please provide the job description as pasted text or a local file."
            )
    elif source_url and raw_text:
        fetch_status = JDFetchStatus(
            attempted=False,
            source_url=source_url,
            succeeded=False,
            fallback_used=True,
        )

    if not raw_text:
        raise ValueError("Job description intake requires --text, --file, or a fetchable --url")

    parsed = parse_job_description(
        raw_text,
        slug=slug,
        source_url=source_url,
        fetch_status=fetch_status,
        role_title_override=role_title,
        company_name_override=company_name,
        extra_known_skills=extra_known_skills,
    )
    jd_md = (
        f"# Job Description Intake — {parsed.role_title or slug}\n\n"
        f"- **Slug:** `{slug}`\n"
        f"- **Source URL:** {source_url or 'Pasted / Local input'}\n"
        f"- **Captured At:** {parsed.captured_at.isoformat()}\n\n"
        f"---\n\n{raw_text}\n"
    )
    save_application_text(paths, slug, "jd.md", jd_md)
    save_application_yaml(paths, slug, "jd_parsed.yaml", parsed)
    return parsed
