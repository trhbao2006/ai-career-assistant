"""Kiểm thử bộ chấm điểm ATS 6 trụ cột chuẩn Resume Matcher và kiểm tra hành văn."""

from core.ats_scorer import (
    evaluate_ats,
    evaluate_writing_quality,
    extract_parenthetical_aliases,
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
    SkillGroup,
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
        experience=[
            ExperienceItem(
                title="Kế toán",
                company="Cty Y",
                date_range="Đang làm",
                bullets=["Lập 12 báo cáo tài chính bằng Excel đúng hạn 100%."],
            )
        ],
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


def test_parenthetical_bilingual_skills_and_role_matching() -> None:
    assert extract_parenthetical_aliases("Phát triển mã nguồn sạch (Clean Code)") == [
        "Phát triển mã nguồn sạch",
        "Clean Code",
    ]
    assert extract_parenthetical_aliases("Python (ưu tiên)") == ["Python"]
    assert extract_parenthetical_aliases("Java (2024)") == ["Java"]

    jd = JobRequirements(
        role="Backend Developer (Fresher - Junior)",
        required_skills=[
            "Phát triển mã nguồn sạch (Clean Code)",
            "Tối ưu hiệu năng (Performance Optimization)",
            "Python (ưu tiên)",
        ],
        keywords=["Clean Code", "Tối ưu hiệu năng", "Python"],
    )
    resume = ParsedResume(
        personal_info=PersonalInfo(name="Nam", headline="Backend Developer", email="nam@example.com"),
        summary="Backend Developer chuyên Python và tối ưu hiệu năng API.",
        experience=[
            ExperienceItem(
                title="Backend Developer",
                company="TechCo",
                date_range="01/2023 - Hiện tại",
                bullets=[
                    "Áp dụng Clean Code khi xây dựng 15 API bằng Python giúp giảm 30% độ trễ.",
                    "Tối ưu hiệu năng truy vấn cơ sở dữ liệu phục vụ 2000 người dùng.",
                ],
            )
        ],
        education=[EducationItem(school="ĐH CNTT", degree="KTPM", date_range="09/2019 - 06/2023", details="GPA: 3.4/4.0")],
        skills=["Python", "Clean Code", "Tối ưu hiệu năng"],
    )

    res = evaluate_ats(resume, jd)
    assert res.sub_scores.title_match == 100.0
    assert res.sub_scores.skills_coverage == 100.0
    assert res.missing_required_skills == []
    assert not term_in_text("Python (ưu tiên)", "Đã có bằng đại học ưu tiên", {"python (ưu tiên)": ["python"]})


def test_writing_quality_checks_missing_metrics_summary_and_education() -> None:
    jd = JobRequirements(
        role="Backend Developer",
        required_skills=["Node.js", "PostgreSQL"],
        keywords=["Node.js", "PostgreSQL"],
    )
    resume = ParsedResume(
        personal_info=PersonalInfo(name="An", headline="Backend Developer", email="an@example.com"),
        summary="Tôi đang tìm kiếm một môi trường ổn định để phát triển bản thân.",
        experience=[
            ExperienceItem(
                title="Backend Developer",
                company="X",
                date_range="01/2023 - 12/2023",
                bullets=[
                    "Xây dựng RESTful API xử lý 10.000 request/ngày với Node.js.",
                    "Triển khai hệ thống phân quyền với JWT cho ứng dụng nội bộ.",
                    "Làm việc theo quy trình Agile và quản lý task trên Trello.",
                    "Thiết kế endpoint và tích hợp PostgreSQL cho dịch vụ quản lý kho.",
                ],
            )
        ],
        education=[
            EducationItem(school="ĐH A", degree="CNTT", date_range="09/2019 - 06/2023", details=""),
            EducationItem(
                school="ĐH B",
                degree="KTPM",
                date_range="09/2020 - 06/2024",
                details="Đồ án tốt nghiệp: Xây dựng hệ thống quản lý kho hàng bằng Node.js.",
            ),
        ],
        skills=["Node.js", "PostgreSQL", "JWT"],
    )

    res = evaluate_ats(resume, jd)
    report = res.writing_quality
    issue_types = {i.issue_type for i in report.issues}

    assert report.total_bullets == 4
    assert report.quantified_bullets == 1
    assert "missing_metric" in issue_types
    assert "summary_first_person" in issue_types
    assert "summary_generic" in issue_types
    assert "summary_jd_mismatch" in issue_types
    assert "education_missing_details" in issue_types
    assert "education_missing_metric" in issue_types

    missing_metric_hints = [i.suggestion for i in report.issues if i.issue_type == "missing_metric"]
    assert any("vai trò" in h.casefold() or "phân quyền" in h.casefold() for h in missing_metric_hints)
    assert any("sprint" in h.casefold() for h in missing_metric_hints)
    assert any("1/4" in rec and "50%" in rec for rec in res.recommendations)


def test_score_improvements_deterministic_gains_sum_to_gap() -> None:
    jd = JobRequirements(
        role="AI Engineer",
        required_skills=["PyTorch", "LangChain", "RAG"],
        preferred_skills=["Kubernetes"],
        keywords=["AI Engineer", "PyTorch", "LangChain", "RAG", "LLM", "Kubernetes"],
    )
    resume = ParsedResume(
        personal_info=PersonalInfo(name="Tran Van A", headline="Back-end developer", email="a@example.com"),
        summary="Phát triển API bằng Node.js và MongoDB.",
        experience=[
            ExperienceItem(
                title="Back-end developer",
                company="CoreStack",
                date_range="08/2021 - Nay",
                bullets=[
                    "Xây dựng RESTful API bằng Node.js và MongoDB.",
                    "Thiết kế hệ thống phân quyền JWT cho ứng dụng nội bộ.",
                ],
            )
        ],
        education=[EducationItem(school="ĐH Đông Á", degree="KTPM", date_range="2015 - 2019")],
        skills=["Node.js", "MongoDB", "PyTorch"],
    )

    res = evaluate_ats(resume, jd)
    assert res.overall_score < 40.0
    assert res.match_level == "Needs Improvement"
    assert len(res.score_improvements) >= 4

    gains = [item.estimated_gain for item in res.score_improvements]
    assert gains == sorted(gains, reverse=True)
    assert abs(sum(gains) - (100.0 - res.overall_score)) <= 0.5
    assert res.sub_scores.writing_quality == res.writing_quality.score

    # Kiem tra 3 nhom Breakdown va loi date_format khi ngay thang khong dong nhat
    assert res.breakdown.jd_match_score is not None
    assert res.breakdown.ats_score is not None
    assert res.breakdown.content_score == res.writing_quality.score
    assert any(i.issue_type == "date_format" for i in res.writing_quality.issues)


def test_skill_groups_or_vs_and_matching_and_improvements() -> None:
    # 1. Nhom OR (1 trong cac: Python/C++/Java) + AND (Git, Docker) + Alias trong nhom OR (Postgres)
    jd = JobRequirements(
        role="Backend Developer",
        required_skills=["Git", "Docker"],
        required_skill_groups=[
            SkillGroup(label="Ngôn ngữ", options=["Python", "C++", "Java"], min_match=1),
            SkillGroup(label="Cơ sở dữ liệu", options=["PostgreSQL", "MySQL"], min_match=1),
        ],
        keywords=["Git", "Docker", "Python", "C++", "Java", "Postgres"],
        skill_aliases=[SkillAlias(canonical="PostgreSQL", aliases=["Postgres"])],
    )
    resume_java = ParsedResume(
        personal_info=PersonalInfo(name="An", headline="Backend Developer", email="an@example.com"),
        summary="Chuyên sâu phát triển hệ thống Java và Postgres hiệu năng cao.",
        experience=[
            ExperienceItem(
                title="Backend Developer",
                company="TechX",
                date_range="01/2023 - 12/2024",
                bullets=["Xây dựng 12 REST API bằng Java, tối ưu Postgres, quản lý bằng Git và Docker."],
            )
        ],
        education=[EducationItem(school="ĐH BK", degree="CNTT", date_range="09/2019 - 06/2023")],
        skills=["Java", "PostgreSQL", "Git", "Docker"],
    )
    res_full = evaluate_ats(resume_java, jd)
    assert res_full.sub_scores.keyword_match == 100.0
    assert res_full.sub_scores.skills_coverage == 100.0
    assert res_full.missing_required_skills == []
    assert res_full.overall_score == 100.0
    assert not any(i.issue_type == "summary_jd_mismatch" for i in res_full.writing_quality.issues)

    # 2. Nhom OR voi min_match=2 + Keyword Stuffing -> khong cong dup muc tang diem du kien
    jd_min2 = JobRequirements(
        role="Systems Engineer",
        required_skills=["Git"],
        required_skill_groups=[
            SkillGroup(label="Ngôn ngữ", options=["Python", "C++", "Java"], min_match=2),
        ],
        keywords=["Git"],
    )
    resume_stuffed = ParsedResume(
        personal_info=PersonalInfo(name="Binh", headline="Systems Engineer", email="b@example.com"),
        summary="Phát triển dịch vụ với Git và Java.",
        experience=[
            ExperienceItem(
                title="Systems Engineer",
                company="CorpY",
                date_range="01/2022 - 12/2024",
                bullets=["Triển khai 8 dịch vụ phân tán và quản lý mã nguồn bằng Git giảm 20% lỗi."],
            )
        ],
        education=[EducationItem(school="ĐH CNTT", degree="KHMT", date_range="09/2018 - 06/2022")],
        skills=["Git", "Python", "Java"],
    )
    res_stuffed = evaluate_ats(resume_stuffed, jd_min2)
    assert res_stuffed.sub_scores.skills_coverage == 87.5
    assert set(res_stuffed.unverified_skills) == {"Python", "Java"}
    gains = [item.estimated_gain for item in res_stuffed.score_improvements]
    assert abs(sum(gains) - (100.0 - res_stuffed.overall_score)) <= 0.5

    # 3. CV chi co 1/2 ky nang trong nhom min_match=2 -> bao thieu dung nhan nhom
    resume_one = resume_stuffed.model_copy(deep=True)
    resume_one.skills = ["Git", "Java"]
    res_miss = evaluate_ats(resume_one, jd_min2)
    assert any("Ít nhất 2 trong các: Python / C++ / Java" in m for m in res_miss.missing_required_skills)
    assert any("Ít nhất 2 trong các: Python / C++ / Java" in m for m in res_miss.missing_keywords)
