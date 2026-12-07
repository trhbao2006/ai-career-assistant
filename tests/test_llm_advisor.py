"""Kiểm thử tầng AI Cố vấn đánh giá CV-JD và xuất báo cáo Markdown."""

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
    PriorityAction,
)


class _MockAdvisorLLM:
    """LLM giả lập ghi nhận prompt truyền vào và trả về CVCoachingResult hợp lệ."""

    def __init__(self) -> None:
        self.last_prompt = ""
        self.last_system = ""

    def generate_structured(self, prompt, system_instruction, response_schema, temperature=0.2):
        assert response_schema is CVCoachingResult
        self.last_prompt = prompt
        self.last_system = system_instruction
        return CVCoachingResult(
            verdict_summary="Hồ sơ đạt 78.5/100, phù hợp mức Khá với vị trí Marketing Executive nhưng thiếu chứng minh số liệu Google Ads.",
            strengths=["Có kinh nghiệm chạy chiến dịch Facebook Ads và lập kế hoạch nội dung."],
            weaknesses=["Thiếu kỹ năng bắt buộc Google Analytics theo yêu cầu JD."],
            score_explanation="Điểm khớp từ khóa đạt cao nhờ kinh nghiệm nội dung, nhưng độ phủ kỹ năng bị trừ do thiếu Google Analytics.",
            priority_actions=[
                PriorityAction(
                    category="Kỹ năng & Từ khóa",
                    priority="Cao",
                    action="Bổ sung kinh nghiệm đo lường trên Google Analytics nếu từng sử dụng trong dự án.",
                )
            ],
            bullet_rewrites=[
                BulletRewriteSuggestion(
                    location="Kinh nghiệm 1 (Marketing Executive)",
                    original_bullet="Chịu trách nhiệm viết bài Facebook cho công ty.",
                    improved_bullet="Triển khai nội dung Facebook giúp tăng [điền số liệu]% tương tác và mang về [điền số liệu] khách hàng tiềm năng/tháng.",
                    target_keywords=["Facebook Ads", "Content Marketing"],
                    reason="Chuyển từ mô tả thụ động sang cấu trúc kết quả Google XYZ mà không bịa số liệu.",
                )
            ],
            interview_focus_notes=["Chuẩn bị giải thích cách đo ROI chiến dịch khi chưa dùng sâu Google Analytics."],
        )


def test_generate_coaching_passes_ats_context_and_returns_schema() -> None:
    resume = ParsedResume(
        personal_info=PersonalInfo(name="Trần Thu Hà", headline="Marketing Executive", email="ha@example.com"),
        summary="2 năm kinh nghiệm Content Marketing và Facebook Ads.",
        experience=[
            ExperienceItem(
                title="Marketing Executive",
                company="Media JSC",
                date_range="02/2022 - Hiện tại",
                bullets=["Chịu trách nhiệm viết bài Facebook cho công ty."],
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
    assert "layout_complexity:warn" in mock_llm.last_prompt
    assert "[điền số liệu]" in mock_llm.last_system
    assert len(coaching.bullet_rewrites) == 1
    assert "[điền số liệu]" in coaching.bullet_rewrites[0].improved_bullet

    md_out = format_coaching_markdown(
        file_name="cv_thu_ha.pdf",
        resume=resume,
        jd=jd,
        ats_result=ats_result,
        parse_report=parse_report,
        coaching=coaching,
    )
    assert "# Báo cáo Đánh giá CV theo Job Description" in md_out
    assert "Google Analytics" in md_out
    assert "Bố cục 2 cột." in md_out
    weird = re.findall(r"[\u2013\u2014\u2022\u2026\u2192\U0001F300-\U0001FAFF\u2600-\u27BF]", md_out)
    assert weird == []
