import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from config.taxonomies import get_domain_config, normalize_domain_name
from config.taxonomies.transferable import TRANSFERABLE_SKILLS


def build_regex_pattern(alias: str) -> re.Pattern:
    """Sinh biểu thức chính quy an toàn cho từng alias kỹ năng."""
    alias_clean = alias.strip().lower()

    # Java (không được khớp nhầm JavaScript)
    if alias_clean == "java":
        return re.compile(r"\bjava\b(?!\s*script)", re.IGNORECASE)

    # Kỹ năng có ký tự đặc biệt ở rìa (+, #, .)
    special_chars = {"+", "#", "."}
    has_special_edge = alias_clean[0] in special_chars or alias_clean[-1] in special_chars

    escaped = re.escape(alias_clean)
    if has_special_edge:
        pattern_str = rf"(?<![a-zA-Z0-9_]){escaped}(?![a-zA-Z0-9_+#])"
    else:
        pattern_str = rf"\b{escaped}\b"

    return re.compile(pattern_str, re.IGNORECASE)


def _compile_taxonomy(taxonomy: Dict[str, Dict[str, List[str]]]) -> Dict[str, Dict[str, List[re.Pattern]]]:
    return {
        category: {
            canonical_name: [build_regex_pattern(alias) for alias in aliases]
            for canonical_name, aliases in skills.items()
        }
        for category, skills in taxonomy.items()
    }


# Cache taxonomy đã biên dịch theo từng domain; giữ COMPILED_TAXONOMY cho tương thích nội bộ
_COMPILED_TAXONOMIES: Dict[str, Dict[str, Dict[str, List[re.Pattern]]]] = {
    "it": _compile_taxonomy(get_domain_config("it").taxonomy),
}
COMPILED_TAXONOMY = _COMPILED_TAXONOMIES["it"]
_COMPILED_TRANSFERABLE = {
    name: [build_regex_pattern(alias) for alias in aliases]
    for name, aliases in TRANSFERABLE_SKILLS.items()
}


def get_compiled_taxonomy(domain: str = "it") -> Dict[str, Dict[str, List[re.Pattern]]]:
    key = normalize_domain_name(domain)
    if key not in _COMPILED_TAXONOMIES:
        cfg = get_domain_config(key)
        _COMPILED_TAXONOMIES[key] = _compile_taxonomy(cfg.taxonomy)
    return _COMPILED_TAXONOMIES[key]


def extract_skills(text: str, domain: str = "it") -> Dict[str, List[str]]:
    compiled = get_compiled_taxonomy(domain)
    if not text:
        return {cat: [] for cat in compiled}

    results: Dict[str, List[str]] = {}
    for category, skills_dict in compiled.items():
        results[category] = [
            skill
            for skill, patterns in skills_dict.items()
            if any(p.search(text) for p in patterns)
        ]
    return results


def extract_transferable_skills(text: str) -> List[str]:
    """Trích xuất các kỹ năng chuyển đổi (dùng chung đa ngành)."""
    if not text:
        return []
    return [
        skill
        for skill, patterns in _COMPILED_TRANSFERABLE.items()
        if any(p.search(text) for p in patterns)
    ]


@dataclass
class SkillExtractionResult:
    explicit_skills: Dict[str, List[str]]
    implicit_skills: Dict[str, List[str]]
    all_found_skills: Dict[str, List[str]]
    project_skills: Optional[Dict[str, List[str]]] = None
    domain: str = "it"
    transferable_skills: Optional[List[str]] = None
    origin_domain: str = "it"
    origin_domain_skills: Optional[Dict[str, List[str]]] = None


def analyze_cv_skills(
    sections: Dict[str, str],
    domain: str = "it",
    origin_domain: Optional[str] = None,
) -> SkillExtractionResult:
    """Phân tích kỹ năng từ các section đã bóc tách theo ngành đánh giá và ngành gốc."""
    domain_key = normalize_domain_name(domain)
    origin_key = normalize_domain_name(origin_domain) if origin_domain else domain_key

    skills_text = sections.get("skills", "")
    explicit_skills = extract_skills(skills_text, domain=domain_key)

    project_exp_text = f"{sections.get('projects', '')}\n{sections.get('experience', '')}".strip()
    project_skills = extract_skills(project_exp_text, domain=domain_key)

    implicit_skills: Dict[str, List[str]] = {}
    all_found_skills: Dict[str, List[str]] = {}
    all_categories = set(explicit_skills.keys()) | set(project_skills.keys())

    for category in all_categories:
        exp_list = explicit_skills.get(category, [])
        proj_list = project_skills.get(category, [])
        exp_set = set(exp_list)
        implicit_skills[category] = [skill for skill in proj_list if skill not in exp_set]
        all_found_skills[category] = exp_list + implicit_skills[category]

    full_text = "\n".join(v for v in sections.values() if v)
    transferable = extract_transferable_skills(full_text)
    # Nếu CV trái ngành, trích thêm kỹ năng thuộc ngành gốc để tầng AI hiệu chỉnh nhận xét
    origin_skills = extract_skills(full_text, domain=origin_key) if origin_key != domain_key else None

    return SkillExtractionResult(
        explicit_skills=explicit_skills,
        implicit_skills=implicit_skills,
        all_found_skills=all_found_skills,
        project_skills=project_skills,
        domain=domain_key,
        transferable_skills=transferable,
        origin_domain=origin_key,
        origin_domain_skills=origin_skills,
    )


def analyze_cv_for_it_scale(sections: Dict[str, str], detected_domain: str = "it") -> SkillExtractionResult:
    """Trích xuất kỹ năng theo thang chuẩn CNTT và giữ thêm kỹ năng ngành gốc nếu CV trái ngành."""
    return analyze_cv_skills(sections, domain="it", origin_domain=detected_domain)
