"""Kiểm thử ánh xạ lỗi từng dòng và kết xuất HTML bôi màu trực tiếp trên bản xem trước CV."""

from core.ats_scorer import evaluate_ats
from core.cv_highlighter import build_cv_highlight_report, render_cv_highlight_html
from core.schemas import (
    ATSParseReport,
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParseCheckItem,
    ParsedResume,
    PersonalInfo,
    ProjectItem,
)


def test_build_highlight_and_render_html_covers_all_categories_and_escapes_xss() -> None:
    long_bullet = "Phát triển hệ thống quản lý bán hàng đa kênh cho doanh nghiệp vừa và nhỏ " + ("chi tiết " * 38)
    resume = ParsedResume(
        personal_info=PersonalInfo(
            name="Nguyễn <script>alert(1)</script> An",
            headline="Backend Developer",
            email="an@example.com",
        ),
        summary="Tôi đang tìm kiếm một môi trường ổn định để phát triển bản thân.",
        experience=[
            ExperienceItem(
                title="Backend Developer",
                company="TechCorp",
                date_range="01/2023 - Hiện tại",
                bullets=[
                    "Tham gia xây dựng RESTful API bằng Node.js cho ứng dụng nội bộ.",
                    long_bullet,
                    "Xây dựng dịch vụ xử lý 10.000 request/ngày với độ trễ dưới 120ms.",
                ],
            )
        ],
        projects=[
            ProjectItem(
                name="SmartInventory",
                role="Developer",
                date_range="Jan 2022 - Dec 2022",
                bullets=["Tôi phát triển tính năng quản lý kho hàng theo quy trình Agile."],
            )
        ],
        education=[
            EducationItem(
                school="ĐH Công nghệ",
                degree="KTPM",
                date_range="2018 - 2022",
                details="Đồ án tốt nghiệp: Xây dựng cổng thanh toán nội bộ.",
            ),
            EducationItem(
                school="Trung tâm Tin học",
                degree="Chứng chỉ Web",
                date_range="06/2021 - 12/2021",
                details="",
            ),
        ],
        skills=["Node.js", "RESTful API"],
    )
    jd = JobRequirements(
        role="Backend Developer",
        required_skills=["Python", "PostgreSQL"],
        keywords=["Python", "PostgreSQL", "Docker"],
    )
    ats = evaluate_ats(resume, jd)
    parse_report = ATSParseReport(
        is_parseable=True,
        file_type="pdf",
        page_count=2,
        char_count=1500,
        has_two_columns=True,
        checks=[
            ParseCheckItem(
                check_id="layout_complexity",
                status="warn",
                message="Phát hiện bố cục nhiều cột hoặc bảng phức tạp.",
            )
        ],
    )

    report = build_cv_highlight_report(resume, ats.writing_quality, parse_report)
    assert report.total_issues == len(ats.writing_quality.issues)
    assert report.matched_issues == report.total_issues
    assert report.unmatched_issues == []

    assert report.category_counts["too_long"] >= 1
    assert report.category_counts["missing_metric"] >= 3
    assert report.category_counts["format_issue"] >= 4

    html_out = render_cv_highlight_html(report)
    assert "hl-too-long" in html_out
    assert "hl-missing-metric" in html_out
    assert "hl-format-issue" in html_out
    assert "Cảnh báo định dạng tài liệu ATS" in html_out
    assert "Phát hiện bố cục nhiều cột" in html_out
    assert "<script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
