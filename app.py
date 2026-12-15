"""Giao diện Web cho hệ thống AI Career Assistant"""

import hashlib
import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import altair as alt
import pandas as pd
import streamlit as st

from core.ats_scorer import compute_breakdown_scores, evaluate_ats
from core.cv_editor import (
    EditActionItem,
    apply_edit_action,
    build_edit_actions,
    export_resume_docx,
    export_resume_markdown,
    has_unfilled_placeholder,
    line_key_for_action,
)
from core.cv_highlighter import build_cv_highlight_report, render_cv_highlight_html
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
from core.language import detect_resume_language, placeholder_hint_for_language
from core.llm_advisor import format_coaching_markdown, generate_cv_coaching
from core.llm_client import GeminiClient, LLMClientError, MissingAPIKeyError, has_configured_api_key
from core.parsers import MIN_JD_CHARS, extract_jd_requirements, parse_resume_markdown
from core.schemas import (
    ATSParseReport,
    ATSScoreResult,
    ATSSubScores,
    CVCoachingResult,
    JobRequirements,
    ParsedResume,
    WritingQualityReport,
)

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
    """Chạy trọn luồng đánh giá CV (PDF/DOCX) theo JD"""
    cleaned_jd = (jd_text or "").strip()
    if len(cleaned_jd) < MIN_JD_CHARS:
        return {
            "ok": False,
            "error": f"Vui lòng nhập nội dung Job Description (JD) tối thiểu {MIN_JD_CHARS} ký tự",
        }

    intake = extract_cv(file_bytes, file_name=file_name)
    if not intake.is_valid:
        return {"ok": False, "error": intake.error_message or "Không thể đọc nội dung tệp CV"}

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
        return {"ok": False, "error": f"Lỗi phân tích bằng Gemini AI: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Lỗi hệ thống: {exc}"}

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
    bd = ats_result.breakdown
    if bd.ats_score is None and bd.content_score is None and bd.jd_match_score is None:
        ats_result.breakdown = compute_breakdown_scores(
            ats_result.sub_scores,
            ats_result.writing_quality,
        )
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
        "parsed_resume": parsed_resume.model_dump(),
        "jd_requirements": jd_requirements.model_dump(),
        "ats_result": ats_result.model_dump(),
        "parse_report": parse_report.model_dump(),
        "coaching": coaching.model_dump(),
        "report_markdown": report_md,
        "created_at": rec.created_at,
    }


def _format_subscore_val(val: Optional[float]) -> float:
    return float(val) if val is not None else 0.0


def _resolve_breakdown_dict(ats: Dict[str, Any]) -> Dict[str, Optional[float]]:
    bd = ats.get("breakdown") or {}
    jd_val = bd.get("jd_match_score")
    ats_val = bd.get("ats_score")
    content_val = bd.get("content_score")
    if jd_val is None and ats_val is None and content_val is None:
        sub = ATSSubScores.model_validate(ats.get("sub_scores") or {})
        writing = WritingQualityReport.model_validate(ats.get("writing_quality") or {})
        computed = compute_breakdown_scores(sub, writing)
        return {
            "jd_match_score": computed.jd_match_score,
            "ats_score": computed.ats_score,
            "content_score": computed.content_score,
        }
    return {
        "jd_match_score": jd_val,
        "ats_score": ats_val,
        "content_score": content_val,
    }


def recompute_draft_payload(
    base_payload: Dict[str, Any],
    working_resume: ParsedResume,
) -> Dict[str, Any]:
    """Tái chấm điểm ATS và tạo lại báo cáo 3 lớp cho bản nháp CV bằng Python thuần."""
    jd_requirements = JobRequirements.model_validate(base_payload.get("jd_requirements") or {})
    parse_report = ATSParseReport.model_validate(base_payload.get("parse_report") or {})
    coaching = CVCoachingResult.model_validate(base_payload.get("coaching") or {})
    ats_result = evaluate_ats(working_resume, jd_requirements)
    report_md = format_coaching_markdown(
        file_name=str(base_payload.get("file_name") or "cv"),
        resume=working_resume,
        jd=jd_requirements,
        ats_result=ats_result,
        parse_report=parse_report,
        coaching=coaching,
    )
    updated = dict(base_payload)
    updated["parsed_resume"] = working_resume.model_dump()
    updated["ats_result"] = ats_result.model_dump()
    updated["report_markdown"] = report_md
    return updated


def _build_draft_token(base_payload: Dict[str, Any]) -> str:
    raw_key = "|".join([
        str(base_payload.get("record_id") or ""),
        str(base_payload.get("file_name") or ""),
        str(base_payload.get("created_at") or ""),
        json.dumps(base_payload.get("parsed_resume") or {}, sort_keys=True, ensure_ascii=False),
    ])
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:12]


def _get_or_init_draft_state(base_payload: Dict[str, Any]) -> Dict[str, Any]:
    token = _build_draft_token(base_payload)
    current = st.session_state.get("draft_editor")
    if isinstance(current, dict) and current.get("token") == token:
        return current

    base_resume = ParsedResume.model_validate(base_payload.get("parsed_resume") or {})
    jd_req = JobRequirements.model_validate(base_payload.get("jd_requirements") or {})
    ats_res = ATSScoreResult.model_validate(base_payload.get("ats_result") or {})
    coaching = CVCoachingResult.model_validate(base_payload.get("coaching") or {})
    actions = build_edit_actions(base_resume, jd_req, ats_res, coaching)

    state: Dict[str, Any] = {
        "token": token,
        "base_resume": base_resume.model_dump(),
        "working_resume": base_resume.model_dump(),
        "actions": actions,
        "statuses": {act.action_id: "pending" for act in actions},
        "applied_texts": {},
        "undo_stack": [],
        "saved_record_id": None,
        "last_action_summary": None,
        "pending_toast": None,
    }
    st.session_state["draft_editor"] = state
    return state


def _push_draft_undo(draft_state: Dict[str, Any]) -> None:
    draft_state["undo_stack"].append((
        json.loads(json.dumps(draft_state["working_resume"], ensure_ascii=False)),
        dict(draft_state["statuses"]),
        dict(draft_state["applied_texts"]),
    ))


def _format_edited_file_name(file_name: str) -> str:
    p = Path(file_name or "cv.pdf")
    if "(Da sua)" in p.stem:
        return p.name
    suffix = p.suffix or ".pdf"
    return f"{p.stem} (Da sua){suffix}"


def _build_static_score_chart(
    rows: List[Dict[str, Any]],
    padding_inner: float = 0.35,
) -> alt.LayerChart:
    """Dựng biểu đồ cột tĩnh khóa thang 0-100, nhãn nằm ngang và tắt zoom/pan."""
    df = pd.DataFrame(rows)
    order = [r["label"] for r in rows]
    base = alt.Chart(df).encode(
        x=alt.X(
            "label:N",
            sort=order,
            scale=alt.Scale(paddingInner=padding_inner, paddingOuter=0.2),
            axis=alt.Axis(labelAngle=0, title=None, labelLimit=120, labelOverlap=False),
        ),
        y=alt.Y(
            "score:Q",
            scale=alt.Scale(domain=[0, 100], nice=False, clamp=True),
            axis=alt.Axis(title=None, values=[0, 20, 40, 60, 80, 100]),
        ),
        tooltip=[
            alt.Tooltip("full_name:N", title="Hạng mục"),
            alt.Tooltip("score:Q", title="Điểm (/100)", format=".1f"),
        ],
    )
    bars = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
    labels = base.mark_text(dy=-8, fontSize=12, fontWeight="bold").encode(
        text=alt.Text("score:Q", format=".1f"),
    )
    return (
        (bars + labels)
        .properties(
            height=250,
            padding={"top": 22, "left": 8, "right": 8, "bottom": 8},
            usermeta={"embedOptions": {"actions": False}},
        )
        .configure_view(strokeWidth=0)
    )


def _render_breakdown_tab(payload: Dict[str, Any]) -> None:
    ats = payload.get("ats_result") or {}
    sub = ats.get("sub_scores") or {}
    writing = ats.get("writing_quality") or {}
    bd = _resolve_breakdown_dict(ats)

    writing_sub_val = sub.get("writing_quality")
    if writing_sub_val is None and int(writing.get("total_bullets", 0) or 0) > 0:
        writing_sub_val = writing.get("score")

    st.markdown(
        """<style>
.st-key-breakdown_group_chart [data-testid="stElementToolbar"],
.st-key-breakdown_pillar_chart [data-testid="stElementToolbar"],
.st-key-breakdown_group_chart [data-testid="StyledFullScreenButton"],
.st-key-breakdown_pillar_chart [data-testid="StyledFullScreenButton"],
.st-key-breakdown_group_chart button[title*="fullscreen" i],
.st-key-breakdown_pillar_chart button[title*="fullscreen" i],
.st-key-breakdown_group_chart .vega-embed summary,
.st-key-breakdown_pillar_chart .vega-embed summary {
    display: none !important;
}
.st-key-breakdown_group_chart canvas,
.st-key-breakdown_pillar_chart canvas,
.st-key-breakdown_group_chart svg,
.st-key-breakdown_pillar_chart svg {
    touch-action: none;
    user-select: none;
}
</style>""",
        unsafe_allow_html=True,
    )

    c_group, c_detail = st.columns(2)
    with c_group:
        st.subheader("3 nhóm điểm")
        group_rows: List[Dict[str, Any]] = [
            {"label": "Khớp JD", "full_name": "Khớp JD (75%)", "score": _format_subscore_val(bd.get("jd_match_score"))},
            {"label": "ATS", "full_name": "Tương thích ATS (15%)", "score": _format_subscore_val(bd.get("ats_score"))},
            {
                "label": "Nội dung",
                "full_name": "Nội dung & Hành văn (10%)",
                "score": _format_subscore_val(bd.get("content_score")),
            },
        ]
        st.altair_chart(
            _build_static_score_chart(group_rows, padding_inner=0.45),
            width="stretch",
            key="breakdown_group_chart",
        )

    with c_detail:
        st.subheader("6 trụ cột ATS")
        detail_rows: List[Dict[str, Any]] = [
            {"label": "Từ khóa", "full_name": "Khớp từ khóa (40%)", "score": _format_subscore_val(sub.get("keyword_match"))},
            {"label": "Kỹ năng", "full_name": "Độ phủ kỹ năng (20%)", "score": _format_subscore_val(sub.get("skills_coverage"))},
            {"label": "Chức danh", "full_name": "Khớp chức danh (15%)", "score": _format_subscore_val(sub.get("title_match"))},
            {
                "label": "Cấu trúc",
                "full_name": "Đầy đủ cấu trúc (10%)",
                "score": _format_subscore_val(sub.get("section_completeness")),
            },
            {
                "label": "Ngày tháng",
                "full_name": "Đồng nhất ngày tháng (5%)",
                "score": _format_subscore_val(sub.get("date_consistency")),
            },
            {"label": "Hành văn", "full_name": "Hành văn & Số liệu (10%)", "score": _format_subscore_val(writing_sub_val)},
        ]
        st.altair_chart(
            _build_static_score_chart(detail_rows, padding_inner=0.32),
            width="stretch",
            key="breakdown_pillar_chart",
        )

    unscored_notes = []
    if sub.get("title_match") is None:
        unscored_notes.append("Chức danh")
    if sub.get("date_consistency") is None:
        unscored_notes.append("Ngày tháng (<2 mốc)")
    if sub.get("writing_quality") is None and int(writing.get("total_bullets", 0) or 0) == 0:
        unscored_notes.append("Hành văn")
    if unscored_notes:
        st.caption("Đã chia lại trọng số (thiếu dữ liệu): " + "; ".join(unscored_notes))

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("#### Đã khớp")
        matched_kw = ats.get("matched_keywords") or []
        st.markdown(f"**Từ khóa ({len(matched_kw)}):** {', '.join(matched_kw) or 'Chưa có.'}")
        matched_req = ats.get("matched_required_skills") or []
        st.markdown(
            f"**Kỹ năng bắt buộc ({len(matched_req)}):** {', '.join(matched_req) or 'Chưa có.'}"
        )
        unlisted = ats.get("unlisted_evidence_skills") or []
        if unlisted:
            st.info(f"Thiếu ở mục Skills: {', '.join(unlisted)}")

    with col_right:
        st.markdown("#### Còn thiếu & Cảnh báo")
        missing_req = ats.get("missing_required_skills") or []
        if missing_req:
            st.error(f"Thiếu kỹ năng bắt buộc ({len(missing_req)}): {', '.join(missing_req)}")
        else:
            st.success("Đủ kỹ năng bắt buộc.")

        missing_pref = ats.get("missing_preferred_skills") or []
        if missing_pref:
            st.markdown(f"**Thiếu ưu tiên:** {', '.join(missing_pref)}")

        missing_kw = ats.get("missing_keywords") or []
        if missing_kw:
            st.markdown(f"**Thiếu từ khóa:** {', '.join(missing_kw)}")

        unverified = ats.get("unverified_skills") or []
        if unverified:
            st.warning(
                f"Keyword Stuffing ({len(unverified)} - chưa có bằng chứng): "
                + ", ".join(unverified)
            )

    improvements = ats.get("score_improvements") or []
    if improvements:
        st.markdown("#### Lộ trình tăng điểm")
        rows_html: List[str] = []
        for imp in improvements:
            cat_title = html.escape(f"{imp.get('category', '')} - {imp.get('title', '')}")
            gain_val = float(imp.get("estimated_gain", 0.0) or 0.0)
            gain_str = html.escape(f"+{gain_val:.1f}" if gain_val > 0 else "Khuyến nghị")
            detail_str = html.escape(str(imp.get("detail", "") or ""))
            rows_html.append(
                "<tr>"
                f"<td>{cat_title}</td>"
                f"<td style=\"text-align:center;white-space:nowrap;\">{gain_str}</td>"
                f"<td>{detail_str}</td>"
                "</tr>"
            )
        roadmap_html = (
            "<style>"
            ".roadmap-table{width:100%;border-collapse:collapse;font-size:0.9rem;table-layout:fixed;}"
            ".roadmap-table th,.roadmap-table td{border:1px solid rgba(128,128,128,0.28);"
            "padding:8px 10px;text-align:left;vertical-align:top;white-space:normal;word-break:break-word;}"
            ".roadmap-table th{background:rgba(128,128,128,0.12);font-weight:600;}"
            "</style>"
            "<table class=\"roadmap-table\">"
            "<thead><tr>"
            "<th style=\"width:30%;\">Hạng mục</th>"
            "<th style=\"width:12%;text-align:center;\">Dự kiến</th>"
            "<th style=\"width:58%;\">Chi tiết</th>"
            "</tr></thead>"
            f"<tbody>{''.join(rows_html)}</tbody>"
            "</table>"
        )
        st.markdown(roadmap_html, unsafe_allow_html=True)
    else:
        recs = ats.get("recommendations") or []
        if recs:
            st.markdown("#### Khuyến nghị ATS")
            for r in recs:
                st.markdown(f"- {r}")


def _render_rewrite_tab(payload: Dict[str, Any]) -> None:
    coaching = payload.get("coaching") or {}

    st.subheader("Gợi ý viết lại (STAR / XYZ)")
    st.caption("Dựa trên dữ liệu thật của CV, không tự bịa số liệu.")

    improved_summary = (coaching.get("improved_summary") or "").strip()
    if improved_summary:
        with st.container(border=True):
            st.markdown("#### Tóm tắt")
            st.code(improved_summary, language=None, wrap_lines=True)

    rewrites = coaching.get("bullet_rewrites") or []
    if rewrites:
        st.markdown("#### Câu mô tả cần viết lại")
        for idx, item in enumerate(rewrites, 1):
            loc_txt = (item.get("location") or "").strip()
            header_txt = f"**#{idx} - {loc_txt}**" if loc_txt else f"**#{idx}**"
            with st.container(border=True):
                st.markdown(header_txt)
                st.markdown(f"*Gốc:* {item.get('original_bullet', '')}")
                st.code(item.get("improved_bullet", ""), language=None, wrap_lines=True)
                if item.get("metric_hint"):
                    st.markdown(f"**Số liệu gợi ý:** {item['metric_hint']}")
                kws = ", ".join(item.get("target_keywords") or []) or "-"
                st.caption(f"Từ khóa: {kws} | Lý do: {item.get('reason', '')}")
    elif not improved_summary:
        st.success("Không có mục cần viết lại.")


def _render_highlight_and_editor_tab(
    base_payload: Dict[str, Any],
    active_view: Dict[str, Any],
    draft_state: Dict[str, Any],
) -> None:
    token = draft_state["token"]
    actions: List[EditActionItem] = draft_state["actions"]
    statuses: Dict[str, str] = draft_state["statuses"]
    working_resume = ParsedResume.model_validate(draft_state["working_resume"])
    is_modified = draft_state["working_resume"] != draft_state["base_resume"]

    ats_view = active_view.get("ats_result") or {}
    writing_report = WritingQualityReport.model_validate(ats_view.get("writing_quality") or {})
    parse_data = active_view.get("parse_report") or {}
    parse_report = ATSParseReport.model_validate(parse_data) if parse_data else None
    highlight_report = build_cv_highlight_report(working_resume, writing_report, parse_report)

    st.subheader("Lỗi trên CV & Sửa nhanh")
    counts = highlight_report.category_counts
    h1, h2, h3 = st.columns(3)
    h1.metric("Quá dài (>40 từ)", counts.get("too_long", 0))
    h2.metric("Thiếu số liệu", counts.get("missing_metric", 0))
    h3.metric("Định dạng / Hành văn", counts.get("format_issue", 0))

    total_b = writing_report.total_bullets
    quant_b = writing_report.quantified_bullets
    pct_b = (quant_b / total_b * 100.0) if total_b > 0 else 0.0
    applied_count = sum(1 for s in statuses.values() if s == "applied")
    skipped_count = sum(1 for s in statuses.values() if s == "skipped")
    st.caption(
        f"Có số liệu: {quant_b}/{total_b} ({pct_b:.0f}%) | "
        f"Điểm nội dung: {writing_report.score:.1f}/100 | "
        f"Đã sửa: {applied_count}/{len(actions)}, bỏ qua: {skipped_count}"
    )

    def _evaluate_ats_dict(resume_obj: ParsedResume) -> Dict[str, Any]:
        jd_req = JobRequirements.model_validate(base_payload.get("jd_requirements") or {})
        return evaluate_ats(resume_obj, jd_req).model_dump()

    b1, b2, b3, b4 = st.columns([2, 2, 3, 3])
    if b1.button(
        "Hoàn tác",
        key=f"btn_undo_{token}",
        disabled=not draft_state["undo_stack"],
        use_container_width=True,
    ):
        prev_resume, prev_statuses, prev_applied = draft_state["undo_stack"].pop()
        restored_ats = _evaluate_ats_dict(ParsedResume.model_validate(prev_resume))
        undo_msg = _format_score_step_summary("Vừa hoàn tác", ats_view, restored_ats)
        draft_state["working_resume"] = prev_resume
        draft_state["statuses"] = prev_statuses
        draft_state["applied_texts"] = prev_applied
        draft_state["saved_record_id"] = None
        draft_state["last_action_summary"] = undo_msg if prev_resume != draft_state["base_resume"] else None
        draft_state["pending_toast"] = undo_msg
        st.rerun()

    if b2.button(
        "Đặt lại gốc",
        key=f"btn_reset_{token}",
        disabled=not is_modified,
        use_container_width=True,
    ):
        _push_draft_undo(draft_state)
        draft_state["working_resume"] = json.loads(
            json.dumps(draft_state["base_resume"], ensure_ascii=False)
        )
        draft_state["statuses"] = {act.action_id: "pending" for act in actions}
        draft_state["applied_texts"] = {}
        draft_state["saved_record_id"] = None
        draft_state["last_action_summary"] = None
        draft_state["pending_toast"] = "Đã khôi phục toàn bộ CV về bản gốc."
        st.rerun()

    if b3.button(
        "Lưu vào lịch sử",
        key=f"btn_save_draft_{token}",
        disabled=not is_modified,
        use_container_width=True,
    ):
        new_id = save_analysis(
            file_name=_format_edited_file_name(str(base_payload.get("file_name") or "cv.pdf")),
            jd_text=str(base_payload.get("jd_text") or ""),
            markdown_resume=export_resume_markdown(working_resume),
            parsed_resume=working_resume,
            jd_requirements=JobRequirements.model_validate(base_payload.get("jd_requirements") or {}),
            ats_result=ATSScoreResult.model_validate(active_view.get("ats_result") or {}),
            parse_report=ATSParseReport.model_validate(base_payload.get("parse_report") or {}),
            coaching=CVCoachingResult.model_validate(base_payload.get("coaching") or {}),
            model_used=str(base_payload.get("model_used") or ""),
            db_path=DEFAULT_DB_PATH,
        )
        draft_state["saved_record_id"] = new_id
        st.rerun()

    stem = Path(str(base_payload.get("file_name") or "cv")).stem
    b4.download_button(
        label="Tải CV (.docx)",
        data=export_resume_docx(working_resume),
        file_name=f"{stem}_da_sua.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        key=f"dl_edited_docx_{token}",
        use_container_width=True,
    )

    if draft_state.get("saved_record_id"):
        st.success(f"Đã lưu phiên #{draft_state['saved_record_id']}.")

    base_resume_obj = ParsedResume.model_validate(draft_state["base_resume"])
    cv_lang = detect_resume_language(base_resume_obj)
    ph_hint = placeholder_hint_for_language(cv_lang)

    # Ánh xạ số thứ tự #1, #2... giữa danh sách thẻ trái và bản xem trước CV phải
    badge_map: Dict[Any, List[str]] = {}
    for card_idx, action in enumerate(actions, 1):
        if statuses.get(action.action_id, "pending") != "pending":
            continue
        badge_label = f"#{card_idx}"
        l_key = line_key_for_action(action)
        if l_key is not None:
            badge_map.setdefault(l_key, []).append(badge_label)
        elif action.kind == "date_format":
            for hk in highlight_report.line_map:
                if hk[2] == "date":
                    badge_map.setdefault(hk, []).append(badge_label)

    col_left, col_right = st.columns([4, 8])
    with col_left:
        st.markdown(f"#### Đề xuất ({len(actions)})")
        with st.container(height=720, border=False, key=f"tab2_actions_scroll_{token}"):
            if not actions:
                st.info("Không có đề xuất sửa.")
            for card_idx, action in enumerate(actions, 1):
                status = statuses.get(action.action_id, "pending")
                status_tag = {"pending": "Chờ duyệt", "applied": "Đã sửa", "skipped": "Bỏ qua"}.get(
                    status, status
                )
                with st.container(border=True):
                    st.markdown(f"**#{card_idx} {action.title}** ({status_tag})")
                    st.caption(f"Vị trí: {action.location}")

                    if status == "pending":
                        if action.editable:
                            edited_val = st.text_area(
                                "Nội dung sửa:",
                                value=action.proposed_text,
                                height=88,
                                key=f"draft_input_{token}_{action.action_id}",
                            )
                            if has_unfilled_placeholder(edited_val):
                                st.caption(f"Thay {ph_hint} bằng số thật trước khi áp dụng.")
                        else:
                            st.markdown(f"*Đề xuất:* {action.proposed_text}")
                            edited_val = action.proposed_text

                        if action.metric_hint:
                            st.caption(f"Số liệu gợi ý: {action.metric_hint}")
                        if action.reason:
                            st.caption(f"Lý do: {action.reason}")

                        c_ok, c_skip = st.columns(2)
                        if c_ok.button(
                            "Áp dụng",
                            key=f"btn_apply_{token}_{action.action_id}",
                            type="primary",
                            use_container_width=True,
                        ):
                            _push_draft_undo(draft_state)
                            next_resume = apply_edit_action(working_resume, action, custom_text=edited_val)
                            next_ats = _evaluate_ats_dict(next_resume)
                            step_msg = _format_score_step_summary(
                                f"Vừa áp dụng #{card_idx}",
                                ats_view,
                                next_ats,
                                unfilled_placeholder=has_unfilled_placeholder(edited_val),
                                placeholder_hint=ph_hint,
                            )
                            draft_state["working_resume"] = next_resume.model_dump()
                            draft_state["statuses"][action.action_id] = "applied"
                            draft_state["applied_texts"][action.action_id] = edited_val
                            draft_state["saved_record_id"] = None
                            draft_state["last_action_summary"] = step_msg
                            draft_state["pending_toast"] = step_msg
                            st.rerun()
                        if c_skip.button(
                            "Bỏ qua",
                            key=f"btn_skip_{token}_{action.action_id}",
                            use_container_width=True,
                        ):
                            _push_draft_undo(draft_state)
                            draft_state["statuses"][action.action_id] = "skipped"
                            st.rerun()

                    elif status == "applied":
                        applied_txt = draft_state["applied_texts"].get(action.action_id, action.proposed_text)
                        st.success("Đã áp dụng.")
                        st.code(applied_txt, language=None, wrap_lines=True)
                        if has_unfilled_placeholder(applied_txt):
                            st.caption(f"Còn {ph_hint}, chưa tính có số liệu.")
                    else:
                        st.caption("Đã bỏ qua.")

    with col_right:
        st.markdown("#### Xem trước CV")
        with st.container(height=720, border=False, key=f"tab2_preview_scroll_{token}"):
            st.markdown(render_cv_highlight_html(highlight_report, badge_map=badge_map), unsafe_allow_html=True)


_STICKY_SCORE_BAR_CSS = """<style>
div[data-testid="stMainBlockContainer"] .st-key-sticky_score_bar,
div[data-testid="stMainBlockContainer"] div[data-testid="stLayoutWrapper"]:has(> .st-key-sticky_score_bar) {
    position: sticky !important;
    top: 3.75rem;
    z-index: 99;
    background-color: #0e1117;
    background-color: light-dark(#ffffff, #0e1117);
    border: 1px solid rgba(128, 128, 128, 0.28);
    border-radius: 10px;
    padding: 0.5rem 0.85rem 0.45rem 0.85rem;
    margin-bottom: 0.35rem;
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.16);
}
div[data-testid="stMainBlockContainer"] div[data-testid="stLayoutWrapper"]:has(> .st-key-sticky_score_bar) > .st-key-sticky_score_bar {
    position: static !important;
    border: none;
    box-shadow: none;
    padding: 0;
    margin: 0;
    background: transparent;
}
.st-key-sticky_score_bar [data-testid="stMetricValue"] {
    font-size: 1.6rem;
    line-height: 1.2;
}
.st-key-sticky_score_bar [data-testid="stMetricLabel"] p,
.st-key-sticky_score_bar [data-testid="stMetricDelta"] {
    font-size: 0.82rem;
}
.st-key-sticky_score_bar [data-testid="stCaptionContainer"] p {
    margin-bottom: 0;
    font-size: 0.82rem;
}
@media (max-width: 640px) {
    div[data-testid="stMainBlockContainer"] .st-key-sticky_score_bar,
    div[data-testid="stMainBlockContainer"] div[data-testid="stLayoutWrapper"]:has(> .st-key-sticky_score_bar) {
        position: static !important;
    }
}
</style>"""


def _metric_delta_text(
    is_modified: bool,
    cur_val: Optional[float],
    base_val: Optional[float],
) -> Optional[str]:
    if not is_modified or cur_val is None or base_val is None:
        return None
    diff = float(cur_val) - float(base_val)
    if abs(diff) < 0.05:
        return None
    return f"{diff:+.1f}"


def _format_score_step_summary(
    action_label: str,
    before_ats: Dict[str, Any],
    after_ats: Dict[str, Any],
    unfilled_placeholder: bool = False,
    placeholder_hint: str = "[điền số liệu: ...]",
) -> str:
    """Tóm tắt mức tăng/giảm điểm ngay sau khi áp dụng hoặc hoàn tác một đề xuất."""
    before_total = float(before_ats.get("overall_score", 0.0))
    after_total = float(after_ats.get("overall_score", 0.0))
    total_diff = after_total - before_total

    before_bd = _resolve_breakdown_dict(before_ats)
    after_bd = _resolve_breakdown_dict(after_ats)
    pillar_parts: List[str] = []
    for key, label in (
        ("jd_match_score", "Khớp JD"),
        ("ats_score", "ATS"),
        ("content_score", "Nội dung"),
    ):
        b_val = before_bd.get(key)
        a_val = after_bd.get(key)
        if b_val is not None and a_val is not None:
            diff = float(a_val) - float(b_val)
            if abs(diff) >= 0.05:
                pillar_parts.append(f"{label} {diff:+.1f}")

    if abs(total_diff) >= 0.05 or pillar_parts:
        msg = f"{action_label}: Tổng {before_total:.1f} -> {after_total:.1f} ({total_diff:+.1f} điểm)"
        if pillar_parts:
            msg += " | " + " | ".join(pillar_parts)
        return msg
    if unfilled_placeholder:
        return (
            f"{action_label}: Điểm chưa đổi ({after_total:.1f}/100) - "
            f"hãy thay {placeholder_hint} bằng số thật để tăng điểm Nội dung."
        )
    return f"{action_label}: Điểm tổng giữ nguyên ({after_total:.1f}/100)."


def _render_result_view(payload: Dict[str, Any]) -> None:
    draft_state = _get_or_init_draft_state(payload)
    pending_toast = draft_state.get("pending_toast")
    if pending_toast:
        draft_state["pending_toast"] = None
        st.toast(str(pending_toast))
    working_resume = ParsedResume.model_validate(draft_state["working_resume"])
    is_modified = draft_state["working_resume"] != draft_state["base_resume"]
    active_view = recompute_draft_payload(payload, working_resume) if is_modified else payload

    ats = active_view.get("ats_result") or {}
    base_ats = payload.get("ats_result") or {}
    parse_report = active_view.get("parse_report") or {}
    bd = _resolve_breakdown_dict(ats)
    base_bd = _resolve_breakdown_dict(base_ats)

    meta_parts = [
        f"**Ứng viên:** {active_view.get('candidate_name') or '-'}",
        f"**Vị trí:** {active_view.get('target_role') or '-'}",
        f"**Tệp:** `{active_view.get('file_name') or '-'}`",
    ]
    if active_view.get("model_used"):
        meta_parts.append(f"**Model:** `{active_view['model_used']}`")
    if active_view.get("created_at"):
        meta_parts.append(f"**Lưu:** {active_view['created_at']}")
    if is_modified:
        meta_parts.append("**Bản nháp đã sửa**")
    st.markdown(" | ".join(meta_parts))

    cur_overall = float(ats.get("overall_score", 0.0))
    base_overall = float(base_ats.get("overall_score", 0.0))
    overall_diff = cur_overall - base_overall
    match_level = str(ats.get("match_level") or "-")

    jd_val = bd.get("jd_match_score")
    ats_val = bd.get("ats_score")
    content_val = bd.get("content_score")

    with st.container(key="sticky_score_bar"):
        m1, m2, m3, m4 = st.columns(4)
        if is_modified and abs(overall_diff) >= 0.05:
            m1.metric(
                "Tổng điểm",
                f"{cur_overall:.1f} / 100",
                delta=f"{overall_diff:+.1f} ({match_level})",
                delta_color="normal",
            )
        else:
            m1.metric(
                "Tổng điểm",
                f"{cur_overall:.1f} / 100",
                delta=match_level,
                delta_color="off",
            )
        m2.metric(
            "Khớp JD (75%)",
            f"{float(jd_val):.1f} / 100" if jd_val is not None else "-",
            delta=_metric_delta_text(is_modified, jd_val, base_bd.get("jd_match_score")),
        )
        m3.metric(
            "ATS (15%)",
            f"{float(ats_val):.1f} / 100" if ats_val is not None else "-",
            delta=_metric_delta_text(is_modified, ats_val, base_bd.get("ats_score")),
        )
        m4.metric(
            "Nội dung (10%)",
            f"{float(content_val):.1f} / 100" if content_val is not None else "-",
            delta=_metric_delta_text(is_modified, content_val, base_bd.get("content_score")),
        )
        if is_modified or draft_state.get("last_action_summary"):
            status_bits: List[str] = []
            if is_modified:
                applied_count = sum(1 for s in draft_state["statuses"].values() if s == "applied")
                total_actions = len(draft_state["actions"])
                status_bits.append(
                    f"Bản nháp đã sửa ({applied_count}/{total_actions} đề xuất) | "
                    f"Gốc: {base_overall:.1f} -> Hiện tại: {cur_overall:.1f} ({overall_diff:+.1f} điểm)"
                )
            if draft_state.get("last_action_summary"):
                status_bits.append(str(draft_state["last_action_summary"]))
            st.caption(" | ".join(status_bits))

    stem = Path(active_view.get("file_name") or "cv").stem
    rec_key = active_view.get("record_id") or "latest"
    dl_c1, dl_c2 = st.columns(2)
    dl_c1.download_button(
        label="Tải báo cáo (.md)",
        data=(active_view.get("report_markdown") or "").encode("utf-8"),
        file_name=f"{stem}_danh_gia_cv.md",
        mime="text/markdown",
        use_container_width=True,
        key=f"dl_report_md_{rec_key}",
    )
    export_json = json.dumps(
        {
            "file_name": active_view.get("file_name"),
            "candidate_name": active_view.get("candidate_name"),
            "target_role": active_view.get("target_role"),
            "ats_result": active_view.get("ats_result"),
            "parse_report": active_view.get("parse_report"),
            "coaching": active_view.get("coaching"),
        },
        ensure_ascii=False,
        indent=2,
    )
    dl_c2.download_button(
        label="Tải JSON (.json)",
        data=export_json.encode("utf-8"),
        file_name=f"{stem}_danh_gia_cv.json",
        mime="application/json",
        use_container_width=True,
        key=f"dl_report_json_{rec_key}",
    )

    warn_checks = [
        c for c in (parse_report.get("checks") or [])
        if c.get("status") in ("warn", "fail")
    ]
    if warn_checks:
        st.warning(
            "Cảnh báo đọc file: " + "; ".join(c.get("message", "") for c in warn_checks)
        )

    tab1, tab2, tab3 = st.tabs([
        "1. Điểm thành phần",
        "2. Lỗi & Sửa CV",
        "3. Gợi ý viết lại",
    ])
    with tab1:
        _render_breakdown_tab(active_view)
    with tab2:
        _render_highlight_and_editor_tab(payload, active_view, draft_state)
    with tab3:
        _render_rewrite_tab(active_view)

    st.markdown(_STICKY_SCORE_BAR_CSS, unsafe_allow_html=True)


def main() -> None:
    st.set_page_config(page_title="AI Career Assistant - Danh gia CV theo JD", layout="wide")
    st.title("AI Career Assistant")
    st.caption("Đánh giá CV (PDF/DOCX) theo JD bằng ATS + Gemini AI.")

    if "active_payload" not in st.session_state:
        st.session_state["active_payload"] = None
    if "jd_text_input" not in st.session_state:
        st.session_state["jd_text_input"] = ""

    with st.sidebar:
        st.header("Cấu hình")

        manual_api_key = st.text_input(
            "GEMINI_API_KEY",
            type="password",
            help="Bắt buộc (dùng .env hoặc nhập tại đây).",
        )
        st.session_state["manual_api_key"] = manual_api_key
        key_ready = has_configured_api_key(manual_api_key)
        if key_ready:
            st.success("API key sẵn sàng.")
        else:
            st.error("Thiếu GEMINI_API_KEY.")

        uploaded_file = st.file_uploader("1. Tải CV (PDF/DOCX)", type=["pdf", "docx"])

        jd_text = st.text_area(
            "2. Dán JD 1 vị trí mục tiêu (bắt buộc)",
            key="jd_text_input",
            height=200,
            placeholder="Dán mô tả công việc (JD) của 1 vị trí cụ thể tại đây...",
        )
        if len((jd_text or "").strip()) < MIN_JD_CHARS:
            st.caption(f"Nhập JD cho 1 vị trí cụ thể (tối thiểu {MIN_JD_CHARS} ký tự).")

        analyze_clicked = st.button(
            "Đánh giá CV",
            type="primary",
            use_container_width=True,
            disabled=not key_ready,
        )

        st.divider()
        st.subheader("Lịch sử")
        history_items = list_analyses(limit=15, db_path=DEFAULT_DB_PATH)
        if not history_items:
            st.caption("Chưa có lịch sử.")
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
            st.warning("Chưa tải lên tệp CV.")
        elif len((jd_text or "").strip()) < MIN_JD_CHARS:
            st.warning("Chưa nhập đủ nội dung JD.")
        else:
            with st.spinner("Đang phân tích CV..."):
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
                st.error(f"Lỗi đánh giá: {result.get('error', 'Không xác định.')}")

    active_payload = st.session_state.get("active_payload")
    if active_payload:
        _render_result_view(active_payload)
    else:
        st.markdown("### Bắt đầu nhanh")
        st.markdown(
            "1. Nhập `GEMINI_API_KEY` (hoặc dùng `.env`).\n"
            "2. Tải **CV (PDF/DOCX)** và dán **JD** ở thanh bên trái.\n"
            "3. Bấm **Đánh giá CV** để xem: **Điểm thành phần**, **Lỗi & Sửa CV**, và **Gợi ý viết lại**."
        )


if __name__ == "__main__":
    main()
