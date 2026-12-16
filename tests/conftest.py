"""Synthetic multi-profession fixtures for Resumeio tests (zero personal data)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from resumeio.schemas import (
    AchievementRecord,
    ApprovalDecision,
    ApprovalStatus,
    CareerPreferences,
    CareerProfile,
    CertificationRecord,
    ConfidenceLevel,
    ContactInfo,
    EducationRecord,
    EmploymentRole,
    FactStatus,
    FreelanceExperienceRecord,
    LeadershipRecord,
    MetricValue,
    ProjectClassification,
    ProjectFactBank,
    ProjectRecord,
    RoleFactBank,
    SkillDepth,
    SkillRecord,
    SourceRef,
    SourceType,
    SummaryRecord,
    VerificationStatus,
)
from resumeio.storage import WorkspacePaths, save_career_profile


def synthetic_source(label: str = "synthetic_fixture.md") -> SourceRef:
    digest = hashlib.sha256(label.encode("utf-8")).hexdigest()
    return SourceRef(
        source_id=f"src_{digest[:12]}",
        source_type=SourceType.MARKDOWN,
        original_filename=label,
        immutable_path=f"synthetic://{label}",
        sha256=digest,
        location="test_fixture",
        excerpt=label,
    )


def _base_meta(fact_status: FactStatus = FactStatus.VERIFIED) -> dict:
    return {
        "source": synthetic_source(),
        "fact_status": fact_status,
        "verification_status": (
            VerificationStatus.USER_VERIFIED
            if fact_status == FactStatus.VERIFIED
            else VerificationStatus.UNVERIFIED
        ),
        "approval_status": (
            ApprovalStatus.REJECTED
            if fact_status == FactStatus.REJECTED_OR_OUTDATED
            else ApprovalStatus.APPROVED
        ),
        "confidence": ConfidenceLevel.AS_WRITTEN,
        "approval_log": [
            ApprovalDecision(
                status=ApprovalStatus.APPROVED,
                fact_status=fact_status,
                reviewer="synthetic-test",
                notes="Synthetic fixture record.",
            )
        ],
    }


def make_designer_profile() -> CareerProfile:
    """Synthetic Profile 1: Product and Visual Designer (Elena Vance)."""
    m = _base_meta()
    return CareerProfile(
        contact=ContactInfo(
            id="contact_elena",
            full_name="Elena Vance",
            email="elena.vance@example.com",
            phone="+1 555-010-1001",
            location="Austin, TX",
            linkedin="linkedin.com/in/elena-vance-example",
            portfolio_url="elenavance.example.com",
            **m,
        ),
        preferences=CareerPreferences(
            id="pref_elena",
            industry="Design & Technology",
            profession="Design",
            career_stage="experienced",
            experience_years=4.0,
            target_roles=["Product Designer", "Visual Designer", "UX Designer"],
            preferred_locations=["Austin, TX", "Remote"],
            work_modes=["remote", "hybrid"],
            work_arrangements=["full_time_permanent", "independent_contract", "freelance"],
            **m,
        ),
        summary=SummaryRecord(
            id="sum_elena",
            headline="Product and Visual Designer",
            narrative="Product and visual designer with 4 years of experience shipping B2B web workflows, component libraries, and brand systems.",
            **m,
        ),
        fact_bank=RoleFactBank(
            roles=[
                EmploymentRole(
                    id="role_elena_1",
                    company="Loomis Labs",
                    title="Product Designer",
                    start_date="Mar 2023",
                    end_date="Present",
                    is_current=True,
                    location="Austin, TX",
                    work_arrangement="Hybrid",
                    stack=["Figma", "Design Systems", "Prototyping"],
                    **m,
                ),
                EmploymentRole(
                    id="role_elena_2",
                    company="Brightline Studio",
                    title="Visual Designer",
                    start_date="Jan 2021",
                    end_date="Feb 2023",
                    location="Austin, TX",
                    work_arrangement="On-site",
                    stack=["Adobe Illustrator", "Typography", "Brand Identity"],
                    **m,
                ),
            ],
            achievements=[
                AchievementRecord(
                    id="ach_elena_1",
                    role_id="role_elena_1",
                    original_information="Redesigned the self-serve onboarding flow in Figma, cutting setup drop-off by 28% across 14,000 new workspaces.",
                    description="Redesigned the self-serve onboarding flow in Figma, cutting setup drop-off by 28% across 14,000 new workspaces.",
                    action="Redesigned",
                    result="Cut setup drop-off by 28%",
                    supporting_metrics=[MetricValue(name="drop_off_reduction", value="28", unit="%")],
                    skills_involved=["Product Design", "UX Design", "Figma", "Prototyping"],
                    **m,
                ),
                AchievementRecord(
                    id="ach_elena_2",
                    role_id="role_elena_1",
                    original_information="Maintained a 65-component Figma design system and ran bi-weekly usability testing with product managers and engineers.",
                    description="Maintained a 65-component Figma design system and ran bi-weekly usability testing with product managers and engineers.",
                    action="Maintained",
                    skills_involved=["Design Systems", "User Research", "Figma", "Cross-Functional Collaboration"],
                    **m,
                ),
                AchievementRecord(
                    id="ach_elena_3",
                    role_id="role_elena_2",
                    original_information="Created modular brand identity guidelines, typography scales, and custom vector illustrations for 11 client launches.",
                    description="Created modular brand identity guidelines, typography scales, and custom vector illustrations for 11 client launches.",
                    action="Created",
                    skills_involved=["Visual Design", "Brand Identity", "Typography", "Adobe Illustrator"],
                    **m,
                ),
            ],
        ),
        project_bank=ProjectFactBank(
            projects=[
                ProjectRecord(
                    id="proj_elena_1",
                    name="Civic Transit Wayfinding Case Study",
                    project_type=ProjectClassification.CASE_STUDY,
                    description="Independent information architecture and commuter map redesign.",
                    technologies=["Figma", "Information Architecture"],
                    outcomes=["Documented 12 route signage patterns"],
                    **m,
                )
            ]
        ),
        education=[
            EducationRecord(
                id="edu_elena_1",
                institution="State College of Art & Design",
                degree="B.F.A. in Communication Design",
                graduation_date="2020",
                **m,
            )
        ],
        skills=[
            SkillRecord(id=f"sk_e_{i}", name=name, category="Design", kind="skill", depth=SkillDepth.UNKNOWN, **m)
            for i, name in enumerate(
                [
                    "Product Design",
                    "UX Design",
                    "UI Design",
                    "Visual Design",
                    "Design Systems",
                    "Prototyping",
                    "User Research",
                    "Information Architecture",
                    "Brand Identity",
                    "Typography",
                    "Figma",
                    "Adobe Illustrator",
                    "Cross-Functional Collaboration",
                ],
                start=1,
            )
        ],
    )


def make_developer_profile() -> CareerProfile:
    """Synthetic Profile 2: Software Developer (Jordan Taylor)."""
    m = _base_meta()
    return CareerProfile(
        contact=ContactInfo(
            id="contact_jordan",
            full_name="Jordan Taylor",
            email="jordan.taylor@example.com",
            location="San Francisco, CA",
            github="github.com/jordan-taylor-example",
            **m,
        ),
        preferences=CareerPreferences(
            id="pref_jordan",
            industry="Software",
            profession="Software Engineering",
            career_stage="experienced",
            experience_years=4.0,
            target_roles=["Software Developer", "Backend Engineer", "Software Engineer"],
            preferred_locations=["San Francisco, CA", "Remote"],
            work_modes=["remote", "hybrid"],
            work_arrangements=["full_time_permanent", "independent_contract"],
            **m,
        ),
        summary=SummaryRecord(
            id="sum_jordan",
            headline="Backend Software Developer",
            narrative="Software developer focused on Python APIs, SQL databases, containerized deployments, and automated testing.",
            **m,
        ),
        fact_bank=RoleFactBank(
            roles=[
                EmploymentRole(
                    id="role_j_1",
                    company="Northstar Cloud",
                    title="Backend Engineer",
                    start_date="Jan 2023",
                    end_date="Present",
                    is_current=True,
                    location="San Francisco, CA",
                    stack=["Python", "SQL", "Docker", "REST APIs"],
                    **m,
                ),
                EmploymentRole(
                    id="role_j_2",
                    company="Harbor Systems",
                    title="Junior Software Developer",
                    start_date="Jun 2021",
                    end_date="Dec 2022",
                    location="Seattle, WA",
                    stack=["Python", "SQL", "Git"],
                    **m,
                ),
            ],
            achievements=[
                AchievementRecord(
                    id="ach_j_1",
                    role_id="role_j_1",
                    original_information="Built REST APIs in Python and PostgreSQL serving 120,000 monthly accounts with 99.95% uptime.",
                    description="Built REST APIs in Python and PostgreSQL serving 120,000 monthly accounts with 99.95% uptime.",
                    action="Built",
                    result="99.95% uptime across 120,000 monthly accounts",
                    skills_involved=["Python", "SQL", "REST APIs"],
                    **m,
                ),
                AchievementRecord(
                    id="ach_j_2",
                    role_id="role_j_1",
                    original_information="Containerized billing services with Docker and cut CI/CD integration test runtime by 42%.",
                    description="Containerized billing services with Docker and cut CI/CD integration test runtime by 42%.",
                    action="Containerized",
                    result="Cut CI/CD test runtime by 42%",
                    skills_involved=["Docker", "CI/CD", "Automated Testing", "Git"],
                    **m,
                ),
            ],
        ),
        project_bank=ProjectFactBank(
            projects=[
                ProjectRecord(
                    id="proj_j_1",
                    name="Structured Log Inspector CLI",
                    project_type=ProjectClassification.OPEN_SOURCE,
                    description="Local Python CLI tool for filtering JSON application logs.",
                    technologies=["Python", "Automated Testing"],
                    outcomes=["Published open-source CLI package"],
                    **m,
                )
            ]
        ),
        education=[
            EducationRecord(
                id="edu_j_1",
                institution="Pacific State University",
                degree="B.S. in Computer Science",
                graduation_date="2021",
                **m,
            )
        ],
        skills=[
            SkillRecord(id=f"sk_j_{i}", name=name, category="Engineering", kind="skill", depth=SkillDepth.UNKNOWN, **m)
            for i, name in enumerate(
                ["Python", "SQL", "REST APIs", "Docker", "Git", "CI/CD", "Automated Testing", "Cross-Functional Collaboration"],
                start=1,
            )
        ],
    )


def make_marketing_profile() -> CareerProfile:
    """Synthetic Profile 3: Marketing Professional (Maya Brooks)."""
    m = _base_meta()
    return CareerProfile(
        contact=ContactInfo(
            id="contact_maya",
            full_name="Maya Brooks",
            email="maya.brooks@example.com",
            location="Chicago, IL",
            **m,
        ),
        preferences=CareerPreferences(
            id="pref_maya",
            industry="Marketing",
            profession="Marketing",
            career_stage="experienced",
            experience_years=5.0,
            target_roles=["Marketing Manager", "Growth Marketing Manager", "Digital Marketing Specialist"],
            preferred_locations=["Chicago, IL", "Remote"],
            work_modes=["remote", "hybrid"],
            work_arrangements=["full_time_permanent", "retainer"],
            **m,
        ),
        summary=SummaryRecord(
            id="sum_maya",
            headline="Growth & Digital Marketing Manager",
            narrative="Marketing manager with 5 years of experience running B2B SEO, paid search, lifecycle email, and HubSpot attribution programs.",
            **m,
        ),
        fact_bank=RoleFactBank(
            roles=[
                EmploymentRole(
                    id="role_m_1",
                    company="Cedar Commerce",
                    title="Growth Marketing Manager",
                    start_date="Feb 2022",
                    end_date="Present",
                    is_current=True,
                    location="Chicago, IL",
                    **m,
                )
            ],
            achievements=[
                AchievementRecord(
                    id="ach_m_1",
                    role_id="role_m_1",
                    original_information="Scaled organic SEO and paid search campaigns using Google Analytics and HubSpot, lifting qualified pipeline by 34%.",
                    description="Scaled organic SEO and paid search campaigns using Google Analytics and HubSpot, lifting qualified pipeline by 34%.",
                    action="Scaled",
                    skills_involved=["SEO", "SEM / Paid Search", "Google Analytics", "HubSpot", "Email Marketing"],
                    **m,
                ),
                AchievementRecord(
                    id="ach_m_2",
                    role_id="role_m_1",
                    original_information="Ran lifecycle email experiments and conversion rate optimization tests across 80,000 subscribers.",
                    description="Ran lifecycle email experiments and conversion rate optimization tests across 80,000 subscribers.",
                    action="Ran",
                    skills_involved=["Email Marketing", "Conversion Rate Optimization", "A/B Testing"],
                    **m,
                ),
            ],
        ),
        education=[
            EducationRecord(id="edu_m_1", institution="Midwest University", degree="B.A. in Marketing", graduation_date="2019", **m)
        ],
        skills=[
            SkillRecord(id=f"sk_m_{i}", name=name, category="Marketing", kind="skill", depth=SkillDepth.UNKNOWN, **m)
            for i, name in enumerate(
                ["SEO", "SEM / Paid Search", "Email Marketing", "Content Marketing", "HubSpot", "Google Analytics", "Conversion Rate Optimization", "A/B Testing"],
                start=1,
            )
        ],
    )


def make_analyst_profile() -> CareerProfile:
    """Synthetic Profile 4: Data Analyst (Liam Chen)."""
    m = _base_meta()
    return CareerProfile(
        contact=ContactInfo(
            id="contact_liam",
            full_name="Liam Chen",
            email="liam.chen@example.com",
            location="Toronto, ON",
            **m,
        ),
        preferences=CareerPreferences(
            id="pref_liam",
            industry="Analytics",
            profession="Data & Analytics",
            career_stage="experienced",
            experience_years=3.0,
            target_roles=["Data Analyst", "Business Intelligence Analyst", "Product Analyst"],
            preferred_locations=["Toronto, ON", "Remote"],
            work_modes=["remote", "hybrid", "onsite"],
            work_arrangements=["full_time_permanent", "independent_contract"],
            **m,
        ),
        summary=SummaryRecord(
            id="sum_liam",
            headline="Data Analyst",
            narrative="Data analyst experienced in SQL warehousing, Tableau and Power BI reporting, and A/B test evaluation.",
            **m,
        ),
        fact_bank=RoleFactBank(
            roles=[
                EmploymentRole(
                    id="role_l_1",
                    company="Maple Retail Group",
                    title="Data Analyst",
                    start_date="May 2023",
                    end_date="Present",
                    is_current=True,
                    location="Toronto, ON",
                    **m,
                )
            ],
            achievements=[
                AchievementRecord(
                    id="ach_l_1",
                    role_id="role_l_1",
                    original_information="Built SQL models and Tableau executive dashboards tracking weekly retention and cohort revenue.",
                    description="Built SQL models and Tableau executive dashboards tracking weekly retention and cohort revenue.",
                    action="Built",
                    skills_involved=["SQL", "Tableau", "Data Analysis", "Data Visualization"],
                    **m,
                ),
                AchievementRecord(
                    id="ach_l_2",
                    role_id="role_l_1",
                    original_information="Analyzed checkout A/B testing experiments in Python and Excel for 6 regional product teams.",
                    description="Analyzed checkout A/B testing experiments in Python and Excel for 6 regional product teams.",
                    action="Analyzed",
                    skills_involved=["Python", "Excel", "A/B Testing", "Statistics", "Stakeholder Management"],
                    **m,
                ),
            ],
        ),
        education=[
            EducationRecord(id="edu_l_1", institution="Lakeview University", degree="B.Sc. in Statistics", graduation_date="2022", **m)
        ],
        certifications=[
            CertificationRecord(id="cert_l_1", name="Tableau Desktop Specialist", issuer="Tableau", date_earned="2023", **m)
        ],
        skills=[
            SkillRecord(id=f"sk_l_{i}", name=name, category="Analytics", kind="skill", depth=SkillDepth.UNKNOWN, **m)
            for i, name in enumerate(
                ["SQL", "Python", "Tableau", "Excel", "Data Analysis", "Data Visualization", "A/B Testing", "Statistics", "Stakeholder Management"],
                start=1,
            )
        ],
    )


def make_graduate_profile() -> CareerProfile:
    """Synthetic Profile 5: Fresh Graduate (Samira Patel)."""
    m = _base_meta()
    return CareerProfile(
        contact=ContactInfo(
            id="contact_samira",
            full_name="Samira Patel",
            email="samira.patel@example.com",
            location="Boston, MA",
            github="github.com/samira-patel-example",
            **m,
        ),
        preferences=CareerPreferences(
            id="pref_samira",
            industry="Technology",
            profession="Software Engineering",
            career_stage="fresh_graduate",
            experience_years=0.5,
            target_roles=["Software Engineering Intern", "Graduate Trainee", "Junior Software Developer", "Software Developer"],
            preferred_locations=["Boston, MA", "Remote"],
            work_modes=["remote", "hybrid", "onsite"],
            work_arrangements=["full_time_permanent", "internship"],
            **m,
        ),
        summary=SummaryRecord(
            id="sum_samira",
            headline="Computer Science Graduate",
            narrative="Recent Computer Science graduate with capstone experience building Python APIs, SQL databases, and React web tools.",
            **m,
        ),
        fact_bank=RoleFactBank(roles=[], achievements=[]),
        project_bank=ProjectFactBank(
            projects=[
                ProjectRecord(
                    id="proj_s_1",
                    name="Campus Course Scheduler",
                    project_type=ProjectClassification.ACADEMIC,
                    date_range="2025",
                    role_or_capacity="Lead Student Developer",
                    description="Built a Python REST API and React interface backed by SQLite for 300 student test schedules.",
                    technologies=["Python", "React", "SQL", "REST APIs", "Git"],
                    outcomes=["Completed capstone demo with automated pytest suite"],
                    **m,
                )
            ]
        ),
        education=[
            EducationRecord(id="edu_s_1", institution="New England Institute", degree="B.S. in Computer Science", graduation_date="May 2026", **m)
        ],
        leadership=[
            LeadershipRecord(id="lead_s_1", title="Coding Club Coordinator", organization="New England Institute", dates="2024 – 2025", **m)
        ],
        skills=[
            SkillRecord(id=f"sk_s_{i}", name=name, category="Software", kind="skill", depth=SkillDepth.UNKNOWN, **m)
            for i, name in enumerate(["Python", "React", "SQL", "REST APIs", "Git", "Automated Testing"], start=1)
        ],
    )


@pytest.fixture
def workspace_factory(tmp_path: Path):
    """Create an isolated temporary Resumeio workspace initialized with a profile."""

    def _create(profile: CareerProfile | None = None, name: str = "ws") -> WorkspacePaths:
        root = tmp_path / name
        root.mkdir(parents=True, exist_ok=True)
        paths = WorkspacePaths(root=root)
        paths.ensure_dirs()
        if profile is not None:
            save_career_profile(paths, profile)
        return paths

    return _create
