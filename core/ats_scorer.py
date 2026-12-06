import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from config.taxonomies import get_domain_config, normalize_domain_name
from core.skills_extractor import extract_skills, extract_transferable_skills

KNOWN_DETECTED_DOMAINS = {
    "it", "economics", "healthcare", "education",
    "engineering", "design_media", "hr_admin", "other",
}


@dataclass
class ATSScoreResult:
    total_score: float                      # Tổng điểm thang 100
    match_level: str                        # Phân loại mức độ sẵn sàng hoặc phù hợp
    breakdown: Dict[str, float]             # Điểm chi tiết từng trụ cột
    missing_skills: Dict[str, List[str]]    # Các kỹ năng quan trọng còn thiếu (Skill Gap)
    unlisted_project_skills: List[str]      # Kỹ năng có dùng nhưng quên ghi vào Skills
    actionable_feedback: List[str]          # Các lời khuyên sửa CV cụ thể
    domain: str = "it"                      # Thang đánh giá mục tiêu
    detected_domain: str = "it"             # Ngành nhận diện thực tế của CV
    is_cross_domain: bool = False           # Cờ nhận diện CV trái ngành
    foundation_score: float = 0.0           # Điểm Nền tảng CV (Cấu trúc /20 + Tác động /25)
    it_readiness_score: float = 0.0         # Điểm Sẵn sàng CNTT (Kỹ năng /40 + Trình bày /15)
    origin_domain_skills: Optional[Dict[str, List[str]]] = None
    transferable_skills: Optional[List[str]] = None
    used_experience_fallback: bool = False
    project_source: str = "projects"

    @property
    def unlisted_Project_skills(self) -> List[str]:
        """Tương thích ngược với định dạng cũ."""
        return self.unlisted_project_skills


_PLACEHOLDER_PROJECT_TEXTS = {
    "n/a", "n a", "na", "none", "null", "updating", "tbd",
    "không có", "chưa có", "updating...", "-",
}


def _has_meaningful_projects(proj_text: str) -> bool:
    """Kiểm tra mục Projects có nội dung thực chất hay chỉ là placeholder/quá ngắn."""
    raw_lower = (proj_text or "").strip().lower()
    if not raw_lower or raw_lower in _PLACEHOLDER_PROJECT_TEXTS:
        return False

    cleaned = re.sub(r"[\s\-_•*:.,|/]+", " ", raw_lower).strip()
    if not cleaned or cleaned in _PLACEHOLDER_PROJECT_TEXTS:
        return False

    if len(cleaned) < 20 and len(cleaned.split()) < 4:
        return False
    return True


def resolve_project_evidence(sections: Dict[str, str]) -> Tuple[str, str, bool]:
    """
    Xác định văn bản bằng chứng dự án/thực chiến từ `projects` và `experience`.
    Nếu mục `projects` trống hoặc chỉ là placeholder, tự động fallback sang `experience`.
    """
    proj_text = (sections.get("projects") or "").strip()
    exp_text = (sections.get("experience") or "").strip()

    proj_clean = re.sub(r"[\s\-_•*:.,|/]+", " ", proj_text.lower()).strip()
    is_placeholder = (
        not proj_text
        or proj_text.lower() in _PLACEHOLDER_PROJECT_TEXTS
        or proj_clean in _PLACEHOLDER_PROJECT_TEXTS
    )

    if _has_meaningful_projects(proj_text):
        if exp_text:
            return f"{exp_text}\n{proj_text}", "projects_and_experience", False
        return proj_text, "projects", False

    if exp_text:
        return exp_text, "experience_fallback", True

    if proj_text and not is_placeholder:
        return proj_text, "projects", False

    return "", "none", False


def extract_domain_terms(text: str, domain: str = "it") -> List[str]:
    """Trích xuất thuật ngữ chuyên môn theo đúng nhóm ngành."""
    terms = get_domain_config(domain).domain_terms
    if not terms or not text:
        return []
    text_lower = text.lower()
    found = []
    for term in terms:
        escaped = re.escape(term)
        pattern = rf"(?<![a-zA-Z0-9_]){escaped}(?![a-zA-Z0-9_])"
        if re.search(pattern, text_lower):
            found.append(term)
    return found


PLACEHOLDER_URL_PATTERNS = [
    r"github\.com/(?:your-?username|your-?name|username|example|user|account|abc)\b",
    r"gitlab\.com/(?:your-?username|your-?name|username|example)\b",
    r"linkedin\.com/in/(?:your-?name|username|example|abc)\b",
]

ANONYMIZED_LINK_PATTERNS = [
    r"\[(?:github|portfolio|linkedin|link)[^\]]*\]",
    r"\b(?:your_github|link_github|your_linkedin)\b",
]


def check_profile_link(text: str) -> Tuple[float, Optional[str]]:
    """Kiểm tra liên kết GitHub/GitLab/LinkedIn (tối đa 5 điểm)."""
    url_matches = re.findall(
        r"(?:https?://)?(?:www\.)?((?:github\.com|gitlab\.com|linkedin\.com)/[a-zA-Z0-9_\-\./]+)",
        text,
        re.IGNORECASE,
    )

    anon_matches = []
    for p in ANONYMIZED_LINK_PATTERNS:
        anon_matches.extend(re.findall(p, text, re.IGNORECASE))

    if not url_matches and not anon_matches:
        return 0.0, "Nên bổ sung link GitHub hoặc LinkedIn vào phần thông tin liên hệ để nhà tuyển dụng kiểm chứng."

    if url_matches:
        for url in url_matches:
            is_placeholder = any(re.search(p, url, re.IGNORECASE) for p in PLACEHOLDER_URL_PATTERNS)
            if is_placeholder:
                return 2.5, f"Phát hiện đường dẫn dạng mẫu (placeholder): '{url}'. Vui lòng thay bằng liên kết thật của bạn."

            full_url = url if url.startswith(("http://", "https://")) else f"https://{url}"
            try:
                req = urllib.request.Request(
                    full_url,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                    method="HEAD",
                )
                with urllib.request.urlopen(req, timeout=1.2) as resp:
                    if resp.status == 200:
                        return 5.0, None
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return 1.0, f"Đường dẫn [{url}] trả về mã lỗi 404 (Link chết hoặc Private). Hãy kiểm tra lại!"
                return 5.0, None
            except Exception:
                return 5.0, None

        return 5.0, None

    if anon_matches:
        return 3.5, f"Nhận diện liên kết dạng ẩn danh trong CV mẫu: '{anon_matches[0]}'. Nhớ điền link thật khi ứng tuyển."

    return 0.0, "Nên bổ sung link GitHub hoặc LinkedIn vào phần thông tin liên hệ."


# =========================================================================
# TRỤ CỘT 1: ĐỘ HOÀN THIỆN CẤU TRÚC CV (Tối đa 20 điểm)
# =========================================================================
def score_section_completeness(sections: Dict[str, str]) -> Tuple[float, List[str]]:
    score = 0.0
    feedback = []

    if sections.get("contact", "").strip():
        score += 5.0
    else:
        feedback.append("Thiếu thông tin liên hệ (Email, SĐT) ở đầu CV.")

    if sections.get("education", "").strip():
        score += 5.0
    else:
        feedback.append("Thiếu mục Học vấn (Education).")

    if sections.get("skills", "").strip():
        score += 5.0
    else:
        feedback.append("Thiếu mục Kỹ năng (Skills) tách biệt - ATS sẽ khó quét từ khóa.")

    has_exp = bool(sections.get("experience", "").strip())
    has_proj = bool(sections.get("projects", "").strip())
    if has_exp or has_proj:
        score += 5.0
    else:
        feedback.append("Thiếu mục Kinh nghiệm (Experience) hoặc Dự án (Projects).")

    return score, feedback


# =========================================================================
# TRỤ CỘT 2: ĐỘ PHỦ KỸ NĂNG & CHỐNG KEYWORD STUFFING (Tối đa 40 điểm)
# =========================================================================
def score_skill_coverage(
    all_found_skills: Dict[str, List[str]],
    jd_text: Optional[str] = None,
    project_skills: Optional[Dict[str, List[str]]] = None,
    domain: str = "it",
) -> Tuple[float, Dict[str, List[str]], List[str]]:
    domain_key = normalize_domain_name(domain)
    cfg = get_domain_config(domain_key)

    weights = cfg.weights
    core_reqs = cfg.core_skills
    target_counts = cfg.target_counts

    jd_skills = extract_skills(jd_text, domain=domain_key) if jd_text else {}
    jd_total_skills = sum(len(skills) for skills in jd_skills.values()) if jd_skills else 0
    use_jd_mode = bool(jd_text and jd_total_skills >= 2)

    score = 0.0
    missing_skills: Dict[str, List[str]] = {}
    feedback = []

    if jd_text and not use_jd_mode:
        feedback.append(
            f"Văn bản JD cung cấp chỉ nhận diện được {jd_total_skills} kỹ năng thuộc nhóm [{domain_key}]. "
            f"Hệ thống tự động đối chiếu theo tiêu chuẩn ngành {domain_key.upper()} để đảm bảo khách quan."
        )

    for category, weight in weights.items():
        found_set = set(all_found_skills.get(category, []))
        proj_set = set(project_skills.get(category, [])) if project_skills else None

        # Chống Keyword Stuffing: đối chiếu ngược kỹ năng với Projects/Experience
        if proj_set is not None and found_set:
            verified_skills = [s for s in found_set if s in proj_set]
            unverified_skills = [s for s in found_set if s not in proj_set]
            n_actual = len(verified_skills) + 0.6 * len(unverified_skills)

            if len(unverified_skills) >= 2:
                feedback.append(
                    f"Cảnh báo Keyword Stuffing ở nhóm [{category}]: Các kỹ năng [{', '.join(unverified_skills)}] "
                    "chỉ liệt kê ở mục Skills mà chưa có trong mô tả Kinh nghiệm/Dự án."
                )
        else:
            n_actual = float(len(found_set))

        if use_jd_mode and jd_skills.get(category):
            target_set = set(jd_skills[category])
            expected_num = max(len(target_set), 1)
            missing = sorted(list(target_set - found_set))
            if missing:
                missing_skills[category] = missing
        else:
            target_set = set(core_reqs.get(category, []))
            if target_set:
                expected_num = min(len(target_set), target_counts.get(category, 2))
                missing = sorted(list(target_set - found_set))
                if missing and len(found_set) < expected_num:
                    missing_skills[category] = missing
            else:
                expected_num = 0

        ratio = min(n_actual / max(expected_num, 1), 1.0) if expected_num > 0 else 1.0
        score += 40.0 * weight * ratio

        if expected_num > 0 and ratio < 0.5:
            feedback.append(
                f"Nhóm kỹ năng [{category}] đang thiếu hụt cho hướng {domain_key.upper()} "
                f"(Mới có {len(found_set)}/{expected_num} kỹ năng kỳ vọng)."
            )

    return round(score, 1), missing_skills, feedback


# =========================================================================
# TRỤ CỘT 3: CHIỀU SÂU, ACTION VERBS & SỐ LIỆU (Tối đa 25 điểm)
# Hỗ trợ Fallback Projects -> Experience và từ điển ngành gốc khi trái ngành
# =========================================================================
def score_impact_and_metrics(
    sections: Dict[str, str],
    domain: str = "it",
    origin_domain: Optional[str] = None,
) -> Tuple[float, List[str]]:
    domain_key = normalize_domain_name(domain)
    origin_key = normalize_domain_name(origin_domain) if origin_domain else domain_key
    cfg = get_domain_config(domain_key)
    origin_cfg = get_domain_config(origin_key) if origin_key != domain_key else cfg

    exp_proj_text, _, _ = resolve_project_evidence(sections)
    if not exp_proj_text:
        return 0.0, ["Mục Dự án/Kinh nghiệm chưa có nội dung. Đây là phần quan trọng nhất để đánh giá năng lực."]

    score = 0.0
    feedback = []

    desc_lines = [line.strip() for line in exp_proj_text.splitlines() if len(line.strip()) > 15]
    char_len = len(exp_proj_text)

    if origin_key != domain_key:
        # Kết hợp từ điển ngành gốc và ngành đích để chấm công bằng cột Nền tảng CV
        domain_terms = list(dict.fromkeys(
            extract_domain_terms(exp_proj_text, domain=origin_key)
            + extract_domain_terms(exp_proj_text, domain=domain_key)
        ))
        has_domain_terms_dict = bool(origin_cfg.domain_terms)
        term_domain = origin_key
        action_verbs = list(dict.fromkeys(cfg.action_verbs + origin_cfg.action_verbs))
    else:
        domain_terms = extract_domain_terms(exp_proj_text, domain=domain_key)
        has_domain_terms_dict = bool(cfg.domain_terms)
        term_domain = domain_key
        action_verbs = cfg.action_verbs

    # 1. Chiều sâu chuyên môn (10 điểm)
    is_detailed = len(desc_lines) >= 4 or char_len >= 300
    is_medium = len(desc_lines) >= 2 or char_len >= 120

    if not has_domain_terms_dict:
        score += 10.0 if is_detailed else (7.0 if is_medium else 3.0)
    elif is_detailed and len(domain_terms) >= 2:
        score += 10.0
    elif is_detailed and len(domain_terms) == 1:
        score += 8.5
        feedback.append(f"Mô tả có độ dài tốt nhưng nên bổ sung thêm thuật ngữ chuyên môn ngành {term_domain.upper()}.")
    elif is_detailed and len(domain_terms) == 0:
        score += 5.0
        if term_domain == "it":
            feedback.append(
                "Cảnh báo nội dung sáo rỗng: Mô tả kinh nghiệm/dự án thiếu thuật ngữ chuyên môn CNTT "
                "(API, Database, Docker, Testing, Hệ thống...)."
            )
        else:
            feedback.append(
                f"Cảnh báo nội dung chung chung: Mô tả kinh nghiệm thiếu từ khóa chuyên môn ngành {term_domain.upper()}."
            )
    elif is_medium and len(domain_terms) >= 1:
        score += 7.0
        feedback.append("Nên mô tả chi tiết hơn các thành tựu/đầu việc cụ thể (bổ sung thêm 2-3 gạch đầu dòng).")
    elif is_medium:
        score += 5.0
        feedback.append("Mô tả kinh nghiệm/dự án còn ngắn và thiếu thuật ngữ chuyên môn.")
    else:
        score += 3.0
        feedback.append("Nội dung mô tả còn sơ sài, cần viết rõ nhiệm vụ và kết quả đạt được.")

    # 2. Động từ hành động (8 điểm)
    text_lower = exp_proj_text.lower()
    matched_verbs = [v for v in action_verbs if v in text_lower]

    if len(matched_verbs) >= 3:
        score += 8.0
    elif len(matched_verbs) >= 1:
        score += 5.0
        feedback.append("Nên dùng thêm các động từ hành động mạnh (Thiết kế, Tối ưu, Triển khai, Led, Improved...) ở đầu mỗi ý.")
    else:
        score += 2.0
        feedback.append("Cách viết mô tả còn thụ động, nên mở đầu mỗi gạch đầu dòng bằng động từ hành động.")

    # 3. Số liệu định lượng (7 điểm) - hỗ trợ chỉ số kỹ thuật, kinh doanh, y tế, giáo dục
    metrics_pattern = re.compile(
        r"(\$\s?\d+(?:[.,]\d+)*[kKmMbB]?\+?|"
        r"\d+(?:[.,]\d+)*\+?\s*(?:%|ms|s\b|giây|request|req|rps|tps|users|người dùng|"
        r"bản ghi|records|apis|endpoints|tables|clients|customers|patients|students|hours|projects|"
        r"khách hàng|học viên|học sinh|bệnh nhân|triệu|tỷ|x\b|"
        r"members|thành viên|nhân sự|đơn hàng|orders|tickets|systems|hệ thống|"
        r"dự án|sản phẩm|products|vnd|vnđ|usd|uptime|sla)|"
        r"(?:uptime|sla)\s*:?\s*\d+(?:[.,]\d+)*%?|"
        r"giảm\s+\d+|tăng\s+\d+|rút ngắn|tối ưu\s+\d+|"
        r"increased\s+\w+\s+by\s+\d+|reduced\s+\w+\s+by\s+\d+)",
        re.IGNORECASE,
    )
    metric_count = len(metrics_pattern.findall(exp_proj_text))

    if metric_count >= 2:
        score += 7.0
    elif metric_count == 1:
        score += 5.0
        feedback.append(f"Đã có {metric_count} số liệu định lượng. Nên bổ sung thêm 1-2 chỉ số kết quả nữa để CV nổi bật hơn.")
    else:
        score += 2.0
        feedback.append("Nên bổ sung số liệu đo lường cụ thể (%, doanh thu, số lượng người dùng/khách hàng/học viên, thời gian xử lý).")

    return round(score, 1), feedback


# =========================================================================
# TRỤ CỘT 4: TRÌNH BÀY, LIÊN KẾT & TÍNH NHẤT QUÁN (Tối đa 15 điểm)
# =========================================================================
def score_presentation_and_consistency(
    sections: Dict[str, str],
    explicit_skills: Dict[str, List[str]],
    implicit_skills: Dict[str, List[str]],
    domain: str = "it",
    is_cross_domain: bool = False,
) -> Tuple[float, List[str], List[str]]:
    domain_key = normalize_domain_name(domain)
    cfg = get_domain_config(domain_key)

    score = 0.0
    feedback = []

    search_text = "\n".join([
        sections.get("contact", ""),
        sections.get("summary", ""),
        sections.get("projects", ""),
        sections.get("experience", ""),
    ])

    # 1. Kiểm tra liên kết (5 điểm)
    if cfg.is_tech_heavy and not is_cross_domain:
        link_score, link_fb = check_profile_link(search_text)
        score += link_score
        if link_fb:
            feedback.append(link_fb)
    else:
        # Không bắt buộc GitHub khi đánh giá ngành ngoài IT hoặc CV trái ngành
        has_profile = bool(re.search(r"linkedin\.com/|github\.com/|gitlab\.com/|portfolio", search_text, re.I))
        has_email_or_phone = bool(re.search(r"@|\d{8,}", sections.get("contact", "")))
        if has_profile:
            score += 5.0
        elif has_email_or_phone:
            score += 4.0
            if is_cross_domain:
                feedback.append("Nên bổ sung liên kết LinkedIn, Portfolio hoặc GitHub nếu có dự án chuyển ngành sang CNTT.")
            else:
                feedback.append("Nên bổ sung thêm liên kết LinkedIn hoặc Portfolio chuyên môn (nếu có).")
        else:
            score += 1.0
            feedback.append("Nên bổ sung đầy đủ thông tin liên hệ hoặc LinkedIn ở đầu CV.")

    # 2. Tính nhất quán giữa Skills (Explicit) và Experience/Projects (Implicit) (10 điểm)
    unlisted = []
    for sk_list in implicit_skills.values():
        unlisted.extend(sk_list)

    explicit_total = sum(len(v) for v in explicit_skills.values())

    if explicit_total > 0 and len(unlisted) == 0:
        score += 10.0
    elif explicit_total > 0 and len(unlisted) > 0:
        score += 6.0
        feedback.append(
            f"Phát hiện {len(unlisted)} kỹ năng có dùng trong Kinh nghiệm/Dự án nhưng quên ghi ở mục Skills: {', '.join(unlisted[:5])}."
        )
    elif is_cross_domain:
        score += 2.0
        feedback.append(
            "CV chưa ghi nhận kỹ năng CNTT trong mục Kỹ năng (Skills); "
            "nên bổ sung kỹ năng công cụ hoặc kỹ năng chuyển đổi phù hợp vị trí mục tiêu."
        )
    else:
        score += 2.0
        feedback.append("Toàn bộ kỹ năng đang nằm rải rác trong bài viết, cần gom lên mục Kỹ năng (Skills).")

    return round(score, 1), unlisted, feedback


# =========================================================================
# HÀM ĐIỀU PHỐI CHÍNH (MAIN ATS ORCHESTRATOR)
# =========================================================================
def evaluate_cv_ats(
    sections: Dict[str, str],
    all_found_skills: Dict[str, List[str]],
    explicit_skills: Dict[str, List[str]],
    implicit_skills: Dict[str, List[str]],
    jd_text: Optional[str] = None,
    project_skills: Optional[Dict[str, List[str]]] = None,
    domain: str = "it",
    detected_domain: Optional[str] = None,
    origin_domain_skills: Optional[Dict[str, List[str]]] = None,
) -> ATSScoreResult:
    domain_key = normalize_domain_name(domain)
    raw_detected = (detected_domain or domain_key).strip().lower()
    detected_label = raw_detected if raw_detected in KNOWN_DETECTED_DOMAINS else normalize_domain_name(raw_detected)
    origin_norm = normalize_domain_name(detected_label)
    is_cross_domain = (domain_key == "it" and origin_norm != "it")

    full_text = "\n".join(v for v in sections.values() if v)
    if is_cross_domain and origin_domain_skills is None:
        origin_domain_skills = extract_skills(full_text, domain=origin_norm)

    evidence_text, project_source, used_exp_fallback = resolve_project_evidence(sections)
    if project_skills is None or (used_exp_fallback and not any(project_skills.values())):
        project_skills = extract_skills(evidence_text, domain=domain_key)

    s_struct, fb_struct = score_section_completeness(sections)
    s_skill, missing_skills, fb_skill = score_skill_coverage(
        all_found_skills=all_found_skills,
        jd_text=jd_text,
        project_skills=project_skills,
        domain=domain_key,
    )
    s_impact, fb_impact = score_impact_and_metrics(
        sections,
        domain=domain_key,
        origin_domain=origin_norm if is_cross_domain else None,
    )
    s_pres, unlisted_skills, fb_pres = score_presentation_and_consistency(
        sections,
        explicit_skills,
        implicit_skills,
        domain=domain_key,
        is_cross_domain=is_cross_domain,
    )

    foundation_score = round(s_struct + s_impact, 1)
    it_readiness_score = round(s_skill + s_pres, 1)
    total_score = round(foundation_score + it_readiness_score, 1)

    if is_cross_domain:
        if total_score >= 75:
            match_level = "High IT Readiness"
        elif total_score >= 50:
            match_level = "Moderate IT Readiness"
        else:
            match_level = "Early Transition (Cross-Domain)"
    elif total_score >= 80:
        match_level = "Excellent Match"
    elif total_score >= 60:
        match_level = "Good Match"
    else:
        match_level = "Low Match"

    transferable = extract_transferable_skills(full_text)

    all_feedback = fb_struct + fb_skill + fb_impact + fb_pres
    if is_cross_domain:
        all_feedback.append(
            f"Phát hiện CV thuộc nhóm ngành {detected_label.upper()} được chấm trên thang CNTT: "
            f"Nền tảng CV đạt {foundation_score}/45 và Độ sẵn sàng CNTT đạt {it_readiness_score}/55; "
            "cần kết hợp tầng AI và dữ liệu ngành để hiệu chỉnh nhận xét."
        )
    if used_exp_fallback:
        all_feedback.append(
            "Không phát hiện mục Dự án (Projects) riêng - hệ thống đã tự động dùng mục Kinh nghiệm (Experience) "
            "để chấm điểm thành tựu và đối chiếu kỹ năng thực chiến."
        )

    return ATSScoreResult(
        total_score=total_score,
        match_level=match_level,
        breakdown={
            "section_completeness": s_struct,
            "skill_coverage": s_skill,
            "impact_and_metrics": s_impact,
            "presentation_and_links": s_pres,
        },
        missing_skills=missing_skills,
        unlisted_project_skills=unlisted_skills,
        actionable_feedback=all_feedback,
        domain=domain_key,
        detected_domain=detected_label,
        is_cross_domain=is_cross_domain,
        foundation_score=foundation_score,
        it_readiness_score=it_readiness_score,
        origin_domain_skills=origin_domain_skills,
        transferable_skills=transferable,
        used_experience_fallback=used_exp_fallback,
        project_source=project_source,
    )
