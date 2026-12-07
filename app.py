"""Giao diện Web Dashboard Streamlit cho hệ thống AI Career Assistant v2."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from core.ats_scorer import evaluate_ats
from core.database import (
    AnalysisRecord,
    DEFAULT_DB_PATH,
    delete_analysis,
    get_analysis_by_id,
    get_cached_payload,
    list_analyses,
    save_analysis,
    set_cached_payload,
)
from core.intake import extract_cv
from core.llm_advisor import format_coaching_markdown, generate_cv_coaching
from core.llm_client import GeminiClient, LLMClientError, MissingAPIKeyError, has_configured_api_key
from core.parsers import MIN_JD_CHARS, extract_jd_requirements, parse_resume_markdown
from core.schemas import ATSParseReport, ATSScoreResult, CVCoachingResult, JobRequirements, ParsedResume

SAMPLE_JDS_JSON_PATH = Path("dataset/linkedin_jds/sample_jds_by_domain.json")

BUILTIN_SAMPLE_JDS: Dict[str, str] = {
    "CNTT - Backend Developer (Mẫu VI)": (
        "Vị trí: Backend Developer (Fresher - Junior)\n"
        "- Thành thạo Python (FastAPI/Django) hoặc Node.js / Java (Spring Boot).\n"
        "- Kinh nghiệm làm việc với cơ sở dữ liệu PostgreSQL / MySQL, Redis và thiết kế RESTful API.\n"
        "- Nắm vững Git, Docker, viết Unit Test và tối ưu hiệu năng truy vấn."
    ),
    "Dữ liệu - Data / Business Analyst (Mẫu VI)": (
        "Vị trí: Data Analyst / Business Analyst\n"
        "- Thành thạo SQL truy vấn tổng hợp dữ liệu, Excel nâng cao và trực quan hóa trên Power BI hoặc Tableau.\n"
        "- Có khả năng phân tích chỉ số KPI kinh doanh, làm sạch dữ liệu bằng Python là lợi thế.\n"
        "- Kỹ năng thu thập yêu cầu nghiệp vụ, viết báo cáo insight và giao tiếp với các phòng ban."
    ),
    "Kinh tế - Digital Marketing Executive (Mẫu VI)": (
        "Vị trí: Digital Marketing Executive\n"
        "- Lập kế hoạch và triển khai chiến dịch quảng cáo trên Facebook Ads, Google Ads và SEO.\n"
        "- Theo dõi chỉ số chuyển đổi ROI/ROAS bằng Google Analytics, tối ưu nội dung và ngân sách.\n"
        "- Phối hợp với đội thiết kế xây dựng landing page và báo cáo hiệu quả hàng tuần."
    ),
    "Tài chính - Kế toán Tổng hợp (Mẫu VI)": (
        "Vị trí: Kế toán Tổng hợp\n"
        "- Thực hiện hạch toán chứng từ, kê khai thuế GTGT/TNDN và lập báo cáo tài chính định kỳ.\n"
        "- Thành thạo phần mềm kế toán MISA, Excel nâng cao và nắm vững chuẩn mực kế toán Việt Nam (VAS).\n"
        "- Cẩn thận, trung thực, có kinh nghiệm quyết toán thuế và đối chiếu công nợ."
    ),
    "Nhân sự - Chuyên viên Tuyển dụng HR (Mẫu VI)": (
        "Vị trí: Chuyên viên Tuyển dụng (Talent Acquisition / HR)\n"
        "- Quản lý quy trình tuyển dụng end-to-end: đăng tin, sàng lọc CV, phỏng vấn đánh giá và onboarding.\n"
        "- Sử dụng thành thạo LinkedIn Recruiter, hệ thống ATS và các kênh tuyển dụng việc làm.\n"
        "- Kỹ năng giao tiếp, xây dựng thương hiệu tuyển dụng và tổng hợp báo cáo chỉ số tuyển dụng."
    ),
}


def _clean_ascii_punct(text: str) -> str:
    return (text or "").replace("\u2013", "-").replace("\u2014", "-").replace("\u2022", "-").strip()


def load_sample_jds(json_path: Path = SAMPLE_JDS_JSON_PATH) -> Dict[str, str]:
    """Tải danh sách JD mẫu đa ngành (kết hợp mẫu tiếng Việt và trích mẫu LinkedIn JDs)."""
    samples = dict(BUILTIN_SAMPLE_JDS)
    path = Path(json_path)
    if not path.exists():
        return samples

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for domain_key, items in raw.items():
                if not isinstance(items, list):
                    continue
                for item in items[:2]:
                    if not isinstance(item, dict):
                        continue
                    title = _clean_ascii_punct(str(item.get("title") or ""))
                    desc = _clean_ascii_punct(str(item.get("description") or ""))
                    if not title or len(desc) < 40:
                        continue
                    label = f"{domain_key} - {title[:45]} (LinkedIn)"
                    samples[label] = f"Position: {title}\n{desc[:1500]}"
    except Exception:
        pass
    return samples


def run_cv_jd_evaluation(
    file_bytes: bytes,
    file_name: str,
    jd_text: str,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    db_path: Optional[Path] = DEFAULT_DB_PATH,
    llm_client: Optional[Any] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Chạy trọn luồng đánh giá CV (PDF/DOCX) theo JD bắt buộc bằng Markdown + Gemini + ATS."""
    cleaned_jd = (jd_text or "").strip()
    if len(cleaned_jd) < MIN_JD_CHARS:
        return {
            "ok": False,
            "error": f"Vui lòng nhập nội dung Job Description (JD) tối thiểu {MIN_JD_CHARS} ký tự để đối chiếu.",
        }

    intake = extract_cv(file_bytes, file_name=file_name)
    if not intake.is_valid:
        return {"ok": False, "error": intake.error_message or "Không thể đọc nội dung tệp CV."}

    try:
        active_client = llm_client or GeminiClient(api_key=api_key, model_name=model_name)
    except MissingAPIKeyError as exc:
        return {"ok": False, "error": str(exc)}

    cache_get = None
    cache_set = None
    if use_cache and db_path is not None:
        cache_get = lambda key: get_cached_payload(key, db_path=db_path)
        cache_set = lambda key, kind, payload, mdl: set_cached_payload(
            key, kind, payload, model_used=mdl, db_path=db_path
        )

    try:
        parsed_resume = parse_resume_markdown(
            intake.markdown_text,
            llm_client=active_client,
            cache_get=cache_get,
            cache_set=cache_set,
        )
        jd_requirements = extract_jd_requirements(
            cleaned_jd,
            llm_client=active_client,
            cache_get=cache_get,
            cache_set=cache_set,
        )
        ats_result = evaluate_ats(parsed_resume, jd_requirements)
        coaching = generate_cv_coaching(
            resume=parsed_resume,
            jd=jd_requirements,
            ats_result=ats_result,
            parse_report=intake.parse_report,
            llm_client=active_client,
            jd_text=cleaned_jd,
        )
    except (LLMClientError, ValueError) as exc:
        return {"ok": False, "error": f"Lỗi khi phân tích bằng Gemini AI: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Lỗi hệ thống không mong muốn: {exc}"}

    model_used = str(getattr(active_client, "last_used_model", "") or "")
    report_markdown = format_coaching_markdown(
        file_name=file_name,
        resume=parsed_resume,
        jd=jd_requirements,
        ats_result=ats_result,
        parse_report=intake.parse_report,
        coaching=coaching,
    )

    record_id: Optional[int] = None
    if db_path is not None:
        record_id = save_analysis(
            file_name=file_name,
            jd_text=cleaned_jd,
            markdown_resume=intake.markdown_text,
            parsed_resume=parsed_resume,
            jd_requirements=jd_requirements,
            ats_result=ats_result,
            parse_report=intake.parse_report,
            coaching=coaching,
            model_used=model_used,
            db_path=db_path,
        )

    candidate_name = (parsed_resume.personal_info.name or Path(file_name).stem).strip()
    return {
        "ok": True,
        "record_id": record_id,
        "file_name": file_name,
        "candidate_name": candidate_name,
        "target_role": jd_requirements.role or "Chưa rõ vị trí",
        "target_company": jd_requirements.company or "",
        "model_used": model_used,
        "jd_text": cleaned_jd,
        "markdown_resume": intake.markdown_text,
        "parsed_resume": parsed_resume.model_dump(),
        "jd_requirements": jd_requirements.model_dump(),
        "ats_result": ats_result.model_dump(),
        "parse_report": intake.parse_report.model_dump(),
        "coaching": coaching.model_dump(),
        "report_markdown": report_markdown,
        "created_at": "",
    }


def record_to_view_payload(rec: AnalysisRecord) -> Dict[str, Any]:
    """Chuyển bản ghi lịch sử SQLite sang cùng cấu trúc payload hiển thị trên UI."""
    parsed_resume = ParsedResume.model_validate(rec.parsed_resume)
    jd_requirements = JobRequirements.model_validate(rec.jd_requirements)
    ats_result = ATSScoreResult.model_validate(rec.ats_result)
    parse_report = ATSParseReport.model_validate(rec.parse_report)
    coaching = CVCoachingResult.model_validate(rec.coaching)

    report_md = format_coaching_markdown(
        file_name=rec.file_name,
        resume=parsed_resume,
        jd=jd_requirements,
        ats_result=ats_result,
        parse_report=parse_report,
        coaching=coaching,
    )

    return {
        "ok": True,
        "record_id": rec.id,
        "file_name": rec.file_name,
        "candidate_name": rec.candidate_name or Path(rec.file_name).stem,
        "target_role": rec.target_role or "Chưa rõ vị trí",
        "target_company": rec.target_company or "",
        "model_used": rec.model_used,
        "jd_text": rec.jd_text,
        "markdown_resume": rec.markdown_resume,
        "parsed_resume": rec.parsed_resume,
        "jd_requirements": rec.jd_requirements,
        "ats_result": rec.ats_result,
        "parse_report": rec.parse_report,
        "coaching": rec.coaching,
        "report_markdown": report_md,
        "created_at": rec.created_at,
    }


@st.cache_data
def _get_cached_sample_jds() -> Dict[str, str]:
    return load_sample_jds()


def _format_subscore_val(val: Optional[float]) -> float:
    return float(val) if val is not None else 0.0


def _render_ats_and_jd_tab(payload: Dict[str, Any]) -> None:
    ats = payload.get("ats_result") or {}
    sub = ats.get("sub_scores") or {}
    parse_report = payload.get("parse_report") or {}
    writing = ats.get("writing_quality") or {}

    st.subheader("Biểu đồ điểm ATS theo 5 thành phần (Chuẩn Resume Matcher)")
    rows: List[Dict[str, Any]] = [
        {"Thành phần": "1. Khớp từ khóa (40%)", "Điểm": _format_subscore_val(sub.get("keyword_match"))},
        {"Thành phần": "2. Độ phủ kỹ năng (20%)", "Điểm": _format_subscore_val(sub.get("skills_coverage"))},
        {"Thành phần": "3. Khớp chức danh (15%)", "Điểm": _format_subscore_val(sub.get("title_match"))},
        {"Thành phần": "4. Đầy đủ cấu trúc (15%)", "Điểm": _format_subscore_val(sub.get("section_completeness"))},
        {"Thành phần": "5. Đồng nhất ngày tháng (10%)", "Điểm": _format_subscore_val(sub.get("date_consistency"))},
    ]
    chart_df = pd.DataFrame(rows)
    st.bar_chart(chart_df.set_index("Thành phần")["Điểm"])

    unscored_notes = []
    if sub.get("title_match") is None:
        unscored_notes.append("Khớp chức danh (JD chưa ghi rõ chức danh)")
    if sub.get("date_consistency") is None:
        unscored_notes.append("Đồng nhất ngày tháng (CV có ít hơn 2 mốc thời gian)")
    if unscored_notes:
        st.caption("Mục không đủ dữ liệu để chấm đã được tự phân bổ lại trọng số: " + "; ".join(unscored_notes))

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("#### Từ khóa & Kỹ năng đã khớp")
        matched_kw = ats.get("matched_keywords") or []
        st.markdown(f"**Từ khóa JD đã khớp ({len(matched_kw)}):** {', '.join(matched_kw) or 'Chưa khớp từ khóa nào.'}")
        matched_req = ats.get("matched_required_skills") or []
        st.markdown(
            f"**Kỹ năng bắt buộc đạt ({len(matched_req)}):** {', '.join(matched_req) or 'Chưa ghi nhận.'}"
        )
        unlisted = ats.get("unlisted_evidence_skills") or []
        if unlisted:
            st.info(f"Kỹ năng có làm trong Kinh nghiệm/Dự án nhưng quên ghi ở mục Skills: {', '.join(unlisted)}")

    with col_right:
        st.markdown("#### Lỗ hổng kỹ năng & Cảnh báo ATS")
        missing_req = ats.get("missing_required_skills") or []
        if missing_req:
            st.error(f"Kỹ năng bắt buộc còn thiếu ({len(missing_req)}): {', '.join(missing_req)}")
        else:
            st.success("Không thiếu kỹ năng bắt buộc nào được trích từ JD.")

        missing_pref = ats.get("missing_preferred_skills") or []
        if missing_pref:
            st.markdown(f"**Kỹ năng ưu tiên còn thiếu:** {', '.join(missing_pref)}")

        missing_kw = ats.get("missing_keywords") or []
        if missing_kw:
            st.markdown(f"**Từ khóa JD còn thiếu:** {', '.join(missing_kw)}")

        unverified = ats.get("unverified_skills") or []
        if unverified:
            st.warning(
                f"Cảnh báo Keyword Stuffing ({len(unverified)} kỹ năng chỉ liệt kê ở Skills nhưng chưa thấy trong Kinh nghiệm/Dự án): "
                + ", ".join(unverified)
            )

    recs = ats.get("recommendations") or []
    if recs:
        st.markdown("#### Khuyến nghị kỹ thuật từ bộ chấm ATS")
        for r in recs:
            st.markdown(f"- {r}")

    st.divider()
    c_parse, c_write = st.columns(2)
    with c_parse:
        st.markdown("#### Kiểm tra khả năng đọc tài liệu (ATS Parse Check)")
        checks = parse_report.get("checks") or []
        if checks:
            chk_df = pd.DataFrame(checks).rename(
                columns={"check_id": "Tiêu chí", "status": "Trạng thái", "message": "Chi tiết"}
            )
            st.dataframe(chk_df, use_container_width=True, hide_index=True)

    with c_write:
        st.markdown("#### Đánh giá chất lượng hành văn")
        st.caption(
            f"Số câu mô tả: {writing.get('total_bullets', 0)} | "
            f"Có số liệu định lượng: {writing.get('quantified_bullets', 0)} | "
            f"Điểm hành văn: {float(writing.get('score', 0.0)):.1f}/100"
        )
        issues = writing.get("issues") or []
        if issues:
            for iss in issues[:6]:
                st.markdown(
                    f"- **[{iss.get('location', '')} - {iss.get('issue_type', '')}]** "
                    f"{iss.get('excerpt', '')} -> *{iss.get('suggestion', '')}*"
                )
        else:
            st.success("Không phát hiện lỗi mở đầu thụ động hay ngôi thứ nhất trong các câu mô tả.")


def _render_coaching_tab(payload: Dict[str, Any]) -> None:
    coaching = payload.get("coaching") or {}

    st.subheader("Đánh giá & Gợi ý cải thiện từ AI Cố vấn")
    if coaching.get("verdict_summary"):
        st.info(coaching["verdict_summary"])
    if coaching.get("score_explanation"):
        st.write(coaching["score_explanation"])

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Điểm mạnh thực tế")
        for s in coaching.get("strengths") or []:
            st.markdown(f"- {s}")
    with c2:
        st.markdown("#### Điểm yếu & Khoảng trống cần bù")
        for w in coaching.get("weaknesses") or []:
            st.markdown(f"- {w}")

    actions = coaching.get("priority_actions") or []
    if actions:
        st.markdown("#### Bảng hành động ưu tiên")
        act_df = pd.DataFrame(actions).rename(
            columns={"category": "Nhóm", "priority": "Ưu tiên", "action": "Hành động cụ thể"}
        )
        st.dataframe(act_df, use_container_width=True, hide_index=True)

    rewrites = coaching.get("bullet_rewrites") or []
    if rewrites:
        st.markdown("#### Gợi ý viết lại mô tả kinh nghiệm / dự án (Google XYZ)")
        for idx, item in enumerate(rewrites, 1):
            with st.container(border=True):
                st.markdown(f"**Gợi ý {idx} - {item.get('location', '')}**")
                st.markdown(f"*Câu gốc:* {item.get('original_bullet', '')}")
                st.code(item.get("improved_bullet", ""), language=None)
                kws = ", ".join(item.get("target_keywords") or []) or "-"
                st.caption(f"Từ khóa mục tiêu: {kws} | Lý do: {item.get('reason', '')}")

    notes = coaching.get("interview_focus_notes") or []
    if notes:
        st.markdown("#### Chuẩn bị cho vòng phỏng vấn")
        for n in notes:
            st.markdown(f"- {n}")


def _render_export_tab(payload: Dict[str, Any]) -> None:
    st.subheader("Xuất báo cáo & Kiểm tra dữ liệu bóc tách")
    stem = Path(payload.get("file_name") or "cv").stem
    rec_key = payload.get("record_id") or "latest"

    c1, c2 = st.columns(2)
    c1.download_button(
        label="Tải báo cáo đánh giá (.md)",
        data=(payload.get("report_markdown") or "").encode("utf-8"),
        file_name=f"{stem}_danh_gia_cv.md",
        mime="text/markdown",
        use_container_width=True,
        key=f"dl_report_md_{rec_key}",
    )
    export_json = json.dumps(
        {
            "file_name": payload.get("file_name"),
            "candidate_name": payload.get("candidate_name"),
            "target_role": payload.get("target_role"),
            "ats_result": payload.get("ats_result"),
            "coaching": payload.get("coaching"),
            "parsed_resume": payload.get("parsed_resume"),
            "jd_requirements": payload.get("jd_requirements"),
        },
        ensure_ascii=False,
        indent=2,
    )
    c2.download_button(
        label="Tải kết quả đầy đủ (.json)",
        data=export_json.encode("utf-8"),
        file_name=f"{stem}_danh_gia_cv.json",
        mime="application/json",
        use_container_width=True,
        key=f"dl_report_json_{rec_key}",
    )

    with st.expander("Xem CV đã chuyển sang Markdown"):
        st.code(payload.get("markdown_resume") or "", language="markdown")

    with st.expander("Xem JSON CV đã bóc tách (ParsedResume)"):
        st.json(payload.get("parsed_resume") or {})

    with st.expander("Xem JSON yêu cầu JD đã trích xuất (JobRequirements)"):
        st.json(payload.get("jd_requirements") or {})


def _render_result_view(payload: Dict[str, Any]) -> None:
    ats = payload.get("ats_result") or {}
    sub = ats.get("sub_scores") or {}
    writing = ats.get("writing_quality") or {}
    parse_report = payload.get("parse_report") or {}

    meta_parts = [
        f"**Ứng viên:** {payload.get('candidate_name') or '-'}",
        f"**Vị trí JD:** {payload.get('target_role') or '-'}",
        f"**Tệp:** `{payload.get('file_name') or '-'}`",
    ]
    if payload.get("model_used"):
        meta_parts.append(f"**Model:** `{payload['model_used']}`")
    if payload.get("created_at"):
        meta_parts.append(f"**Lưu lúc:** {payload['created_at']}")
    st.markdown(" | ".join(meta_parts))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Điểm ATS tổng", f"{float(ats.get('overall_score', 0.0)):.1f} / 100")
    m2.metric("Xếp loại", str(ats.get("match_level") or "-"))
    kw_val = sub.get("keyword_match")
    m3.metric("Khớp từ khóa JD", f"{float(kw_val):.1f}%" if kw_val is not None else "-")
    m4.metric("Hành văn CV", f"{float(writing.get('score', 0.0)):.1f} / 100")

    warn_checks = [
        c for c in (parse_report.get("checks") or [])
        if c.get("status") in ("warn", "fail")
    ]
    if warn_checks:
        st.warning(
            "Lưu ý đọc tài liệu ATS: " + "; ".join(c.get("message", "") for c in warn_checks)
        )

    tab1, tab2, tab3 = st.tabs([
        "1. Điểm ATS & Đối chiếu JD",
        "2. Đánh giá & Gợi ý AI Coach",
        "3. Dữ liệu bóc tách & Xuất báo cáo",
    ])
    with tab1:
        _render_ats_and_jd_tab(payload)
    with tab2:
        _render_coaching_tab(payload)
    with tab3:
        _render_export_tab(payload)


def main() -> None:
    st.set_page_config(page_title="AI Career Assistant - Danh gia CV theo JD", layout="wide")
    st.title("AI Career Assistant - Đánh giá CV theo Job Description")
    st.caption(
        "Chuyển CV (PDF/DOCX) sang Markdown, dùng Gemini LLM bóc tách cấu trúc, "
        "chấm điểm ATS minh bạch theo chuẩn Resume Matcher và đề xuất cải thiện cụ thể."
    )

    sample_jds = _get_cached_sample_jds()
    if "active_payload" not in st.session_state:
        st.session_state["active_payload"] = None
    if "jd_text_input" not in st.session_state:
        st.session_state["jd_text_input"] = ""
    if "last_sample_choice" not in st.session_state:
        st.session_state["last_sample_choice"] = "Tự nhập JD riêng"

    with st.sidebar:
        st.header("Cấu hình đánh giá")

        manual_api_key = st.text_input(
            "GEMINI_API_KEY (tùy chọn nếu đã có .env)",
            type="password",
            help="Hệ thống bắt buộc có GEMINI_API_KEY để bóc tách CV/JD và sinh gợi ý cải thiện.",
        )
        key_ready = has_configured_api_key(manual_api_key)
        if key_ready:
            st.success("GEMINI_API_KEY đã sẵn sàng.")
        else:
            st.error("Chưa phát hiện GEMINI_API_KEY. Hãy cấu hình tệp .env hoặc nhập khóa ở trên.")

        uploaded_file = st.file_uploader("1. Tải lên CV (PDF hoặc DOCX)", type=["pdf", "docx"])

        sample_options = ["Tự nhập JD riêng"] + list(sample_jds.keys())
        selected_sample = st.selectbox("2. Chọn nhanh JD mẫu đa ngành (tùy chọn)", options=sample_options)
        if selected_sample != st.session_state["last_sample_choice"]:
            st.session_state["last_sample_choice"] = selected_sample
            if selected_sample in sample_jds:
                st.session_state["jd_text_input"] = sample_jds[selected_sample]

        jd_text = st.text_area(
            "3. Nội dung JD mục tiêu (bắt buộc)",
            key="jd_text_input",
            height=170,
            placeholder="Dán mô tả công việc (Job Description) muốn đối chiếu tại đây...",
        )

        analyze_clicked = st.button(
            "Đánh giá CV theo JD",
            type="primary",
            use_container_width=True,
            disabled=not key_ready,
        )

        st.divider()
        st.subheader("Lịch sử đánh giá (SQLite)")
        history_items = list_analyses(limit=15, db_path=DEFAULT_DB_PATH)
        if not history_items:
            st.caption("Chưa có phiên đánh giá nào được lưu.")
        else:
            for item in history_items:
                rec_id = item["id"]
                role_txt = item["target_role"] or "JD"
                label = f"#{rec_id} {item['file_name']} - {role_txt[:18]} ({item['overall_score']:.0f}d)"
                c_lbl, c_view, c_del = st.columns([5, 2, 2])
                c_lbl.caption(label)
                if c_view.button("Xem", key=f"view_hist_{rec_id}"):
                    rec = get_analysis_by_id(rec_id, db_path=DEFAULT_DB_PATH)
                    if rec is not None:
                        st.session_state["active_payload"] = record_to_view_payload(rec)
                        st.rerun()
                if c_del.button("Xóa", key=f"del_hist_{rec_id}"):
                    delete_analysis(rec_id, db_path=DEFAULT_DB_PATH)
                    active = st.session_state.get("active_payload")
                    if active and active.get("record_id") == rec_id:
                        st.session_state["active_payload"] = None
                    st.rerun()

    if analyze_clicked:
        if uploaded_file is None:
            st.warning("Vui lòng tải lên một tệp CV định dạng PDF hoặc DOCX.")
        elif len((jd_text or "").strip()) < MIN_JD_CHARS:
            st.warning("Vui lòng nhập đầy đủ nội dung Job Description (JD) trước khi bấm Đánh giá.")
        else:
            with st.spinner("Đang chuyển CV sang Markdown, bóc tách cấu trúc bằng Gemini và chấm điểm ATS..."):
                result = run_cv_jd_evaluation(
                    file_bytes=uploaded_file.getvalue(),
                    file_name=uploaded_file.name,
                    jd_text=jd_text,
                    api_key=manual_api_key or None,
                    db_path=DEFAULT_DB_PATH,
                )
            if result.get("ok"):
                st.session_state["active_payload"] = result
                st.rerun()
            else:
                st.error(f"Không thể hoàn tất đánh giá: {result.get('error', 'Lỗi không xác định.')}")

    active_payload = st.session_state.get("active_payload")
    if active_payload:
        _render_result_view(active_payload)
    else:
        st.markdown("### Hướng dẫn sử dụng")
        st.markdown(
            "1. Đảm bảo đã có `GEMINI_API_KEY` (trong tệp `.env` hoặc nhập trực tiếp ở thanh bên trái).\n"
            "2. Tải lên tệp **CV (.pdf hoặc .docx)** thuộc bất kỳ ngành nghề nào.\n"
            "3. Dán **Job Description (JD)** mục tiêu hoặc chọn nhanh một **JD mẫu đa ngành**.\n"
            "4. Bấm **Đánh giá CV theo JD** để nhận:\n"
            "   - **Điểm ATS 5 thành phần (thang 100)** kiểu Resume Matcher, phát hiện từ khóa thiếu, Keyword Stuffing và lỗi đọc PDF.\n"
            "   - **Nhận xét & Gợi ý cải thiện Google XYZ** dựa trên dữ liệu thực tế của CV (không tự ý bịa hay sửa đè CV)."
        )


if __name__ == "__main__":
    main()
