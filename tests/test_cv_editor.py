"""Unit test cho bo xu ly de xuat sua CV theo xac nhan va xuat DOCX."""

import io

import docx

from core.ats_scorer import evaluate_ats
from core.cv_editor import (
    RewriteTarget,
    apply_edit_action,
    build_edit_actions,
    export_resume_docx,
    export_resume_markdown,
    has_unfilled_placeholder,
    line_key_for_action,
    locate_rewrite_target,
    normalize_resume_dates,
)
from core.cv_highlighter import build_cv_highlight_report, render_cv_highlight_html
from core.intake import extract_cv
from core.language import detect_resume_language, is_language_mismatch
from core.schemas import (
    BulletRewriteSuggestion,
    CVCoachingResult,
    EducationItem,
    ExperienceItem,
    JobRequirements,
    ParsedResume,
    PersonalInfo,
    ProjectItem,
)


def _sample_resume() -> ParsedResume:
    return ParsedResume(
        personal_info=PersonalInfo(
            name="Nguyen Minh An",
            headline="Junior Developer",
            email="minhan@example.com",
            phone="0901234567",
            location="Ha Noi",
        ),
        summary="Toi dang tim kiem moi truong on dinh de hoc hoi them.",
        experience=[
            ExperienceItem(
                title="Back-end Developer",
                company="TechViet",
                date_range="01/2022 - Nay",
                bullets=[
                    "Tham gia phat trien API cho he thong noi bo.",
                    "Ho tro viet tai lieu va kiem thu chuc nang.",
                ],
            ),
            ExperienceItem(
                title="Intern Developer",
                company="SoftLab",
                date_range="Jun 2021 - Dec 2021",
                bullets=["Tham gia phat trien API cho he thong noi bo."],
            ),
        ],
        projects=[
            ProjectItem(
                name="ShopAPI",
                role="Developer",
                date_range="2023",
                bullets=["Xay dung RESTful API bang Python va Docker cho he thong don hang."],
            )
        ],
        education=[
            EducationItem(
                school="Dai hoc Bach Khoa",
                degree="CNTT",
                date_range="09/2018 - 06/2022",
                details="GPA 3.4/4.0",
            )
        ],
        skills=["Python"],
    )


def _sample_jd() -> JobRequirements:
    return JobRequirements(
        role="Backend Developer",
        company="FinTech",
        required_skills=["Python", "Docker", "PostgreSQL", "RESTful API"],
        preferred_skills=["Redis"],
        keywords=["Backend Developer", "Python", "Docker", "PostgreSQL", "RESTful API"],
    )


def test_locate_rewrite_target_handles_exact_substring_and_duplicates() -> None:
    resume = _sample_resume()
    s1 = BulletRewriteSuggestion(
        location="Kinh nghiem 1 (Back-end Developer)",
        original_bullet="Tham gia phat trien API cho he thong noi bo.",
        improved_bullet="Thiet ke RESTful API phuc vu [dien so lieu: so nguoi dung].",
        reason="Bo sung dong tu hanh dong va so lieu.",
    )
    t1 = locate_rewrite_target(resume, s1)
    assert t1 == RewriteTarget(section="experience", item_index=0, bullet_index=0)

    # Bullet trung noi dung o Kinh nghiem 2 phai duoc chon khi Kinh nghiem 1 da nam trong used_targets
    s2 = BulletRewriteSuggestion(
        location="Kinh nghiem 2",
        original_bullet="Tham gia phat trien API cho he thong noi bo",
        improved_bullet="Thiet ke RESTful API.",
        reason="Loai bo dong tu mo dau yeu.",
    )
    t2 = locate_rewrite_target(resume, s2, used_targets={t1})
    assert t2 == RewriteTarget(section="experience", item_index=1, bullet_index=0)

    s_proj = BulletRewriteSuggestion(
        location="Du an 1",
        original_bullet="Xay dung RESTful API bang Python",
        improved_bullet="Toi uu RESTful API bang Python va Docker.",
        reason="Long ghep tu khoa ky thuat tu JD.",
    )
    t_proj = locate_rewrite_target(resume, s_proj)
    assert t_proj == RewriteTarget(section="projects", item_index=0, bullet_index=0)


def test_normalize_dates_preserves_year_only_and_standardizes_month_formats() -> None:
    resume = _sample_resume()
    updated, changes = normalize_resume_dates(resume)
    assert len(changes) == 1
    assert updated.experience[1].date_range == "06/2021 - 12/2021"
    # Moc chi co nam phai duoc giu nguyen
    assert updated.projects[0].date_range == "2023"
    assert updated.education[0].date_range == "09/2018 - 06/2022"
    # Ban goc khong bi thay doi
    assert resume.experience[1].date_range == "Jun 2021 - Dec 2021"


def test_apply_actions_improves_ats_score_and_exports_valid_docx() -> None:
    resume = _sample_resume()
    jd = _sample_jd()
    base_ats = evaluate_ats(resume, jd)

    coaching = CVCoachingResult(
        improved_summary="Backend Developer co kinh nghiem Python, RESTful API va Docker.",
        bullet_rewrites=[
            BulletRewriteSuggestion(
                location="Kinh nghiem 1",
                formula="Google XYZ",
                original_bullet="Tham gia phat trien API cho he thong noi bo.",
                improved_bullet="Da dat duoc [dien so lieu: % hieu nang] thong qua viec phat trien API.",
                metric_hint="% giam thoi gian phan hoi, so API",
                reason="Dung dong tu manh va bo sung KPI.",
            )
        ],
    )
    actions = build_edit_actions(resume, jd, base_ats, coaching)
    action_map = {a.action_id: a for a in actions}

    assert "rewrite_summary" in action_map
    assert "rewrite_bullet_1" in action_map
    assert "line_experience_0_bullet_1" in action_map
    assert "det_unlisted_skills" in action_map
    assert "det_date_format" in action_map
    assert line_key_for_action(action_map["rewrite_bullet_1"]) == ("experience", 0, "bullet", 0)
    assert line_key_for_action(action_map["line_experience_0_bullet_1"]) == ("experience", 0, "bullet", 1)
    assert has_unfilled_placeholder(action_map["rewrite_bullet_1"].proposed_text)

    hl_rep = build_cv_highlight_report(resume, base_ats.writing_quality)
    html_with_badges = render_cv_highlight_html(
        hl_rep,
        badge_map={("experience", 0, "bullet", 0): ["#1"]},
    )
    assert "hl-badge" in html_with_badges
    assert ">#1<" in html_with_badges

    working = apply_edit_action(resume, action_map["rewrite_summary"])
    working = apply_edit_action(
        working,
        action_map["rewrite_bullet_1"],
        custom_text="Thiet ke 25 RESTful API phuc vu 12000 nguoi dung, giam 35% thoi gian phan hoi.",
    )
    working = apply_edit_action(working, action_map["det_unlisted_skills"])
    working = apply_edit_action(working, action_map["det_date_format"])

    # Ban goc khong bi bien doi
    assert resume.skills == ["Python"]

    new_ats = evaluate_ats(working, jd)
    assert new_ats.overall_score > base_ats.overall_score
    assert (new_ats.breakdown.content_score or 0.0) > (base_ats.breakdown.content_score or 0.0)
    assert "Docker" in working.skills and "RESTful API" in working.skills

    md_out = export_resume_markdown(working)
    assert "Thiet ke 25 RESTful API" in md_out

    docx_bytes = export_resume_docx(working)
    assert len(docx_bytes) > 1000
    re_extracted = extract_cv(docx_bytes, file_name="draft.docx")
    assert re_extracted.is_valid is True
    assert "Thiet ke 25 RESTful API" in re_extracted.markdown_text
    assert "Docker" in re_extracted.markdown_text


def test_language_detection_mismatch_and_english_export() -> None:
    en_resume = ParsedResume(
        personal_info=PersonalInfo(
            name="Nguyen Van An",
            headline="Java Backend Intern",
            email="an@example.com",
            location="Ho Chi Minh City",
        ),
        summary=(
            "IT student with knowledge of ReactJS, Java Spring, and MySQL. "
            "Experienced in developing basic front-end interfaces and backend APIs."
        ),
        experience=[
            ExperienceItem(
                title="Backend Intern",
                company="TechCorp",
                date_range="06/2023 - 12/2023",
                bullets=[
                    "Built RESTful APIs using Java Spring Boot and MySQL for internal users.",
                ],
            )
        ],
        projects=[
            ProjectItem(
                name="OrderService",
                role="Developer",
                date_range="2023",
                bullets=["Developed order management service with Docker and Redis."],
            )
        ],
        education=[
            EducationItem(
                school="Dai hoc Bach Khoa",
                degree="Software Engineering",
                date_range="09/2020 - 06/2024",
                details="GPA: 3.5/4.0",
            )
        ],
        skills=["Java", "Spring Boot", "ReactJS", "MySQL"],
    )

    assert detect_resume_language(en_resume) == "en"
    assert is_language_mismatch("en", "Java Developer Intern có kinh nghiệm thực tế trong việc phát triển backend.") is True
    assert is_language_mismatch("en", "Built APIs achieving [điền số liệu: %] latency reduction.") is True
    assert is_language_mismatch("en", "Built RESTful APIs reducing latency by [add metric: % reduction].") is False
    assert is_language_mismatch("vi", "Experienced IT student developing backend APIs and databases.") is True
    assert is_language_mismatch("en", "Docker, Redis, PostgreSQL") is False
    assert has_unfilled_placeholder("Achieved [add metric: % latency reduction]") is True

    md_out = export_resume_markdown(en_resume)
    assert "## Work Experience" in md_out
    assert "## Skills" in md_out
    assert "## Education" in md_out
    assert "## Kinh nghiệm làm việc" not in md_out
    assert "## Kỹ năng" not in md_out

    docx_bytes = export_resume_docx(en_resume)
    doc = docx.Document(io.BytesIO(docx_bytes))
    doc_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Work Experience" in doc_text
    assert "Skills" in doc_text
    assert "Education" in doc_text
    assert "Kinh nghiệm làm việc" not in doc_text
    assert "Kỹ năng" not in doc_text

    ats = evaluate_ats(en_resume, _sample_jd())
    hl_html = render_cv_highlight_html(build_cv_highlight_report(en_resume, ats.writing_quality))
    assert "Work Experience" in hl_html
    assert "Summary" in hl_html
    assert "Kinh nghiệm làm việc" not in hl_html

    en_coaching = CVCoachingResult(
        improved_summary="Java Backend Intern skilled in Spring Boot, ReactJS, and MySQL.",
        bullet_rewrites=[
            BulletRewriteSuggestion(
                location="Experience 1",
                formula="Google XYZ",
                original_bullet="Built RESTful APIs using Java Spring Boot and MySQL for internal users.",
                improved_bullet="Built [add metric: number of APIs] RESTful APIs with Spring Boot and MySQL.",
                metric_hint="Number of APIs and response latency.",
                reason="Quantifies backend API output.",
            )
        ],
    )
    en_actions = build_edit_actions(en_resume, _sample_jd(), ats, en_coaching)
    assert en_actions
    for act in en_actions:
        assert not is_language_mismatch("en", act.title)
        assert not is_language_mismatch("en", act.reason)
        assert len(act.title.split()) <= 12
        assert len(act.reason.split()) <= 25
