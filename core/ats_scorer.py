"""Bộ chấm điểm ATS tất định 6 thành phần chuẩn Resume Matcher + Hành văn (tối ưu song ngữ Việt-Anh)."""

import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

from core.schemas import (
    ATSScoreResult,
    ATSSubScores,
    BreakdownScores,
    JobRequirements,
    ParsedResume,
    ScoreImprovementItem,
    SkillGroup,
    WritingIssue,
    WritingQualityReport,
)

ATS_WEIGHTS: Dict[str, float] = {
    "keyword_match": 0.40,
    "skills_coverage": 0.20,
    "title_match": 0.15,
    "section_completeness": 0.10,
    "date_consistency": 0.05,
    "writing_quality": 0.10,
}

_TITLE_STOPWORDS = frozenset({
    "a", "an", "and", "the", "of", "for", "in", "to", "at", "with", "on",
    "và", "của", "tại", "cho", "với", "trong", "hoặc",
})

_PAREN_TERM_RE = re.compile(r"^(.+?)\s*\(([^()]+)\)\s*$")
_NON_ALIAS_PAREN_QUALIFIERS = frozenset({
    "cơ bản", "nâng cao", "tùy chọn", "ưu tiên", "bắt buộc", "nếu có", "lợi thế",
    "basic", "advanced", "optional", "preferred", "required", "plus",
    "fresher", "intern", "junior", "senior", "middle", "mid", "level", "vi", "en",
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
_GENERIC_SUMMARY_RE = re.compile(
    r"(?:tìm kiếm một môi trường ổn định|môi trường ổn định|môi trường năng động|"
    r"học hỏi thêm kinh nghiệm|phát triển bản thân|seeking a challenging|"
    r"looking for an opportunity|seeking an opportunity)",
    re.IGNORECASE,
)
_METRIC_RE = re.compile(
    r"(?:"
    r"\$\s?\d+(?:[.,]\d+)*[kKmMbB]?\+?|"
    r"(?<!\w)\d+(?:[.,]\d+)*\+?\s*%|"
    r"(?<!\w)\d+(?:[.,]\d+)*\+?\s*(?:"
    r"ms|s|giây|phút|giờ|ngày|tuần|tháng|năm|"
    r"req(?:uests?)?|rps|tps|apis?|endpoints?|services?|tính năng|features?|sprints?|"
    r"bản ghi|records?|tài liệu|docs?|vai trò|roles?|thành viên|members?|"
    r"test\s*cases?|báo cáo|reports?|dashboards?|giao dịch|transactions?|"
    r"chiến dịch|campaigns?|công ty|doanh nghiệp|"
    r"users?|người dùng|người|khách hàng|học viên|học sinh|bệnh nhân|nhân sự|"
    r"đơn hàng|orders?|tickets?|dự án|projects?|sản phẩm|tỷ|triệu|nghìn|vnd|vnđ|usd|x"
    r")\b|"
    r"\b(?:tăng|giảm|rút ngắn|tối ưu|tiết kiệm|đạt|xử lý|phục vụ|quản lý|hỗ trợ|triển khai|xây dựng)\s+"
    r"(?:(?:hơn|trên|dưới|khoảng|tới|đến|gần)\s+)?\d+(?:[.,]\d+)*(?:\s*%)?"
    r")",
    re.IGNORECASE,
)
_STYLE_SUMMARY_ISSUES = frozenset({
    "weak_opener",
    "first_person",
    "too_long",
    "summary_first_person",
    "summary_generic",
    "summary_jd_mismatch",
})


def _norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def extract_parenthetical_aliases(term: str) -> List[str]:
    """Tách thuật ngữ dạng 'Cụm từ' thành các biến thể đồng nghĩa hợp lệ."""
    cleaned = _norm_space(term)
    match = _PAREN_TERM_RE.match(cleaned)
    if not match:
        return []

    outer = _norm_space(match.group(1))
    inner = _norm_space(match.group(2))
    aliases: List[str] = []

    if sum(1 for ch in outer if ch.isalnum()) >= 2:
        aliases.append(outer)

    if (
        sum(1 for ch in inner if ch.isalnum()) >= 2
        and inner.casefold() not in _NON_ALIAS_PAREN_QUALIFIERS
        and not re.match(r"^\d", inner)
        and inner.casefold() != outer.casefold()
    ):
        aliases.append(inner)

    return aliases


def build_alias_map(jd: JobRequirements) -> Dict[str, List[str]]:
    """Tạo bảng tra cứu từ đồng nghĩa / viết tắt 2 chiều từ SkillAlias và cụm từ trong ngoặc của JD."""
    alias_map: Dict[str, set] = {}

    def _register_group(raw_terms: Iterable[str]) -> None:
        group = {_norm_space(item).casefold() for item in raw_terms if _norm_space(item)}
        if len(group) < 2:
            return
        for item in group:
            alias_map.setdefault(item, set()).update(group - {item})

    for entry in jd.skill_aliases:
        _register_group([entry.canonical, *entry.aliases])

    all_terms = list(jd.required_skills) + list(jd.preferred_skills) + list(jd.keywords)
    for grp in jd.required_skill_groups + jd.preferred_skill_groups:
        all_terms.extend(grp.options)
    for term in all_terms:
        paren_aliases = extract_parenthetical_aliases(term)
        if paren_aliases:
            _register_group([term, *paren_aliases])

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


def _valid_skill_groups(groups: Iterable[SkillGroup]) -> List[Tuple[str, List[str], int]]:
    """Chuẩn hóa danh sách SkillGroup hợp lệ thành (nhãn hiển thị, options, min_match)."""
    out: List[Tuple[str, List[str], int]] = []
    for grp in groups:
        opts = _dedupe_preserve(grp.options)
        if not opts:
            continue
        needed = max(1, min(int(grp.min_match or 1), len(opts)))
        prefix = f"1 trong các: {' / '.join(opts)}" if needed == 1 else f"Ít nhất {needed} trong các: {' / '.join(opts)}"
        out.append((prefix, opts, needed))
    return out


def _group_option_keys(
    groups: List[Tuple[str, List[str], int]],
    alias_map: Optional[Dict[str, List[str]]] = None,
) -> set:
    """Tập khóa chuẩn hóa của mọi kỹ năng (và alias) thuộc các nhóm OR."""
    keys = {opt.casefold() for _, opts, _ in groups for opt in opts}
    if alias_map:
        for opt_key in list(keys):
            keys.update(alias_map.get(opt_key, []))
    return keys


def score_keyword_match(
    resume: ParsedResume,
    jd: JobRequirements,
    alias_map: Dict[str, List[str]],
) -> Tuple[Optional[float], List[str], List[str]]:
    """Thành phần 1 (40%): Tỷ lệ từ khóa JD xuất hiện đúng ranh giới từ trong CV (hỗ trợ nhóm OR)."""
    req_groups = _valid_skill_groups(jd.required_skill_groups)
    pref_groups = _valid_skill_groups(jd.preferred_skill_groups)
    group_opt_keys = _group_option_keys(req_groups + pref_groups, alias_map)

    raw_keywords = _dedupe_preserve(jd.keywords)
    if not raw_keywords:
        raw_keywords = _dedupe_preserve(list(jd.required_skills) + list(jd.preferred_skills))
    keywords = [kw for kw in raw_keywords if kw.casefold() not in group_opt_keys]

    total_units = len(keywords) + len(req_groups)
    if total_units == 0:
        return None, [], []

    full_text = _flatten_resume_text(resume)
    matched: List[str] = []
    missing: List[str] = []
    for kw in keywords:
        if term_in_text(kw, full_text, alias_map):
            matched.append(kw)
        else:
            missing.append(kw)

    for label, opts, needed in req_groups:
        hits = [opt for opt in opts if term_in_text(opt, full_text, alias_map)]
        if len(hits) >= needed:
            matched.append(" / ".join(hits[:needed]))
        else:
            missing.append(label)

    score = round((len(matched) / total_units) * 100.0, 1)
    return score, matched, missing


def score_skills_coverage(
    resume: ParsedResume,
    jd: JobRequirements,
    alias_map: Dict[str, List[str]],
) -> Tuple[Optional[float], List[str], List[str], List[str], List[str], List[str]]:
    """Thành phần 2 (20%): Độ phủ kỹ năng JD (AND + nhóm OR) kèm kiểm tra Keyword Stuffing và kỹ năng ẩn."""
    req_groups = _valid_skill_groups(jd.required_skill_groups)
    pref_groups = _valid_skill_groups(jd.preferred_skill_groups)
    group_opt_keys = _group_option_keys(req_groups + pref_groups, alias_map)

    req_skills = [s for s in _dedupe_preserve(jd.required_skills) if s.casefold() not in group_opt_keys]
    req_keys = {r.casefold() for r in req_skills}
    pref_skills = [
        s for s in _dedupe_preserve(jd.preferred_skills)
        if s.casefold() not in req_keys and s.casefold() not in group_opt_keys
    ]
    if not req_skills and not pref_skills and not req_groups and not pref_groups:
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

    # Chấm nhóm kỹ năng thay thế (OR): mỗi nhóm là 1 đơn vị trọng số
    for skill_groups, weight, is_required in (
        (req_groups, 1.0, True),
        (pref_groups, 0.5, False),
    ):
        for label, opts, needed in skill_groups:
            total_weight += weight
            ev_hits = [o for o in opts if term_in_text(o, evidence_text, alias_map)]
            sk_hits = [o for o in opts if term_in_text(o, skills_text, alias_map)]
            any_hits = [
                o for o in opts
                if o in ev_hits or o in sk_hits or term_in_text(o, full_text, alias_map)
            ]

            if len(ev_hits) >= needed:
                earned_weight += weight
                if is_required:
                    matched_req.append(" / ".join(ev_hits[:needed]))
                for o in ev_hits[:needed]:
                    if o not in sk_hits:
                        unlisted_evidence.append(o)
            elif len(any_hits) >= needed:
                earned_weight += weight * (0.75 if has_evidence_section else 1.0)
                if is_required:
                    matched_req.append(" / ".join(any_hits[:needed]))
                if has_evidence_section:
                    for o in any_hits[:needed]:
                        if o in sk_hits and o not in ev_hits:
                            unverified.append(o)
            else:
                if is_required:
                    missing_req.append(label)
                else:
                    missing_pref.append(label)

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

    base_role = _norm_space(re.sub(r"\s*\([^()]*\)", "", role))
    role_candidates = [role]
    if base_role and base_role.casefold() != role.casefold():
        role_candidates.append(base_role)

    headline = resume.personal_info.headline or ""
    if any(term_in_text(cand, headline, alias_map) for cand in role_candidates):
        return 100.0

    recent_title = resume.experience[0].title if resume.experience else ""
    summary_and_recent = f"{resume.summary}\n{recent_title}"
    if any(term_in_text(cand, summary_and_recent, alias_map) for cand in role_candidates):
        return 75.0

    role_tokens = _title_tokens(base_role or role)
    if not role_tokens:
        role_tokens = _title_tokens(role)
    if not role_tokens:
        return 0.0
    candidate_tokens = _title_tokens(f"{headline} {recent_title}")
    overlap = len(role_tokens & candidate_tokens) / len(role_tokens)
    return round(overlap * 50.0, 1)


def get_missing_sections(resume: ParsedResume) -> List[str]:
    """Liệt kê chính xác các mục nền tảng còn thiếu trong CV."""
    checks = [
        (
            bool((resume.personal_info.email or "").strip() or (resume.personal_info.phone or "").strip()),
            "Thông tin liên hệ (Email/SĐT)",
        ),
        (bool((resume.summary or "").strip()), "Tóm tắt / Mục tiêu nghề nghiệp"),
        (bool(resume.experience or resume.projects), "Kinh nghiệm hoặc Dự án"),
        (bool(resume.education), "Học vấn"),
        (bool(resume.skills), "Kỹ năng"),
    ]
    return [label for present, label in checks if not present]


def score_section_completeness(resume: ParsedResume) -> float:
    """Thành phần 4 (10%): Độ đầy đủ thông tin liên hệ và 4 mục cốt lõi của CV."""
    missing = get_missing_sections(resume)
    return round(((5 - len(missing)) / 5.0) * 100.0, 1)


def score_date_consistency(resume: ParsedResume) -> Optional[float]:
    """Thành phần 5 (5%): Độ đồng nhất định dạng mốc thời gian (hỗ trợ cả tiếng Việt và tiếng Anh)."""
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


def _suggest_metric_hint(text: str) -> str:
    """Gợi ý loại số liệu cụ thể dựa theo ngữ cảnh của câu mô tả trong CV."""
    low = (text or "").casefold()
    if any(k in low for k in ("test", "kiểm thử", "junit", "jest", "postman", "qa", "qc", "ci/cd", "gitlab", "github actions")):
        return "Bổ sung số lượng API/test case đã kiểm thử, tỷ lệ % test coverage hoặc thời gian rút ngắn khi chạy CI/CD."
    if any(k in low for k in ("jwt", "auth", "phân quyền", "bảo mật", "security", "oauth", "rbac", "token")):
        return "Bổ sung số vai trò (roles), số lượng người dùng được phân quyền hoặc tỷ lệ giảm lỗi/rủi ro bảo mật."
    if any(k in low for k in ("thanh toán", "payment", "đơn hàng", "order", "tài chính", "giao dịch", "ngân hàng", "momo", "vnpay")):
        return "Bổ sung quy mô người dùng, số lượng giao dịch/đơn hàng xử lý hoặc tỷ lệ thành công (%)."
    if any(k in low for k in ("tài liệu", "api spec", "doc")):
        return "Bổ sung số lượng tài liệu/API đã bàn giao, số thành viên hoặc số team đã phối hợp hỗ trợ."
    if any(k in low for k in ("agile", "scrum", "sprint", "trello", "jira")):
        return "Bổ sung số sprint hoặc số dự án đã tham gia, tần suất release hoặc quy mô thành viên trong nhóm."
    if any(k in low for k in ("database", "sql", "mysql", "postgres", "mongodb", "redis", "cache", "truy vấn", "query", "hiệu năng")):
        return "Bổ sung % thời gian truy vấn giảm được, tỷ lệ cache hit, số bảng/bản ghi hoặc mức giảm tải database."
    if any(k in low for k in ("api", "endpoint", "restful", "graphql", "cronjob", "service", "backend")):
        return "Bổ sung số lượng API/endpoint hoặc service đã triển khai, lưu lượng request hoặc thời gian phản hồi (ms)."
    if any(k in low for k in ("dashboard", "báo cáo", "power bi", "tableau", "phân tích", "dữ liệu", "kpi", "excel", "marketing", "seo", "ads")):
        return "Bổ sung số lượng báo cáo/dashboard, quy mô dữ liệu xử lý hoặc % cải thiện KPI (doanh thu, traffic, ROI)."
    if any(k in low for k in ("log", "monitor", "docker", "deploy", "server", "triển khai", "vận hành")):
        return "Bổ sung thời gian phát hiện/xử lý sự cố (MTTR), uptime (%) hoặc số dịch vụ đã đóng gói và vận hành."
    if any(k in low for k in ("hỗ trợ", "phối hợp", "frontend", "team", "nhóm")):
        return "Bổ sung số thành viên/nhóm đã phối hợp, số tính năng hoặc đầu việc đã hỗ trợ hoàn thành."
    return "Bổ sung số liệu định lượng cụ thể (số lượng đầu việc/API, quy mô người dùng, % cải thiện hoặc thời gian tiết kiệm)."


def evaluate_writing_quality(
    resume: ParsedResume,
    jd: Optional[JobRequirements] = None,
    alias_map: Optional[Dict[str, List[str]]] = None,
) -> WritingQualityReport:
    """Đánh giá chất lượng hành văn, số liệu định lượng, Tóm tắt và Học vấn (không dùng LLM)."""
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

    style_and_summary_issues: List[WritingIssue] = []
    date_format_issues: List[WritingIssue] = []
    metric_issues: List[WritingIssue] = []
    education_issues: List[WritingIssue] = []

    # Kiểm tra đồng nhất định dạng mốc thời gian theo từng mục (không trừ thêm điểm hành văn)
    date_entries: List[Tuple[str, str, List[str]]] = []
    style_counts: Counter = Counter()
    for prefix, items, name_fn in (
        ("Kinh nghiệm", resume.experience, lambda it: it.title or it.company or "N/A"),
        ("Dự án", resume.projects, lambda it: it.name or "N/A"),
        ("Học vấn", resume.education, lambda it: it.school or it.degree or "N/A"),
    ):
        for idx, item in enumerate(items, 1):
            dr = _norm_space(item.date_range)
            if not dr:
                continue
            groups = [m.lastgroup for m in _DATE_PATTERN.finditer(dr) if m.lastgroup]
            if groups:
                loc = f"{prefix} {idx} ({name_fn(item)})"
                date_entries.append((loc, dr, groups))
                style_counts.update(groups)

    if sum(style_counts.values()) >= 2 and len(style_counts) > 1:
        dominant_style = style_counts.most_common(1)[0][0]
        for loc, dr, groups in date_entries:
            if any(g != dominant_style for g in groups):
                date_format_issues.append(WritingIssue(
                    location=loc,
                    issue_type="date_format",
                    excerpt=dr if len(dr) <= 100 else dr[:97].rstrip() + "...",
                    suggestion="Định dạng ngày tháng chưa đồng nhất với phần còn lại của CV; hãy thống nhất theo 1 kiểu duy nhất (ví dụ MM/YYYY hoặc MMM YYYY).",
                ))

    # Kiểm tra đoạn Tóm tắt / Mục tiêu nghề nghiệp
    summary_text = _norm_space(resume.summary)
    summary_penalty = 0.0
    if summary_text:
        summary_excerpt = summary_text if len(summary_text) <= 100 else summary_text[:97].rstrip() + "..."
        if _FIRST_PERSON_RE.search(summary_text):
            summary_penalty += 5.0
            style_and_summary_issues.append(WritingIssue(
                location="Tóm tắt (Summary)",
                issue_type="summary_first_person",
                excerpt=summary_excerpt,
                suggestion="Loại bỏ đại từ ngôi thứ nhất (Tôi, Mình, I, My) trong đoạn Tóm tắt để văn phong chuyên nghiệp hơn.",
            ))
        if _GENERIC_SUMMARY_RE.search(summary_text):
            summary_penalty += 5.0
            style_and_summary_issues.append(WritingIssue(
                location="Tóm tắt (Summary)",
                issue_type="summary_generic",
                excerpt=summary_excerpt,
                suggestion="Thay thế mục tiêu chung chung bằng định hướng vị trí cụ thể, thế mạnh kỹ thuật và giá trị mang lại cho JD.",
            ))
        if jd is not None and (jd.role or jd.required_skills or jd.required_skill_groups):
            active_aliases = alias_map if alias_map is not None else build_alias_map(jd)
            role = _norm_space(jd.role)
            base_role = _norm_space(re.sub(r"\s*\([^()]*\)", "", role))
            group_opts = [opt for grp in jd.required_skill_groups for opt in grp.options]
            jd_targets = _dedupe_preserve([role, base_role, *jd.required_skills, *group_opts])
            if jd_targets and not any(term_in_text(target, summary_text, active_aliases) for target in jd_targets):
                summary_penalty += 5.0
                style_and_summary_issues.append(WritingIssue(
                    location="Tóm tắt (Summary)",
                    issue_type="summary_jd_mismatch",
                    excerpt=summary_excerpt,
                    suggestion="Đoạn Tóm tắt chưa nhắc tới chức danh mục tiêu hoặc kỹ năng bắt buộc trong JD; hãy lồng ghép trực tiếp tên vị trí và kỹ năng trọng tâm.",
                ))
    summary_penalty = min(10.0, summary_penalty)

    # Kiểm tra mục Học vấn (mang tính khuyến nghị, không trừ điểm hành văn)
    for idx, edu in enumerate(resume.education, 1):
        loc = f"Học vấn {idx} ({edu.school or edu.degree or 'N/A'})"
        details = _norm_space(edu.details)
        if not details:
            edu_excerpt = _norm_space(f"{edu.school} - {edu.degree}".strip(" -")) or loc
            education_issues.append(WritingIssue(
                location=loc,
                issue_type="education_missing_details",
                excerpt=edu_excerpt[:100],
                suggestion="Nếu có, bổ sung GPA (khi >= 3.0/4.0), học bổng, thành tích học tập hoặc đồ án/môn học liên quan đến JD.",
            ))
        elif re.search(r"(?:đồ án|khóa luận|luận văn|project|thesis)", details, re.IGNORECASE) and not _METRIC_RE.search(details):
            edu_excerpt = details if len(details) <= 100 else details[:97].rstrip() + "..."
            education_issues.append(WritingIssue(
                location=loc,
                issue_type="education_missing_metric",
                excerpt=edu_excerpt,
                suggestion="Bổ sung kết quả đo lường cho đồ án/khóa luận (quy mô dữ liệu, số tính năng, điểm đánh giá hoặc công nghệ chính).",
            ))

    if not bullets:
        return WritingQualityReport(
            score=0.0,
            total_bullets=0,
            quantified_bullets=0,
            issues=(style_and_summary_issues + date_format_issues + education_issues)[:40],
        )

    quantified_count = 0
    bullet_penalty = 0.0

    for loc, text in bullets:
        excerpt = text if len(text) <= 100 else text[:97].rstrip() + "..."
        if _METRIC_RE.search(text):
            quantified_count += 1
        else:
            metric_issues.append(WritingIssue(
                location=loc,
                issue_type="missing_metric",
                excerpt=excerpt,
                suggestion=_suggest_metric_hint(text),
            ))

        if _WEAK_OPENER_RE.search(text):
            bullet_penalty += 8.0
            style_and_summary_issues.append(WritingIssue(
                location=loc,
                issue_type="weak_opener",
                excerpt=excerpt,
                suggestion="Mở đầu bằng động từ hành động cụ thể (Xây dựng, Tối ưu, Triển khai, Phân tích...) thay vì mô tả thụ động.",
            ))
        if _FIRST_PERSON_RE.search(text):
            bullet_penalty += 10.0
            style_and_summary_issues.append(WritingIssue(
                location=loc,
                issue_type="first_person",
                excerpt=excerpt,
                suggestion="Loại bỏ đại từ nhân xưng ngôi thứ nhất (Tôi, Mình, I, My) để câu văn chuẩn phong cách CV.",
            ))
        if len(text.split()) > 40:
            bullet_penalty += 6.0
            style_and_summary_issues.append(WritingIssue(
                location=loc,
                issue_type="too_long",
                excerpt=excerpt,
                suggestion="Câu mô tả dài hơn 40 từ; nên tách hoặc rút gọn thành 1 ý súc tích gắn với kết quả.",
            ))

    quant_ratio = quantified_count / len(bullets)
    lack_metrics_penalty = max(0.0, (0.50 - quant_ratio) * 70.0) if quant_ratio < 0.50 else 0.0
    style_penalty = min(55.0, bullet_penalty * (5.0 / max(len(bullets), 3)))
    raw_score = 100.0 - style_penalty - summary_penalty - lack_metrics_penalty
    final_score = round(max(0.0, min(100.0, raw_score)), 1)

    ordered_issues = (style_and_summary_issues + date_format_issues + metric_issues + education_issues)[:40]
    return WritingQualityReport(
        score=final_score,
        total_bullets=len(bullets),
        quantified_bullets=quantified_count,
        issues=ordered_issues,
    )


def _build_score_improvements(
    sub: ATSSubScores,
    eff_weights: Dict[str, float],
    jd: JobRequirements,
    role: str,
    matched_kw_count: int,
    missing_kw: List[str],
    missing_req: List[str],
    missing_pref: List[str],
    unverified: List[str],
    unlisted_evidence: List[str],
    missing_sections: List[str],
    writing: WritingQualityReport,
) -> Tuple[List[ScoreImprovementItem], Dict[str, float]]:
    """Tính mức tăng điểm ATS dự kiến (+điểm) theo từng hạng mục không chồng lấn."""
    items: List[ScoreImprovementItem] = []
    gains: Dict[str, float] = {}

    if sub.keyword_match is not None and sub.keyword_match < 100.0 and missing_kw:
        w = eff_weights.get("keyword_match", 0.0)
        gain = round((100.0 - sub.keyword_match) * w, 1)
        total_kw = max(1, matched_kw_count + len(missing_kw))
        per_kw = round((100.0 / total_kw) * w, 1)
        gains["missing_kw"] = gain
        kw_preview = ", ".join(missing_kw[:6]) + ("..." if len(missing_kw) > 6 else "")
        items.append(ScoreImprovementItem(
            category="Khớp từ khóa",
            title=f"Bổ sung {len(missing_kw)} từ khóa JD còn thiếu",
            detail=f"Còn thiếu: {kw_preview} (mỗi từ khóa khớp tăng khoảng +{per_kw:.1f} điểm tổng).",
            estimated_gain=gain,
            current_subscore=sub.keyword_match,
            target_subscore=100.0,
        ))

    if sub.skills_coverage is not None and sub.skills_coverage < 100.0:
        w = eff_weights.get("skills_coverage", 0.0)
        alias_map = build_alias_map(jd)
        req_groups = _valid_skill_groups(jd.required_skill_groups)
        pref_groups = _valid_skill_groups(jd.preferred_skill_groups)
        group_opt_keys = _group_option_keys(req_groups + pref_groups, alias_map)
        req_skills = [s for s in _dedupe_preserve(jd.required_skills) if s.casefold() not in group_opt_keys]
        standalone_req_keys = {r.casefold() for r in req_skills}
        pref_skills = [
            s for s in _dedupe_preserve(jd.preferred_skills)
            if s.casefold() not in standalone_req_keys and s.casefold() not in group_opt_keys
        ]
        standalone_pref_keys = {p.casefold() for p in pref_skills}
        skill_total_weight = max(
            1e-6,
            (len(req_skills) + len(req_groups)) * 1.0 + (len(pref_skills) + len(pref_groups)) * 0.5,
        )
        skills_total_gain = round((100.0 - sub.skills_coverage) * w, 1)
        accounted_gain = 0.0

        if missing_req:
            delta_sub = (len(missing_req) * 1.0 / skill_total_weight) * 100.0
            req_gain = round(delta_sub * w, 1)
            accounted_gain += req_gain
            gains["missing_req"] = req_gain
            items.append(ScoreImprovementItem(
                category="Độ phủ kỹ năng",
                title=f"Bổ sung {len(missing_req)} kỹ năng bắt buộc còn thiếu",
                detail=f"Chèn và chứng minh trong Kinh nghiệm/Dự án: {', '.join(missing_req[:6])}.",
                estimated_gain=req_gain,
                current_subscore=sub.skills_coverage,
                target_subscore=round(min(100.0, sub.skills_coverage + delta_sub), 1),
            ))

        if unverified:
            unverified_keys = {s.casefold() for s in unverified}
            lost_unverified = 0.0
            for s_key in unverified_keys:
                if s_key in standalone_req_keys:
                    lost_unverified += 0.25 * 1.0
                elif s_key in standalone_pref_keys:
                    lost_unverified += 0.25 * 0.5
            for _, opts, _ in req_groups:
                if any(opt.casefold() in unverified_keys for opt in opts):
                    lost_unverified += 0.25 * 1.0
            for _, opts, _ in pref_groups:
                if any(opt.casefold() in unverified_keys for opt in opts):
                    lost_unverified += 0.25 * 0.5
            delta_sub = (lost_unverified / skill_total_weight) * 100.0
            unverified_gain = round(delta_sub * w, 1)
            accounted_gain += unverified_gain
            gains["unverified"] = unverified_gain
            items.append(ScoreImprovementItem(
                category="Độ phủ kỹ năng",
                title=f"Chứng minh {len(unverified)} kỹ năng nghi Keyword Stuffing",
                detail=(
                    f"Đưa ví dụ thực hành của [{', '.join(unverified[:5])}] vào Kinh nghiệm hoặc Dự án "
                    "thay vì chỉ liệt kê ở mục Skills."
                ),
                estimated_gain=unverified_gain,
                current_subscore=sub.skills_coverage,
                target_subscore=round(min(100.0, sub.skills_coverage + delta_sub), 1),
            ))

        if missing_pref:
            delta_sub = (len(missing_pref) * 0.5 / skill_total_weight) * 100.0
            pref_gain = round(delta_sub * w, 1)
            accounted_gain += pref_gain
            gains["missing_pref"] = pref_gain
            items.append(ScoreImprovementItem(
                category="Độ phủ kỹ năng",
                title=f"Bổ sung {len(missing_pref)} kỹ năng ưu tiên (điểm cộng)",
                detail=f"Nếu từng làm qua, hãy bổ sung: {', '.join(missing_pref[:6])}.",
                estimated_gain=pref_gain,
                current_subscore=sub.skills_coverage,
                target_subscore=round(min(100.0, sub.skills_coverage + delta_sub), 1),
            ))

        residual_gain = round(skills_total_gain - accounted_gain, 1)
        if residual_gain >= 0.2:
            gains["skills_residual"] = residual_gain
            items.append(ScoreImprovementItem(
                category="Độ phủ kỹ năng",
                title="Chứng minh kỹ năng đã nêu vào Kinh nghiệm/Dự án",
                detail="Một số kỹ năng JD mới xuất hiện ở Tóm tắt/Học vấn; hãy đưa dẫn chứng thực tế vào Kinh nghiệm hoặc Dự án.",
                estimated_gain=residual_gain,
                current_subscore=sub.skills_coverage,
                target_subscore=100.0,
            ))

    if sub.title_match is not None and sub.title_match < 100.0 and role:
        w = eff_weights.get("title_match", 0.0)
        gain = round((100.0 - sub.title_match) * w, 1)
        gains["title_match"] = gain
        items.append(ScoreImprovementItem(
            category="Khớp chức danh",
            title="Đồng bộ chức danh mục tiêu ở Headline",
            detail=f"Đưa chức danh '{role}' vào dòng tiêu đề ngay dưới tên (Headline) để tối đa hóa điểm chức danh.",
            estimated_gain=gain,
            current_subscore=sub.title_match,
            target_subscore=100.0,
        ))

    if missing_sections and sub.section_completeness is not None and sub.section_completeness < 100.0:
        w = eff_weights.get("section_completeness", 0.0)
        gain = round((100.0 - sub.section_completeness) * w, 1)
        gains["section_completeness"] = gain
        items.append(ScoreImprovementItem(
            category="Đầy đủ cấu trúc",
            title=f"Bổ sung {len(missing_sections)} mục CV còn thiếu",
            detail=f"Các mục còn thiếu: {', '.join(missing_sections)}.",
            estimated_gain=gain,
            current_subscore=sub.section_completeness,
            target_subscore=100.0,
        ))

    if sub.date_consistency is not None and sub.date_consistency < 100.0:
        w = eff_weights.get("date_consistency", 0.0)
        gain = round((100.0 - sub.date_consistency) * w, 1)
        gains["date_consistency"] = gain
        items.append(ScoreImprovementItem(
            category="Đồng nhất ngày tháng",
            title="Chuẩn hóa một định dạng ngày tháng duy nhất",
            detail="Dùng thống nhất 1 kiểu (ví dụ MM/YYYY - MM/YYYY hoặc MMM YYYY - MMM YYYY) cho toàn bộ Kinh nghiệm, Dự án, Học vấn.",
            estimated_gain=gain,
            current_subscore=sub.date_consistency,
            target_subscore=100.0,
        ))

    if sub.writing_quality is not None and sub.writing_quality < 100.0:
        w = eff_weights.get("writing_quality", 0.0)
        writing_total_gain = round((100.0 - sub.writing_quality) * w, 1)
        quant_ratio = writing.quantified_bullets / max(1, writing.total_bullets)
        lack_metrics_penalty = max(0.0, (0.50 - quant_ratio) * 70.0) if quant_ratio < 0.50 else 0.0
        total_lost = max(1e-6, 100.0 - sub.writing_quality)
        lack_part = min(total_lost, lack_metrics_penalty)
        has_style_or_summary = any(i.issue_type in _STYLE_SUMMARY_ISSUES for i in writing.issues)

        lack_gain = 0.0
        other_gain = 0.0
        if lack_part > 0 and has_style_or_summary:
            lack_gain = round(writing_total_gain * (lack_part / total_lost), 1)
            other_gain = round(writing_total_gain - lack_gain, 1)
        elif lack_part > 0:
            lack_gain = writing_total_gain
        else:
            other_gain = writing_total_gain

        if lack_gain > 0.0:
            gains["lack_metrics"] = lack_gain
            items.append(ScoreImprovementItem(
                category="Hành văn & Số liệu",
                title="Bổ sung số liệu định lượng cho câu mô tả",
                detail=(
                    f"Hiện mới có {writing.quantified_bullets}/{writing.total_bullets} câu có số liệu "
                    "(mục tiêu >= 50%); bổ sung % cải thiện, quy mô người dùng, tốc độ hoặc khối lượng xử lý."
                ),
                estimated_gain=lack_gain,
                current_subscore=sub.writing_quality,
                target_subscore=round(min(100.0, sub.writing_quality + lack_part), 1),
            ))
        if other_gain > 0.0:
            gains["style_summary"] = other_gain
            items.append(ScoreImprovementItem(
                category="Hành văn & Số liệu",
                title="Khắc phục lỗi hành văn & tóm tắt",
                detail="Thay mở đầu thụ động bằng động từ hành động mạnh, bỏ đại từ ngôi thứ nhất và gắn Tóm tắt sát JD.",
                estimated_gain=other_gain,
                current_subscore=sub.writing_quality,
                target_subscore=round(min(100.0, sub.writing_quality + max(0.0, total_lost - lack_part)), 1),
            ))

    if unlisted_evidence:
        items.append(ScoreImprovementItem(
            category="Độ phủ kỹ năng",
            title=f"Ghi bổ sung {len(unlisted_evidence)} kỹ năng thực chiến vào mục Skills",
            detail=f"Bạn đã làm [{', '.join(unlisted_evidence[:5])}] trong Kinh nghiệm/Dự án nhưng quên liệt kê ở mục Skills.",
            estimated_gain=0.0,
            current_subscore=sub.skills_coverage,
            target_subscore=sub.skills_coverage,
        ))

    items.sort(key=lambda item: (-item.estimated_gain, item.category))
    return items, gains


def _gain_prefix(gain: Optional[float]) -> str:
    if gain is not None and gain >= 0.1:
        return f"[+{gain:.1f} điểm] "
    return ""


def _build_recommendations(
    sub: ATSSubScores,
    role: str,
    missing_kw: List[str],
    missing_req: List[str],
    unverified: List[str],
    unlisted_evidence: List[str],
    missing_sections: List[str],
    writing: WritingQualityReport,
    gains: Dict[str, float],
) -> List[str]:
    """Tổng hợp các khuyến nghị sửa CV cụ thể kèm dự báo mức tăng điểm ATS."""
    tips: List[str] = []

    if sub.title_match is not None and sub.title_match < 100.0 and role:
        tips.append(
            f"{_gain_prefix(gains.get('title_match'))}"
            f"Đưa chính xác chức danh mục tiêu '{role}' vào dòng tiêu đề (Headline) hoặc đoạn tóm tắt đầu CV để vượt qua bộ lọc chức danh của ATS."
        )

    if missing_req:
        tips.append(
            f"{_gain_prefix(gains.get('missing_req'))}"
            f"Bổ sung hoặc làm nổi bật các kỹ năng bắt buộc còn thiếu theo JD: {', '.join(missing_req[:6])}."
        )

    if missing_kw and sub.keyword_match is not None and sub.keyword_match < 100.0:
        tips.append(
            f"{_gain_prefix(gains.get('missing_kw'))}"
            f"Tăng tỷ lệ khớp từ khóa JD bằng cách lồng ghép tự nhiên các từ khóa còn thiếu: {', '.join(missing_kw[:6])}."
        )

    if unverified:
        tips.append(
            f"{_gain_prefix(gains.get('unverified'))}"
            f"Cảnh báo Keyword Stuffing: Các kỹ năng [{', '.join(unverified[:5])}] mới chỉ liệt kê ở mục Skills mà chưa có ví dụ sử dụng trong Kinh nghiệm hoặc Dự án."
        )

    if unlisted_evidence:
        tips.append(
            f"Phát hiện {len(unlisted_evidence)} kỹ năng bạn đã làm trong Kinh nghiệm/Dự án nhưng quên ghi ở mục Skills: {', '.join(unlisted_evidence[:5])}."
        )

    if missing_sections:
        tips.append(
            f"{_gain_prefix(gains.get('section_completeness'))}"
            f"Bổ sung các phần còn thiếu của CV: {', '.join(missing_sections)}."
        )

    if sub.date_consistency is not None and sub.date_consistency < 100.0:
        tips.append(
            f"{_gain_prefix(gains.get('date_consistency'))}"
            "Thống nhất một định dạng ngày tháng duy nhất xuyên suốt CV (ví dụ 01/2023 - 06/2024 hoặc Jan 2023 - Jun 2024) để ATS tính đúng số năm kinh nghiệm."
        )

    if writing.total_bullets > 0 and (writing.quantified_bullets / writing.total_bullets) < 0.50:
        tips.append(
            f"{_gain_prefix(gains.get('lack_metrics'))}"
            f"Mới có {writing.quantified_bullets}/{writing.total_bullets} câu mô tả có số liệu định lượng (mục tiêu >= 50%); "
            "hãy bổ sung chỉ số cụ thể (%, số lượng, thời gian, doanh thu) để tăng độ thuyết phục."
        )

    if gains.get("style_summary", 0.0) >= 0.1:
        tips.append(
            f"{_gain_prefix(gains.get('style_summary'))}"
            "Khắc phục lỗi hành văn/tóm tắt (mở đầu bằng động từ hành động mạnh, bỏ đại từ ngôi thứ nhất, gắn Tóm tắt với JD)."
        )

    if not tips:
        tips.append("CV đã bám sát các yêu cầu cốt lõi của JD; hãy tinh chỉnh lại câu chữ cho thật súc tích trước khi ứng tuyển.")
    return tips


def _weighted_avg(pairs: List[Tuple[Optional[float], float]]) -> Optional[float]:
    valid = [(val, w) for val, w in pairs if val is not None and w > 0]
    if not valid:
        return None
    total_w = sum(w for _, w in valid)
    return round(sum(val * w for val, w in valid) / total_w, 1)


def compute_breakdown_scores(
    sub: ATSSubScores,
    writing: Optional[WritingQualityReport] = None,
) -> BreakdownScores:
    """Tổng hợp 6 trụ cột thành 3 nhóm điểm thành phần: Khớp JD, ATS và Nội dung."""
    jd_match = _weighted_avg([
        (sub.keyword_match, ATS_WEIGHTS["keyword_match"]),
        (sub.skills_coverage, ATS_WEIGHTS["skills_coverage"]),
        (sub.title_match, ATS_WEIGHTS["title_match"]),
    ])
    ats_compat = _weighted_avg([
        (sub.section_completeness, ATS_WEIGHTS["section_completeness"]),
        (sub.date_consistency, ATS_WEIGHTS["date_consistency"]),
    ])
    content = sub.writing_quality
    if content is None and writing is not None and writing.total_bullets > 0:
        content = round(float(writing.score), 1)
    return BreakdownScores(
        ats_score=ats_compat,
        content_score=content,
        jd_match_score=jd_match,
    )


def evaluate_ats(resume: ParsedResume, jd: JobRequirements) -> ATSScoreResult:
    """Chấm điểm ATS toàn diện theo 6 thành phần chuẩn Resume Matcher + Hành văn."""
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
    missing_sections = get_missing_sections(resume)
    section_score = round(((5 - len(missing_sections)) / 5.0) * 100.0, 1)
    date_score = score_date_consistency(resume)
    writing_report = evaluate_writing_quality(resume, jd=jd, alias_map=alias_map)
    writing_subscore = writing_report.score if writing_report.total_bullets > 0 else None

    sub_dict: Dict[str, Optional[float]] = {
        "keyword_match": kw_score,
        "skills_coverage": skill_score,
        "title_match": title_score,
        "section_completeness": section_score,
        "date_consistency": date_score,
        "writing_quality": writing_subscore,
    }
    scorable = {k: v for k, v in sub_dict.items() if v is not None}
    total_weight = sum(ATS_WEIGHTS[k] for k in scorable)
    eff_weights = {k: (ATS_WEIGHTS[k] / total_weight) for k in scorable} if total_weight > 0 else {}
    overall = (
        round(sum(val * eff_weights[k] for k, val in scorable.items()), 1)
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
    breakdown = compute_breakdown_scores(sub_scores, writing_report)
    role_norm = _norm_space(jd.role)
    score_improvements, gains = _build_score_improvements(
        sub=sub_scores,
        eff_weights=eff_weights,
        jd=jd,
        role=role_norm,
        matched_kw_count=len(matched_kw),
        missing_kw=missing_kw,
        missing_req=missing_req,
        missing_pref=missing_pref,
        unverified=unverified,
        unlisted_evidence=unlisted_evidence,
        missing_sections=missing_sections,
        writing=writing_report,
    )
    recommendations = _build_recommendations(
        sub=sub_scores,
        role=role_norm,
        missing_kw=missing_kw,
        missing_req=missing_req,
        unverified=unverified,
        unlisted_evidence=unlisted_evidence,
        missing_sections=missing_sections,
        writing=writing_report,
        gains=gains,
    )

    return ATSScoreResult(
        overall_score=overall,
        match_level=match_level,
        sub_scores=sub_scores,
        breakdown=breakdown,
        matched_keywords=matched_kw,
        missing_keywords=missing_kw,
        matched_required_skills=matched_req,
        missing_required_skills=missing_req,
        missing_preferred_skills=missing_pref,
        unverified_skills=unverified,
        unlisted_evidence_skills=unlisted_evidence,
        recommendations=recommendations,
        score_improvements=score_improvements,
        writing_quality=writing_report,
    )
