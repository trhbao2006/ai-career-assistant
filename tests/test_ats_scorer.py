"""Kiểm thử bộ chấm điểm ATS 5 thành phần kiểu Resume Matcher và kiểm tra hành văn."""

from core.ats_scorer import (
    evaluate_ats,
    evaluate_writing_quality,
    score_date_consistency,
    score_title_match,
    term_in_text,
)
from core.schemas import (
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParsedResume,
    PersonalInfo,
    ProjectItem,
    SkillAlias,
)


def _sample_jd() -> JobRequirements:
    return JobRequirements(
        role="Data Analyst",
        company="FinTech Vietnam",
        required_skills=["SQL", "Power BI", "Data Analysis"],
        preferred_skills=["Python"],
        keywords=["SQL", "Power BI", "Data Analysis", "PostgreSQL", "Dashboard", "KPI"],
        skill_aliases=[
            SkillAlias(canonical="Data Analysis", aliases=["Phân tích dữ liệu"]),
            SkillAlias(canonical="PostgreSQL", aliases=["Postgres"]),
        ],
    )


def test_term_in_text_boundary_and_aliases() -> None:
    aliases = {"data analysis": ["phân tích dữ liệu"], "postgresql": ["postgres"]}
    assert term_in_text("Java", "Kinh nghiệm lập trình Java Spring Boot") is True
    assert term_in_text("Java", "Kinh nghiệm JavaScript và TypeScript") is False
    assert term_in_text("C++", "Lập trình hệ thống C++ và Python") is True
    assert term_in_text(".NET", "Phát triển backend trên C#/.NET Core") is True
    assert term_in_text("Data Analysis", "Phân tích dữ liệu bán hàng", aliases) is True
    assert term_in_text("PostgreSQL", "Truy vấn cơ sở dữ liệu Postgres", aliases) is True


def test_evaluate_ats_strong_match_with_aliases() -> None:
    resume = ParsedResume(
        personal_info=PersonalInfo(
            name="Lê Minh Hoàng",
            headline="Data Analyst",
            email="hoang@example.com",
            phone="0901234567",
        ),
        summary="Hơn 2 năm kinh nghiệm phân tích dữ liệu và xây dựng báo cáo KPI.",
        experience=[
            ExperienceItem(
                title="Data Analyst",
                company="ABC Retail",
                date_range="01/2022 - Hiện tại",
                bullets=[
                    "Phân tích dữ liệu bán hàng trên Postgres, tối ưu truy vấn SQL giảm 35% thời gian chạy báo cáo.",
                    "Thiết kế 12 Dashboard theo dõi KPI kinh doanh trên Power BI cho 50 người dùng.",
                ],
            )
        ],
        projects=[
            ProjectItem(
                name="Customer Churn",
                role="Analyst",
                date_range="06/2023 - 12/2023",
                bullets=["Xây dựng pipeline Python làm sạch 100.000 bản ghi khách hàng."],
            )
        ],
        education=[EducationItem(school="ĐH Kinh tế Quốc dân", degree="MIS", date_range="09/2018 - 06/2022")],
        skills=["SQL", "Power BI", "Python", "PostgreSQL", "Data Analysis"],
    )
    res = evaluate_ats(resume, _sample_jd())
    assert res.overall_score >= 95.0
    assert res.match_level == "Strong Match"
    assert res.sub_scores.keyword_match == 100.0
    assert res.sub_scores.skills_coverage == 100.0
    assert res.sub_scores.title_match == 100.0
    assert res.sub_scores.section_completeness == 100.0
    assert res.sub_scores.date_consistency == 100.0
    assert res.missing_required_skills == []
    assert res.unverified_skills == []


def test_keyword_stuffing_and_unlisted_evidence_detection() -> None:
    resume = ParsedResume(
        personal_info=PersonalInfo(name="B", headline="Chuyên viên vận hành", email="b@example.com"),
        summary="Vận hành thương mại điện tử.",
        experience=[
            ExperienceItem(
                title="Operations Executive",
                company="Shop X",
                date_range="2021 - 2024",
                bullets=["Theo dõi 200 đơn hàng mỗi ngày và lập báo cáo Power BI."],
            )
        ],
        education=[EducationItem(school="ĐH A", degree="QTKD", date_range="2017 - 2021")],
        # Ghi SQL ở mục Skills nhưng không chứng minh trong Experience/Projects; quên ghi Power BI ở Skills
        skills=["SQL", "Excel"],
    )
    res = evaluate_ats(resume, _sample_jd())
    assert "SQL" in res.unverified_skills
    assert "Power BI" in res.unlisted_evidence_skills
    assert "Data Analysis" in res.missing_required_skills
    assert any("Keyword Stuffing" in tip for tip in res.recommendations)


def test_weight_redistribution_when_title_and_dates_unscorable() -> None:
    jd = JobRequirements(
        role="",
        required_skills=["Excel"],
        keywords=["Excel", "Báo cáo tài chính"],
    )
    resume = ParsedResume(
        personal_info=PersonalInfo(name="C", email="c@example.com"),
        summary="Kế toán tổng hợp với Excel và Báo cáo tài chính.",
        experience=[ExperienceItem(title="Kế toán", company="Cty Y", date_range="Đang làm", bullets=["Lập báo cáo tài chính bằng Excel hàng tháng."])],
        education=[EducationItem(school="ĐH Tài chính", degree="Kế toán", date_range="")],
        skills=["Excel"],
    )
    res = evaluate_ats(resume, jd)
    assert res.sub_scores.title_match is None
    assert res.sub_scores.date_consistency is None
    # Các thành phần có thể chấm đều đạt 100% -> điểm tổng sau khi phân bổ lại trọng số phải là 100.0
    assert res.overall_score == 100.0


def test_date_consistency_supports_vietnamese_and_english_formats() -> None:
    mixed_resume = ParsedResume(
        experience=[
            ExperienceItem(date_range="Tháng 3/2023 - Hiện tại"),
            ExperienceItem(date_range="Jan 2021 - Dec 2022"),
        ],
        education=[EducationItem(date_range="2017 - 2021")],
    )
    score = score_date_consistency(mixed_resume)
    # 1 vi_month_year + 2 en_month_year + 2 year_only = 5 mốc, dominant = 2 -> 40.0%
    assert score == 40.0

    consistent_vi = ParsedResume(
        experience=[
            ExperienceItem(date_range="01/2023 - Hiện tại"),
            ExperienceItem(date_range="06/2021 - 12/2022"),
        ],
        education=[EducationItem(date_range="09/2017 - 05/2021")],
    )
    assert score_date_consistency(consistent_vi) == 100.0


def test_title_match_partial_word_overlap() -> None:
    jd = JobRequirements(role="Senior Marketing Manager")
    resume = ParsedResume(
        personal_info=PersonalInfo(headline="Digital Marketing Specialist"),
        summary="Kinh nghiệm triển khai chiến dịch quảng cáo.",
    )
    score = score_title_match(resume, jd, {})
    assert score is not None and 0.0 < score <= 50.0


def test_writing_quality_catches_weak_openers_and_first_person() -> None:
    resume = ParsedResume(
        experience=[
            ExperienceItem(
                title="Nhân viên kinh doanh",
                bullets=[
                    "Chịu trách nhiệm bán hàng và chăm sóc khách hàng.",
                    "Tôi tham gia viết báo cáo doanh thu tuần " + ("chi tiết " * 38),
                ],
            )
        ]
    )
    report = evaluate_writing_quality(resume)
    issue_types = {i.issue_type for i in report.issues}
    assert report.total_bullets == 2
    assert report.quantified_bullets == 0
    assert "weak_opener" in issue_types
    assert "first_person" in issue_types
    assert "too_long" in issue_types
    assert report.score < 70.0
