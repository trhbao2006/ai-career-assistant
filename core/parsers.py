"""Tầng LLM Parser bóc tách CV Markdown và Job Description thành dữ liệu có cấu trúc."""

import hashlib
import re
from typing import Any, Callable, Dict, List, Optional

from core.llm_client import sanitize_prompt_text
from core.schemas import JobRequirements, ParsedResume, SkillAlias

CacheGetter = Callable[[str], Optional[Dict[str, Any]]]
CacheSetter = Callable[[str, str, Dict[str, Any], str], None]

MIN_JD_CHARS = 20

_RESUME_SYSTEM_PROMPT = (
    "Bạn là chuyên gia bóc tách dữ liệu hồ sơ ứng viên (CV Parser). "
    "Nhiệm vụ là đọc CV định dạng Markdown và ánh xạ trung thực sang JSON theo đúng schema.\n"
    "Quy tắc bắt buộc:\n"
    "1. Chỉ trích xuất thông tin thực sự có trong CV, tuyệt đối không tự bịa công ty, kỹ năng hay số liệu.\n"
    "2. Giữ nguyên văn mốc thời gian ở trường date_range để phục vụ kiểm tra tính đồng nhất.\n"
    "3. Tách riêng từng gạch đầu dòng công việc/dự án vào mảng bullets, giữ nguyên ngôn ngữ gốc của CV.\n"
    "4. Gom đầy đủ kỹ năng được liệt kê ở mục Skills vào trường skills."
)

_JD_SYSTEM_PROMPT = (
    "Bạn là chuyên gia phân tích mô tả công việc (JD Analyzer) cho mọi ngành nghề, hỗ trợ cả tiếng Việt và tiếng Anh.\n"
    "Quy tắc bắt buộc:\n"
    "1. Trích đúng chức danh tuyển dụng vào trường role và tên công ty (nếu có) vào company.\n"
    "2. Phân tách rõ required_skills (kỹ năng/công cụ bắt buộc) và preferred_skills (ưu tiên/điểm cộng).\n"
    "3. Liệt kê tối đa 25 cụm từ khóa cốt lõi quan trọng nhất của JD vào keywords (không viết cả câu dài).\n"
    "4. Với các kỹ năng viết tắt hoặc có tên song ngữ Anh-Việt phổ biến trong JD "
    "(ví dụ PostgreSQL -> Postgres, Phân tích dữ liệu -> Data Analysis, Excel nâng cao -> Microsoft Excel), "
    "bổ sung ánh xạ vào skill_aliases để đối chiếu công bằng."
)


def compute_text_hash(text: str) -> str:
    """Tính mã băm SHA-256 trên văn bản đã chuẩn hóa khoảng trắng để làm khóa cache."""
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _dedupe_clean_list(items: List[str], limit: Optional[int] = None) -> List[str]:
    """Loại bỏ phần tử rỗng hoặc trùng lặp không phân biệt hoa thường, giữ nguyên thứ tự."""
    seen = set()
    cleaned: List[str] = []
    for item in items:
        val = re.sub(r"\s+", " ", (item or "").strip())
        if not val:
            continue
        key = val.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(val)
        if limit is not None and len(cleaned) >= limit:
            break
    return cleaned


def parse_resume_markdown(
    markdown_text: str,
    llm_client: Any,
    cache_get: Optional[CacheGetter] = None,
    cache_set: Optional[CacheSetter] = None,
) -> ParsedResume:
    """Dùng Gemini LLM bóc tách CV Markdown thành đối tượng ParsedResume (có hỗ trợ cache)."""
    raw_md = (markdown_text or "").strip()
    if len(raw_md) < 30:
        raise ValueError("Nội dung CV Markdown quá ngắn để bóc tách cấu trúc.")

    cache_key = f"resume_v2:{compute_text_hash(raw_md)}"
    if cache_get is not None:
        cached = cache_get(cache_key)
        if cached:
            return ParsedResume.model_validate(cached)

    safe_md = sanitize_prompt_text(raw_md, max_chars=18000)
    prompt = (
        "Hãy bóc tách toàn bộ cấu trúc của CV Markdown dưới đây thành JSON chuẩn.\n\n"
        f"=== CV MARKDOWN ===\n{safe_md}\n=== HẾT CV ==="
    )
    parsed = llm_client.generate_structured(
        prompt=prompt,
        system_instruction=_RESUME_SYSTEM_PROMPT,
        response_schema=ParsedResume,
        temperature=0.05,
    )
    parsed.skills = _dedupe_clean_list(parsed.skills)
    parsed.certifications = _dedupe_clean_list(parsed.certifications)
    parsed.languages = _dedupe_clean_list(parsed.languages)

    if cache_set is not None:
        model_used = str(getattr(llm_client, "last_used_model", "") or "")
        cache_set(cache_key, "resume", parsed.model_dump(), model_used)

    return parsed


def extract_jd_requirements(
    jd_text: str,
    llm_client: Any,
    cache_get: Optional[CacheGetter] = None,
    cache_set: Optional[CacheSetter] = None,
) -> JobRequirements:
    """Dùng Gemini LLM trích xuất yêu cầu tuyển dụng từ Job Description (bắt buộc)."""
    raw_jd = (jd_text or "").strip()
    if len(raw_jd) < MIN_JD_CHARS:
        raise ValueError(
            f"Nội dung Job Description (JD) quá ngắn hoặc bị bỏ trống (cần tối thiểu {MIN_JD_CHARS} ký tự)."
        )

    cache_key = f"jd_v2:{compute_text_hash(raw_jd)}"
    if cache_get is not None:
        cached = cache_get(cache_key)
        if cached:
            return JobRequirements.model_validate(cached)

    safe_jd = sanitize_prompt_text(raw_jd, max_chars=12000)
    prompt = (
        "Hãy phân tích Job Description (JD) dưới đây và trích xuất yêu cầu tuyển dụng có cấu trúc.\n\n"
        f"=== JOB DESCRIPTION ===\n{safe_jd}\n=== HẾT JD ==="
    )
    jd_req = llm_client.generate_structured(
        prompt=prompt,
        system_instruction=_JD_SYSTEM_PROMPT,
        response_schema=JobRequirements,
        temperature=0.05,
    )
    jd_req.required_skills = _dedupe_clean_list(jd_req.required_skills)
    jd_req.preferred_skills = _dedupe_clean_list(jd_req.preferred_skills)
    jd_req.keywords = _dedupe_clean_list(jd_req.keywords, limit=25)
    jd_req.experience_requirements = _dedupe_clean_list(jd_req.experience_requirements)
    jd_req.education_requirements = _dedupe_clean_list(jd_req.education_requirements)

    cleaned_aliases: List[SkillAlias] = []
    for item in jd_req.skill_aliases:
        canonical = (item.canonical or "").strip()
        aliases = _dedupe_clean_list(item.aliases)
        if canonical and aliases:
            cleaned_aliases.append(SkillAlias(canonical=canonical, aliases=aliases))
    jd_req.skill_aliases = cleaned_aliases

    if cache_set is not None:
        model_used = str(getattr(llm_client, "last_used_model", "") or "")
        cache_set(cache_key, "jd", jd_req.model_dump(), model_used)

    return jd_req
