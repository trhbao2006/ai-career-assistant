"""Bộ chấm điểm ATS tất định 5 thành phần chuẩn Resume Matcher (tối ưu song ngữ Việt-Anh)."""

import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

from core.schemas import (
    ATSScoreResult,
    ATSSubScores,
    JobRequirements,
    ParsedResume,
    WritingIssue,
    WritingQualityReport,
)

ATS_WEIGHTS: Dict[str, float] = {
    "keyword_match": 0.40,
    "skills_coverage": 0.20,
    "title_match": 0.15,
    "section_completeness": 0.15,
    "date_consistency": 0.10,
}

_TITLE_STOPWORDS = frozenset({
    "a", "an", "and", "the", "of", "for", "in", "to", "at", "with", "on",
    "và", "của", "tại", "cho", "với", "trong", "hoặc",
})

# Đặt vi_month_year trước month_slash_year để "Tháng 3/2023" không bị bắt tách làm 2 kiểu
_YEAR = r"(?:19|20)\d{2}"
_EN_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
    r"|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DATE_PATTERN = re.compile(
    rf"(?P<vi_month_year>\b(?:tháng|thg|t)\s*(?:0?[1-9]|1[0-2])\s*[/.-]?\s*{_YEAR}\b)"
    rf"|(?P<iso>\b{_YEAR}[-/](?:0?[1-9]|1[0-2])\b)"
    rf"|(?P<month_slash_year>\b(?:0?[1-9]|1[0-2])[/.-]{_YEAR}\b)"
    rf"|(?P<en_month_year>\b{_EN_MONTH}\.?,?\s+{_YEAR}\b)"
    rf"|(?P<year_only>\b{_YEAR}\b)",
    re.IGNORECASE,
)

_WEAK_OPENERS = (
    "chịu trách nhiệm",
    "tham gia vào",
    "tham gia",
    "hỗ trợ việc",
    "hỗ trợ",
    "phụ trách",
    "làm các công việc",
    "responsible for",
    "helped with",
    "helped to",
    "helped",
    "assisted with",
    "assisted in",
    "assisted",
    "worked on",
    "involved in",
    "duties included",
)
_WEAK_OPENER_RE = re.compile(
    r"^\s*(?:" + "|".join(re.escape(w) for w in _WEAK_OPENERS) + r")\b",
    re.IGNORECASE,
)
_FIRST_PERSON_RE = re.compile(r"(?:\bI\b|\b(?:me|my|mine|myself|tôi|bản thân tôi|mình)\b)", re.IGNORECASE)
_METRIC_RE = re.compile(
    r"(?:\$\s?\d+(?:[.,]\d+)*[kKmMbB]?\+?|"
    r"\d+(?:[.,]\d+)*\+?\s*(?:%|ms|s\b|giây|phút|giờ|ngày|tuần|tháng|năm|req|rps|tps|"
    r"users|người dùng|người|khách hàng|học viên|học sinh|bệnh nhân|nhân sự|"
    r"đơn hàng|orders|tickets|dự án|projects|sản phẩm|tỷ|triệu|nghìn|vnd|vnđ|usd|x\b)|"
    r"(?:tăng|giảm|rút ngắn|tối ưu|tiết kiệm|đạt)\s+\d+(?:[.,]\d+)*)",
    re.IGNORECASE,
)


def _norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def build_alias_map(jd: JobRequirements) -> Dict[str, List[str]]:
    """Tạo bảng tra cứu từ đồng nghĩa / viết tắt 2 chiều từ danh sách SkillAlias của JD."""
    alias_map: Dict[str, set] = {}
    for entry in jd.skill_aliases:
        group = {_norm_space(entry.canonical).casefold()}
        for alias in entry.aliases:
            cleaned = _norm_space(alias).casefold()
            if cleaned:
                group.add(cleaned)
        group.discard("")
        if len(group) < 2:
            continue
        for item in group:
            alias_map.setdefault(item, set()).update(group - {item})
    return {k: sorted(v) for k, v in alias_map.items()}


def term_in_text(
    term: str,
    text: str,
    alias_map: Optional[Dict[str, List[str]]] = None,
) -> bool:
    """Kiểm tra từ khóa (hoặc biến thể đồng nghĩa) xuất hiện đúng ranh giới từ trong văn bản."""
    norm_term = _norm_space(term).casefold()
    norm_text = _norm_space(text).casefold()
    if not norm_term or not norm_text:
        return False

    candidates = [norm_term]
    if alias_map and norm_term in alias_map:
        candidates.extend(alias_map[norm_term])

    for cand in candidates:
        escaped = re.escape(cand)
        pattern = rf"(?<!\w){escaped}(?!\w)"
        if re.search(pattern, norm_text):
            return True
    return False


def _dedupe_preserve(items: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in items:
        val = _norm_space(raw)
        if not val:
            continue
        key = val.casefold()
        if key not in seen:
            seen.add(key)
            out.append(val)
    return out


def _collect_evidence_text(resume: ParsedResume) -> str:
    """Gom phần văn bản thực chứng từ Kinh nghiệm làm việc và Dự án."""
    parts: List[str] = []
    for exp in resume.experience:
        parts.extend([exp.title, exp.company, *exp.bullets])
    for proj in resume.projects:
        parts.extend([proj.name, proj.role, *proj.bullets])
    return "\n".join(p for p in parts if p)


def _flatten_resume_text(resume: ParsedResume) -> str:
    """Gom toàn bộ văn bản có nghĩa của CV để kiểm tra khớp từ khóa JD."""
    parts: List[str] = [
        resume.personal_info.headline,
        resume.summary,
        _collect_evidence_text(resume),
        " | ".join(resume.skills),
        " | ".join(resume.certifications),
        " | ".join(resume.languages),
    ]
    for edu in resume.education:
        parts.extend([edu.school, edu.degree, edu.details])
    return "\n".join(p for p in parts if p)


def score_keyword_match(
    resume: ParsedResume,
    jd: JobRequirements,
    alias_map: Dict[str, List[str]],
) -> Tuple[Optional[float], List[str], List[str]]:
    """Thành phần 1 (40%): Tỷ lệ từ khóa JD xuất hiện đúng ranh giới từ trong CV."""
    keywords = _dedupe_preserve(jd.keywords)
    if not keywords:
        keywords = _dedupe_preserve(list(jd.required_skills) + list(jd.preferred_skills))
    if not keywords:
        return None, [], []

    full_text = _flatten_resume_text(resume)
    matched: List[str] = []
    missing: List[str] = []
    for kw in keywords:
        if term_in_text(kw, full_text, alias_map):
            matched.append(kw)
        else:
            missing.append(kw)

    score = round((len(matched) / len(keywords)) * 100.0, 1)
    return score, matched, missing


def score_skills_coverage(
    resume: ParsedResume,
    jd: JobRequirements,
    alias_map: Dict[str, List[str]],
) -> Tuple[Optional[float], List[str], List[str], List[str], List[str], List[str]]:
    """Thành phần 2 (20%): Độ phủ kỹ năng JD kèm kiểm tra Keyword Stuffing và kỹ năng ẩn."""
    req_skills = _dedupe_preserve(jd.required_skills)
    pref_skills = [
        s for s in _dedupe_preserve(jd.preferred_skills)
        if s.casefold() not in {r.casefold() for r in req_skills}
    ]
    if not req_skills and not pref_skills:
        return None, [], [], [], [], []

    skills_text = " | ".join(resume.skills)
    evidence_text = _collect_evidence_text(resume)
    full_text = _flatten_resume_text(resume)
    has_evidence_section = bool(evidence_text.strip())

    matched_req: List[str] = []
    missing_req: List[str] = []
    missing_pref: List[str] = []
    unverified: List[str] = []
    unlisted_evidence: List[str] = []

    earned_weight = 0.0
    total_weight = 0.0

    for group_skills, weight, is_required in (
        (req_skills, 1.0, True),
        (pref_skills, 0.5, False),
    ):
        for skill in group_skills:
            total_weight += weight
            in_evidence = term_in_text(skill, evidence_text, alias_map)
            in_skills_list = term_in_text(skill, skills_text, alias_map)
            in_anywhere = in_evidence or in_skills_list or term_in_text(skill, full_text, alias_map)

            if in_evidence:
                earned_weight += weight
                if is_required:
                    matched_req.append(skill)
                if not in_skills_list:
                    unlisted_evidence.append(skill)
            elif in_anywhere:
                # Chỉ liệt kê ở Skills/Summary mà chưa chứng minh trong Kinh nghiệm/Dự án -> giảm nhẹ trọng số
                earned_weight += weight * (0.75 if has_evidence_section else 1.0)
                if is_required:
                    matched_req.append(skill)
                if in_skills_list and has_evidence_section:
                    unverified.append(skill)
            else:
                if is_required:
                    missing_req.append(skill)
                else:
                    missing_pref.append(skill)

    score = round((earned_weight / max(total_weight, 1e-6)) * 100.0, 1)
    return (
        score,
        matched_req,
        missing_req,
        missing_pref,
        _dedupe_preserve(unverified),
        _dedupe_preserve(unlisted_evidence),
    )


def _title_tokens(text: str) -> set:
    return {
        tok for tok in re.findall(r"[^\W_]+", (text or "").casefold())
        if tok not in _TITLE_STOPWORDS
    }


def score_title_match(
    resume: ParsedResume,
    jd: JobRequirements,
    alias_map: Dict[str, List[str]],
) -> Optional[float]:
    """Thành phần 3 (15%): Khớp chức danh JD trong Headline, Summary hoặc chức danh gần nhất."""
    role = _norm_space(jd.role)
    if not role:
        return None

    headline = resume.personal_info.headline or ""
    if term_in_text(role, headline, alias_map):
        return 100.0

    recent_title = resume.experience[0].title if resume.experience else ""
    summary_and_recent = f"{resume.summary}\n{recent_title}"
    if term_in_text(role, summary_and_recent, alias_map):
        return 75.0

    role_tokens = _title_tokens(role)
    if not role_tokens:
        return 0.0
    candidate_tokens = _title_tokens(f"{headline} {recent_title}")
    overlap = len(role_tokens & candidate_tokens) / len(role_tokens)
    return round(overlap * 50.0, 1)


def score_section_completeness(resume: ParsedResume) -> float:
    """Thành phần 4 (15%): Độ đầy đủ thông tin liên hệ và 4 mục cốt lõi của CV."""
    has_contact = bool((resume.personal_info.email or "").strip() or (resume.personal_info.phone or "").strip())
    has_summary = bool((resume.summary or "").strip())
    has_exp_or_proj = bool(resume.experience or resume.projects)
    has_education = bool(resume.education)
    has_skills = bool(resume.skills)

    present = sum([has_contact, has_summary, has_exp_or_proj, has_education, has_skills])
    return round((present / 5.0) * 100.0, 1)


def score_date_consistency(resume: ParsedResume) -> Optional[float]:
    """Thành phần 5 (10%): Độ đồng nhất định dạng mốc thời gian (hỗ trợ cả tiếng Việt và tiếng Anh)."""
    date_strings: List[str] = []
    for exp in resume.experience:
        if (exp.date_range or "").strip():
            date_strings.append(exp.date_range)
    for proj in resume.projects:
        if (proj.date_range or "").strip():
            date_strings.append(proj.date_range)
    for edu in resume.education:
        if (edu.date_range or "").strip():
            date_strings.append(edu.date_range)

    style_counts: Counter = Counter()
    for val in date_strings:
        for match in _DATE_PATTERN.finditer(val):
            if match.lastgroup:
                style_counts[match.lastgroup] += 1

    total = sum(style_counts.values())
    if total < 2:
        return None
    dominant = max(style_counts.values())
    return round((dominant / total) * 100.0, 1)


def evaluate_writing_quality(resume: ParsedResume) -> WritingQualityReport:
    """Đánh giá chất lượng hành văn các bullet kinh nghiệm/dự án (không dùng LLM)."""
    bullets: List[Tuple[str, str]] = []
    for idx, exp in enumerate(resume.experience, 1):
        loc = f"Kinh nghiệm {idx} ({exp.title or exp.company or 'N/A'})"
        for b in exp.bullets:
            if (b or "").strip():
                bullets.append((loc, _norm_space(b)))
    for idx, proj in enumerate(resume.projects, 1):
        loc = f"Dự án {idx} ({proj.name or 'N/A'})"
        for b in proj.bullets:
            if (b or "").strip():
                bullets.append((loc, _norm_space(b)))

    if not bullets:
        return WritingQualityReport(score=0.0, total_bullets=0, quantified_bullets=0, issues=[])

    issues: List[WritingIssue] = []
    quantified_count = 0
    penalty_points = 0.0

    for loc, text in bullets:
        excerpt = text if len(text) <= 100 else text[:97].rstrip() + "..."
        if _METRIC_RE.search(text):
            quantified_count += 1

        if _WEAK_OPENER_RE.search(text):
            penalty_points += 8.0
            issues.append(WritingIssue(
                location=loc,
                issue_type="weak_opener",
                excerpt=excerpt,
                suggestion="Mở đầu bằng động từ hành động cụ thể (Xây dựng, Tối ưu, Triển khai, Phân tích...) thay vì mô tả thụ động.",
            ))
        if _FIRST_PERSON_RE.search(text):
            penalty_points += 10.0
            issues.append(WritingIssue(
                location=loc,
                issue_type="first_person",
                excerpt=excerpt,
                suggestion="Loại bỏ đại từ nhân xưng ngôi thứ nhất (Tôi, Mình, I, My) để câu văn chuẩn phong cách CV.",
            ))
        if len(text.split()) > 40:
            penalty_points += 6.0
            issues.append(WritingIssue(
                location=loc,
                issue_type="too_long",
                excerpt=excerpt,
                suggestion="Câu mô tả dài hơn 40 từ; nên tách hoặc rút gọn thành 1 ý súc tích gắn với kết quả.",
            ))

    quant_ratio = quantified_count / len(bullets)
    # Điểm gốc 100, phạt nhẹ nếu thiếu số liệu trên toàn bộ CV và trừ theo lỗi hành văn
    lack_metrics_penalty = max(0.0, (0.35 - quant_ratio) * 60.0) if quant_ratio < 0.35 else 0.0
    raw_score = 100.0 - min(60.0, penalty_points * (5.0 / max(len(bullets), 3))) - lack_metrics_penalty
    final_score = round(max(0.0, min(100.0, raw_score)), 1)

    return WritingQualityReport(
        score=final_score,
        total_bullets=len(bullets),
        quantified_bullets=quantified_count,
        issues=issues[:12],
    )


def _build_recommendations(
    sub: ATSSubScores,
    role: str,
    missing_kw: List[str],
    missing_req: List[str],
    unverified: List[str],
    unlisted_evidence: List[str],
    writing: WritingQualityReport,
) -> List[str]:
    """Tổng hợp các khuyến nghị sửa CV cụ thể từ kết quả chấm ATS tất định."""
    tips: List[str] = []

    if sub.title_match is not None and sub.title_match < 100.0 and role:
        tips.append(
            f"Đưa chính xác chức danh mục tiêu '{role}' vào dòng tiêu đề (Headline) hoặc đoạn tóm tắt đầu CV để vượt qua bộ lọc chức danh của ATS."
        )

    if missing_req:
        tips.append(
            f"Bổ sung hoặc làm nổi bật các kỹ năng bắt buộc còn thiếu theo JD: {', '.join(missing_req[:6])}."
        )
    elif sub.keyword_match is not None and sub.keyword_match < 65.0 and missing_kw:
        tips.append(
            f"Tăng tỷ lệ khớp từ khóa JD bằng cách lồng ghép tự nhiên các từ khóa còn thiếu: {', '.join(missing_kw[:6])}."
        )

    if unverified:
        tips.append(
            f"Cảnh báo Keyword Stuffing: Các kỹ năng [{', '.join(unverified[:5])}] mới chỉ liệt kê ở mục Skills mà chưa có ví dụ sử dụng trong Kinh nghiệm hoặc Dự án."
        )

    if unlisted_evidence:
        tips.append(
            f"Phát hiện {len(unlisted_evidence)} kỹ năng bạn đã làm trong Kinh nghiệm/Dự án nhưng quên ghi ở mục Skills: {', '.join(unlisted_evidence[:5])}."
        )

    if sub.section_completeness is not None and sub.section_completeness < 100.0:
        tips.append(
            "Kiểm tra lại đủ 5 phần cơ bản của CV: Thông tin liên hệ (Email/SĐT), Tóm tắt, Kinh nghiệm/Dự án, Học vấn và Kỹ năng."
        )

    if sub.date_consistency is not None and sub.date_consistency < 100.0:
        tips.append(
            "Thống nhất một định dạng ngày tháng duy nhất xuyên suốt CV (ví dụ 01/2023 - 06/2024 hoặc Jan 2023 - Jun 2024) để ATS tính đúng số năm kinh nghiệm."
        )

    if writing.total_bullets > 0 and writing.quantified_bullets == 0:
        tips.append(
            "CV chưa có số liệu định lượng ở phần Kinh nghiệm/Dự án; hãy bổ sung chỉ số cụ thể (%, số lượng, thời gian, doanh thu) để tăng độ thuyết phục."
        )

    if not tips:
        tips.append("CV đã bám sát các yêu cầu cốt lõi của JD; hãy tinh chỉnh lại câu chữ cho thật súc tích trước khi ứng tuyển.")
    return tips


def evaluate_ats(resume: ParsedResume, jd: JobRequirements) -> ATSScoreResult:
    """Chấm điểm ATS toàn diện theo 5 thành phần chuẩn Resume Matcher và đánh giá hành văn."""
    alias_map = build_alias_map(jd)

    kw_score, matched_kw, missing_kw = score_keyword_match(resume, jd, alias_map)
    (
        skill_score,
        matched_req,
        missing_req,
        missing_pref,
        unverified,
        unlisted_evidence,
    ) = score_skills_coverage(resume, jd, alias_map)
    title_score = score_title_match(resume, jd, alias_map)
    section_score = score_section_completeness(resume)
    date_score = score_date_consistency(resume)
    writing_report = evaluate_writing_quality(resume)

    sub_dict: Dict[str, Optional[float]] = {
        "keyword_match": kw_score,
        "skills_coverage": skill_score,
        "title_match": title_score,
        "section_completeness": section_score,
        "date_consistency": date_score,
    }
    scorable = {k: v for k, v in sub_dict.items() if v is not None}
    total_weight = sum(ATS_WEIGHTS[k] for k in scorable)
    overall = (
        round(sum(val * ATS_WEIGHTS[k] for k, val in scorable.items()) / total_weight, 1)
        if total_weight > 0
        else 0.0
    )

    if overall >= 80.0:
        match_level = "Strong Match"
    elif overall >= 60.0:
        match_level = "Moderate Match"
    else:
        match_level = "Needs Improvement"

    sub_scores = ATSSubScores(**sub_dict)
    recommendations = _build_recommendations(
        sub=sub_scores,
        role=_norm_space(jd.role),
        missing_kw=missing_kw,
        missing_req=missing_req,
        unverified=unverified,
        unlisted_evidence=unlisted_evidence,
        writing=writing_report,
    )

    return ATSScoreResult(
        overall_score=overall,
        match_level=match_level,
        sub_scores=sub_scores,
        matched_keywords=matched_kw,
        missing_keywords=missing_kw,
        matched_required_skills=matched_req,
        missing_required_skills=missing_req,
        missing_preferred_skills=missing_pref,
        unverified_skills=unverified,
        unlisted_evidence_skills=unlisted_evidence,
        recommendations=recommendations,
        writing_quality=writing_report,
    )
