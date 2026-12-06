"""
Kiểm thử toàn vẹn bộ Taxonomy đa ngành (config/taxonomies/).
Mục đích: Đảm bảo 4 nhóm ngành (IT, Kinh tế, Y tế, Giáo dục) và nhóm Transferable
có tổng trọng số bằng 1.0, core skills hợp lệ và biên dịch regex an toàn.
"""

from config.taxonomies import (
    DOMAIN_REGISTRY,
    get_domain_config,
    list_supported_domains,
    normalize_domain_name,
)
from config.taxonomies.transferable import TRANSFERABLE_SKILLS
from core.skills_extractor import build_regex_pattern, extract_transferable_skills


def test_all_domains_weights_and_schema():
    domains = list_supported_domains()
    assert set(domains) == {"it", "economics", "healthcare", "education", "other"}

    for dom in domains:
        cfg = get_domain_config(dom)
        total_w = sum(cfg.weights.values())
        assert abs(total_w - 1.0) < 1e-6, f"Tổng trọng số '{dom}' phải bằng 1.0 (hiện tại: {total_w})"
        assert set(cfg.weights.keys()) == set(cfg.taxonomy.keys()), f"Keys trọng số '{dom}' không khớp taxonomy"

        for cat, skills in cfg.core_skills.items():
            assert cat in cfg.taxonomy, f"Category '{cat}' trong core_skills '{dom}' không tồn tại"
            for sk in skills:
                assert sk in cfg.taxonomy[cat], f"Core skill '{sk}' không nằm trong taxonomy '{dom}.{cat}'"


def test_domain_aliases_and_regex_compilation():
    assert normalize_domain_name("backend") == "it"
    assert normalize_domain_name("INFORMATION-TECHNOLOGY") == "it"
    assert normalize_domain_name("FINANCE") == "economics"
    assert normalize_domain_name("TEACHER") == "education"
    assert normalize_domain_name("HEALTHCARE") == "healthcare"

    for dom in DOMAIN_REGISTRY:
        cfg = get_domain_config(dom)
        for cat, skills_dict in cfg.taxonomy.items():
            assert len(skills_dict) > 0, f"Nhóm '{dom}.{cat}' bị rỗng"
            for skill_name, aliases in skills_dict.items():
                assert len(aliases) > 0, f"Kỹ năng '{skill_name}' thiếu alias"
                for alias in aliases:
                    pat = build_regex_pattern(alias)
                    assert pat is not None


def test_transferable_skills_extraction():
    assert len(TRANSFERABLE_SKILLS) >= 10
    sample = "Strong leadership, communication, MS Excel reporting, and problem solving skills."
    found = extract_transferable_skills(sample)
    assert "Leadership" in found
    assert "Communication" in found
    assert "MS Office & Productivity" in found
    assert "Problem Solving" in found
