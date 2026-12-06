import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field

from core.career_transitions import (
    CareerTransitionKnowledgeBase,
    DEFAULT_LINKEDIN_JDS_PATH,
    ITJDBenchmark,
    TransitionDatasetContext,
    format_jd_benchmark_block,
    format_transition_prompt_block,
    get_it_jd_benchmark,
)
from core.skills_extractor import extract_transferable_skills

# Khởi tạo an toàn cho google-genai
try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False


# =====================================================================
# PYDANTIC SCHEMAS CHO NHÁNH A: ĐÁNH GIÁ CV NGÀNH CNTT (THANG CHUẨN IT)
# =====================================================================

class QuickRecommendation(BaseModel):
    category: str = Field(
        description="Nhóm đề xuất: Kỹ năng CNTT / Dự án & Kinh nghiệm / Số liệu đo lường / Trình bày"
    )
    action: str = Field(
        description="Hành động cụ thể, ngắn gọn ứng viên cần làm ngay để tăng điểm CV"
    )
    priority: str = Field(
        description="Mức độ ưu tiên: Cao / Trung bình / Khuyến khích"
    )


class ScoreReasoning(BaseModel):
    strengths: List[str] = Field(
        description="Danh sách các điểm sáng kỹ thuật nổi bật giúp ứng viên ghi điểm"
    )
    weaknesses: List[str] = Field(
        description="Các lỗ hổng kỹ năng, thiếu số liệu hoặc câu từ khiến CV bị trừ điểm"
    )
    detailed_explanation: str = Field(
        description="Lý giải toàn diện vì sao CV đạt mức điểm này trên thang chuẩn CNTT"
    )


class ExperienceBulletRewrite(BaseModel):
    original_description: str = Field(
        description="Đoạn mô tả ban đầu trích xuất từ CV của ứng viên (hoặc tóm tắt ngắn)"
    )
    improved_bullet_point: str = Field(
        description="Dòng mô tả viết lại chuẩn ATS theo công thức Google XYZ (Action Verb + Kỹ thuật + Metrics)"
    )
    highlighted_skills: List[str] = Field(
        description="Các từ khóa kỹ thuật CNTT cốt lõi được lồng ghép nổi bật"
    )
    why_it_is_better: str = Field(
        description="Giải thích ngắn gọn vì sao cách viết mới thuyết phục hơn"
    )


class CVAdviceResult(BaseModel):
    overall_score: float = Field(
        description="Điểm số đánh giá tổng hợp của CV trên thang chuẩn CNTT (0-100)"
    )
    match_level: str = Field(
        description="Xếp loại mức độ phù hợp: 'Excellent Match', 'Good Match', hoặc 'Low Match'"
    )
    domain: str = Field(
        description="Nhóm ngành đánh giá (mặc định: 'it')"
    )
    verdict_summary: str = Field(
        description="Nhận định cô đọng 1-2 câu về hồ sơ ứng viên trên thang chuẩn CNTT"
    )
    score_reasoning: ScoreReasoning = Field(
        description="Phân tích và lý giải chi tiết vì sao có kết quả điểm như vậy"
    )
    short_recommendations: List[QuickRecommendation] = Field(
        description="Danh sách 3-4 đề xuất hành động ngắn gọn để ứng viên tăng điểm ngay"
    )
    rewritten_bullets: List[ExperienceBulletRewrite] = Field(
        description="Danh sách các gạch đầu dòng dự án/kinh nghiệm viết lại theo công thức Google XYZ"
    )
    jd_benchmark_summary: str = Field(
        description="Tóm tắt đối chiếu với yêu cầu tuyển dụng CNTT thực tế từ LinkedIn JDs hoặc JD mục tiêu"
    )


# =====================================================================
# PYDANTIC SCHEMAS CHO NHÁNH B: HIỆU CHỈNH CV TRÁI NGÀNH (JOBHOP / ESCO)
# =====================================================================

class ITLiteRoleSuggestion(BaseModel):
    role_name: str = Field(
        description="Tên vị trí IT-lite đề xuất (Ví dụ: Business Analyst, Data Analyst, QA/QC Tester)"
    )
    esco_code: str = Field(
        description="Mã nghề chuẩn ESCO trích từ dữ liệu Career Transitions (Ví dụ: 2511.3, 2511.9)"
    )
    fit_score: float = Field(
        description="Mức độ phù hợp ước tính trên thang 100 dựa trên hồ sơ và bằng chứng chuyển nghề"
    )
    transition_evidence: str = Field(
        description="Bằng chứng thống kê chuyển nghề thực tế từ JobHop/ESCO (số lượt, cặp nghề nguồn -> đích)"
    )
    why_it_fits: str = Field(
        description="Lý do kỹ năng và kinh nghiệm ngành cũ của ứng viên có lợi thế ở vị trí này"
    )
    bridging_skills_needed: List[str] = Field(
        description="3-5 kỹ năng cầu nối trọng tâm cần học thêm để sẵn sàng ứng tuyển"
    )


class ExperienceReframeItem(BaseModel):
    original_experience: str = Field(
        description="Kinh nghiệm hoặc đầu việc gốc từ CV ngành cũ của ứng viên"
    )
    reframed_bullet_point: str = Field(
        description="Gạch đầu dòng viết lại theo ngôn ngữ IT-lite chuẩn Google XYZ (giữ trung thực bối cảnh gốc)"
    )
    highlighted_transferable_skills: List[str] = Field(
        description="Các kỹ năng chuyển đổi được làm nổi bật (VD: Data Analysis, Stakeholder Management, QA)"
    )
    relevance_to_target_role: str = Field(
        description="Giải thích ngắn gọn vì sao cách diễn đạt mới thuyết phục nhà tuyển dụng IT-lite"
    )


class CapstoneProjectProposal(BaseModel):
    title: str = Field(
        description="Tên đồ án nghiệp vụ thay thế tận dụng kiến thức ngành cũ"
    )
    target_role: str = Field(
        description="Vị trí IT-lite mục tiêu của đồ án này"
    )
    domain_leverage: str = Field(
        description="Cách đồ án tận dụng lợi thế nghiệp vụ từ ngành gốc của ứng viên"
    )
    deliverables: List[str] = Field(
        description="Các sản phẩm đầu ra cụ thể đưa vào Portfolio/CV (File SRS, SQL Script, Dashboard, Test Plan)"
    )
    execution_steps: List[str] = Field(
        description="Các bước thực hiện đồ án từ đầu đến khi hoàn thiện portfolio"
    )
    expected_cv_bullet: str = Field(
        description="Dòng mô tả mẫu chuẩn Google XYZ ứng viên có thể đưa vào CV sau khi làm xong đồ án"
    )


class RoadmapPhase(BaseModel):
    phase: str = Field(
        description="Giai đoạn lộ trình (Ví dụ: Tháng 1: Nền tảng & Cầu nối kỹ năng)"
    )
    goals: List[str] = Field(
        description="Danh sách các mục tiêu hành động cụ thể trong giai đoạn này"
    )
    recommended_tools: List[str] = Field(
        description="Các công cụ thực hành ưu tiên (VD: SQL, Power BI, Figma, Postman, Jira)"
    )


class CareerTransitionAdviceResult(BaseModel):
    source_domain: str = Field(
        description="Nhóm ngành gốc của ứng viên (ECONOMICS, EDUCATION, HEALTHCARE, ...)"
    )
    recommended_primary_role: str = Field(
        description="Vị trí IT-lite ưu tiên số 1 phù hợp nhất để chuyển ngành"
    )
    readiness_score: float = Field(
        description="Điểm mức độ sẵn sàng chuyển ngành trên thang 100"
    )
    readiness_level: str = Field(
        description="Phân loại: 'High Readiness' (>=75), 'Moderate Readiness' (>=55), hoặc 'Early Exploration' (<55)"
    )
    executive_summary: str = Field(
        description="Tóm tắt chiến lược chuyển ngành và hiệu chỉnh đánh giá thang CNTT trong 2-3 câu"
    )
    dataset_evidence_summary: str = Field(
        description="Tóm tắt bằng chứng dữ liệu thực tế từ JobHop/ESCO và LinkedIn JDs củng cố nhận xét"
    )
    transferable_strengths: List[str] = Field(
        description="Những thế mạnh chuyển đổi nổi bật ứng viên đang có sẵn từ CV ngành gốc"
    )
    skill_gaps_for_transition: List[str] = Field(
        description="Các lỗ hổng kỹ năng cầu nối cần lấp đầy khi sang IT-lite"
    )
    recommended_it_lite_roles: List[ITLiteRoleSuggestion] = Field(
        description="Top 2-3 vị trí IT-lite phù hợp nhất kèm mã ESCO và dẫn chứng dataset"
    )
    reframed_experiences: List[ExperienceReframeItem] = Field(
        description="Danh sách kinh nghiệm ngành cũ được tái cấu trúc (Re-framing) theo ngôn ngữ IT-lite"
    )
    capstone_projects: List[CapstoneProjectProposal] = Field(
        description="1-2 đồ án nghiệp vụ thực chiến giúp thay thế khoảng trống đồ án IT"
    )
    transition_roadmap: List[RoadmapPhase] = Field(
        description="Lộ trình hành động chuyển ngành 90 ngày (3 giai đoạn)"
    )
    quick_actions: List[QuickRecommendation] = Field(
        description="3-4 hành động ưu tiên có thể làm ngay trong tuần này để nâng cấp CV"
    )


# =====================================================================
# SYSTEM PROMPTS CHO GEMINI
# =====================================================================

SYSTEM_PROMPT_IT_CV_ADVISOR = """
Bạn là một Senior Technical Recruiter & Principal IT Engineer đánh giá CV ứng tuyển lĩnh vực Công nghệ thông tin (Software, Data, Cloud/DevOps, Systems/QA).
Nhiệm vụ của bạn là đưa ra đánh giá trung thực dựa trên điểm ATS thang CNTT và dữ liệu JD tham chiếu:

1. LÝ GIẢI ĐIỂM SỐ MINH BẠCH:
   - Tận dụng điểm ATS 4 trụ cột, danh sách kỹ năng nhận diện và Skill Gap để giải thích rõ điểm mạnh/điểm trừ.
   - Không bịa đặt kỹ năng, công cụ hay số liệu không có trong CV gốc.
2. ĐỀ XUẤT HÀNH ĐỘNG NGẮN GỌN (3-4 mục):
   - Tập trung bù Skill Gap trọng tâm theo chuẩn CNTT hoặc JD mục tiêu và bổ sung số liệu đo lường.
3. VIẾT LẠI MÔ TẢ CHUẨN GOOGLE XYZ:
   - Viết lại 2-3 gạch đầu dòng dự án hoặc kinh nghiệm theo công thức: "Đạt được [X], đo lường bằng [Y], thông qua việc làm [Z]" giữ trung thực bối cảnh gốc.
""".strip()


SYSTEM_PROMPT_CAREER_TRANSITION = """
Bạn là một Senior Career Transition Coach & IT-lite Hiring Manager chuyên hiệu chỉnh nhận xét cho ứng viên trái ngành sau khi CV đã được chấm trên thang chuẩn CNTT.

QUY TẮC BẮT BUỘC:
1. TRUNG THỰC DỮ LIỆU (STRICT GROUNDING): Chỉ trích dẫn mã ESCO, số lượt chuyển đổi và kỹ năng JD CNTT nằm trong khối dữ liệu JobHop/ESCO và LinkedIn JDs được cung cấp; tuyệt đối không tự bịa số liệu thống kê hay mã ESCO mới.
2. HIỆU CHỈNH CÔNG BẰNG THANG CNTT: Phân biệt rõ điểm Nền tảng CV (/45) với Độ sẵn sàng CNTT (/55); ghi nhận đúng năng lực ngành gốc trước khi đề xuất lộ trình chuyển sang nhóm IT-lite.
3. TÁI CẤU TRÚC KINH NGHIỆM (RE-FRAMING EXPERIENCE): Viết lại chính kinh nghiệm ngành cũ sang ngôn ngữ IT-lite theo công thức Google XYZ, khai thác tối đa Transferable Skills.
4. ĐỒ ÁN NGHIỆP VỤ & LỘ TRÌNH 90 NGÀY: Đề xuất 1-2 đồ án cầu nối gắn với ngành gốc và chia rõ lộ trình 3 tháng với công cụ cụ thể (SQL, Power BI, Postman, Jira, Figma, BPMN...).
""".strip()


# =====================================================================
# LỚP ĐIỀU PHỐI LLM ADVISOR 2 NHÁNH
# =====================================================================

class LLMAdvisor:
    """
    Bộ điều phối Cố vấn AI 2 nhánh sử dụng Gemini Structured Outputs (tự fallback offline):
    - Nhánh A (CV CNTT): Đánh giá, lý giải điểm thang CNTT và viết lại mô tả Google XYZ.
    - Nhánh B (CV trái ngành): Hiệu chỉnh nhận xét bằng JobHop/ESCO + LinkedIn IT JDs.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: str = "gemini-flash-lite-latest",
        transition_dataset_dir: Optional[Path] = None,
        jds_csv_path: Optional[Path] = None,
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            env_path = os.path.join(os.getcwd(), ".env")
            if os.path.exists(env_path):
                try:
                    with open(env_path, "r", encoding="utf-8") as f:
                        for line in f:
                            clean_line = line.strip()
                            if clean_line.startswith("GEMINI_API_KEY="):
                                self.api_key = clean_line.split("=", 1)[1].strip().strip('"').strip("'")
                                break
                except Exception:
                    pass

        self.model_name = model_name
        self.client = None
        self.jds_csv_path = Path(jds_csv_path) if jds_csv_path is not None else DEFAULT_LINKEDIN_JDS_PATH
        self.transition_kb = CareerTransitionKnowledgeBase(dataset_dir=transition_dataset_dir)

        if self.api_key and GENAI_AVAILABLE:
            try:
                self.client = genai.Client(api_key=self.api_key)
            except Exception:
                self.client = None

    @property
    def is_connected(self) -> bool:
        """Kiểm tra Gemini Client đã được khởi tạo thành công hay chưa."""
        return self.client is not None

    def _call_gemini_structured(
        self,
        prompt: str,
        system_instruction: str,
        response_schema: Any,
    ) -> Optional[Any]:
        """Gọi Gemini API với Pydantic Structured Outputs và auto-fallback qua các model dự phòng."""
        if not self.client:
            return None

        models_to_try = [self.model_name] + [
            m for m in ("gemini-flash-latest", "gemini-3.8-flash") if m != self.model_name
        ]
        for target_model in models_to_try:
            try:
                response = self.client.models.generate_content(
                    model=target_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=0.3,
                    ),
                )
                if response.parsed:
                    return response.parsed
            except Exception:
                continue
        return None

    @staticmethod
    def _extract_candidate_lines(sections: Dict[str, str], limit: int = 2) -> List[str]:
        """Trích tối đa `limit` dòng mô tả có nghĩa từ Projects hoặc Experience để viết lại."""
        raw_text = (sections.get("projects") or sections.get("experience") or "").strip()
        lines: List[str] = []
        for line in raw_text.splitlines():
            clean_l = re.sub(r"^[\-\*•\d\.\)\s]+", "", line).strip()
            if len(clean_l) >= 25 and not clean_l.endswith(":"):
                lines.append(clean_l)
            if len(lines) >= limit:
                break
        return lines

    # =====================================================================
    # BỘ ĐIỀU PHỐI THỐNG NHẤT 2 NHÁNH
    # =====================================================================

    def advise(
        self,
        sections: Dict[str, str],
        ats_score_result: Any,
        all_found_skills: Optional[Dict[str, List[str]]] = None,
        structured_markdown: Optional[str] = None,
        jd_text: Optional[str] = None,
        target_role: Optional[str] = None,
        use_llm: bool = True,
    ) -> Union[CVAdviceResult, CareerTransitionAdviceResult]:
        """Điều phối nhận xét AI tự động theo cờ `is_cross_domain` của ATS Scorer."""
        if getattr(ats_score_result, "is_cross_domain", False):
            return self.advise_cross_domain_cv(
                sections=sections,
                ats_score_result=ats_score_result,
                all_found_skills=all_found_skills,
                structured_markdown=structured_markdown,
                target_role=target_role,
                use_llm=use_llm,
            )
        return self.advise_it_cv(
            sections=sections,
            ats_score_result=ats_score_result,
            all_found_skills=all_found_skills,
            structured_markdown=structured_markdown,
            jd_text=jd_text,
            use_llm=use_llm,
        )

    # =====================================================================
    # NHÁNH A: ĐÁNH GIÁ & TỐI ƯU CV NGÀNH CNTT (THANG CHUẨN CNTT)
    # =====================================================================

    def advise_it_cv(
        self,
        sections: Dict[str, str],
        ats_score_result: Optional[Any],
        all_found_skills: Optional[Dict[str, List[str]]] = None,
        structured_markdown: Optional[str] = None,
        jd_text: Optional[str] = None,
        use_llm: bool = True,
    ) -> CVAdviceResult:
        """Đánh giá, lý giải điểm và viết lại bullet Google XYZ cho CV ngành CNTT."""
        resolved_skills = all_found_skills or {}
        jd_benchmark = get_it_jd_benchmark("Software Developer", jds_csv_path=self.jds_csv_path)

        if use_llm and self.client:
            content_block = (
                f"### CẤU TRÚC CHI TIẾT CV (MARKDOWN):\n{structured_markdown}"
                if structured_markdown
                else f"### NỘI DUNG DỰ ÁN & KINH NGHIỆM:\n{(sections.get('projects') or sections.get('experience') or '(Chưa có chi tiết)').strip()}"
            )
            missing_skills = getattr(ats_score_result, "missing_skills", {}) if ats_score_result else {}
            ats_context = ""
            if ats_score_result:
                ats_context = (
                    f"### KẾT QUẢ ATS SCORER (THANG CHUẨN CNTT):\n"
                    f"- Tổng điểm: {getattr(ats_score_result, 'total_score', 70.0)} / 100 ({getattr(ats_score_result, 'match_level', 'Good Match')})\n"
                    f"- Điểm tách: Nền tảng {getattr(ats_score_result, 'foundation_score', 0.0)}/45 | Sẵn sàng CNTT {getattr(ats_score_result, 'it_readiness_score', 0.0)}/55\n"
                    f"- Breakdown: {json.dumps(getattr(ats_score_result, 'breakdown', {}), ensure_ascii=False)}\n"
                    f"- Phản hồi hệ thống: {json.dumps(getattr(ats_score_result, 'actionable_feedback', []), ensure_ascii=False)}\n"
                )
            jd_custom_block = f"\n### JD MỤC TIÊU NGƯỜI DÙNG CUNG CẤP:\n{jd_text.strip()[:1200]}\n" if jd_text and jd_text.strip() else ""

            prompt = f"""
# PHÂN TÍCH CV NGÀNH CÔNG NGHỆ THÔNG TIN
- Kỹ năng CNTT nhận diện: {json.dumps(resolved_skills, ensure_ascii=False)}
- Lỗ hổng kỹ năng (Skill Gap): {json.dumps(missing_skills, ensure_ascii=False)}
{ats_context}
{format_jd_benchmark_block(jd_benchmark)}
{jd_custom_block}
{content_block}

# YÊU CẦU ĐẦU RA (THEO SCHEMA JSON CVAdviceResult):
1. `overall_score`, `match_level`, `domain` ("it"), `verdict_summary` nhất quán với thang chuẩn CNTT.
2. `score_reasoning`: nêu 2-4 điểm mạnh thực tế, 2-4 thiếu sót và lý giải chi tiết mức điểm.
3. `short_recommendations`: 3-4 đề xuất hành động ngắn gọn, rõ mức ưu tiên.
4. `rewritten_bullets`: viết lại 2-3 dòng dự án/kinh nghiệm từ CV gốc theo công thức Google XYZ.
5. `jd_benchmark_summary`: đối chiếu ngắn gọn kỹ năng CV với yêu cầu JD thực tế ở trên.
""".strip()

            parsed = self._call_gemini_structured(
                prompt=prompt,
                system_instruction=SYSTEM_PROMPT_IT_CV_ADVISOR,
                response_schema=CVAdviceResult,
            )
            if parsed is not None:
                return parsed

        return self._fallback_it_cv_advice(
            sections=sections,
            ats_score_result=ats_score_result,
            all_found_skills=resolved_skills,
            jd_benchmark=jd_benchmark,
            jd_text=jd_text,
        )

    def _fallback_it_cv_advice(
        self,
        sections: Dict[str, str],
        ats_score_result: Optional[Any],
        all_found_skills: Dict[str, List[str]],
        jd_benchmark: ITJDBenchmark,
        jd_text: Optional[str] = None,
    ) -> CVAdviceResult:
        """Tạo đánh giá và viết lại CV CNTT ngoại tuyến khi không gọi Gemini API."""
        total_score = float(getattr(ats_score_result, "total_score", 70.0)) if ats_score_result else 70.0
        match_level = getattr(ats_score_result, "match_level", "Good Match") if ats_score_result else "Good Match"
        foundation = float(getattr(ats_score_result, "foundation_score", 0.0)) if ats_score_result else 0.0
        it_readiness = float(getattr(ats_score_result, "it_readiness_score", 0.0)) if ats_score_result else 0.0
        missing_skills = getattr(ats_score_result, "missing_skills", {}) if ats_score_result else {}
        unlisted = getattr(ats_score_result, "unlisted_project_skills", []) if ats_score_result else []

        # 1. Tổng hợp điểm mạnh theo 4 nhóm kỹ năng it_general
        strengths: List[str] = []
        group_labels = {
            "software_and_data": "Nền tảng ngôn ngữ, framework và dữ liệu",
            "engineering_and_concepts": "Tư duy kỹ thuật phần mềm và quy trình",
            "cloud_devops_security": "Công cụ triển khai Cloud, DevOps và bảo mật",
            "systems_and_support": "Kỹ năng hệ thống, mạng và vận hành",
        }
        for key, label in group_labels.items():
            skills_list = all_found_skills.get(key, [])
            if skills_list:
                strengths.append(f"{label}: {', '.join(skills_list[:4])}.")
        if foundation >= 35.0:
            strengths.append(f"Cấu trúc và cách trình bày tác động đạt mức tốt ({foundation}/45 điểm Nền tảng).")
        if not strengths:
            strengths.append("CV đã có khung thông tin cơ bản phục vụ sàng lọc ATS ngành CNTT.")

        # 2. Tổng hợp điểm trừ từ Skill Gap và kỹ năng ẩn
        weaknesses: List[str] = []
        missing_flat = [sk for lst in missing_skills.values() for sk in lst]
        if missing_flat:
            weaknesses.append(f"Còn thiếu một số kỹ năng trọng tâm trên thang CNTT: {', '.join(missing_flat[:5])}.")
        if unlisted:
            weaknesses.append(f"Có {len(unlisted)} kỹ năng xuất hiện trong Dự án/Kinh nghiệm nhưng chưa ghi ở mục Skills: {', '.join(unlisted[:4])}.")
        if foundation and foundation < 30.0:
            weaknesses.append("Mô tả dự án/kinh nghiệm còn mỏng, thiếu động từ hành động hoặc số liệu định lượng.")
        if not weaknesses:
            weaknesses.append("Nên bổ sung thêm số liệu đo lường hiệu năng hoặc quy mô người dùng để tăng độ thuyết phục.")

        # 3. Đề xuất hành động ngắn gọn
        short_recs: List[QuickRecommendation] = []
        if missing_flat:
            short_recs.append(
                QuickRecommendation(
                    category="Kỹ năng CNTT",
                    action=f"Bổ sung thực hành và thể hiện rõ các kỹ năng còn thiếu: {', '.join(missing_flat[:3])}.",
                    priority="Cao",
                )
            )
        if unlisted:
            short_recs.append(
                QuickRecommendation(
                    category="Trình bày",
                    action=f"Đưa các kỹ năng đã dùng trong dự án ({', '.join(unlisted[:3])}) lên mục Kỹ năng (Skills).",
                    priority="Cao",
                )
            )
        short_recs.append(
            QuickRecommendation(
                category="Số liệu đo lường",
                action="Gắn chỉ số định lượng cụ thể vào mỗi đầu việc (%, ms, req/s, số bản ghi hoặc số người dùng).",
                priority="Cao",
            )
        )
        short_recs.append(
            QuickRecommendation(
                category="Dự án & Kinh nghiệm",
                action="Đính kèm link GitHub/Portfolio kiểm chứng mã nguồn và cấu trúc lại bullet theo công thức Google XYZ.",
                priority="Trung bình",
            )
        )

        # 4. Viết lại mô tả dự án/kinh nghiệm theo Google XYZ từ dòng thật của CV
        flat_skills = [sk for lst in all_found_skills.values() for sk in lst][:4] or ["Git", "SQL", "RESTful API"]
        candidate_lines = self._extract_candidate_lines(sections, limit=2)
        rewritten_bullets: List[ExperienceBulletRewrite] = []
        for line in candidate_lines:
            short_orig = line if len(line) <= 180 else line[:177] + "..."
            hl = [sk for sk in flat_skills if sk.lower() in line.lower()][:3] or flat_skills[:3]
            rewritten_bullets.append(
                ExperienceBulletRewrite(
                    original_description=short_orig,
                    improved_bullet_point=(
                        f"Thiết kế và tối ưu hóa đầu việc '{short_orig.rstrip('.')}' bằng {', '.join(hl)}, "
                        "giúp cải thiện hiệu suất xử lý và đảm bảo độ ổn định hệ thống theo chỉ số đo lường cụ thể."
                    ),
                    highlighted_skills=hl,
                    why_it_is_better="Mở đầu bằng động từ hành động mạnh, nhấn mạnh công nghệ lõi và gắn kết quả định lượng chuẩn Google XYZ.",
                )
            )
        if not rewritten_bullets:
            rewritten_bullets.append(
                ExperienceBulletRewrite(
                    original_description="Phát triển ứng dụng web và quản lý dữ liệu hệ thống.",
                    improved_bullet_point=(
                        f"Xây dựng và kiểm thử module ứng dụng sử dụng {', '.join(flat_skills[:3])}, "
                        "đáp ứng quy trình API chuẩn hóa và giảm thời gian xử lý truy vấn."
                    ),
                    highlighted_skills=flat_skills[:3],
                    why_it_is_better="Cụ thể hóa công nghệ sử dụng và kết quả đầu ra theo cấu trúc Google XYZ thay cho mô tả chung chung.",
                )
            )

        # 5. Đối chiếu benchmark LinkedIn IT JD
        jd_note = "theo JD người dùng cung cấp và " if jd_text and jd_text.strip() else ""
        jd_benchmark_summary = (
            f"Đã đối chiếu {jd_note}tập {jd_benchmark.jd_count} JD nhóm {jd_benchmark.track} "
            f"(nguồn: {jd_benchmark.data_source}); các kỹ năng xuất hiện nhiều nhất gồm: "
            f"{', '.join(jd_benchmark.top_it_skills[:5])}."
        )

        detailed_explanation = (
            f"CV đạt {total_score}/100 điểm ({match_level}) trên thang chuẩn CNTT "
            f"(Nền tảng CV: {foundation}/45 | Độ sẵn sàng CNTT: {it_readiness}/55). "
            "Điểm số phản ánh trực tiếp độ phủ kỹ năng CNTT, số liệu định lượng và tính nhất quán giữa Skills với Dự án/Kinh nghiệm."
        )

        return CVAdviceResult(
            overall_score=total_score,
            match_level=match_level,
            domain="it",
            verdict_summary=(
                f"Hồ sơ đạt {total_score}/100 ({match_level}) trên thang chuẩn CNTT; "
                "cần ưu tiên bù Skill Gap trọng tâm và chuẩn hóa câu mô tả theo Google XYZ."
            ),
            score_reasoning=ScoreReasoning(
                strengths=strengths,
                weaknesses=weaknesses,
                detailed_explanation=detailed_explanation,
            ),
            short_recommendations=short_recs[:4],
            rewritten_bullets=rewritten_bullets,
            jd_benchmark_summary=jd_benchmark_summary,
        )

    # =====================================================================
    # NHÁNH B: HIỆU CHỈNH NHẬN XÉT CV TRÁI NGÀNH (JOBHOP / ESCO + IT JDS)
    # =====================================================================

    def advise_cross_domain_cv(
        self,
        sections: Dict[str, str],
        ats_score_result: Any,
        all_found_skills: Optional[Dict[str, List[str]]] = None,
        structured_markdown: Optional[str] = None,
        target_role: Optional[str] = None,
        use_llm: bool = True,
    ) -> CareerTransitionAdviceResult:
        """Gọi luồng hiệu chỉnh nhận xét cho CV trái ngành từ kết quả ATS thang CNTT."""
        detected_domain = getattr(ats_score_result, "detected_domain", None) or getattr(ats_score_result, "domain", "other")
        transferable = getattr(ats_score_result, "transferable_skills", None)
        return self.advise_career_transition(
            source_domain=detected_domain,
            sections=sections,
            transferable_skills=transferable,
            all_found_skills=all_found_skills,
            structured_markdown=structured_markdown,
            ats_score_result=ats_score_result,
            target_role=target_role,
            use_llm=use_llm,
        )

    def build_career_transition_prompt(
        self,
        transition_ctx: TransitionDatasetContext,
        cv_text: str,
        transferable_skills: List[str],
        all_found_skills: Optional[Dict[str, List[str]]] = None,
        structured_markdown: Optional[str] = None,
        ats_score_result: Optional[Any] = None,
        jd_benchmark: Optional[ITJDBenchmark] = None,
    ) -> str:
        """Tạo prompt chuẩn hóa đính kèm bằng chứng JobHop/ESCO và benchmark JD CNTT."""
        transition_block = format_transition_prompt_block(transition_ctx)
        jd_block = f"\n{format_jd_benchmark_block(jd_benchmark)}\n" if jd_benchmark else ""
        cv_block = (
            f"### CẤU TRÚC CV CHUẨN HÓA (MARKDOWN):\n{structured_markdown}"
            if structured_markdown
            else f"### NỘI DUNG HỒ SƠ CV NGÀNH GỐC:\n{cv_text.strip() or '(Chưa có nội dung chi tiết)'}"
        )

        ats_block = ""
        if ats_score_result:
            origin_skills = getattr(ats_score_result, "origin_domain_skills", None) or {}
            ats_block = (
                f"\n### CHỈ SỐ ATS THANG CNTT HIỆN TẠI:\n"
                f"- Điểm tổng thang CNTT: {getattr(ats_score_result, 'total_score', 'N/A')} / 100 "
                f"({getattr(ats_score_result, 'match_level', 'N/A')})\n"
                f"- Điểm tách: Nền tảng CV {getattr(ats_score_result, 'foundation_score', 'N/A')}/45 | "
                f"Độ sẵn sàng CNTT {getattr(ats_score_result, 'it_readiness_score', 'N/A')}/55\n"
                f"- Ngành nhận diện: {getattr(ats_score_result, 'detected_domain', 'N/A')} "
                f"(Trái ngành: {getattr(ats_score_result, 'is_cross_domain', False)})\n"
                f"- Kỹ năng ngành gốc: {json.dumps(origin_skills, ensure_ascii=False)}\n"
                f"- Dùng Experience Fallback: {getattr(ats_score_result, 'used_experience_fallback', False)}\n"
                f"- Breakdown: {json.dumps(getattr(ats_score_result, 'breakdown', {}), ensure_ascii=False)}\n"
            )

        return f"""
# HỒ SƠ ỨNG VIÊN TRÁI NGÀNH CHẤM TRÊN THANG CNTT
- **Ngành gốc nhận diện:** {transition_ctx.source_domain}
- **Vị trí mục tiêu mong muốn:** {transition_ctx.target_role_requested or 'Tự động đề xuất theo dữ liệu & CV'}
- **Transferable Skills trích xuất từ CV:** {json.dumps(transferable_skills, ensure_ascii=False)}
- **Kỹ năng CNTT hiện có:** {json.dumps(all_found_skills or {}, ensure_ascii=False)}
{ats_block}
{transition_block}
{jd_block}
{cv_block}

# YÊU CẦU ĐẦU RA (THEO SCHEMA JSON CareerTransitionAdviceResult):
1. Chỉ trích dẫn mã ESCO, số lượt chuyển đổi và kỹ năng JD nằm trong khối dữ liệu ở trên.
2. Hiệu chỉnh nhận xét công bằng dựa trên điểm Nền tảng CV và đề xuất top 2-3 vị trí IT-lite phù hợp (`recommended_it_lite_roles`), khớp `recommended_primary_role` với hạng #1.
3. Thực hiện **Re-framing Experience** (`reframed_experiences`) cho 2-3 kinh nghiệm từ CV sang ngôn ngữ IT-lite chuẩn Google XYZ.
4. Đề xuất 1-2 **Đồ án nghiệp vụ thay thế** (`capstone_projects`) tận dụng trực tiếp kiến thức ngành {transition_ctx.source_domain}.
5. Xây dựng **Lộ trình 90 ngày** (`transition_roadmap` gồm 3 giai đoạn) và 3-4 **Hành động nhanh** (`quick_actions`).
""".strip()

    def advise_career_transition(
        self,
        source_domain: str,
        cv_text: str = "",
        sections: Optional[Dict[str, str]] = None,
        transferable_skills: Optional[List[str]] = None,
        all_found_skills: Optional[Dict[str, List[str]]] = None,
        structured_markdown: Optional[str] = None,
        ats_score_result: Optional[Any] = None,
        target_role: Optional[str] = None,
        use_llm: bool = True,
    ) -> CareerTransitionAdviceResult:
        """
        Tư vấn và hiệu chỉnh nhận xét cho CV trái ngành sang nhóm IT-lite,
        kết hợp dữ liệu chuyển nghề JobHop/ESCO, LinkedIn IT JDs và Gemini Structured Outputs.
        """
        resolved_cv_text = (cv_text or "").strip()
        if not resolved_cv_text and sections:
            resolved_cv_text = "\n".join(v.strip() for v in sections.values() if v and v.strip())

        if transferable_skills is None:
            resolved_transferable = extract_transferable_skills(resolved_cv_text)
        else:
            resolved_transferable = list(transferable_skills)

        transition_ctx = self.transition_kb.get_transition_context(
            source_domain=source_domain,
            cv_text=resolved_cv_text,
            target_role=target_role,
            transferable_skills=resolved_transferable,
            top_k=5,
            it_lite_only=True,
        )

        primary_track = (
            transition_ctx.recommended_targets[0].track
            if transition_ctx.recommended_targets
            else (target_role or "Software Developer")
        )
        jd_benchmark = get_it_jd_benchmark(primary_track, jds_csv_path=self.jds_csv_path)

        if use_llm and self.client:
            prompt = self.build_career_transition_prompt(
                transition_ctx=transition_ctx,
                cv_text=resolved_cv_text,
                transferable_skills=resolved_transferable,
                all_found_skills=all_found_skills,
                structured_markdown=structured_markdown,
                ats_score_result=ats_score_result,
                jd_benchmark=jd_benchmark,
            )
            parsed = self._call_gemini_structured(
                prompt=prompt,
                system_instruction=SYSTEM_PROMPT_CAREER_TRANSITION,
                response_schema=CareerTransitionAdviceResult,
            )
            if parsed is not None:
                return parsed

        return self._fallback_career_transition(
            transition_ctx=transition_ctx,
            cv_text=resolved_cv_text,
            sections=sections or {},
            transferable_skills=resolved_transferable,
            all_found_skills=all_found_skills or {},
            ats_score_result=ats_score_result,
            jd_benchmark=jd_benchmark,
        )

    def _fallback_career_transition(
        self,
        transition_ctx: TransitionDatasetContext,
        cv_text: str,
        sections: Dict[str, str],
        transferable_skills: List[str],
        all_found_skills: Dict[str, List[str]],
        ats_score_result: Optional[Any] = None,
        jd_benchmark: Optional[ITJDBenchmark] = None,
    ) -> CareerTransitionAdviceResult:
        """Tạo nhận xét hiệu chỉnh trái ngành ngoại tuyến dựa trên JobHop/ESCO và LinkedIn JDs."""
        domain_labels_vi = {
            "ECONOMICS": "Kinh tế / Tài chính / Kinh doanh",
            "EDUCATION": "Giáo dục & Đào tạo",
            "HEALTHCARE": "Y tế & Chăm sóc sức khỏe",
            "ENGINEERING": "Kỹ thuật & Vận hành",
            "DESIGN_MEDIA": "Thiết kế & Truyền thông",
            "HR_ADMIN": "Nhân sự & Hành chính",
            "OTHER": "Đa ngành / Vận hành",
        }
        domain_leverage_map = {
            "ECONOMICS": "báo cáo tài chính, đối chiếu số liệu, KPI doanh thu và quy trình ERP/CRM",
            "EDUCATION": "thiết kế giáo trình, đánh giá năng lực người học, tài liệu hóa và vận hành LMS",
            "HEALTHCARE": "quy trình tiếp nhận bệnh nhân, hồ sơ bệnh án điện tử EMR/HIS và tuân thủ an toàn dữ liệu",
            "ENGINEERING": "chẩn đoán lỗi hệ thống, quy trình bảo trì kỹ thuật, đọc tài liệu đặc tả và kiểm soát chất lượng",
            "DESIGN_MEDIA": "tư duy thẩm mỹ giao diện, hành trình trải nghiệm người dùng, biên tập nội dung và vận hành kênh số",
            "HR_ADMIN": "điều phối quy trình nội bộ, quản lý dữ liệu nhân sự/chấm công, soạn thảo SOP và hỗ trợ người dùng",
            "OTHER": "vận hành quy trình chuẩn SOP, xử lý sự cố khách hàng và kiểm soát độ chính xác dữ liệu",
        }

        src_dom = transition_ctx.source_domain
        dom_vi = domain_labels_vi.get(src_dom, src_dom)
        dom_leverage = domain_leverage_map.get(src_dom, domain_leverage_map["OTHER"])

        targets = transition_ctx.recommended_targets
        if not targets:
            transition_ctx = self.transition_kb._query_from_builtin_summary(
                dom=transition_ctx.source_domain,
                combined_lower=cv_text.lower(),
                hint_terms=[],
                requested_targets=set(),
                target_role=transition_ctx.target_role_requested,
                top_k=5,
            )
            targets = transition_ctx.recommended_targets
        primary = targets[0]

        if jd_benchmark is None:
            jd_benchmark = get_it_jd_benchmark(primary.track, jds_csv_path=self.jds_csv_path)

        # Kết hợp điểm tổng thang CNTT với điểm Nền tảng (/45) để hiệu chỉnh công bằng cho CV trái ngành
        ats_base = float(getattr(ats_score_result, "total_score", 62.0)) if ats_score_result else 62.0
        foundation = float(getattr(ats_score_result, "foundation_score", 0.0)) if ats_score_result else 0.0
        it_readiness = float(getattr(ats_score_result, "it_readiness_score", 0.0)) if ats_score_result else 0.0
        base_signal = max(ats_base, foundation * 1.45) if foundation > 0 else ats_base

        exp_text = (sections.get("experience") or sections.get("projects") or cv_text).strip()
        exp_bonus = 6.0 if len(exp_text) >= 180 else (2.0 if exp_text else -6.0)
        transfer_bonus = min(len(transferable_skills) * 2.5, 12.0)
        source_match_bonus = 4.0 if transition_ctx.matched_source_occupations else 0.0
        readiness_score = round(
            max(35.0, min(94.0, 0.58 * base_signal + 18.0 + exp_bonus + transfer_bonus + source_match_bonus)),
            1,
        )
        if readiness_score >= 75.0:
            readiness_level = "High Readiness"
        elif readiness_score >= 55.0:
            readiness_level = "Moderate Readiness"
        else:
            readiness_level = "Early Exploration"

        # 1. Đề xuất top 2-3 vị trí IT-lite gắn trực tiếp với bằng chứng ESCO
        role_suggestions: List[ITLiteRoleSuggestion] = []
        for rec in targets[:3]:
            pair_notes = "; ".join(
                f"{p.from_label} -> {p.to_label} ({p.transition_count} lượt)"
                for p in rec.matched_source_pairs[:2]
            )
            evidence_text = (
                f"ESCO {rec.esco_code} ({rec.esco_label}): ghi nhận {rec.domain_transition_count} lượt chuyển từ nhóm "
                f"{src_dom} ({rec.share_pct}% trong {transition_ctx.total_domain_events:,} lượt)"
                + (f"; cặp tiêu biểu: {pair_notes}." if pair_notes else ".")
            )
            role_suggestions.append(
                ITLiteRoleSuggestion(
                    role_name=rec.vi_name,
                    esco_code=rec.esco_code,
                    fit_score=rec.relevance_score,
                    transition_evidence=evidence_text,
                    why_it_fits=(
                        f"Kinh nghiệm {dom_vi} về {dom_leverage} chuyển hóa trực tiếp sang nhiệm vụ của {rec.track}, "
                        "giúp rút ngắn thời gian làm quen nghiệp vụ so với ứng viên thuần kỹ thuật."
                    ),
                    bridging_skills_needed=rec.bridging_skills,
                )
            )

        # 2. Tổng hợp điểm mạnh chuyển đổi (gồm cả kỹ năng ngành gốc nếu có) và khoảng trống kỹ năng
        strengths = [
            f"Sở hữu kỹ năng chuyển đổi thực tế: {sk} - rất cần thiết khi làm việc ở vai trò {primary.track}."
            for sk in transferable_skills[:4]
        ]
        origin_skills_map = getattr(ats_score_result, "origin_domain_skills", None) or {}
        origin_flat = [sk for lst in origin_skills_map.values() for sk in lst]
        if origin_flat:
            strengths.append(f"Kỹ năng chuyên môn ngành gốc ({src_dom}): {', '.join(origin_flat[:5])}.")
        found_flat = [sk for lst in all_found_skills.values() for sk in lst]
        if found_flat:
            strengths.append(f"Đã có nền tảng công cụ/kỹ năng CNTT bước đầu: {', '.join(found_flat[:5])}.")
        if transition_ctx.matched_source_occupations:
            strengths.append(
                f"Nghề nguồn khớp với dữ liệu chuyển việc thành công trên JobHop/ESCO: "
                f"{', '.join(transition_ctx.matched_source_occupations[:3])}."
            )
        if not strengths:
            strengths.append(f"Có nền tảng tư duy nghiệp vụ thuộc nhóm ngành {dom_vi}, thuận lợi để bắt đầu với {primary.track}.")

        skill_gaps = list(primary.bridging_skills)

        # 3. Tái cấu trúc kinh nghiệm (Re-framing Experience) từ các dòng thực tế trong CV
        raw_lines = self._extract_candidate_lines({"experience": exp_text}, limit=2)
        reframed_items = self._build_fallback_reframed_experiences(
            raw_lines=raw_lines,
            source_domain=src_dom,
            dom_vi=dom_vi,
            primary_track=primary.track,
            transferable_skills=transferable_skills,
        )

        # 4. Đề xuất đồ án nghiệp vụ thay thế (Capstone) theo cặp (source_domain x track)
        capstones = self._build_fallback_capstones(
            source_domain=src_dom,
            dom_vi=dom_vi,
            dom_leverage=dom_leverage,
            primary_track=primary.track,
            primary_role_name=primary.vi_name,
            bridging_skills=primary.bridging_skills,
        )

        # 5. Lộ trình 90 ngày + Hành động nhanh
        tools_m1 = primary.bridging_skills[:2]
        tools_m2 = primary.bridging_skills[2:4] or ["Jira", "Notion / Confluence"]
        tools_m3 = primary.bridging_skills[4:] or ["GitHub Portfolio", "LinkedIn", "Mock Interview"]

        roadmap = [
            RoadmapPhase(
                phase="Tháng 1: Chuẩn hóa tư duy & Kỹ năng cầu nối cốt lõi",
                goals=[
                    f"Nắm vững quy trình làm việc của {primary.track} và hoàn thành bài tập thực hành {', '.join(tools_m1)}.",
                    "Tái cấu trúc toàn bộ mục Experience trong CV theo ngôn ngữ IT-lite và công thức Google XYZ.",
                ],
                recommended_tools=tools_m1 + ["Google Docs / Notion"],
            ),
            RoadmapPhase(
                phase="Tháng 2: Xây dựng Đồ án Nghiệp vụ thay thế (Capstone Portfolio)",
                goals=[
                    f"Hoàn thiện đồ án '{capstones[0].title}' tận dụng trực tiếp kiến thức ngành {dom_vi}.",
                    "Đóng gói tài liệu sản phẩm (SRS/Dashboard/Test Plan) công khai trên GitHub hoặc Notion Portfolio.",
                ],
                recommended_tools=tools_m2 + ["GitHub / Notion"],
            ),
            RoadmapPhase(
                phase="Tháng 3: Tối ưu ATS & Ứng tuyển có mục tiêu",
                goals=[
                    "Đối chiếu CV mới với 5-10 JD vị trí Fresher/Junior bằng ATS Scorer để đạt >= 75 điểm.",
                    "Luyện tập trả lời câu hỏi phỏng vấn tình huống kết hợp kinh nghiệm ngành cũ và đồ án mới.",
                ],
                recommended_tools=tools_m3 + ["LinkedIn", "TopCV / ITViec"],
            ),
        ]

        quick_actions = [
            QuickRecommendation(
                category="Trình bày",
                action=f"Đổi tiêu đề CV và phần Summary hướng thẳng tới vị trí {primary.track} kèm thế mạnh ngành {dom_vi}.",
                priority="Cao",
            ),
            QuickRecommendation(
                category="Số liệu đo lường",
                action="Bổ sung ít nhất 2 số liệu định lượng (%, thời gian rút ngắn, số hồ sơ/khách hàng xử lý) vào mục Experience.",
                priority="Cao",
            ),
            QuickRecommendation(
                category="Kỹ năng CNTT",
                action=f"Bắt đầu học và bổ sung bộ kỹ năng cầu nối ưu tiên: {', '.join(primary.bridging_skills[:3])}.",
                priority="Trung bình",
            ),
            QuickRecommendation(
                category="Dự án & Kinh nghiệm",
                action=f"Thêm 1 mục Capstone Project nghiệp vụ ({capstones[0].title}) vào CV để bù khoảng trống dự án IT.",
                priority="Trung bình",
            ),
        ]

        matched_note = (
            f" Khớp trực tiếp với nhóm nghề nguồn: {', '.join(transition_ctx.matched_source_occupations[:3])}."
            if transition_ctx.matched_source_occupations
            else ""
        )
        jd_note = (
            f" Tham chiếu thêm {jd_benchmark.jd_count} LinkedIn IT JD nhóm {jd_benchmark.track} "
            f"(nguồn: {jd_benchmark.data_source}; kỹ năng nổi bật: {', '.join(jd_benchmark.top_it_skills[:4])})."
        )
        dataset_summary = (
            f"Dựa trên {transition_ctx.total_domain_events:,} lượt chuyển việc thực tế từ nhóm {src_dom} sang IT "
            f"({transition_ctx.total_domain_pairs} cặp lộ trình chuẩn ESCO, nguồn: {transition_ctx.data_source}), "
            f"vị trí {primary.esco_label} (ESCO {primary.esco_code}) ghi nhận {primary.domain_transition_count} lượt chuyển đổi.{matched_note}"
            f"{jd_note}"
        )

        scale_note = (
            f"Trên thang chuẩn CNTT, CV đạt Nền tảng {foundation}/45 và Độ sẵn sàng CNTT {it_readiness}/55. "
            if foundation > 0
            else ""
        )

        return CareerTransitionAdviceResult(
            source_domain=src_dom,
            recommended_primary_role=primary.vi_name,
            readiness_score=readiness_score,
            readiness_level=readiness_level,
            executive_summary=(
                f"{scale_note}Với nền tảng {dom_vi}, hướng chuyển ngành ít rủi ro và tận dụng được lợi thế nghiệp vụ cao nhất là "
                f"{primary.vi_name} (ESCO {primary.esco_code}). Chiến lược tối ưu là tái cấu trúc kinh nghiệm cũ theo ngôn ngữ IT-lite "
                "kết hợp 1 đồ án nghiệp vụ thực chiến thay vì học lập trình thuần túy từ đầu."
            ),
            dataset_evidence_summary=dataset_summary,
            transferable_strengths=strengths,
            skill_gaps_for_transition=skill_gaps,
            recommended_it_lite_roles=role_suggestions,
            reframed_experiences=reframed_items,
            capstone_projects=capstones,
            transition_roadmap=roadmap,
            quick_actions=quick_actions,
        )

    @staticmethod
    def _build_fallback_reframed_experiences(
        raw_lines: List[str],
        source_domain: str,
        dom_vi: str,
        primary_track: str,
        transferable_skills: List[str],
    ) -> List[ExperienceReframeItem]:
        track_angle = {
            "Data Analyst": ("phân tích và chuẩn hóa dữ liệu nghiệp vụ", ["Data Analysis & Reporting", "MS Office & Productivity"], "làm sạch dữ liệu, trích xuất KPI và trực quan hóa báo cáo"),
            "Business Analyst": ("thu thập yêu cầu, chuẩn hóa quy trình và phối hợp liên phòng ban", ["Process Improvement", "Documentation", "Communication"], "phân tích luồng nghiệp vụ và chuyển hóa thành đặc tả hệ thống"),
            "Business Analyst / IT Consultant": ("tư vấn giải pháp quy trình và làm việc với khách hàng", ["Communication", "Problem Solving", "Documentation"], "kết nối nhu cầu nghiệp vụ với giải pháp công nghệ"),
            "QA / QC Tester": ("kiểm soát chất lượng, đối chiếu sai sót và tuân thủ quy trình", ["Problem Solving", "Process Improvement", "Documentation"], "kiểm thử độ chính xác, viết kịch bản test và phát hiện lỗi sớm"),
            "IT Project / Product Management": ("điều phối tiến độ, quản lý nguồn lực và giao tiếp các bên liên quan", ["Project Management", "Leadership", "Team Collaboration"], "lập kế hoạch sprint, kiểm soát rủi ro và giữ tiến độ bàn giao"),
            "IT Operations Management": ("vận hành quy trình chuẩn hóa và xử lý sự cố vận hành", ["Process Improvement", "Project Management", "Problem Solving"], "duy trì SLA và tối ưu hóa vận hành hệ thống"),
            "IT Support / Helpdesk": ("tiếp nhận sự cố, phân tích nguyên nhân gốc rễ và hỗ trợ người dùng", ["Customer Service", "Problem Solving", "Communication"], "giải quyết ticket nhanh và nâng cao trải nghiệm người dùng"),
            "IT Operations & Config": ("cấu hình vận hành quy trình kỹ thuật và kiểm soát trạng thái hệ thống", ["Problem Solving", "Documentation", "Process Improvement"], "triển khai cấu hình và giám sát vận hành ổn định"),
            "Web Content / Digital Ops": ("quản trị nội dung số, tối ưu trải nghiệm đọc và theo dõi hiệu suất kênh", ["Communication", "Data Analysis & Reporting", "Documentation"], "vận hành CMS, tối ưu SEO và phân tích hành vi người dùng"),
            "UI/UX Design": ("thiết kế trực quan, tối ưu luồng tương tác và nhất quán trải nghiệm", ["Communication", "Problem Solving", "Team Collaboration"], "xây dựng wireframe/prototype dễ dùng cho người dùng cuối"),
            "Web Content / SEO": ("phân tích từ khóa, tối ưu cấu trúc nội dung và đo lường chuyển đổi", ["Data Analysis & Reporting", "Communication"], "tối ưu hiển thị tìm kiếm và phân tích lưu lượng truy cập"),
            "IT Documentation / BA": ("hệ thống hóa tài liệu quy trình và tri thức vận hành", ["Documentation", "Communication", "Process Improvement"], "xây dựng tài liệu chuẩn và hướng dẫn người dùng"),
        }
        angle_desc, default_hl, why_focus = track_angle.get(
            primary_track,
            ("chuẩn hóa quy trình và xử lý dữ liệu công việc", ["Problem Solving", "Communication"], "ứng dụng trực tiếp vào quy trình IT-lite"),
        )
        hl_skills = transferable_skills[:3] if transferable_skills else default_hl

        items: List[ExperienceReframeItem] = []
        for line in raw_lines:
            short_orig = line if len(line) <= 180 else line[:177] + "..."
            items.append(
                ExperienceReframeItem(
                    original_experience=short_orig,
                    reframed_bullet_point=(
                        f"Chuẩn hóa và số hóa quy trình {angle_desc} dựa trên nghiệp vụ thực tế ({short_orig.rstrip('.')}), "
                        "giúp nâng cao độ chính xác báo cáo và rút ngắn thời gian phối hợp xử lý đầu việc."
                    ),
                    highlighted_transferable_skills=hl_skills,
                    relevance_to_target_role=(
                        f"Chuyển đổi câu văn thuần ngành {dom_vi} sang ngôn ngữ {primary_track}, nhấn mạnh khả năng {why_focus}."
                    ),
                )
            )

        if not items:
            domain_examples = {
                "ECONOMICS": "Tổng hợp và đối chiếu số liệu báo cáo doanh thu, chi phí hàng tháng trên Excel.",
                "EDUCATION": "Soạn giáo án, theo dõi điểm số và phản hồi tiến độ học tập cho học viên.",
                "HEALTHCARE": "Tiếp nhận thông tin bệnh nhân, nhập liệu hồ sơ và tuân thủ quy trình kiểm tra an toàn.",
                "DESIGN_MEDIA": "Thiết kế ấn phẩm truyền thông và phối hợp nhóm nội dung xuất bản đúng hạn.",
                "HR_ADMIN": "Quản lý hồ sơ nhân sự, chấm công và điều phối quy trình hành chính nội bộ.",
            }
            sample_orig = domain_examples.get(source_domain, "Thực hiện báo cáo định kỳ, xử lý yêu cầu khách hàng và tối ưu quy trình làm việc.")
            items.append(
                ExperienceReframeItem(
                    original_experience=sample_orig,
                    reframed_bullet_point=(
                        f"Áp dụng tư duy {angle_desc} để chuẩn hóa đầu việc '{sample_orig.rstrip('.')}', "
                        "đảm bảo 100% dữ liệu/quy trình được kiểm tra nhất quán và rút ngắn 25% thời gian xử lý."
                    ),
                    highlighted_transferable_skills=hl_skills,
                    relevance_to_target_role=f"Giúp nhà tuyển dụng {primary_track} thấy rõ tư duy hệ thống và khả năng {why_focus}.",
                )
            )
        return items

    @staticmethod
    def _build_fallback_capstones(
        source_domain: str,
        dom_vi: str,
        dom_leverage: str,
        primary_track: str,
        primary_role_name: str,
        bridging_skills: List[str],
    ) -> List[CapstoneProjectProposal]:
        domain_cases = {
            "ECONOMICS": ("Hệ thống Quản lý Doanh thu & Công nợ B2B", "dữ liệu giao dịch tài chính và đối chiếu công nợ"),
            "EDUCATION": ("Nền tảng Quản lý Học tập & Theo dõi Tiến độ Học viên (LMS)", "dữ liệu điểm số, tỷ lệ hoàn thành bài học và quy trình đào tạo"),
            "HEALTHCARE": ("Hệ thống Đặt lịch Khám & Quản lý Hồ sơ Bệnh án Điện tử (EMR/HIS)", "luồng tiếp nhận bệnh nhân, hồ sơ y tế và quy tắc tuân thủ dữ liệu"),
            "ENGINEERING": ("Hệ thống Theo dõi Bảo trì Thiết bị & Cảnh báo Sự cố (CMMS)", "nhật ký lỗi kỹ thuật, lịch bảo trì và quy trình xử lý sự cố"),
            "DESIGN_MEDIA": ("Cổng Quản trị Nội dung Số & Thư viện Giao diện Sản phẩm", "luồng xuất bản nội dung, thiết kế UI và đo lường tương tác"),
            "HR_ADMIN": ("Hệ thống Quản lý Quy trình Onboarding & Chấm công Nhân sự (HRIS)", "dữ liệu nhân sự, quy trình phê duyệt nghỉ phép và tài liệu SOP"),
            "OTHER": ("Hệ thống Quản lý Đơn hàng & Điều phối Vận hành Nội bộ", "luồng xử lý yêu cầu, tồn kho và chỉ số SLA vận hành"),
        }
        case_title, case_data = domain_cases.get(source_domain, domain_cases["OTHER"])

        if primary_track in {"Data Analyst", "Data Operations / SQL"}:
            return [
                CapstoneProjectProposal(
                    title=f"Phân tích dữ liệu & Dashboard BI cho {case_title}",
                    target_role=primary_role_name,
                    domain_leverage=f"Tận dụng hiểu biết {dom_vi} về {dom_leverage} để đặt đúng câu hỏi nghiệp vụ và định nghĩa KPI chuẩn xác.",
                    deliverables=[
                        "Script SQL làm sạch, JOIN và tổng hợp các bảng dữ liệu nghiệp vụ.",
                        "Dashboard tương tác trên Power BI / Tableau theo dõi 5+ chỉ số KPI cốt lõi.",
                        "Báo cáo Business Insights & đề xuất hành động tối ưu trên GitHub/Notion.",
                    ],
                    execution_steps=[
                        f"Thu thập hoặc mô phỏng bộ dữ liệu về {case_data} (tối thiểu 5.000 dòng).",
                        "Dùng SQL (CTE, Window Functions) chuẩn hóa dữ liệu và tính các chỉ số theo kỳ.",
                        "Thiết kế mô hình dữ liệu Star Schema và xây dựng Dashboard 2 trang trên Power BI.",
                    ],
                    expected_cv_bullet=(
                        f"Xây dựng bộ truy vấn SQL và Dashboard Power BI phân tích {case_data} (>5.000 bản ghi), "
                        "phát hiện 3 điểm nghẽn quy trình giúp đề xuất tối ưu 15% hiệu suất vận hành."
                    ),
                )
            ]

        if primary_track in {"QA / QC Tester"}:
            return [
                CapstoneProjectProposal(
                    title=f"Bộ Test Plan, Test Case & Kiểm thử API cho {case_title}",
                    target_role=primary_role_name,
                    domain_leverage=f"Khai thác sự cẩn trọng và am hiểu quy tắc nghiệp vụ {dom_vi} ({dom_leverage}) để thiết kế các ca kiểm thử biên sát thực tế.",
                    deliverables=[
                        "Tài liệu Test Plan & ma trận 40+ Test Cases (Happy Path, Edge Cases, Negative Cases).",
                        "Postman Collection kiểm thử tự động các REST API chính kèm Assertion status/payload.",
                        "Báo cáo lỗi (Bug Report) chuẩn Jira có ảnh chụp/log tái hiện rõ ràng.",
                    ],
                    execution_steps=[
                        f"Phân tích đặc tả chức năng của {case_title} dựa trên hiểu biết về {case_data}.",
                        "Áp dụng kỹ thuật phân vùng tương đương và giá trị biên để viết 40+ Test Cases.",
                        "Chạy kiểm thử UI & API bằng Postman/Chrome DevTools và tổng hợp Bug Report.",
                    ],
                    expected_cv_bullet=(
                        f"Thiết kế bộ Test Plan và thực thi 45+ Test Cases (UI & API trên Postman) cho mô hình {case_title}, "
                        "phát hiện sớm 12 lỗi logic nghiệp vụ nghiêm trọng trước giai đoạn nghiệm thu."
                    ),
                )
            ]

        if primary_track in {"Business Analyst", "Business Analyst / IT Consultant", "IT Documentation / BA"}:
            return [
                CapstoneProjectProposal(
                    title=f"Đặc tả Yêu cầu (SRS), BPMN & Wireframe cho {case_title}",
                    target_role=primary_role_name,
                    domain_leverage=f"Tận dụng trực tiếp kiến thức thực địa ngành {dom_vi} về {dom_leverage} để mô hình hóa luồng nghiệp vụ chính xác.",
                    deliverables=[
                        "Sơ đồ quy trình AS-IS / TO-BE chuẩn BPMN 2.0 và Use Case Diagram.",
                        "Tài liệu SRS / Product Backlog (15+ User Stories kèm Acceptance Criteria).",
                        "Wireframe giao diện chính trên Figma và truy vấn SQL kiểm tra dữ liệu báo cáo.",
                    ],
                    execution_steps=[
                        f"Khảo sát bài toán thực tế xung quanh {case_data} và vẽ sơ đồ BPMN AS-IS / TO-BE.",
                        "Viết đặc tả SRS hoàn chỉnh gồm User Stories, phân quyền và quy tắc nghiệp vụ.",
                        "Thiết kế Wireframe màn hình cốt lõi trên Figma và xuất hồ sơ Portfolio.",
                    ],
                    expected_cv_bullet=(
                        f"Phân tích quy trình nghiệp vụ AS-IS/TO-BE (BPMN 2.0) và biên soạn tài liệu SRS gồm 18 User Stories "
                        f"kèm Wireframe Figma cho {case_title}, giúp rút ngắn 30% bước thao tác thủ công."
                    ),
                )
            ]

        return [
            CapstoneProjectProposal(
                title=f"Chuẩn hóa Quy trình Vận hành & Portfolio {primary_track} cho {case_title}",
                target_role=primary_role_name,
                domain_leverage=f"Chuyển hóa kinh nghiệm {dom_vi} về {dom_leverage} thành quy trình vận hành số hóa.",
                deliverables=[
                    f"Bộ tài liệu quy trình/triển khai thực hành sử dụng {', '.join(bridging_skills[:2])}.",
                    "Bảng theo dõi KPI / SLA hoặc danh mục cấu hình hệ thống mẫu trên Notion/GitHub.",
                ],
                execution_steps=[
                    f"Chọn 1 bài toán vận hành thực tế gắn với {case_data}.",
                    f"Thực hành áp dụng {', '.join(bridging_skills[:3])} để thiết lập quy trình xử lý chuẩn hóa.",
                    "Đo lường kết quả mô phỏng trước/sau và viết tóm tắt Case Study đưa lên CV.",
                ],
                expected_cv_bullet=(
                    f"Thiết lập quy trình chuẩn hóa và bảng theo dõi vận hành cho {case_title} "
                    f"bằng {', '.join(bridging_skills[:2])}, giúp rút ngắn 25% thời gian xử lý yêu cầu định kỳ."
                ),
            )
        ]
