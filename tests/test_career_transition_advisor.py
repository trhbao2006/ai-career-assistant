"""
Kiểm thử Bước 1 (1.1 & tích hợp 1.2):
- Tầng truy vấn Career Transitions (JobHop / ESCO) đọc dataset thật & builtin fallback (CI).
- Chế độ Tư vấn chuyển ngành sang IT-lite trong core/llm_advisor.py.
- Tích hợp end-to-end với DomainClassifier, SkillsExtractor và ATS Scorer Experience Fallback.
"""

from pathlib import Path

from core.ats_scorer import evaluate_cv_ats
from core.career_transitions import (
    DEFAULT_LINKEDIN_JDS_PATH,
    DEFAULT_TRANSITIONS_DIR,
    CareerTransitionKnowledgeBase,
    format_jd_benchmark_block,
    format_transition_prompt_block,
    get_it_jd_benchmark,
    normalize_transition_domain,
)
from core.domain_classifier import DomainClassifier
from core.llm_advisor import CVAdviceResult, CareerTransitionAdviceResult, LLMAdvisor
from core.resume_schema import build_markdown_resume, build_structured_resume
from core.skills_extractor import analyze_cv_for_it_scale


def test_transition_kb_dataset_files_when_present():
    """Nếu có thư mục dataset/career_transitions cục bộ, phải đọc thành công từ CSV/JSON (UTF-8 BOM safe)."""
    if not DEFAULT_TRANSITIONS_DIR.exists():
        return

    kb = CareerTransitionKnowledgeBase()
    assert kb.data_source == "dataset_files"
    assert len(kb.esco_by_label) >= 2900

    for dom in ("ECONOMICS", "EDUCATION", "HEALTHCARE", "ENGINEERING", "DESIGN_MEDIA", "HR_ADMIN", "OTHER"):
        ctx = kb.get_transition_context(source_domain=dom, top_k=5)
        assert ctx.source_domain == dom
        assert ctx.total_domain_events > 0
        assert len(ctx.recommended_targets) >= 3
        assert ctx.recommended_targets[0].esco_code
        assert ctx.recommended_targets[0].esco_description


def test_transition_kb_builtin_fallback_for_ci(tmp_path: Path):
    """Đảm bảo chạy mượt trên CI (khi không có thư mục dataset/) qua BUILTIN_TRANSITION_SUMMARY."""
    missing_dir = tmp_path / "no_dataset_here"
    kb = CareerTransitionKnowledgeBase(dataset_dir=missing_dir)
    assert kb.data_source == "builtin_summary"

    ctx = kb.get_transition_context(
        source_domain="finance",
        cv_text="Financial analyst with Excel forecasting, KPI reporting, and SQL basics.",
        target_role="Business Analyst",
        transferable_skills=["Data Analysis & Reporting", "MS Office & Productivity"],
    )
    assert ctx.source_domain == "ECONOMICS"
    assert ctx.data_source == "builtin_summary"
    assert ctx.recommended_targets[0].esco_label == "ICT business analyst"
    assert ctx.recommended_targets[0].esco_code == "2511.9"

    # Kiểm tra không khớp nhầm 'ba' bên trong từ 'database'
    ctx_db = kb.get_transition_context(
        source_domain="HR_ADMIN",
        cv_text="HR assistant managing HRIS database.",
        target_role="database",
    )
    assert "database" in ctx_db.recommended_targets[0].esco_label.lower()


def test_bilingual_occupation_matching_and_target_role_priority():
    kb = CareerTransitionKnowledgeBase()

    # 1. CV Kế toán tiếng Việt -> Khớp nghề nguồn ESCO & đẩy Data Analyst / BA lên đầu
    ctx_vn = kb.get_transition_context(
        source_domain=normalize_transition_domain("ECONOMICS"),
        cv_text="Kế toán tổng hợp 3 năm, lập báo cáo tài chính, đối chiếu công nợ và phân tích KPI trên Excel.",
        transferable_skills=["Data Analysis & Reporting", "MS Office & Productivity"],
    )
    assert any("account" in s.lower() for s in ctx_vn.matched_source_occupations)
    top_tracks = [t.track for t in ctx_vn.recommended_targets[:3]]
    assert "Data Analyst" in top_tracks or "Business Analyst" in top_tracks

    # 2. CV Y tế + chỉ định target_role QA/QC Tester
    ctx_qa = kb.get_transition_context(
        source_domain="HEALTHCARE",
        cv_text="Registered nurse responsible for general care, EMR charting, HIPAA compliance, and quality verification.",
        target_role="QA/QC Tester",
    )
    assert ctx_qa.recommended_targets[0].track == "QA / QC Tester"
    assert ctx_qa.recommended_targets[0].esco_code == "2519.6"

    # 3. Kiểm tra khối prompt grounding chứa mã ESCO và số liệu thật
    prompt_block = format_transition_prompt_block(ctx_qa)
    assert "2519.6" in prompt_block
    assert "HEALTHCARE" in prompt_block
    assert "ESCO" in prompt_block


def test_llm_advisor_career_transition_offline_multidomain(tmp_path: Path):
    """Kiểm tra advise_career_transition ở chế độ offline (use_llm=False) trên nhiều ngành."""
    # Dùng builtin fallback để test không phụ thuộc file dataset ngoài repo
    advisor = LLMAdvisor(api_key=None, transition_dataset_dir=tmp_path / "missing_dataset")

    cases = [
        (
            "ECONOMICS",
            "Data Analyst",
            {
                "contact": "Tran Thu Ha | ha@gmail.com | linkedin.com/in/tranthuha",
                "education": "Đại học Kinh tế TP.HCM - Tài chính doanh nghiệp",
                "skills": "Excel, Financial Analysis, Budgeting, Reporting",
                "experience": (
                    "- Analyzed monthly revenue and cash flow variances for 15 SME clients, improving forecast accuracy by 18%.\n"
                    "- Automated weekly KPI tracking spreadsheets in Excel, cutting reporting time by 35%."
                ),
            },
        ),
        (
            "EDUCATION",
            "Business Analyst",
            {
                "contact": "Pham Minh Duc | duc@edu.vn",
                "education": "Đại học Sư phạm Hà Nội",
                "skills": "Curriculum Design, LMS, Assessment, Communication",
                "experience": (
                    "- Designed digital LMS lesson workflows and grading rubrics for 200+ students.\n"
                    "- Documented training requirements and mentored 12 teaching assistants."
                ),
            },
        ),
        (
            "DESIGN_MEDIA",
            None,
            {
                "contact": "Le Hoang Anh | anh@design.io",
                "education": "Arena Multimedia - Graphic Design",
                "skills": "Figma, Adobe Photoshop, Illustrator, UI/UX, Branding",
                "experience": (
                    "- Designed web landing pages, brand assets, and UI mockups in Figma for 10+ marketing campaigns.\n"
                    "- Collaborated with web content team to increase landing page conversion by 22%."
                ),
            },
        ),
    ]

    for dom, target, sections in cases:
        res = advisor.advise_career_transition(
            source_domain=dom,
            sections=sections,
            target_role=target,
            use_llm=False,
        )
        assert isinstance(res, CareerTransitionAdviceResult)
        assert res.source_domain == dom
        assert 0.0 <= res.readiness_score <= 100.0
        assert res.readiness_level in {"High Readiness", "Moderate Readiness", "Early Exploration"}
        assert len(res.recommended_it_lite_roles) >= 2
        assert all(r.esco_code for r in res.recommended_it_lite_roles)
        assert len(res.reframed_experiences) >= 1
        assert len(res.capstone_projects) >= 1
        assert len(res.transition_roadmap) == 3
        assert len(res.quick_actions) >= 3
        assert "ESCO" in res.dataset_evidence_summary


def test_end_to_end_non_it_transition_with_experience_fallback():
    """Tích hợp trọn vẹn: DomainClassifier -> Skills (Thang CNTT) -> ATS Scorer -> AI điều phối nhánh trái ngành."""
    sections = {
        "contact": "Nguyen Ngoc Linh | linh.nguyen@gmail.com | 0988111222 | linkedin.com/in/linhnguyen",
        "education": "Đại học Kinh tế Quốc dân - Kế toán Kiểm toán",
        "skills": "Financial Analysis, Accounting, Excel, Audit, Reconciliation, Communication",
        "experience": (
            "- Managed general ledger reconciliation and monthly financial statements for 25+ business accounts.\n"
            "- Built automated Excel Pivot reporting templates, reducing month-end closing time by 30%.\n"
            "- Audited invoice accuracy with 99.5% compliance across 4 departments."
        ),
        # Không có mục projects -> kích hoạt Experience Fallback
    }
    full_text = "\n".join(sections.values())

    pred = DomainClassifier().predict(full_text)
    assert pred.domain == "ECONOMICS"

    skills_res = analyze_cv_for_it_scale(sections, detected_domain=pred.domain)
    ats_res = evaluate_cv_ats(
        sections=sections,
        all_found_skills=skills_res.all_found_skills,
        explicit_skills=skills_res.explicit_skills,
        implicit_skills=skills_res.implicit_skills,
        domain="it",
        detected_domain=pred.domain,
        origin_domain_skills=skills_res.origin_domain_skills,
    )
    assert ats_res.is_cross_domain is True
    assert ats_res.used_experience_fallback is True
    assert ats_res.project_source == "experience_fallback"
    assert ats_res.foundation_score >= 40.0

    structured_json = build_structured_resume(sections, skills_res, ats_res)
    assert structured_json["ats_evaluation"]["used_experience_fallback"] is True
    assert structured_json["ats_evaluation"]["project_source"] == "experience_fallback"
    assert structured_json["ats_evaluation"]["is_cross_domain"] is True

    md_content = build_markdown_resume(sections, skills_res, ats_res.missing_skills)
    advisor = LLMAdvisor(api_key=None)
    prompt = advisor.build_career_transition_prompt(
        transition_ctx=advisor.transition_kb.get_transition_context(
            source_domain=pred.domain,
            cv_text=full_text,
            transferable_skills=skills_res.transferable_skills,
        ),
        cv_text=full_text,
        transferable_skills=skills_res.transferable_skills or [],
        all_found_skills=skills_res.all_found_skills,
        structured_markdown=md_content,
        ats_score_result=ats_res,
    )
    assert "ESCO" in prompt
    assert "2511" in prompt

    advice = advisor.advise(
        sections=sections,
        ats_score_result=ats_res,
        all_found_skills=skills_res.all_found_skills,
        structured_markdown=md_content,
        use_llm=False,
    )
    assert isinstance(advice, CareerTransitionAdviceResult)
    assert advice.source_domain == "ECONOMICS"
    assert advice.readiness_score >= 60.0
    assert "ESCO" in advice.dataset_evidence_summary
    assert "LinkedIn" in advice.dataset_evidence_summary
    assert any("2511" in r.esco_code for r in advice.recommended_it_lite_roles)
    assert any(
        "reconciliation" in item.original_experience.lower() or "excel" in item.original_experience.lower()
        for item in advice.reframed_experiences
    )


def test_it_jd_benchmark_and_ci_fallback(tmp_path: Path):
    """Kiểm tra đọc benchmark JD CNTT từ LinkedIn JDs cục bộ và fallback khi thiếu dataset (CI)."""
    if DEFAULT_LINKEDIN_JDS_PATH.exists():
        bm_local = get_it_jd_benchmark("Data Analyst")
        assert bm_local.data_source == "linkedin_jds"
        assert bm_local.jd_count > 0
        assert len(bm_local.top_it_skills) > 0

    bm_ci = get_it_jd_benchmark("Business Analyst", jds_csv_path=tmp_path / "missing_jds.csv")
    assert bm_ci.data_source == "builtin_jd_benchmark"
    assert bm_ci.track == "Business Analyst"
    assert bm_ci.jd_count > 0

    block = format_jd_benchmark_block(bm_ci)
    assert "Business Analyst" in block
    assert "builtin_jd_benchmark" in block


def test_advisor_two_branch_routing_offline(tmp_path: Path):
    """Kiểm tra điều phối 2 nhánh offline: CV CNTT -> CVAdviceResult, CV trái ngành -> CareerTransitionAdviceResult."""
    advisor = LLMAdvisor(
        api_key=None,
        transition_dataset_dir=tmp_path / "missing_ct",
        jds_csv_path=tmp_path / "missing_jds.csv",
    )

    # Nhánh A: CV đúng ngành CNTT
    it_sections = {
        "contact": "Le Minh Tuan | tuan@dev.io | 0911222333 | https://github.com/tuan-dev",
        "education": "Đại học Bách Khoa Hà Nội - Công nghệ thông tin",
        "skills": "Python, FastAPI, PostgreSQL, Docker, Git, RESTful API, Unit Testing",
        "projects": (
            "- Thiết kế và triển khai RESTful API đặt vé sử dụng Python FastAPI và PostgreSQL.\n"
            "- Tối ưu truy vấn giúp giảm 35% thời gian phản hồi xuống 25ms cho 2000+ người dùng."
        ),
    }
    it_skills = analyze_cv_for_it_scale(it_sections, detected_domain="IT")
    it_ats = evaluate_cv_ats(
        sections=it_sections,
        all_found_skills=it_skills.all_found_skills,
        explicit_skills=it_skills.explicit_skills,
        implicit_skills=it_skills.implicit_skills,
        domain="it",
        detected_domain="IT",
    )
    assert it_ats.is_cross_domain is False
    it_advice = advisor.advise(
        sections=it_sections,
        ats_score_result=it_ats,
        all_found_skills=it_skills.all_found_skills,
        use_llm=False,
    )
    assert isinstance(it_advice, CVAdviceResult)
    assert it_advice.domain == "it"
    assert len(it_advice.short_recommendations) >= 3
    assert len(it_advice.rewritten_bullets) >= 1
    assert "Cache-Aside" not in it_advice.verdict_summary
    assert "docker-compose.yml" not in it_advice.short_recommendations[0].action

    # Nhánh B: CV trái ngành Giáo dục
    edu_sections = {
        "contact": "Pham Minh Duc | duc@edu.vn | 0987654321",
        "education": "Đại học Sư phạm Hà Nội - Sư phạm Toán",
        "skills": "Curriculum Design, LMS, Assessment, Communication",
        "experience": (
            "- Thiết kế giáo trình và quy trình đánh giá bài kiểm tra trên hệ thống LMS cho 200+ học viên.\n"
            "- Hướng dẫn 12 trợ giảng chuẩn hóa tài liệu đào tạo giúp giảm 25% thời gian chấm bài."
        ),
    }
    edu_skills = analyze_cv_for_it_scale(edu_sections, detected_domain="EDUCATION")
    edu_ats = evaluate_cv_ats(
        sections=edu_sections,
        all_found_skills=edu_skills.all_found_skills,
        explicit_skills=edu_skills.explicit_skills,
        implicit_skills=edu_skills.implicit_skills,
        domain="it",
        detected_domain="EDUCATION",
        origin_domain_skills=edu_skills.origin_domain_skills,
    )
    assert edu_ats.is_cross_domain is True
    edu_advice = advisor.advise(
        sections=edu_sections,
        ats_score_result=edu_ats,
        all_found_skills=edu_skills.all_found_skills,
        use_llm=False,
    )
    assert isinstance(edu_advice, CareerTransitionAdviceResult)
    assert edu_advice.source_domain == "EDUCATION"
    assert "ESCO" in edu_advice.dataset_evidence_summary
    assert "LinkedIn" in edu_advice.dataset_evidence_summary
