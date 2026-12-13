"""Kiểm thử tầng AI Rewrite (Lớp 3) theo STAR / Google XYZ và xuất báo cáo Markdown 3 lớp."""

import re

from core.ats_scorer import evaluate_ats
from core.llm_advisor import format_coaching_markdown, generate_cv_coaching
from core.schemas import (
    ATSParseReport,
    BulletRewriteSuggestion,
    CVCoachingResult,
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParseCheckItem,
    ParsedResume,
    PersonalInfo,
)


class _MockAdvisorLLM:
    """LLM giả lập ghi nhận prompt truyền vào và trả về CVCoachingResult đúng 2 trường Lớp 3."""

    def __init__(self) -> None:
        self.last_prompt = ""
        self.last_system = ""

    def generate_structured(self, prompt, system_instruction, response_schema, temperature=0.2):
        assert response_schema is CVCoachingResult
        self.last_prompt = prompt
        self.last_system = system_instruction
        return CVCoachingResult(
            improved_summary=(
                "Marketing Executive với 2 năm kinh nghiệm Content Marketing và tối ưu chiến dịch Facebook Ads, "
                "định hướng mở rộng đo lường chuyển đổi trên Google Analytics."
            ),
            bullet_rewrites=[
                BulletRewriteSuggestion(
                    location="Kinh nghiệm 1 (Marketing Executive)",
                    formula="Google XYZ",
                    original_bullet="Chịu trách nhiệm viết bài Facebook cho công ty.",
                    improved_bullet=(
                        "Đã đạt được mức tăng [điền số liệu: % tương tác] và mang về [điền số liệu: số lead/tháng], "
                        "thông qua việc triển khai chuỗi nội dung Facebook Ads hướng chuyển đổi."
                    ),
                    metric_hint="Tỷ lệ % tăng trưởng tương tác, số bài viết/tháng và số lead thu về.",
                    target_keywords=["Facebook Ads", "Content Marketing"],
                    reason="Chuyển từ mô tả thụ động sang cấu trúc kết quả Google XYZ mà không bịa số liệu.",
                ),
                BulletRewriteSuggestion(
                    location="Kinh nghiệm 1 (Marketing Executive)",
                    formula="STAR",
                    original_bullet="Hỗ trợ theo dõi hiệu quả quảng cáo hàng tuần.",
                    improved_bullet=(
                        "Trước nhu cầu tối ưu chi phí quảng cáo (S/T), thiết lập bảng theo dõi chỉ số kênh Facebook Ads (A), "
                        "giúp tối ưu [điền số liệu: % chi phí/lead] mỗi tháng (R)."
                    ),
                    metric_hint="Tỷ lệ % giảm CPL hoặc mức tăng ROAS.",
                    target_keywords=["Facebook Ads"],
                    reason="Áp dụng khung STAR thể hiện rõ bối cảnh, hành động và kết quả đo lường.",
                ),
            ],
        )


def test_generate_coaching_passes_ats_context_and_returns_3layer_markdown() -> None:
    resume = ParsedResume(
        personal_info=PersonalInfo(name="Trần Thu Hà", headline="Marketing Executive", email="ha@example.com"),
        summary="2 năm kinh nghiệm Content Marketing và Facebook Ads.",
        experience=[
            ExperienceItem(
                title="Marketing Executive",
                company="Media JSC",
                date_range="02/2022 - Hiện tại",
                bullets=[
                    "Chịu trách nhiệm viết bài Facebook cho công ty.",
                    "Hỗ trợ theo dõi hiệu quả quảng cáo hàng tuần.",
                ],
            )
        ],
        education=[EducationItem(school="ĐH Thương mại", degree="Marketing", date_range="09/2018 - 06/2022")],
        skills=["Content Marketing", "Facebook Ads"],
    )
    jd = JobRequirements(
        role="Marketing Executive",
        company="Brand X",
        required_skills=["Content Marketing", "Google Analytics", "Facebook Ads"],
        keywords=["Content Marketing", "Google Analytics", "Facebook Ads", "SEO"],
    )
    ats_result = evaluate_ats(resume, jd)
    parse_report = ATSParseReport(
        is_parseable=True,
        file_type="pdf",
        page_count=1,
        char_count=900,
        checks=[ParseCheckItem(check_id="layout_complexity", status="warn", message="Bố cục 2 cột.")],
    )
    mock_llm = _MockAdvisorLLM()

    coaching = generate_cv_coaching(
        resume=resume,
        jd=jd,
        ats_result=ats_result,
        parse_report=parse_report,
        llm_client=mock_llm,
        jd_text="Tuyển Marketing Executive biết Google Analytics, Content Marketing, Facebook Ads.",
    )

    assert "Google Analytics" in mock_llm.last_prompt
    assert "[điền số liệu]" in mock_llm.last_system
    assert "STAR" in mock_llm.last_system
    assert "Google XYZ" in mock_llm.last_system
    assert set(CVCoachingResult.model_fields.keys()) == {"improved_summary", "bullet_rewrites"}
    assert len(coaching.bullet_rewrites) == 2
    assert coaching.bullet_rewrites[0].formula == "Google XYZ"
    assert coaching.bullet_rewrites[1].formula == "STAR"
    assert "[điền số liệu" in coaching.bullet_rewrites[0].improved_bullet
    assert coaching.bullet_rewrites[0].metric_hint != ""

    md_out = format_coaching_markdown(
        file_name="cv_thu_ha.pdf",
        resume=resume,
        jd=jd,
        ats_result=ats_result,
        parse_report=parse_report,
        coaching=coaching,
    )
    assert "## 1. Điểm thành phần (Breakdown Score)" in md_out
    assert "## 2. Đánh dấu lỗi từng dòng trên CV (Line-by-line Issues)" in md_out
    assert "## 3. Gợi ý viết lại (AI Rewrite - STAR / Google XYZ)" in md_out
    assert "Dự báo mức tăng điểm ATS theo từng hạng mục" in md_out
    assert "Gợi ý viết lại đoạn Tóm tắt (Summary)" in md_out
    assert "Gợi ý số liệu cần đo" in md_out
    assert "Google Analytics" in md_out
    assert "Bố cục 2 cột." in md_out

    for removed in (
        "Chuẩn bị cho vòng phỏng vấn",
        "Hành động ưu tiên",
        "Nhận định tổng quan",
        "Điểm mạnh",
        "Điểm yếu",
        "Nhận xét Học vấn",
    ):
        assert removed not in md_out

    weird = re.findall(r"[\u2013\u2014\u2022\u2026\u2192\U0001F300-\U0001FAFF\u2600-\u27BF]", md_out)
    assert weird == []


def test_generate_coaching_enforces_english_cv_language_and_retries_on_mismatch() -> None:
    class _RetryMismatchLLM:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        def generate_structured(self, prompt, system_instruction, response_schema, temperature=0.2):
            assert response_schema is CVCoachingResult
            self.prompts.append(prompt)
            if len(self.prompts) == 1:
                return CVCoachingResult(
                    improved_summary="Java Developer Intern có kinh nghiệm phát triển backend với Spring Boot và MySQL.",
                    bullet_rewrites=[
                        BulletRewriteSuggestion(
                            location="Experience 1 (Backend Intern)",
                            formula="Google XYZ",
                            original_bullet="Developed RESTful APIs using Java Spring Boot and MySQL.",
                            improved_bullet="Phát triển RESTful API đạt [điền số liệu: số lượng API] bằng Spring Boot.",
                            metric_hint="Số lượng API và độ trễ.",
                            target_keywords=["Spring Boot"],
                            reason="Bổ sung cấu trúc Google XYZ.",
                        )
                    ],
                )
            return CVCoachingResult(
                improved_summary=(
                    "Java Backend Intern experienced in building RESTful APIs and web interfaces with "
                    "Java Spring Boot, ReactJS, and MySQL."
                ),
                bullet_rewrites=[
                    BulletRewriteSuggestion(
                        location="Experience 1 (Backend Intern)",
                        formula="Google XYZ",
                        original_bullet="Developed RESTful APIs using Java Spring Boot and MySQL.",
                        improved_bullet=(
                            "Built [add metric: number of APIs] RESTful APIs using Java Spring Boot and MySQL, "
                            "reducing response latency by [add metric: % reduction]."
                        ),
                        metric_hint="Số lượng API và tỷ lệ % giảm thời gian phản hồi.",
                        target_keywords=["Spring Boot", "MySQL"],
                        reason="Viết lại chuẩn Google XYZ bằng tiếng Anh theo ngôn ngữ CV gốc.",
                    )
                ],
            )

    en_resume = ParsedResume(
        personal_info=PersonalInfo(name="Tran Minh Duc", headline="Backend Intern", email="duc@example.com"),
        summary="IT student with knowledge of ReactJS, Java Spring, and MySQL.",
        experience=[
            ExperienceItem(
                title="Backend Intern",
                company="Tech Studio",
                date_range="06/2023 - 12/2023",
                bullets=["Developed RESTful APIs using Java Spring Boot and MySQL."],
            )
        ],
        education=[EducationItem(school="HUST", degree="Computer Science", date_range="09/2020 - 06/2024")],
        skills=["Java", "Spring Boot", "ReactJS", "MySQL"],
    )
    jd = JobRequirements(
        role="Java Developer Intern",
        required_skills=["Java", "Spring Boot", "MySQL"],
        keywords=["Java", "Spring Boot", "RESTful API", "MySQL"],
    )
    ats_result = evaluate_ats(en_resume, jd)
    mock_llm = _RetryMismatchLLM()

    coaching = generate_cv_coaching(
        resume=en_resume,
        jd=jd,
        ats_result=ats_result,
        parse_report=None,
        llm_client=mock_llm,
        jd_text="Tuyển thực tập sinh Java Spring Boot biết MySQL và RESTful API.",
    )

    assert len(mock_llm.prompts) == 2
    assert "TIẾNG ANH" in mock_llm.prompts[0]
    assert "[add metric:" in mock_llm.prompts[0]
    assert "<= 30 từ" in mock_llm.prompts[0]
    assert "<= 45 từ" in mock_llm.prompts[0]
    assert "Java Backend Intern experienced in" in coaching.improved_summary
    assert "[add metric:" in coaching.bullet_rewrites[0].improved_bullet
