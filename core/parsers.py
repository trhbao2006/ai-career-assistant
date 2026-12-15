"""Tầng LLM Parser bóc tách CV Markdown và Job Description thành dữ liệu có cấu trúc."""

import hashlib
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.ats_scorer import extract_parenthetical_aliases
from core.llm_client import sanitize_prompt_text
from core.schemas import JobRequirements, ParsedResume, SkillAlias, SkillGroup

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
    "bổ sung ánh xạ vào skill_aliases để đối chiếu công bằng.\n"
    "5. Mỗi mục trong required_skills, preferred_skills và keywords phải là một thuật ngữ độc lập ngắn gọn (1-4 từ). "
    "KHÔNG gộp hai ngôn ngữ trong ngoặc vào cùng một chuỗi như \"Phát triển mã nguồn sạch (Clean Code)\" "
    "(hãy ghi \"Clean Code\" vào skills và đưa \"Phát triển mã nguồn sạch\" hoặc \"mã nguồn sạch\" vào skill_aliases). "
    "KHÔNG gộp 2 kỹ năng riêng bằng dấu & hoặc / (hãy tách riêng \"Napas\" và \"Citad\"). "
    "KHÔNG đưa tên công ty hoặc danh sách cấp bậc chung chung (Intern, Fresher, Junior, Senior) vào keywords kỹ thuật trừ khi gắn trực tiếp với yêu cầu vị trí.\n"
    "6. Phân biệt AND vs OR theo đúng câu chữ JD:\n"
    "   - Yêu cầu tất cả/đi cùng nhau (\"và\", \"and\", bộ stack khác vai trò như HTML/CSS/JS) -> đưa vào required_skills (mặc định AND nếu mơ hồ).\n"
    "   - Có tín hiệu lựa chọn rõ ràng (\"1 trong các\", \"hoặc\", \"or\", \"ít nhất N trong số\", hoặc dấu / giữa công nghệ thay thế cùng vai trò như Python/Java/C++, PostgreSQL/MySQL) "
    "-> đưa vào required_skill_groups (hoặc preferred_skill_groups) với min_match đúng theo JD, KHÔNG lặp lại các options đó vào required_skills hay keywords."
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


def _normalize_parenthetical_terms(jd_req: JobRequirements) -> JobRequirements:
    """Tách thuật ngữ dạng 'Cụm từ (Alias)' trong JD thành SkillAlias để tránh trượt đối chiếu oan."""
    alias_groups: Dict[str, Tuple[str, List[str]]] = {}

    def _register(canonical: str, aliases: List[str]) -> None:
        canon_clean = re.sub(r"\s+", " ", (canonical or "").strip())
        if not canon_clean:
            return
        key = canon_clean.casefold()
        if key not in alias_groups:
            alias_groups[key] = (canon_clean, [])
        existing_canon, existing_aliases = alias_groups[key]
        seen = {existing_canon.casefold()} | {a.casefold() for a in existing_aliases}
        for raw_alias in aliases:
            val = re.sub(r"\s+", " ", (raw_alias or "").strip())
            if not val or val.casefold() in seen:
                continue
            seen.add(val.casefold())
            existing_aliases.append(val)

    for entry in jd_req.skill_aliases:
        _register(entry.canonical, entry.aliases)

    all_terms = list(jd_req.required_skills) + list(jd_req.preferred_skills) + list(jd_req.keywords)
    for grp in jd_req.required_skill_groups + jd_req.preferred_skill_groups:
        all_terms.extend(grp.options)
    for term in all_terms:
        paren_aliases = extract_parenthetical_aliases(term)
        if paren_aliases:
            _register(term, paren_aliases)

    jd_req.skill_aliases = [
        SkillAlias(canonical=canon, aliases=als)
        for canon, als in alias_groups.values()
        if canon and als
    ]
    return jd_req


def _clean_skill_groups(groups: List[SkillGroup]) -> Tuple[List[SkillGroup], List[str]]:
    """Chuẩn hóa nhóm kỹ năng OR; nhóm chỉ có 1 option sẽ hạ thành kỹ năng độc lập."""
    cleaned_groups: List[SkillGroup] = []
    singles: List[str] = []
    for grp in groups:
        opts = _dedupe_clean_list(grp.options)
        if not opts:
            continue
        if len(opts) == 1:
            singles.append(opts[0])
            continue
        min_m = max(1, min(int(grp.min_match or 1), len(opts)))
        label = re.sub(r"\s+", " ", (grp.label or "").strip()) or " / ".join(opts)
        cleaned_groups.append(SkillGroup(label=label, options=opts, min_match=min_m))
    return cleaned_groups, singles


def _clean_job_requirements(jd_req: JobRequirements) -> JobRequirements:
    """Chuẩn hóa danh sách kỹ năng, nhóm OR, từ khóa và alias cho 1 JobRequirements."""
    req_groups, req_singles = _clean_skill_groups(jd_req.required_skill_groups)
    pref_groups, pref_singles = _clean_skill_groups(jd_req.preferred_skill_groups)
    jd_req.required_skill_groups = req_groups
    jd_req.preferred_skill_groups = pref_groups

    group_opt_keys = {
        opt.casefold()
        for grp in (req_groups + pref_groups)
        for opt in grp.options
    }
    jd_req.required_skills = [
        s for s in _dedupe_clean_list(list(jd_req.required_skills) + req_singles)
        if s.casefold() not in group_opt_keys
    ]
    jd_req.preferred_skills = [
        s for s in _dedupe_clean_list(list(jd_req.preferred_skills) + pref_singles)
        if s.casefold() not in group_opt_keys
    ]
    jd_req.keywords = [
        kw for kw in _dedupe_clean_list(jd_req.keywords, limit=25)
        if kw.casefold() not in group_opt_keys
    ]
    jd_req.experience_requirements = _dedupe_clean_list(jd_req.experience_requirements)
    jd_req.education_requirements = _dedupe_clean_list(jd_req.education_requirements)

    cleaned_aliases: List[SkillAlias] = []
    for item in jd_req.skill_aliases:
        canonical = (item.canonical or "").strip()
        aliases = _dedupe_clean_list(item.aliases)
        if canonical and aliases:
            cleaned_aliases.append(SkillAlias(canonical=canonical, aliases=aliases))
    jd_req.skill_aliases = cleaned_aliases
    return _normalize_parenthetical_terms(jd_req)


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

    cache_key = f"jd_v4:{compute_text_hash(raw_jd)}"
    if cache_get is not None:
        cached = cache_get(cache_key)
        if cached:
            return _clean_job_requirements(JobRequirements.model_validate(cached))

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
    jd_req = _clean_job_requirements(jd_req)

    if cache_set is not None:
        model_used = str(getattr(llm_client, "last_used_model", "") or "")
        cache_set(cache_key, "jd", jd_req.model_dump(), model_used)

    return jd_req
