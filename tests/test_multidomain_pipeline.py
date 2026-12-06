"""
Kiểm thử Chặng 3-4 mở rộng đa ngành (skills_extractor.py & ats_scorer.py).
Mục đích: Kiểm tra bóc tách kỹ năng theo từng domain, cơ chế fallback Projects -> Experience,
và chấm điểm ATS công bằng cho các ngành ngoài IT (Kinh tế, Y tế, Giáo dục).
"""

from core.ats_scorer import (
    evaluate_cv_ats,
    resolve_project_evidence,
    score_impact_and_metrics,
    score_presentation_and_consistency,
)
from core.skills_extractor import analyze_cv_skills


def test_multidomain_skill_extraction_and_ats_economics():
    sections = {
        "contact": "Tran Thi B | email: tranb@gmail.com | phone: 0912345678 | linkedin.com/in/tranb",
        "education": "Dai hoc Kinh te Quoc dan - Tai chinh Ngan hang",
        "skills": "Financial Analysis, Budgeting, Excel, SAP, Sales, Communication",
        "experience": (
            "- Managed annual budget of $500k and prepared monthly financial statements under GAAP.\n"
            "- Built forecasting models in Excel, reducing reporting time by 30%.\n"
            "- Increased B2B sales revenue by 20% through structured client acquisition."
        ),
        # Cố tình không có mục projects để kiểm tra fallback
    }

    skills_res = analyze_cv_skills(sections, domain="economics")
    assert "Financial Analysis" in skills_res.all_found_skills["core_finance_accounting"]
    assert "Microsoft Excel" in skills_res.all_found_skills["tools_and_software"]
    assert "Communication" in (skills_res.transferable_skills or [])

    ats_res = evaluate_cv_ats(
        sections=sections,
        all_found_skills=skills_res.all_found_skills,
        explicit_skills=skills_res.explicit_skills,
        implicit_skills=skills_res.implicit_skills,
        domain="economics",
    )
    assert ats_res.domain == "economics"
    assert ats_res.used_experience_fallback is True
    assert ats_res.breakdown["section_completeness"] == 20.0
    assert ats_res.breakdown["impact_and_metrics"] >= 20.0
    assert ats_res.total_score >= 65.0
    # Không cảnh báo thiếu GitHub hay thuật ngữ Backend
    assert all("GitHub" not in fb and "Backend" not in fb for fb in ats_res.actionable_feedback)


def test_experience_fallback_for_impact_and_metrics():
    sections_no_proj = {
        "experience": (
            "- Developed and implemented new classroom curriculum for 120 students.\n"
            "- Improved student reading assessment scores by 18% over 2 semesters.\n"
            "- Coordinated parent conferences and mentoring sessions."
        )
    }
    score, fb = score_impact_and_metrics(sections_no_proj, domain="education")
    assert score >= 20.0, f"Fallback từ Experience cho ngành Education phải đạt >= 20/25 (hiện tại: {score})"
    assert all("sáo rỗng" not in x.lower() for x in fb)


def test_jd_matching_multidomain():
    sections = {
        "contact": "nurse@hospital.org",
        "education": "BSN Nursing",
        "skills": "Patient Care, CPR, EMR, HIPAA, Communication",
        "experience": "- Managed clinical patient care for 15 patients daily and updated EMR charting with 99% accuracy.",
    }
    jd_text = "Looking for Registered Nurse with Patient Care, CPR, EMR charting, and HIPAA compliance."

    skills_res = analyze_cv_skills(sections, domain="healthcare")
    ats_res = evaluate_cv_ats(
        sections=sections,
        all_found_skills=skills_res.all_found_skills,
        explicit_skills=skills_res.explicit_skills,
        implicit_skills=skills_res.implicit_skills,
        jd_text=jd_text,
        domain="healthcare",
    )
    assert ats_res.total_score >= 70.0


def test_resolve_project_evidence_all_cases():
    # 1. Có cả projects thực chất và experience
    text, src, fb = resolve_project_evidence({
        "projects": "Xây dựng hệ thống phân tích dữ liệu bán hàng trên Power BI.",
        "experience": "Nhân viên phân tích kinh doanh 2 năm.",
    })
    assert src == "projects_and_experience"
    assert fb is False
    assert "Power BI" in text and "phân tích kinh doanh" in text

    # 2. Chỉ có projects thực chất
    text, src, fb = resolve_project_evidence({
        "projects": "Xây dựng RESTful API quản lý đơn hàng bằng FastAPI và PostgreSQL.",
        "experience": "",
    })
    assert src == "projects"
    assert fb is False

    # 3. Thiếu projects, có experience -> Fallback
    text, src, fb = resolve_project_evidence({
        "experience": "Developed sales pipeline and financial forecasting reports.",
    })
    assert src == "experience_fallback"
    assert fb is True
    assert "Developed sales pipeline" in text

    # 4. Projects là placeholder ("N/A", "Chưa có") + có experience -> Fallback
    for placeholder in ("N/A", "Chưa có", "None", "Updating..."):
        text, src, fb = resolve_project_evidence({
            "projects": placeholder,
            "experience": "Quản lý vận hành hệ thống kế toán doanh nghiệp trong 3 năm.",
        })
        assert src == "experience_fallback"
        assert fb is True

    # 5. Cả hai đều rỗng
    text, src, fb = resolve_project_evidence({"projects": "", "experience": ""})
    assert text == ""
    assert src == "none"
    assert fb is False


def test_ats_fallback_with_empty_project_skills_and_experience_links():
    sections = {
        "contact": "Le Van C | levanc@gmail.com | 0901234567",
        "education": "Đại học Ngoại thương - Kinh tế đối ngoại",
        "skills": "Financial Analysis, Budgeting, Microsoft Excel, SAP, Sales",
        "projects": "Chưa có",
        "experience": (
            "- Managed financial analysis, budgeting and SAP reporting for 20+ clients, increasing revenue by 25%.\n"
            "- Led a team of 10 thành viên serving 500+ users with 99.9% uptime on internal reporting portal.\n"
            "- Improved cash flow forecasting accuracy and reduced sales reporting time by 40%.\n"
            "- Portfolio & hồ sơ công việc: linkedin.com/in/levanc"
        ),
    }

    skills_res = analyze_cv_skills(sections, domain="economics")
    # Cố tình truyền project_skills rỗng để kiểm tra evaluate_cv_ats tự fallback trích từ experience
    empty_project_skills = {cat: [] for cat in skills_res.all_found_skills}
    ats_res = evaluate_cv_ats(
        sections=sections,
        all_found_skills=skills_res.all_found_skills,
        explicit_skills=skills_res.explicit_skills,
        implicit_skills=skills_res.implicit_skills,
        project_skills=empty_project_skills,
        domain="economics",
    )

    assert ats_res.used_experience_fallback is True
    assert ats_res.project_source == "experience_fallback"
    assert ats_res.breakdown["impact_and_metrics"] >= 22.0
    assert ats_res.breakdown["presentation_and_links"] == 15.0
    assert all("Keyword Stuffing" not in fb for fb in ats_res.actionable_feedback)
    assert any("Kinh nghiệm (Experience)" in fb for fb in ats_res.actionable_feedback)
    assert all("GitHub" not in fb and "Backend" not in fb for fb in ats_res.actionable_feedback)

    # Kiểm tra presentation link fallback với domain it (dùng link placeholder để không phụ thuộc mạng)
    _, _, fb_pres_it = score_presentation_and_consistency(
        sections={
            "contact": "IT Dev | dev@gmail.com",
            "experience": "Xem code tại github.com/your-username/demo-api",
        },
        explicit_skills={"software_and_data": ["Python"]},
        implicit_skills={},
        domain="it",
    )
    assert any("placeholder" in msg.lower() for msg in fb_pres_it)


def test_extended_metrics_pattern_for_experience_cv():
    sections = {
        "experience": (
            "- Coordinated 10 thành viên supporting 500+ users and 20+ clients across 5 hệ thống.\n"
            "- Maintained 99.9% uptime and handled 120 tickets weekly."
        )
    }
    score, _ = score_impact_and_metrics(sections, domain="other")
    # 7 điểm tuyệt đối cho phần metrics
    assert score >= 14.0


def test_it_scale_cross_domain_calibration_flow():
    """Kiểm thử luồng chấm điểm theo thang CNTT cho CV trái ngành và gắn ngữ cảnh ngành gốc."""
    from core.domain_classifier import DomainClassifier
    from core.resume_schema import build_structured_resume
    from core.skills_extractor import analyze_cv_for_it_scale

    sections = {
        "contact": "Tran Thi B | tranb@gmail.com | 0912345678 | linkedin.com/in/tranb",
        "education": "Dai hoc Kinh te Quoc dan - Tai chinh Ngan hang",
        "skills": "Financial Analysis, Budgeting, Excel, SAP, Sales, Communication",
        "experience": (
            "- Managed annual budget of $500k and prepared monthly financial statements under GAAP.\n"
            "- Built forecasting models in Excel, reducing reporting time by 30%.\n"
            "- Led quarterly revenue reconciliation and increased B2B sales by 20%."
        ),
    }

    full_text = "\n".join(sections.values())
    pred = DomainClassifier().predict(full_text)
    assert pred.domain == "ECONOMICS"

    skills_res = analyze_cv_for_it_scale(sections, detected_domain=pred.domain)
    assert skills_res.domain == "it"
    assert skills_res.origin_domain == "economics"
    assert skills_res.origin_domain_skills is not None
    assert "Financial Analysis" in skills_res.origin_domain_skills["core_finance_accounting"]

    ats_res = evaluate_cv_ats(
        sections=sections,
        all_found_skills=skills_res.all_found_skills,
        explicit_skills=skills_res.explicit_skills,
        implicit_skills=skills_res.implicit_skills,
        domain="it",
        detected_domain=pred.domain,
        origin_domain_skills=skills_res.origin_domain_skills,
    )
    assert ats_res.domain == "it"
    assert ats_res.detected_domain == "economics"
    assert ats_res.is_cross_domain is True
    assert ats_res.used_experience_fallback is True
    assert ats_res.foundation_score >= 40.0
    assert ats_res.match_level in {
        "High IT Readiness",
        "Moderate IT Readiness",
        "Early Transition (Cross-Domain)",
    }

    json_res = build_structured_resume(sections, skills_res, ats_res)
    assert "archetype" not in json_res["ats_evaluation"]
    assert json_res["ats_evaluation"]["is_cross_domain"] is True
    assert json_res["ats_evaluation"]["detected_domain"] == "economics"
