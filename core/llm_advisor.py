"""Tầng AI Rewrite (Lớp 3) gợi ý viết lại câu mô tả yếu theo STAR / Google XYZ và đoạn Tóm tắt."""

from typing import Any, List, Optional

from core.ats_scorer import compute_breakdown_scores
from core.cv_highlighter import HIGHLIGHT_CATEGORY_META, _ISSUE_CATEGORY_MAP
from core.language import detect_resume_language, is_language_mismatch
from core.llm_client import sanitize_prompt_text
from core.schemas import (
    ATSParseReport,
    ATSScoreResult,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
)

_COACHING_SYSTEM_PROMPT = (
    "Bạn là chuyên gia tối ưu nội dung CV (AI Rewrite).\n"
    "Mục tiêu: Thực hiện duy nhất Lớp 3 - viết lại đoạn Tóm tắt (improved_summary) và 3-5 gạch đầu dòng yếu nhất/thiếu số liệu nhất "
    "(bullet_rewrites) bám sát JD từ dữ liệu thật của CV.\n"
    "Quy tắc bắt buộc:\n"
    "1. CHỈ xuất ra trường improved_summary và bullet_rewrites theo đúng schema; KHÔNG tạo nhận xét tổng quan, giải thích điểm, "
    "điểm mạnh/yếu, kế hoạch hành động hay gợi ý phỏng vấn.\n"
    "2. NGÔN NGỮ ĐỒNG NHẤT 100% VỚI CV GỐC: Nếu CV gốc dùng tiếng Anh -> viết TOÀN BỘ improved_summary, bullet_rewrites[].improved_bullet, "
    "metric_hint và reason bằng TIẾNG ANH. Nếu CV gốc dùng tiếng Việt -> viết TOÀN BỘ các trường đó bằng TIẾNG VIỆT (giữ thuật ngữ kỹ thuật chuyên ngành), "
    "kể cả khi JD viết bằng ngôn ngữ khác.\n"
    "3. NGẮN GỌN, SÚC TÍCH (BẮT BUỘC): Không viết dài dòng.\n"
    "   - improved_summary: tối đa 2 câu ngắn (khoảng 30-45 từ), không dùng ngôi thứ nhất (Tôi/Mình/I/My).\n"
    "   - Mỗi improved_bullet: đúng 1 câu súc tích (15-30 từ, tuyệt đối <= 35 từ).\n"
    "   - Mỗi metric_hint và reason: tối đa 1 câu ngắn (<= 15 từ).\n"
    "4. KHÔNG bịa đặt thêm kinh nghiệm, kỹ năng, tên công ty hoặc số liệu không tồn tại trong CV. "
    "Khi CV gốc chưa có con số đo lường, dùng placeholder gắn ngữ cảnh đúng ngôn ngữ CV (không dùng mẫu chung [điền số liệu]):\n"
    "   - Nếu CV tiếng Việt: [điền số liệu: <loại chỉ số cụ thể>] (ví dụ: [điền số liệu: số lượng API], [điền số liệu: % test coverage]).\n"
    "   - Nếu CV tiếng Anh: [add metric: <specific metric>] (ví dụ: [add metric: number of APIs], [add metric: % latency reduction]).\n"
    "5. Áp dụng công thức chuẩn phù hợp cho từng câu trong bullet_rewrites (ghi rõ trường formula là 'Google XYZ' hoặc 'STAR'):\n"
    "   - Google XYZ (VI): Đạt [X] đo lường bằng [Y], qua việc [Z].\n"
    "   - Google XYZ (EN): Accomplished [X] as measured by [Y], by doing [Z].\n"
    "   - STAR: (S/T) -> (A) -> (R) ngắn gọn theo đúng ngôn ngữ CV.\n"
    "6. Trong bullet_rewrites, chọn 3-5 câu yếu nhất hoặc thiếu số liệu nhất có sẵn trong CV (giữ nguyên original_bullet từ CV gốc)."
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


def _count_coaching_language_mismatches(cv_lang: str, coaching: CVCoachingResult) -> int:
    count = 1 if is_language_mismatch(cv_lang, coaching.improved_summary) else 0
    for item in coaching.bullet_rewrites:
        if is_language_mismatch(cv_lang, item.improved_bullet):
            count += 1
    return count


def _has_coaching_language_mismatch(cv_lang: str, coaching: CVCoachingResult) -> bool:
    return _count_coaching_language_mismatches(cv_lang, coaching) > 0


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
    cv_lang = detect_resume_language(resume)
    if cv_lang == "en":
        lang_block = (
            "=== NGÔN NGỮ & ĐỘ DÀI BẮT BUỘC ===\n"
            "- Ngôn ngữ gốc của CV là: TIẾNG ANH (en).\n"
            "- BẮT BUỘC viết improved_summary, bullet_rewrites[].improved_bullet, metric_hint và reason 100% bằng TIẾNG ANH (English), "
            "TUYỆT ĐỐI KHÔNG chứa từ tiếng Việt ngay cả khi JD viết bằng tiếng Việt.\n"
            "- Khi thiếu số liệu, chỉ dùng [add metric: <specific metric>] (KHÔNG dùng [điền số liệu]).\n"
            "- Giữ câu ngắn gọn: improved_summary <= 2 câu (<= 45 từ), mỗi improved_bullet 1 câu súc tích (<= 30 từ), metric_hint/reason <= 15 từ."
        )
    else:
        lang_block = (
            "=== NGÔN NGỮ & ĐỘ DÀI BẮT BUỘC ===\n"
            "- Ngôn ngữ gốc của CV là: TIẾNG VIỆT (vi).\n"
            "- BẮT BUỘC viết improved_summary, bullet_rewrites[].improved_bullet, metric_hint và reason bằng TIẾNG VIỆT "
            "(giữ nguyên thuật ngữ kỹ thuật tiếng Anh chuyên ngành).\n"
            "- Khi thiếu số liệu, chỉ dùng [điền số liệu: <loại chỉ số cụ thể>] (KHÔNG dùng [add metric]).\n"
            "- Giữ câu ngắn gọn: improved_summary <= 2 câu (<= 45 từ), mỗi improved_bullet 1 câu súc tích (<= 30 từ), metric_hint/reason <= 15 từ."
        )

    writing = ats_result.writing_quality
    writing_issues = [
        f"- [{w.location}] {w.issue_type}: {w.excerpt} -> Gợi ý: {w.suggestion}"
        for w in writing.issues[:10]
    ]
    bullets_block = "\n".join(_collect_bullets_for_prompt(resume)) or "- (CV chưa có gạch đầu dòng kinh nghiệm/dự án)"
    safe_jd = sanitize_prompt_text(jd_text, max_chars=2500)

    req_skill_labels = list(jd.required_skills)
    for grp in jd.required_skill_groups:
        if grp.options:
            prefix = "1 trong các" if grp.min_match <= 1 else f"ít nhất {grp.min_match} trong các"
            req_skill_labels.append(f"{prefix}: {' / '.join(grp.options)}")
    pref_skill_labels = list(jd.preferred_skills)
    for grp in jd.preferred_skill_groups:
        if grp.options:
            prefix = "1 trong các" if grp.min_match <= 1 else f"ít nhất {grp.min_match} trong các"
            pref_skill_labels.append(f"{prefix}: {' / '.join(grp.options)}")

    prompt = (
        f"Hãy viết lại đoạn Tóm tắt và 3-5 gạch đầu dòng yếu/thiếu số liệu nhất trong CV dưới đây theo công thức Google XYZ hoặc STAR.\n\n"
        f"{lang_block}\n\n"
        f"=== THÔNG TIN CV ===\n"
        f"- Ứng viên: {resume.personal_info.name or 'Chưa rõ'} | Headline: {resume.personal_info.headline or '(Trống)'}\n"
        f"- Tóm tắt hiện tại: {sanitize_prompt_text(resume.summary, max_chars=1200) or '(Trống)'}\n"
        f"- Kỹ năng có trong CV: {', '.join(resume.skills) or '(Trống)'}\n"
        f"- Các gạch đầu dòng kinh nghiệm/dự án thực tế:\n{bullets_block}\n\n"
        f"=== MỤC TIÊU TỪ JD ===\n"
        f"- Vị trí: {jd.role or '(Chưa rõ)'} | Công ty: {jd.company or '(Chưa rõ)'}\n"
        f"- Kỹ năng bắt buộc: {', '.join(req_skill_labels) or '(Không có)'}\n"
        f"- Kỹ năng ưu tiên: {', '.join(pref_skill_labels) or '(Không có)'}\n"
        f"- Từ khóa JD còn thiếu nên lồng ghép tự nhiên (nếu CV có làm): {', '.join(ats_result.missing_keywords[:12]) or '(Không có)'}\n"
        f"- Kỹ năng bắt buộc còn thiếu: {', '.join(ats_result.missing_required_skills) or '(Không có)'}\n"
        f"- Đoạn trích JD gốc:\n{safe_jd or '(Đã trích xuất qua schema)'}\n\n"
        f"=== LỖI HÀNH VĂN / SỐ LIỆU ĐÃ BẮT TẤT ĐỊNH ===\n"
        + ("\n".join(writing_issues) or "- Không có lỗi đáng kể")
    )

    result = llm_client.generate_structured(
        prompt=prompt,
        system_instruction=_COACHING_SYSTEM_PROMPT,
        response_schema=CVCoachingResult,
        temperature=0.2,
    )
    mismatch_count = _count_coaching_language_mismatches(cv_lang, result)
    if mismatch_count > 0:
        target_lang_text = (
            "100% English (use [add metric: ...] when metrics are missing, ZERO Vietnamese words)"
            if cv_lang == "en"
            else "100% Vietnamese (use [điền số liệu: ...] when metrics are missing)"
        )
        retry_prompt = (
            f"{prompt}\n\n"
            f"=== YÊU CẦU SỬA LỖI NGÔN NGỮ BẮT BUỘC ===\n"
            f"Kết quả trước đó bị lẫn ngôn ngữ không khớp với CV gốc. "
            f"Hãy viết lại TOÀN BỘ improved_summary và mọi bullet_rewrites[].improved_bullet strictly in {target_lang_text}."
        )
        retry_result = llm_client.generate_structured(
            prompt=retry_prompt,
            system_instruction=_COACHING_SYSTEM_PROMPT,
            response_schema=CVCoachingResult,
            temperature=0.2,
        )
        if _count_coaching_language_mismatches(cv_lang, retry_result) < mismatch_count:
            return retry_result
    return result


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
