"""Tầng AI Rewrite (Lớp 3) gợi ý viết lại câu mô tả yếu theo STAR / Google XYZ và đoạn Tóm tắt."""

from typing import Any, List, Optional

from core.ats_scorer import compute_breakdown_scores
from core.cv_highlighter import HIGHLIGHT_CATEGORY_META, _ISSUE_CATEGORY_MAP
from core.llm_client import sanitize_prompt_text
from core.schemas import (
    ATSParseReport,
    ATSScoreResult,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
)

_COACHING_SYSTEM_PROMPT = (
    "Bạn là chuyên gia tối ưu nội dung CV (AI Rewrite) viết bằng tiếng Việt rõ ràng, súc tích.\n"
    "Mục tiêu: Thực hiện duy nhất Lớp 3 - viết lại đoạn Tóm tắt (improved_summary) và 3-5 gạch đầu dòng yếu nhất/thiếu số liệu nhất "
    "(bullet_rewrites) bám sát JD từ dữ liệu thật của CV.\n"
    "Quy tắc bắt buộc:\n"
    "1. CHỈ xuất ra trường improved_summary và bullet_rewrites theo đúng schema; KHÔNG tạo nhận xét tổng quan, giải thích điểm, "
    "điểm mạnh/yếu, kế hoạch hành động hay gợi ý phỏng vấn.\n"
    "2. KHÔNG bịa đặt thêm kinh nghiệm, kỹ năng, tên công ty hoặc số liệu không tồn tại trong CV. "
    "Khi viết lại nếu CV gốc chưa có con số đo lường, hãy dùng placeholder gắn ngữ cảnh dạng "
    "[điền số liệu: <loại chỉ số cụ thể>] (ví dụ: [điền số liệu: số lượng API], [điền số liệu: tỷ lệ % test coverage], "
    "[điền số liệu: số người dùng/vai trò]) thay vì chỉ ghi chung [điền số liệu], đồng thời điền trường metric_hint thật cụ thể.\n"
    "3. Áp dụng công thức chuẩn phù hợp cho từng câu trong bullet_rewrites (ghi rõ trường formula là 'Google XYZ' hoặc 'STAR'):\n"
    "   - Google XYZ: Đã đạt được [X] đo lường bằng [Y], thông qua việc làm [Z].\n"
    "   - STAR: Tình huống/Nhiệm vụ (S/T) -> Hành động cụ thể (A) -> Kết quả đo lường (R).\n"
    "4. Trong bullet_rewrites, chọn 3-5 câu yếu nhất hoặc thiếu số liệu nhất có sẵn trong CV (giữ nguyên original_bullet từ CV gốc).\n"
    "5. improved_summary dài 2-3 câu, không dùng ngôi thứ nhất (Tôi/Mình/I), lồng ghép chức danh và kỹ năng có thật trong CV khớp với JD."
)


def _format_subscore(val: Optional[float]) -> str:
    return f"{val:.1f}/100" if val is not None else "Không áp dụng (tự chia lại trọng số)"


def _collect_bullets_for_prompt(resume: ParsedResume, limit: int = 24) -> List[str]:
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
    """Sinh gợi ý viết lại Lớp 3 (improved_summary và bullet_rewrites theo STAR / Google XYZ)."""
    del parse_report  # Lớp 1 và Lớp 2 đã hiển thị báo cáo parse trực tiếp từ tầng tất định
    writing = ats_result.writing_quality
    writing_issues = [
        f"- [{w.location}] {w.issue_type}: {w.excerpt} -> Gợi ý: {w.suggestion}"
        for w in writing.issues[:10]
    ]
    bullets_block = "\n".join(_collect_bullets_for_prompt(resume)) or "- (CV chưa có gạch đầu dòng kinh nghiệm/dự án)"
    safe_jd = sanitize_prompt_text(jd_text, max_chars=2500)

    prompt = (
        f"Hãy viết lại đoạn Tóm tắt và 3-5 gạch đầu dòng yếu/thiếu số liệu nhất trong CV dưới đây theo công thức Google XYZ hoặc STAR.\n\n"
        f"=== THÔNG TIN CV ===\n"
        f"- Ứng viên: {resume.personal_info.name or 'Chưa rõ'} | Headline: {resume.personal_info.headline or '(Trống)'}\n"
        f"- Tóm tắt hiện tại: {sanitize_prompt_text(resume.summary, max_chars=1200) or '(Trống)'}\n"
        f"- Kỹ năng có trong CV: {', '.join(resume.skills) or '(Trống)'}\n"
        f"- Các gạch đầu dòng kinh nghiệm/dự án thực tế:\n{bullets_block}\n\n"
        f"=== MỤC TIÊU TỪ JD ===\n"
        f"- Vị trí: {jd.role or '(Chưa rõ)'} | Công ty: {jd.company or '(Chưa rõ)'}\n"
        f"- Kỹ năng bắt buộc: {', '.join(jd.required_skills) or '(Không có)'}\n"
        f"- Kỹ năng ưu tiên: {', '.join(jd.preferred_skills) or '(Không có)'}\n"
        f"- Từ khóa JD còn thiếu nên lồng ghép tự nhiên (nếu CV có làm): {', '.join(ats_result.missing_keywords[:12]) or '(Không có)'}\n"
        f"- Kỹ năng bắt buộc còn thiếu: {', '.join(ats_result.missing_required_skills) or '(Không có)'}\n"
        f"- Đoạn trích JD gốc:\n{safe_jd or '(Đã trích xuất qua schema)'}\n\n"
        f"=== LỖI HÀNH VĂN / SỐ LIỆU ĐÃ BẮT TẤT ĐỊNH ===\n"
        + ("\n".join(writing_issues) or "- Không có lỗi đáng kể")
    )

    return llm_client.generate_structured(
        prompt=prompt,
        system_instruction=_COACHING_SYSTEM_PROMPT,
        response_schema=CVCoachingResult,
        temperature=0.2,
    )


def _escape_md_cell(text: str) -> str:
    return (text or "").replace("|", "/").replace("\n", " ").strip()


def format_coaching_markdown(
    file_name: str,
    resume: ParsedResume,
    jd: JobRequirements,
    ats_result: ATSScoreResult,
    parse_report: Optional[ATSParseReport],
    coaching: CVCoachingResult,
) -> str:
    """Xuất báo cáo đúng 3 lớp phản hồi (Điểm thành phần, Lỗi từng dòng, AI Rewrite) sang Markdown sạch."""
    sub = ats_result.sub_scores
    bd = ats_result.breakdown
    if bd.ats_score is None and bd.content_score is None and bd.jd_match_score is None:
        bd = compute_breakdown_scores(sub, ats_result.writing_quality)

    writing_val = (
        sub.writing_quality
        if (sub.writing_quality is not None or ats_result.writing_quality.total_bullets == 0)
        else ats_result.writing_quality.score
    )

    lines: List[str] = [
        "# Báo cáo Đánh giá CV theo Job Description (3 Lớp Phản Hồi)",
        "",
        f"- **Tệp CV:** `{file_name}`",
        f"- **Ứng viên:** {resume.personal_info.name or 'Chưa xác định'}",
        f"- **Vị trí mục tiêu (JD):** {jd.role or 'Chưa xác định'}"
        + (f" ({jd.company})" if jd.company else ""),
        f"- **Điểm tổng hợp:** **{ats_result.overall_score:.1f} / 100** ({ats_result.match_level})",
        "",
        "## 1. Điểm thành phần (Breakdown Score)",
        "",
        "| Nhóm đánh giá | Tỷ trọng | Điểm |",
        "| :--- | :---: | :---: |",
        f"| Điểm Khớp JD | 75% | {_format_subscore(bd.jd_match_score)} |",
        f"| Điểm ATS & Cấu trúc | 15% | {_format_subscore(bd.ats_score)} |",
        f"| Điểm Nội dung & Hành văn | 10% | {_format_subscore(bd.content_score)} |",
        "",
        "### Chi tiết 6 trụ cột",
        "",
        "| Thành phần | Trọng số | Điểm |",
        "| :--- | :---: | :---: |",
        f"| Khớp từ khóa JD | 40% | {_format_subscore(sub.keyword_match)} |",
        f"| Độ phủ kỹ năng | 20% | {_format_subscore(sub.skills_coverage)} |",
        f"| Khớp chức danh | 15% | {_format_subscore(sub.title_match)} |",
        f"| Độ đầy đủ cấu trúc | 10% | {_format_subscore(sub.section_completeness)} |",
        f"| Đồng nhất ngày tháng | 5% | {_format_subscore(sub.date_consistency)} |",
        f"| Hành văn & Số liệu | 10% | {_format_subscore(writing_val)} |",
        "",
        f"- **Từ khóa JD đã khớp:** {', '.join(ats_result.matched_keywords) or 'Không có'}",
        f"- **Từ khóa JD còn thiếu:** {', '.join(ats_result.missing_keywords) or 'Không có'}",
        f"- **Kỹ năng bắt buộc còn thiếu:** {', '.join(ats_result.missing_required_skills) or 'Không có'}",
        f"- **Kỹ năng ưu tiên còn thiếu:** {', '.join(ats_result.missing_preferred_skills) or 'Không có'}",
        f"- **Kỹ năng nghi Keyword Stuffing:** {', '.join(ats_result.unverified_skills) or 'Không có'}",
        f"- **Kỹ năng có làm nhưng quên ghi vào Skills:** {', '.join(ats_result.unlisted_evidence_skills) or 'Không có'}",
        "",
    ]

    if ats_result.score_improvements:
        lines.extend([
            "### Dự báo mức tăng điểm ATS theo từng hạng mục",
            "",
            "| Hạng mục | Tăng dự kiến | Chi tiết |",
            "| :--- | :---: | :--- |",
        ])
        for imp in ats_result.score_improvements:
            gain_str = f"+{imp.estimated_gain:.1f} điểm" if imp.estimated_gain > 0 else "Khuyến nghị"
            lines.append(
                f"| {_escape_md_cell(imp.category)} - {_escape_md_cell(imp.title)} | {gain_str} | {_escape_md_cell(imp.detail)} |"
            )
        lines.append("")

    if parse_report is not None:
        lines.extend(["### Kiểm tra khả năng ATS đọc tài liệu (ATS Parse Check)", ""])
        for chk in parse_report.checks:
            lines.append(f"- **[{chk.status.upper()}] {chk.check_id}:** {chk.message}")
        lines.append("")

    lines.extend(["## 2. Đánh dấu lỗi từng dòng trên CV (Line-by-line Issues)", ""])
    writing = ats_result.writing_quality
    lines.append(
        f"- **Tỷ lệ câu có số liệu:** {writing.quantified_bullets}/{writing.total_bullets} "
        f"(Điểm Nội dung: {writing.score:.1f}/100)"
    )
    if writing.issues:
        for iss in writing.issues:
            cat_key = _ISSUE_CATEGORY_MAP.get(iss.issue_type, "format_issue")
            cat_label = HIGHLIGHT_CATEGORY_META[cat_key]["label"]
            lines.append(
                f"- **[{cat_label}] {iss.location}:** {iss.excerpt} -> *{iss.suggestion}*"
            )
    else:
        lines.append("- Không phát hiện câu quá dài, thiếu số liệu hay sai định dạng trên CV.")

    lines.extend(["", "## 3. Gợi ý viết lại (AI Rewrite - STAR / Google XYZ)", ""])
    if coaching.improved_summary:
        lines.extend([
            "### Gợi ý viết lại đoạn Tóm tắt (Summary)",
            "",
            coaching.improved_summary,
            "",
        ])

    if coaching.bullet_rewrites:
        for idx, item in enumerate(coaching.bullet_rewrites, 1):
            kw_str = ", ".join(item.target_keywords) if item.target_keywords else "-"
            formula_tag = item.formula or "Google XYZ"
            lines.extend([
                f"### Gợi ý {idx} [{formula_tag}] - {item.location}",
                f"- **Câu gốc:** {item.original_bullet}",
                f"- **Gợi ý viết lại:** {item.improved_bullet}",
            ])
            if item.metric_hint:
                lines.append(f"- **Gợi ý số liệu cần đo:** {item.metric_hint}")
            lines.extend([
                f"- **Từ khóa lồng ghép:** {kw_str}",
                f"- **Lý do:** {item.reason}",
                "",
            ])
    elif not coaching.improved_summary:
        lines.append("- Không có câu mô tả nào cần viết lại thêm.")

    return "\n".join(lines).strip() + "\n"
