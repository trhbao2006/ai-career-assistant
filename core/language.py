"""Nhận diện ngôn ngữ CV (Tiếng Việt / Tiếng Anh) và kiểm tra lệch ngôn ngữ khi chỉnh sửa."""

import re
from typing import List, Optional

from core.schemas import ParsedResume

_VI_DIACRITIC_RE = re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]",
    re.IGNORECASE,
)
_VI_PLACEHOLDER_RE = re.compile(r"\[[^\]]*(?:điền|dien)\s+(?:số|so)[^\]]*\]", re.IGNORECASE)
_EN_PLACEHOLDER_RE = re.compile(
    r"\[[^\]]*(?:add|insert|fill|enter|specify)\s+(?:metric|number|figure|value|stat|kpi)[^\]]*\]",
    re.IGNORECASE,
)

# Các từ tiếng Việt đặc trưng (cả không dấu lẫn bỏ dấu) không trùng từ vựng tiếng Anh thông dụng
_VI_WORD_TOKENS = frozenset({
    "va", "voi", "cho", "trong", "cua", "cac", "duoc", "xay", "dung",
    "phat", "trien", "thong", "quan", "ly", "tham", "gia", "ho", "tro",
    "toi", "nguoi", "cong", "ty", "kinh", "nghiem", "chuc", "nang",
    "tai", "lieu", "kiem", "thu", "ung", "tim", "moi", "truong",
    "hoc", "hoi", "them", "bang", "phuc", "vu", "giam", "tang",
    "thoi", "gian", "phan", "viet", "bai", "bao", "cao", "khach",
    "hang", "don", "kho", "nhom", "thiet", "ke", "khai", "van",
    "hanh", "noi", "bo", "chuyen", "mon", "thuc", "te", "viec",
    "nam", "vung", "duy", "lap", "trinh", "huong", "doi", "tuong",
    "tot", "nghiep", "uu", "hieu", "qua", "giup", "nhu", "cau",
})

# Các từ tiếng Anh phổ biến trong văn bản CV (tránh các thuật ngữ công nghệ dùng chung trong CV Việt)
_EN_WORD_TOKENS = frozenset({
    "the", "and", "with", "for", "from", "that", "this", "into",
    "in", "of", "to", "by", "across", "through", "using", "based",
    "including", "within", "between", "under", "over", "about",
    "their", "your", "our", "experienced", "experience", "knowledge",
    "eager", "learn", "contribute", "projects", "project",
    "developing", "developed", "develop", "building", "built", "build",
    "designed", "designing", "implemented", "implementing",
    "managed", "managing", "created", "creating", "improved", "improving",
    "reduced", "reducing", "increased", "increasing", "worked", "working",
    "collaborated", "collaborating", "maintained", "maintaining",
    "optimized", "optimizing", "deployed", "deploying",
    "automated", "automating", "delivered", "delivering",
    "achieved", "achieving", "responsible", "assisted", "helped", "led",
    "strong", "basic", "advanced", "interfaces", "databases",
    "applications", "systems", "services", "solutions", "features",
    "performance", "efficiency", "reliability", "users", "customers",
    "team", "members", "student", "graduate", "seeking", "looking",
    "passionate", "skills", "summary", "education", "work",
    "years", "months", "real", "world",
})


def detect_text_language(text: str) -> Optional[str]:
    """Trả về 'vi', 'en' hoặc None nếu chuỗi quá ngắn / trung tính."""
    tokens = re.findall(r"[^\W\d_]+", (text or "").casefold())
    if len(tokens) < 3:
        return None

    vi_diacritic_words = sum(1 for t in tokens if _VI_DIACRITIC_RE.search(t))
    vi_hits = sum(1 for t in tokens if t in _VI_WORD_TOKENS)
    en_hits = sum(1 for t in tokens if t in _EN_WORD_TOKENS)

    vi_score = vi_diacritic_words * 2 + vi_hits
    en_score = en_hits

    if vi_score > en_score and vi_score >= 2:
        return "vi"
    if en_score > vi_score and en_score >= 2:
        return "en"
    if vi_diacritic_words >= 1 and en_score == 0:
        return "vi"
    return None


def detect_resume_language(resume: ParsedResume) -> str:
    """Xác định ngôn ngữ chính của CV từ nội dung câu văn, bỏ qua tên riêng/địa danh/trường."""
    primary_parts: List[str] = []
    if (resume.summary or "").strip():
        primary_parts.append(resume.summary.strip())
    for exp in resume.experience:
        for bullet in exp.bullets:
            if (bullet or "").strip():
                primary_parts.append(bullet.strip())
    for proj in resume.projects:
        for bullet in proj.bullets:
            if (bullet or "").strip():
                primary_parts.append(bullet.strip())

    primary_lang = detect_text_language("\n".join(primary_parts))
    if primary_lang in ("en", "vi"):
        return primary_lang

    secondary_parts: List[str] = []
    if (resume.personal_info.headline or "").strip():
        secondary_parts.append(resume.personal_info.headline.strip())
    for exp in resume.experience:
        if (exp.title or "").strip():
            secondary_parts.append(exp.title.strip())
    for proj in resume.projects:
        if (proj.role or "").strip():
            secondary_parts.append(proj.role.strip())
    for edu in resume.education:
        if (edu.degree or "").strip():
            secondary_parts.append(edu.degree.strip())
        if (edu.details or "").strip():
            secondary_parts.append(edu.details.strip())

    secondary_lang = detect_text_language("\n".join(secondary_parts))
    if secondary_lang in ("en", "vi"):
        return secondary_lang
    return "vi"


def is_language_mismatch(cv_lang: str, text: str) -> bool:
    """Kiểm tra văn bản thay thế có bị lệch so với ngôn ngữ gốc của CV hay không."""
    if cv_lang == "en":
        return bool(_VI_PLACEHOLDER_RE.search(text or "")) or detect_text_language(text) == "vi"
    if cv_lang == "vi":
        return bool(_EN_PLACEHOLDER_RE.search(text or "")) or detect_text_language(text) == "en"
    return False


def language_display_name(lang: str) -> str:
    """Tên hiển thị tiếng Việt của ngôn ngữ CV."""
    return "Tiếng Anh" if lang == "en" else "Tiếng Việt"


def placeholder_hint_for_language(lang: str) -> str:
    """Mẫu thẻ placeholder đúng ngôn ngữ của CV."""
    return "[add metric: ...]" if lang == "en" else "[điền số liệu: ...]"
