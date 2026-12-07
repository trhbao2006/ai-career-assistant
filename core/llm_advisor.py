"""Tầng AI Cố vấn xuất báo cáo đánh giá CV theo JD và gợi ý cải thiện Google XYZ."""

from typing import Any, List, Optional

from core.llm_client import sanitize_prompt_text
from core.schemas import (
    ATSParseReport,
    ATSScoreResult,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
)

_COACHING_SYSTEM_PROMPT = (
    "Bạn là chuyên gia đánh giá CV và cố vấn nghề nghiệp (Career Coach) viết báo cáo bằng tiếng Việt rõ ràng, khách quan.\n"
    "Mục tiêu: Phân tích mức độ phù hợp giữa CV và Job Description (JD) dựa trên điểm ATS đã tính sẵn và gợi ý cách cải thiện CV.\n"
    "Quy tắc bắt buộc:\n"
    "1. Tôn trọng tuyệt đối bộ điểm ATS và danh sách thiếu hụt đã được hệ thống tính toán; không tự bịa điểm số khác.\n"
    "2. KHÔNG bịa đặt thêm kinh nghiệm, kỹ năng, tên công ty hoặc số liệu không tồn tại trong CV. "
    "Khi viết lại câu mô tả theo công thức Google XYZ, nếu CV gốc chưa có con số đo lường, hãy đặt placeholder [điền số liệu].\n"
    "3. Không viết lại cả bản CV hoàn chỉnh; chỉ tập trung đánh giá, giải thích nguyên nhân điểm và gợi ý 3-5 chỉnh sửa giá trị nhất.\n"
    "4. Trong bullet_rewrites, chọn 3-5 câu yếu nhất có sẵn trong CV (giữ nguyên original_bullet từ CV gốc)."
)


def _format_subscore(val: Optional[float]) -> str:
    return f"{val:.1f}/100" if val is not None else "Không áp dụng (tự chia lại trọng số)"


def _collect_bullets_for_prompt(resume: ParsedResume, limit: int = 12) -> List[str]:
    lines: List[str] = []
    for idx, exp in enumerate(resume.experience, 1):
        loc = f"Kinh nghiệm {idx} ({exp.title or exp.company or 'N/A'})"
        for bullet in exp.bullets:
            if (bullet or "").strip():
                lines.append(f"- [{loc}] {bullet.strip()}")
            if len(lines) >= limit:
                return lines
    for idx, proj in enumerate(resume.projects, 1):
        loc = f"Dự án {idx} ({proj.name or 'N/A'})"
        for bullet in proj.bullets:
            if (bullet or "").strip():
                lines.append(f"- [{loc}] {bullet.strip()}")
            if len(lines) >= limit:
                return lines
    return lines


def generate_cv_coaching(
    resume: ParsedResume,
    jd: JobRequirements,
    ats_result: ATSScoreResult,
    parse_report: Optional[ATSParseReport],
    llm_client: Any,
    jd_text: str = "",
) -> CVCoachingResult:
    """Sinh báo cáo đánh giá CV theo JD và gợi ý cải thiện từ kết quả ATS tất định."""
    sub = ats_result.sub_scores
    parse_alerts = []
    if parse_report is not None:
        parse_alerts = [f"- [{c.check_id}:{c.status}] {c.message}" for c in parse_report.checks if c.status != "pass"]

    writing = ats_result.writing_quality
    writing_issues = [f"- [{w.location}] {w.issue_type}: {w.excerpt}" for w in writing.issues[:6]]
    bullets_block = "\n".join(_collect_bullets_for_prompt(resume)) or "- (CV chưa có gạch đầu dòng kinh nghiệm/dự án)"
    safe_jd = sanitize_prompt_text(jd_text, max_chars=4000)

    prompt = (
        f"Hãy đánh giá và gợi ý cải thiện CV cho ứng viên dựa trên các dữ liệu đối chiếu dưới đây.\n\n"
        f"=== THÔNG TIN CV ===\n"
        f"- Ứng viên: {resume.personal_info.name or 'Chưa rõ'} | Headline: {resume.personal_info.headline or '(Trống)'}\n"
        f"- Tóm tắt: {sanitize_prompt_text(resume.summary, max_chars=1200) or '(Trống)'}\n"
        f"- Kỹ năng liệt kê: {', '.join(resume.skills) or '(Trống)'}\n"
        f"- Các gạch đầu dòng kinh nghiệm/dự án thực tế:\n{bullets_block}\n\n"
        f"=== YÊU CẦU TỪ JD ===\n"
        f"- Vị trí: {jd.role or '(Chưa rõ)'} | Công ty: {jd.company or '(Chưa rõ)'}\n"
        f"- Kỹ năng bắt buộc: {', '.join(jd.required_skills) or '(Không có)'}\n"
        f"- Kỹ năng ưu tiên: {', '.join(jd.preferred_skills) or '(Không có)'}\n"
        f"- Kinh nghiệm yêu cầu: {'; '.join(jd.experience_requirements) or '(Không ghi rõ)'}\n"
        f"- Đoạn trích JD gốc:\n{safe_jd or '(Đã trích xuất qua schema)'}\n\n"
        f"=== KẾT QUẢ CHẤM ATS TẤT ĐỊNH ===\n"
        f"- Tổng điểm ATS: {ats_result.overall_score}/100 ({ats_result.match_level})\n"
        f"- Khớp từ khóa (40%): {_format_subscore(sub.keyword_match)}\n"
        f"- Độ phủ kỹ năng (20%): {_format_subscore(sub.skills_coverage)}\n"
        f"- Khớp chức danh (15%): {_format_subscore(sub.title_match)}\n"
        f"- Đầy đủ cấu trúc (15%): {_format_subscore(sub.section_completeness)}\n"
        f"- Đồng nhất ngày tháng (10%): {_format_subscore(sub.date_consistency)}\n"
        f"- Từ khóa đã khớp: {', '.join(ats_result.matched_keywords) or '(Không có)'}\n"
        f"- Từ khóa còn thiếu: {', '.join(ats_result.missing_keywords) or '(Không có)'}\n"
        f"- Kỹ năng bắt buộc còn thiếu: {', '.join(ats_result.missing_required_skills) or '(Không có)'}\n"
        f"- Kỹ năng ưu tiên còn thiếu: {', '.join(ats_result.missing_preferred_skills) or '(Không có)'}\n"
        f"- Kỹ năng nghi Keyword Stuffing (chưa chứng minh trong Kinh nghiệm/Dự án): "
        f"{', '.join(ats_result.unverified_skills) or '(Không có)'}\n"
        f"- Kỹ năng có làm nhưng quên ghi ở mục Skills: "
        f"{', '.join(ats_result.unlisted_evidence_skills) or '(Không có)'}\n"
        f"- Chất lượng hành văn: {writing.score}/100 ({writing.quantified_bullets}/{writing.total_bullets} câu có số liệu)\n"
        f"- Lỗi đọc PDF/DOCX (ATS Parse Check):\n" + ("\n".join(parse_alerts) or "- Không có cảnh báo") + "\n"
        f"- Lỗi hành văn phát hiện:\n" + ("\n".join(writing_issues) or "- Không có lỗi đáng kể")
    )

    return llm_client.generate_structured(
        prompt=prompt,
        system_instruction=_COACHING_SYSTEM_PROMPT,
        response_schema=CVCoachingResult,
        temperature=0.2,
    )


def format_coaching_markdown(
    file_name: str,
    resume: ParsedResume,
    jd: JobRequirements,
    ats_result: ATSScoreResult,
    parse_report: Optional[ATSParseReport],
    coaching: CVCoachingResult,
) -> str:
    """Xuất báo cáo đánh giá CV-JD và gợi ý cải thiện sang Markdown sạch để tải về."""
    sub = ats_result.sub_scores
    lines: List[str] = [
        "# Báo cáo Đánh giá CV theo Job Description",
        "",
        f"- **Tệp CV:** `{file_name}`",
        f"- **Ứng viên:** {resume.personal_info.name or 'Chưa xác định'}",
        f"- **Vị trí mục tiêu (JD):** {jd.role or 'Chưa xác định'}"
        + (f" ({jd.company})" if jd.company else ""),
        f"- **Điểm ATS tổng hợp:** **{ats_result.overall_score:.1f} / 100** ({ats_result.match_level})",
        "",
        "## 1. Bảng điểm ATS theo 5 thành phần",
        "",
        "| Thành phần | Trọng số | Điểm |",
        "| :--- | :---: | :---: |",
        f"| Khớp từ khóa JD | 40% | {_format_subscore(sub.keyword_match)} |",
        f"| Độ phủ kỹ năng | 20% | {_format_subscore(sub.skills_coverage)} |",
        f"| Khớp chức danh | 15% | {_format_subscore(sub.title_match)} |",
        f"| Độ đầy đủ cấu trúc | 15% | {_format_subscore(sub.section_completeness)} |",
        f"| Đồng nhất ngày tháng | 10% | {_format_subscore(sub.date_consistency)} |",
        f"| Chất lượng hành văn (tham khảo) | - | {ats_result.writing_quality.score:.1f}/100 |",
        "",
        "## 2. Nhận định tổng quan từ AI Cố vấn",
        "",
        coaching.verdict_summary or "-",
        "",
        coaching.score_explanation or "",
        "",
        "### Điểm mạnh",
        *([f"- {s}" for s in coaching.strengths] or ["- Chưa ghi nhận điểm mạnh nổi bật."]),
        "",
        "### Điểm yếu & Lỗ hổng kỹ năng",
        *([f"- {w}" for w in coaching.weaknesses] or ["- Không ghi nhận điểm yếu lớn."]),
        "",
        f"- **Kỹ năng bắt buộc còn thiếu:** {', '.join(ats_result.missing_required_skills) or 'Không có'}",
        f"- **Từ khóa JD còn thiếu:** {', '.join(ats_result.missing_keywords) or 'Không có'}",
        f"- **Kỹ năng nghi Keyword Stuffing:** {', '.join(ats_result.unverified_skills) or 'Không có'}",
        f"- **Kỹ năng có làm nhưng quên ghi vào Skills:** {', '.join(ats_result.unlisted_evidence_skills) or 'Không có'}",
        "",
        "## 3. Hành động ưu tiên cần chỉnh sửa",
        "",
        "| Nhóm | Ưu tiên | Hành động cụ thể |",
        "| :--- | :---: | :--- |",
    ]

    for act in coaching.priority_actions:
        lines.append(f"| {act.category} | {act.priority} | {act.action} |")

    if coaching.bullet_rewrites:
        lines.extend(["", "## 4. Gợi ý viết lại mô tả kinh nghiệm / dự án (Google XYZ)", ""])
        for idx, item in enumerate(coaching.bullet_rewrites, 1):
            kw_str = ", ".join(item.target_keywords) if item.target_keywords else "-"
            lines.extend([
                f"### Gợi ý {idx} - {item.location}",
                f"- **Câu gốc:** {item.original_bullet}",
                f"- **Gợi ý viết lại:** {item.improved_bullet}",
                f"- **Từ khóa lồng ghép:** {kw_str}",
                f"- **Lý do:** {item.reason}",
                "",
            ])

    if coaching.interview_focus_notes:
        lines.extend(["## 5. Điểm cần chuẩn bị cho vòng phỏng vấn", ""])
        for note in coaching.interview_focus_notes:
            lines.append(f"- {note}")

    if parse_report is not None:
        lines.extend(["", "## 6. Kiểm tra khả năng ATS đọc tài liệu (ATS Parse Check)", ""])
        for chk in parse_report.checks:
            lines.append(f"- **[{chk.status.upper()}] {chk.check_id}:** {chk.message}")

    return "\n".join(lines).strip() + "\n"
