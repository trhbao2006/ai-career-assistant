"""Giao diện Web Dashboard Streamlit cho hệ thống AI Career Assistant."""

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from core.ats_scorer import evaluate_cv_ats
from core.career_transitions import DEFAULT_LINKEDIN_JDS_PATH, IT_JD_TRACK_PATTERNS
from core.database import (
    AnalysisRecord,
    DEFAULT_DB_PATH,
    delete_analysis,
    get_analysis_by_id,
    list_analyses,
    save_analysis,
)
from core.domain_classifier import DomainClassifier
from core.intake import extract_cv
from core.llm_advisor import LLMAdvisor
from core.resume_schema import build_markdown_resume, build_structured_resume
from core.section_parser import parse_cv_sections
from core.skills_extractor import analyze_cv_for_it_scale

DOMAIN_LABELS_VI: Dict[str, str] = {
    "IT": "Công nghệ thông tin (IT)",
    "ECONOMICS": "Kinh tế / Tài chính / Kinh doanh",
    "HEALTHCARE": "Y tế / Chăm sóc sức khỏe",
    "EDUCATION": "Giáo dục / Đào tạo",
    "ENGINEERING": "Kỹ thuật / Cơ khí / Điện",
    "DESIGN_MEDIA": "Thiết kế / Truyền thông",
    "HR_ADMIN": "Nhân sự / Hành chính / CSKH",
    "OTHER": "Ngành khác",
}

TARGET_ROLE_OPTIONS: List[str] = [
    "Tự động theo dữ liệu",
    "Business Analyst",
    "Data Analyst",
    "QA / QC Tester",
    "IT Support / Helpdesk",
    "IT Project / Product Manager",
    "UI/UX Design",
]

BUILTIN_SAMPLE_IT_JDS: Dict[str, str] = {
    "Software Developer (Mẫu)": (
        "Vị trí: Backend / Software Developer (Fresher - Junior)\n"
        "- Thành thạo Python (FastAPI/Django) hoặc Java (Spring Boot) hoặc JavaScript/TypeScript.\n"
        "- Kinh nghiệm làm việc với cơ sở dữ liệu PostgreSQL / MySQL / Redis và thiết kế RESTful API.\n"
        "- Nắm vững OOP, Unit Testing, Git, Docker và quy trình CI/CD."
    ),
    "Data Analyst (Mẫu)": (
        "Vị trí: Data Analyst / BI Analyst (Fresher - Junior)\n"
        "- Thành thạo SQL truy vấn tổng hợp dữ liệu, Excel nâng cao và trực quan hóa trên Power BI / Tableau.\n"
        "- Biết Python (Pandas, NumPy) để làm sạch dữ liệu và phân tích chỉ số KPI kinh doanh.\n"
        "- Có kỹ năng trình bày insights rõ ràng cho các phòng ban."
    ),
    "Business Analyst (Mẫu)": (
        "Vị trí: IT Business Analyst (Fresher - Junior)\n"
        "- Khả năng thu thập yêu cầu, vẽ quy trình BPMN, viết tài liệu đặc tả SRS và User Stories.\n"
        "- Thành thạo công cụ Wireframe (Figma), quản lý backlog (Jira/Agile/Scrum) và SQL cơ bản.\n"
        "- Giao tiếp tốt giữa khách hàng nghiệp vụ và đội kỹ thuật."
    ),
    "QA / QC Tester (Mẫu)": (
        "Vị trí: QA / QC Software Tester (Fresher - Junior)\n"
        "- Biết thiết kế Test Plan, Test Case, kiểm thử chức năng, kiểm thử hồi quy và báo cáo lỗi trên Jira.\n"
        "- Có kinh nghiệm test RESTful API bằng Postman và truy vấn SQL kiểm tra dữ liệu.\n"
        "- Hiểu quy trình Agile/Scrum; biết Selenium/Playwright hoặc Python là lợi thế."
    ),
}


def load_sample_it_jds(csv_path: Path = DEFAULT_LINKEDIN_JDS_PATH) -> Dict[str, str]:
    """Tải danh sách JD CNTT mẫu (kết hợp builtin và trích mẫu từ LinkedIn JDs nếu có)."""
    samples = dict(BUILTIN_SAMPLE_IT_JDS)
    target_path = Path(csv_path)
    if not target_path.exists():
        return samples

    collected: Dict[str, str] = {}
    try:
        with target_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as f:
            for row in csv.DictReader(f):
                if (row.get("domain_group") or "").strip().upper() != "IT":
                    continue
                title = (row.get("title") or "").strip()
                desc = (row.get("description_clean") or row.get("description") or "").strip()
                if len(desc.split()) < 40:
                    continue
                for track, pattern in IT_JD_TRACK_PATTERNS.items():
                    if track in collected or not pattern.search(title):
                        continue
                    clean_title = title.replace("\u2013", "-").replace("\u2014", "-")[:45].strip()
                    clean_desc = desc.replace("\u2013", "-").replace("\u2014", "-")[:1200].strip()
                    collected[track] = f"{clean_title}\n{clean_desc}"
                    samples[f"{track} - {clean_title} (LinkedIn JD)"] = collected[track]
                    break
                if len(collected) >= len(IT_JD_TRACK_PATTERNS):
                    break
    except Exception:
        pass
    return samples


def _model_to_dict(obj: Any) -> Optional[Dict[str, Any]]:
    """Chuyển đổi đối tượng Pydantic hoặc dict sang dict chuẩn."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    return None


def run_cv_analysis_pipeline(
    pdf_bytes: bytes,
    file_name: str,
    jd_text: str = "",
    domain_override: Optional[str] = None,
    target_role: Optional[str] = None,
    use_llm: bool = False,
    api_key: Optional[str] = None,
    db_path: Optional[Path] = DEFAULT_DB_PATH,
    classifier: Optional[DomainClassifier] = None,
    advisor: Optional[LLMAdvisor] = None,
) -> Dict[str, Any]:
    """Chạy trọn quy trình phân tích CV trên thang CNTT và hiệu chỉnh nhận xét bằng Dataset/AI."""
    intake = extract_cv(pdf_bytes)
    if not intake.is_valid:
        return {"ok": False, "error": intake.error_message or "Không thể đọc nội dung tệp PDF."}

    sections = parse_cv_sections(intake.clean_text)

    active_classifier = classifier or DomainClassifier()
    override_clean = (domain_override or "").strip().upper()
    if override_clean and override_clean != "AUTO":
        detected_domain = override_clean
        confidence = 1.0
        method = "manual_override"
    else:
        pred = active_classifier.predict(intake.clean_text)
        detected_domain = pred.domain
        confidence = pred.confidence
        method = pred.method

    skills_res = analyze_cv_for_it_scale(sections, detected_domain=detected_domain)
    jd_clean = (jd_text or "").strip() or None
    target_clean = (target_role or "").strip() or None
    if target_clean == "Tự động theo dữ liệu":
        target_clean = None

    ats_res = evaluate_cv_ats(
        sections=sections,
        all_found_skills=skills_res.all_found_skills,
        explicit_skills=skills_res.explicit_skills,
        implicit_skills=skills_res.implicit_skills,
        jd_text=jd_clean,
        domain="it",
        detected_domain=detected_domain,
        origin_domain_skills=skills_res.origin_domain_skills,
    )

    json_resume = build_structured_resume(sections, skills_res, ats_res)
    md_resume = build_markdown_resume(sections, skills_res, ats_res.missing_skills)

    active_advisor = advisor or LLMAdvisor(api_key=api_key)
    advice_res = active_advisor.advise(
        sections=sections,
        ats_score_result=ats_res,
        all_found_skills=skills_res.all_found_skills,
        structured_markdown=md_resume,
        jd_text=jd_clean,
        target_role=target_clean,
        use_llm=use_llm,
    )

    advice_mode = "cross_domain" if ats_res.is_cross_domain else "it"
    candidate_name = (json_resume.get("basics") or {}).get("name") or Path(file_name).stem

    record_id: Optional[int] = None
    if db_path is not None:
        record_id = save_analysis(
            file_name=file_name,
            candidate_name=candidate_name,
            ats_result=ats_res,
            json_resume=json_resume,
            markdown_resume=md_resume,
            advice_result=advice_res,
            has_jd=bool(jd_clean),
            db_path=db_path,
        )

    return {
        "ok": True,
        "record_id": record_id,
        "file_name": file_name,
        "candidate_name": candidate_name,
        "used_llm": bool(use_llm and active_advisor.is_connected),
        "prediction_confidence": confidence,
        "prediction_method": method,
        "has_jd": bool(jd_clean),
        "ats_evaluation": json_resume.get("ats_evaluation", {}),
        "json_resume": json_resume,
        "markdown_resume": md_resume,
        "advice_mode": advice_mode,
        "advice_data": _model_to_dict(advice_res),
        "created_at": "",
    }


def record_to_view_payload(rec: AnalysisRecord) -> Dict[str, Any]:
    """Chuyển bản ghi lịch sử SQLite sang cùng cấu trúc payload hiển thị trên UI."""
    json_resume = rec.json_resume or {}
    ats_eval = dict(json_resume.get("ats_evaluation") or {})
    ats_eval.setdefault("total_score", rec.total_score)
    ats_eval.setdefault("foundation_score", rec.foundation_score)
    ats_eval.setdefault("it_readiness_score", rec.it_readiness_score)
    ats_eval.setdefault("match_level", rec.match_level)
    ats_eval.setdefault("detected_domain", rec.detected_domain)
    ats_eval.setdefault("is_cross_domain", rec.is_cross_domain)
    ats_eval.setdefault("used_experience_fallback", rec.used_experience_fallback)

    return {
        "ok": True,
        "record_id": rec.id,
        "file_name": rec.file_name,
        "candidate_name": rec.candidate_name or Path(rec.file_name).stem,
        "used_llm": None,
        "prediction_confidence": None,
        "prediction_method": "history_db",
        "has_jd": rec.has_jd,
        "ats_evaluation": ats_eval,
        "json_resume": json_resume,
        "markdown_resume": rec.markdown_resume,
        "advice_mode": rec.advice_mode,
        "advice_data": rec.advice_data or {},
        "created_at": rec.created_at,
    }


@st.cache_resource
def _get_cached_classifier() -> DomainClassifier:
    return DomainClassifier()


@st.cache_resource
def _get_cached_advisor() -> LLMAdvisor:
    return LLMAdvisor()


@st.cache_data
def _get_cached_sample_jds() -> Dict[str, str]:
    return load_sample_it_jds()


def _format_skill_groups(skill_map: Dict[str, List[str]]) -> List[str]:
    lines: List[str] = []
    for cat, items in (skill_map or {}).items():
        if items:
            lines.append(f"- **{cat}**: {', '.join(items)}")
    return lines


def _render_ats_and_skills_tab(payload: Dict[str, Any]) -> None:
    ats_eval = payload.get("ats_evaluation") or {}
    json_resume = payload.get("json_resume") or {}
    skills_block = json_resume.get("skills") or {}
    breakdown = ats_eval.get("breakdown") or {}

    st.subheader("Biểu đồ điểm ATS theo 4 trụ cột (Thang chuẩn CNTT)")
    chart_df = pd.DataFrame(
        {
            "Trụ cột": [
                "1. Cấu trúc (/20)",
                "2. Kỹ năng CNTT (/40)",
                "3. Tác động & Số liệu (/25)",
                "4. Trình bày & Nhất quán (/15)",
            ],
            "Điểm": [
                float(breakdown.get("section_completeness", 0.0)),
                float(breakdown.get("skill_coverage", 0.0)),
                float(breakdown.get("impact_and_metrics", 0.0)),
                float(breakdown.get("presentation_and_links", 0.0)),
            ],
        }
    )
    st.bar_chart(chart_df.set_index("Trụ cột")["Điểm"])

    col_left, col_right = st.columns(2)

    with col_left:
        st.markdown("#### Kỹ năng nhận diện được")
        explicit_lines = _format_skill_groups(skills_block.get("explicit_skills") or {})
        st.markdown("**Kỹ năng CNTT khai báo (Explicit):**")
        st.markdown("\n".join(explicit_lines) if explicit_lines else "- Chưa ghi nhận kỹ năng CNTT ở mục Skills.")

        implicit_lines = _format_skill_groups(skills_block.get("implicit_skills") or {})
        if implicit_lines:
            st.markdown("**Kỹ năng CNTT ẩn trong Dự án/Kinh nghiệm (Implicit):**")
            st.markdown("\n".join(implicit_lines))

        transferable = ats_eval.get("transferable_skills") or skills_block.get("transferable_skills") or []
        if transferable:
            st.markdown(f"**Kỹ năng chuyển đổi (Transferable Skills):** {', '.join(transferable)}")

        origin_skills = ats_eval.get("origin_domain_skills") or skills_block.get("origin_domain_skills") or {}
        origin_lines = _format_skill_groups(origin_skills)
        if origin_lines:
            st.markdown("**Kỹ năng chuyên môn ngành gốc:**")
            st.markdown("\n".join(origin_lines))

    with col_right:
        st.markdown("#### Lỗ hổng kỹ năng & Khuyến nghị hệ thống")
        missing_lines = _format_skill_groups(ats_eval.get("missing_skills") or {})
        if missing_lines:
            st.markdown("**Kỹ năng CNTT còn thiếu (Skill Gap):**")
            st.markdown("\n".join(missing_lines))
        else:
            st.success("Đã đáp ứng tốt nhóm kỹ năng cốt lõi theo chuẩn đối chiếu.")

        unlisted = ats_eval.get("unlisted_project_skills") or []
        if unlisted:
            st.warning(f"Cần bổ sung vào mục Skills ({len(unlisted)} kỹ năng đang ẩn): {', '.join(unlisted)}")

        feedback_list = ats_eval.get("actionable_feedback") or []
        if feedback_list:
            st.markdown("**Ghi nhận từ bộ chấm ATS:**")
            for fb in feedback_list:
                st.markdown(f"- {fb}")

    st.divider()
    st.markdown("#### Xuất dữ liệu chuẩn hóa")
    dl_col1, dl_col2 = st.columns(2)
    stem = Path(payload.get("file_name") or "resume").stem
    json_str = json.dumps(json_resume, ensure_ascii=False, indent=2)
    md_str = payload.get("markdown_resume") or ""
    dl_col1.download_button(
        label="Tải về JSON Resume (.json)",
        data=json_str.encode("utf-8"),
        file_name=f"{stem}_resume.json",
        mime="application/json",
        use_container_width=True,
        key=f"dl_json_{payload.get('record_id')}_{stem}",
    )
    dl_col2.download_button(
        label="Tải về Structured Markdown (.md)",
        data=md_str.encode("utf-8"),
        file_name=f"{stem}_resume.md",
        mime="text/markdown",
        use_container_width=True,
        key=f"dl_md_{payload.get('record_id')}_{stem}",
    )


def _render_it_advice_tab(advice: Dict[str, Any]) -> None:
    st.subheader("Nhận xét chuyên sâu cho CV ngành CNTT")
    st.write(advice.get("verdict_summary") or "")
    if advice.get("jd_benchmark_summary"):
        st.info(advice["jd_benchmark_summary"])

    reasoning = advice.get("score_reasoning") or {}
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Điểm mạnh nổi bật")
        for item in reasoning.get("strengths") or []:
            st.markdown(f"- {item}")
    with c2:
        st.markdown("#### Điểm cần khắc phục")
        for item in reasoning.get("weaknesses") or []:
            st.markdown(f"- {item}")

    if reasoning.get("detailed_explanation"):
        st.markdown("**Lý giải chi tiết mức điểm:**")
        st.write(reasoning["detailed_explanation"])

    recs = advice.get("short_recommendations") or []
    if recs:
        st.markdown("#### Đề xuất hành động ưu tiên")
        rec_df = pd.DataFrame(recs).rename(
            columns={"category": "Nhóm", "action": "Hành động cụ thể", "priority": "Ưu tiên"}
        )
        st.dataframe(rec_df, use_container_width=True, hide_index=True)

    bullets = advice.get("rewritten_bullets") or []
    if bullets:
        st.markdown("#### Viết lại mô tả dự án / kinh nghiệm (Google XYZ)")
        for idx, b in enumerate(bullets, 1):
            st.markdown(f"**Mẫu {idx}** - *Gốc:* {b.get('original_description', '')}")
            st.code(b.get("improved_bullet_point", ""), language=None)
            hl = b.get("highlighted_skills") or []
            why = b.get("why_it_is_better") or ""
            st.caption(f"Từ khóa: {', '.join(hl)} | Lý do: {why}")


def _render_cross_domain_advice_tab(advice: Dict[str, Any]) -> None:
    st.subheader("Hiệu chỉnh nhận xét CV trái ngành (JobHop/ESCO + LinkedIn IT JDs)")

    c1, c2, c3 = st.columns(3)
    c1.metric("Độ sẵn sàng chuyển ngành", f"{advice.get('readiness_score', 0.0)} / 100")
    c2.metric("Phân loại mức sẵn sàng", str(advice.get("readiness_level") or "-"))
    c3.metric("Vị trí IT-lite ưu tiên #1", str(advice.get("recommended_primary_role") or "-"))

    if advice.get("executive_summary"):
        st.write(advice["executive_summary"])
    if advice.get("dataset_evidence_summary"):
        st.info(advice["dataset_evidence_summary"])

    col_s, col_g = st.columns(2)
    with col_s:
        st.markdown("#### Thế mạnh chuyển đổi từ ngành gốc")
        for item in advice.get("transferable_strengths") or []:
            st.markdown(f"- {item}")
    with col_g:
        st.markdown("#### Kỹ năng cầu nối cần bổ sung")
        for item in advice.get("skill_gaps_for_transition") or []:
            st.markdown(f"- {item}")

    roles = advice.get("recommended_it_lite_roles") or []
    if roles:
        st.markdown("#### Top vị trí IT-lite phù hợp theo dữ liệu ESCO")
        for idx, r in enumerate(roles, 1):
            with st.container(border=True):
                st.markdown(
                    f"**#{idx} {r.get('role_name', '')}** | Mã ESCO: `{r.get('esco_code', '')}` | "
                    f"Độ phù hợp: **{r.get('fit_score', 0.0)} / 100**"
                )
                st.write(r.get("why_it_fits") or "")
                st.caption(f"Bằng chứng: {r.get('transition_evidence', '')}")
                bridging = r.get("bridging_skills_needed") or []
                if bridging:
                    st.markdown(f"- Kỹ năng cầu nối: {', '.join(bridging)}")

    reframed = advice.get("reframed_experiences") or []
    if reframed:
        st.markdown("#### Tái cấu trúc kinh nghiệm ngành cũ (Re-framing Google XYZ)")
        for idx, item in enumerate(reframed, 1):
            st.markdown(f"**Kinh nghiệm {idx}** - *Gốc:* {item.get('original_experience', '')}")
            st.code(item.get("reframed_bullet_point", ""), language=None)
            hl = item.get("highlighted_transferable_skills") or []
            rel = item.get("relevance_to_target_role") or ""
            st.caption(f"Kỹ năng làm nổi bật: {', '.join(hl)} | Ý nghĩa: {rel}")

    capstones = advice.get("capstone_projects") or []
    if capstones:
        st.markdown("#### Đồ án nghiệp vụ thay thế (Capstone Portfolio)")
        for cap in capstones:
            with st.container(border=True):
                st.markdown(f"**{cap.get('title', '')}** (Mục tiêu: {cap.get('target_role', '')})")
                st.write(cap.get("domain_leverage") or "")
                deliverables = cap.get("deliverables") or []
                if deliverables:
                    st.markdown("**Sản phẩm đầu ra:** " + "; ".join(deliverables))
                steps = cap.get("execution_steps") or []
                if steps:
                    st.markdown("**Các bước thực hiện:**")
                    for s_idx, step in enumerate(steps, 1):
                        st.markdown(f"{s_idx}. {step}")
                if cap.get("expected_cv_bullet"):
                    st.markdown("**Dòng mô tả mẫu đưa vào CV:**")
                    st.code(cap["expected_cv_bullet"], language=None)

    roadmap = advice.get("transition_roadmap") or []
    if roadmap:
        st.markdown("#### Lộ trình chuyển đổi 90 ngày")
        r_cols = st.columns(len(roadmap))
        for col, phase in zip(r_cols, roadmap):
            with col:
                with st.container(border=True):
                    st.markdown(f"**{phase.get('phase', '')}**")
                    for goal in phase.get("goals") or []:
                        st.markdown(f"- {goal}")
                    tools = phase.get("recommended_tools") or []
                    if tools:
                        st.caption(f"Công cụ: {', '.join(tools)}")

    quick_actions = advice.get("quick_actions") or []
    if quick_actions:
        st.markdown("#### Hành động ưu tiên trong tuần")
        qa_df = pd.DataFrame(quick_actions).rename(
            columns={"category": "Nhóm", "action": "Hành động cụ thể", "priority": "Ưu tiên"}
        )
        st.dataframe(qa_df, use_container_width=True, hide_index=True)


def _render_result_view(payload: Dict[str, Any]) -> None:
    ats_eval = payload.get("ats_evaluation") or {}
    detected = str(ats_eval.get("detected_domain") or "it").upper()
    domain_text = DOMAIN_LABELS_VI.get(detected, detected)
    is_cross = bool(ats_eval.get("is_cross_domain", False))
    used_fallback = bool(ats_eval.get("used_experience_fallback", False))

    st.markdown(
        f"**Hồ sơ:** {payload.get('candidate_name') or '-'} | "
        f"**Tệp:** `{payload.get('file_name') or '-'}`"
        + (f" | **Lưu lúc:** {payload['created_at']}" if payload.get("created_at") else "")
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Điểm tổng thang CNTT", f"{float(ats_eval.get('total_score', 0.0)):.1f} / 100")
    m2.metric("Xếp loại thang CNTT", str(ats_eval.get("match_level") or "-"))
    m3.metric("Nền tảng CV (/45)", f"{float(ats_eval.get('foundation_score', 0.0)):.1f} / 45")
    m4.metric("Sẵn sàng CNTT (/55)", f"{float(ats_eval.get('it_readiness_score', 0.0)):.1f} / 55")

    if is_cross:
        st.info(
            f"Nhận diện CV trái ngành ({domain_text}). Điểm số phản ánh mức độ sẵn sàng trên thang chuẩn CNTT; "
            "hệ thống đã tự động dùng dữ liệu JobHop/ESCO và LinkedIn IT JDs để hiệu chỉnh nhận xét ở Tab 2."
        )
    else:
        st.success(f"Nhận diện CV đúng nhóm ngành: {domain_text}.")

    if used_fallback:
        st.info("CV không có mục Dự án (Projects) riêng - đã tự động dùng mục Kinh nghiệm (Experience) để chấm điểm thành tựu.")

    tab1, tab2 = st.tabs(["1. Điểm ATS & Kỹ năng CNTT", "2. Nhận xét & Tối ưu AI"])
    with tab1:
        _render_ats_and_skills_tab(payload)
    with tab2:
        advice_data = payload.get("advice_data") or {}
        if payload.get("advice_mode") == "cross_domain":
            _render_cross_domain_advice_tab(advice_data)
        else:
            _render_it_advice_tab(advice_data)


def main() -> None:
    st.set_page_config(page_title="AI Career Assistant - Danh gia CV CNTT", layout="wide")
    st.title("AI Career Assistant - Phân tích & Đánh giá CV trên thang CNTT")
    st.caption(
        "Chấm điểm ATS tất định theo thang Công nghệ thông tin kết hợp Router phân loại ngành và Cố vấn AI hiệu chỉnh theo Dataset."
    )

    classifier = _get_cached_classifier()
    advisor = _get_cached_advisor()
    sample_jds = _get_cached_sample_jds()

    if "active_payload" not in st.session_state:
        st.session_state["active_payload"] = None

    with st.sidebar:
        st.header("Cấu hình phân tích")
        uploaded_file = st.file_uploader("Tải lên CV định dạng PDF", type=["pdf"])

        domain_options = ["AUTO"] + list(DOMAIN_LABELS_VI.keys())
        domain_choice = st.selectbox(
            "Nhóm ngành CV",
            options=domain_options,
            format_func=lambda k: "Tự động (AI Router)" if k == "AUTO" else f"{k} - {DOMAIN_LABELS_VI[k]}",
        )

        jd_options = ["Không dùng JD mẫu (Chấm theo chuẩn CNTT)"] + list(sample_jds.keys())
        selected_jd_key = st.selectbox("Chọn JD CNTT mẫu tham chiếu", options=jd_options)
        default_jd_text = sample_jds.get(selected_jd_key, "") if selected_jd_key in sample_jds else ""
        jd_text = st.text_area(
            "Nội dung JD mục tiêu (tùy chọn)",
            value=default_jd_text,
            height=140,
            placeholder="Dán mô tả công việc (JD) để so khớp trực tiếp...",
        )

        target_role = st.selectbox("Vị trí IT-lite ưu tiên (nếu CV trái ngành)", options=TARGET_ROLE_OPTIONS)

        has_api_key = advisor.is_connected
        use_llm = st.toggle(
            "Bật Gemini Live API (Chặng 5)",
            value=False,
            disabled=not has_api_key,
            help="Cần GEMINI_API_KEY trong môi trường hoặc tệp .env để gọi trực tuyến.",
        )
        if not has_api_key:
            st.caption("Chưa phát hiện GEMINI_API_KEY - hệ thống chạy chế độ Deterministic Fallback (Offline).")

        analyze_clicked = st.button("Phân tích CV", type="primary", use_container_width=True)

        st.divider()
        st.subheader("Lịch sử phân tích (SQLite)")
        history_items = list_analyses(limit=15, db_path=DEFAULT_DB_PATH)
        if not history_items:
            st.caption("Chưa có phiên phân tích nào được lưu.")
        else:
            for item in history_items:
                rec_id = item["id"]
                label = f"#{rec_id} {item['file_name']} ({item['total_score']:.0f}d - {item['detected_domain']})"
                h_col1, h_col2, h_col3 = st.columns([5, 2, 2])
                h_col1.caption(label)
                if h_col2.button("Xem", key=f"view_hist_{rec_id}"):
                    rec = get_analysis_by_id(rec_id, db_path=DEFAULT_DB_PATH)
                    if rec is not None:
                        st.session_state["active_payload"] = record_to_view_payload(rec)
                if h_col3.button("Xóa", key=f"del_hist_{rec_id}"):
                    delete_analysis(rec_id, db_path=DEFAULT_DB_PATH)
                    active = st.session_state.get("active_payload")
                    if active and active.get("record_id") == rec_id:
                        st.session_state["active_payload"] = None
                    st.rerun()

    if analyze_clicked:
        if uploaded_file is None:
            st.warning("Vui lòng tải lên một tệp CV định dạng PDF trước khi bấm Phân tích CV.")
        else:
            with st.spinner("Đang bóc tách PDF, chấm điểm ATS thang CNTT và tổng hợp nhận xét..."):
                result = run_cv_analysis_pipeline(
                    pdf_bytes=uploaded_file.getvalue(),
                    file_name=uploaded_file.name,
                    jd_text=jd_text,
                    domain_override=domain_choice,
                    target_role=target_role,
                    use_llm=use_llm,
                    db_path=DEFAULT_DB_PATH,
                    classifier=classifier,
                    advisor=advisor,
                )
            if result.get("ok"):
                st.session_state["active_payload"] = result
                st.rerun()
            else:
                st.error(f"Không thể phân tích CV: {result.get('error', 'Lỗi không xác định.')}")

    active_payload = st.session_state.get("active_payload")
    if active_payload:
        _render_result_view(active_payload)
    else:
        st.markdown("### Hướng dẫn sử dụng nhanh")
        st.markdown(
            "1. Tải lên tệp **CV PDF** (1-5 trang) ở thanh bên trái.\n"
            "2. (Tùy chọn) Chọn một **JD CNTT mẫu** hoặc dán JD riêng để đối chiếu Skill Gap trực tiếp.\n"
            "3. Bấm **Phân tích CV**:\n"
            "   - **Nếu là CV CNTT:** Chấm 4 trụ cột thang CNTT, đối chiếu LinkedIn IT JDs và viết lại bullet Google XYZ.\n"
            "   - **Nếu là CV trái ngành:** Tách rõ điểm Nền tảng (/45) vs Sẵn sàng CNTT (/55) và dùng dữ liệu JobHop/ESCO hiệu chỉnh nhận xét sang IT-lite."
        )


if __name__ == "__main__":
    main()
