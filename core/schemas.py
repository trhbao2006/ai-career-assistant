"""Định nghĩa toàn bộ cấu trúc dữ liệu Pydantic dùng chung trong hệ thống v2."""

from typing import List, Optional
from pydantic import BaseModel, Field


class PersonalInfo(BaseModel):
    """Thông tin cá nhân và liên hệ trích xuất từ CV."""

    name: str = Field(default="", description="Họ tên ứng viên")
    headline: str = Field(default="", description="Chức danh hoặc mục tiêu nghề nghiệp ngay dưới tên")
    email: str = Field(default="", description="Địa chỉ email")
    phone: str = Field(default="", description="Số điện thoại")
    location: str = Field(default="", description="Địa điểm làm việc hoặc nơi ở")
    links: List[str] = Field(default_factory=list, description="Danh sách liên kết LinkedIn, GitHub, Portfolio")


class ExperienceItem(BaseModel):
    """Một mục kinh nghiệm làm việc trong CV."""

    title: str = Field(default="", description="Chức danh công việc")
    company: str = Field(default="", description="Tên công ty hoặc tổ chức")
    date_range: str = Field(default="", description="Mốc thời gian làm việc nguyên văn")
    bullets: List[str] = Field(default_factory=list, description="Các gạch đầu dòng mô tả công việc và thành tựu")


class ProjectItem(BaseModel):
    """Một mục dự án cá nhân hoặc dự án nghiệp vụ."""

    name: str = Field(default="", description="Tên dự án")
    role: str = Field(default="", description="Vai trò trong dự án")
    date_range: str = Field(default="", description="Thời gian thực hiện dự án")
    bullets: List[str] = Field(default_factory=list, description="Mô tả đầu việc và kết quả dự án")


class EducationItem(BaseModel):
    """Thông tin học vấn hoặc đào tạo."""

    school: str = Field(default="", description="Tên trường hoặc đơn vị đào tạo")
    degree: str = Field(default="", description="Ngành học, bằng cấp")
    date_range: str = Field(default="", description="Thời gian học")
    details: str = Field(default="", description="GPA, thành tích hoặc môn học liên quan")


class ParsedResume(BaseModel):
    """Cấu trúc CV chuẩn hóa được Gemini bóc tách từ CV Markdown."""

    personal_info: PersonalInfo = Field(default_factory=PersonalInfo, description="Thông tin cá nhân")
    summary: str = Field(default="", description="Đoạn tóm tắt hoặc mục tiêu nghề nghiệp")
    experience: List[ExperienceItem] = Field(default_factory=list, description="Danh sách kinh nghiệm làm việc")
    projects: List[ProjectItem] = Field(default_factory=list, description="Danh sách dự án")
    education: List[EducationItem] = Field(default_factory=list, description="Danh sách học vấn")
    skills: List[str] = Field(default_factory=list, description="Danh sách kỹ năng liệt kê trong CV")
    certifications: List[str] = Field(default_factory=list, description="Chứng chỉ, giải thưởng")
    languages: List[str] = Field(default_factory=list, description="Ngoại ngữ")


class SkillAlias(BaseModel):
    """Ánh xạ từ khóa chuẩn và các biến thể viết tắt hoặc song ngữ Việt-Anh."""

    canonical: str = Field(description="Tên kỹ năng hoặc thuật ngữ chính trong JD")
    aliases: List[str] = Field(default_factory=list, description="Các tên gọi khác hoặc viết tắt tương đương")


class JobRequirements(BaseModel):
    """Yêu cầu tuyển dụng trích xuất có cấu trúc từ Job Description."""

    role: str = Field(default="", description="Chức danh vị trí tuyển dụng chính")
    company: str = Field(default="", description="Tên công ty nếu JD có đề cập")
    required_skills: List[str] = Field(default_factory=list, description="Kỹ năng, công cụ hoặc chứng chỉ bắt buộc")
    preferred_skills: List[str] = Field(default_factory=list, description="Kỹ năng ưu tiên hoặc điểm cộng")
    keywords: List[str] = Field(default_factory=list, description="Tối đa 25 từ khóa cốt lõi từ JD để đối chiếu ATS")
    skill_aliases: List[SkillAlias] = Field(default_factory=list, description="Biến thể đồng nghĩa hoặc viết tắt của từ khóa/kỹ năng")
    experience_requirements: List[str] = Field(default_factory=list, description="Yêu cầu số năm kinh nghiệm hoặc nghiệp vụ chính")
    education_requirements: List[str] = Field(default_factory=list, description="Yêu cầu bằng cấp hoặc chuyên ngành")


class ParseCheckItem(BaseModel):
    """Một tiêu chí kiểm tra khả năng đọc tài liệu của hệ thống ATS."""

    check_id: str
    status: str  # pass | warn | fail
    message: str


class ATSParseReport(BaseModel):
    """Báo cáo kỹ thuật về khả năng đọc và bóc tách CV từ PDF/DOCX."""

    is_parseable: bool = True
    file_type: str = "pdf"
    page_count: int = 1
    char_count: int = 0
    has_two_columns: bool = False
    garbled_count: int = 0
    checks: List[ParseCheckItem] = Field(default_factory=list)


class WritingIssue(BaseModel):
    """Lỗi chất lượng câu mô tả trong kinh nghiệm hoặc dự án."""

    location: str
    issue_type: str
    excerpt: str
    suggestion: str


class WritingQualityReport(BaseModel):
    """Tổng hợp đánh giá hành văn các gạch đầu dòng trong CV."""

    score: float = 0.0
    total_bullets: int = 0
    quantified_bullets: int = 0
    issues: List[WritingIssue] = Field(default_factory=list)


class ATSSubScores(BaseModel):
    """Điểm thành phần theo 5 trụ cột chuẩn Resume Matcher (thang 0-100)."""

    keyword_match: Optional[float] = None
    skills_coverage: Optional[float] = None
    title_match: Optional[float] = None
    section_completeness: Optional[float] = None
    date_consistency: Optional[float] = None


class ATSScoreResult(BaseModel):
    """Kết quả chấm điểm ATS tất định khi đối chiếu CV với JD."""

    overall_score: float = 0.0
    match_level: str = "Needs Improvement"
    sub_scores: ATSSubScores = Field(default_factory=ATSSubScores)
    matched_keywords: List[str] = Field(default_factory=list)
    missing_keywords: List[str] = Field(default_factory=list)
    matched_required_skills: List[str] = Field(default_factory=list)
    missing_required_skills: List[str] = Field(default_factory=list)
    missing_preferred_skills: List[str] = Field(default_factory=list)
    unverified_skills: List[str] = Field(default_factory=list)
    unlisted_evidence_skills: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    writing_quality: WritingQualityReport = Field(default_factory=WritingQualityReport)


class PriorityAction(BaseModel):
    """Một hành động cải thiện CV có mức độ ưu tiên."""

    category: str = Field(description="Nhóm: Kỹ năng & Từ khóa / Kinh nghiệm & Dự án / Trình bày ATS / Chức danh & Tóm tắt")
    priority: str = Field(description="Mức ưu tiên: Cao / Trung bình / Khuyến khích")
    action: str = Field(description="Hướng dẫn hành động cụ thể dựa trên thiếu hụt thực tế của CV")


class BulletRewriteSuggestion(BaseModel):
    """Gợi ý viết lại một câu mô tả yếu theo công thức Google XYZ (không bịa dữ liệu)."""

    location: str = Field(description="Vị trí dòng mô tả trong CV (ví dụ: Kinh nghiệm 1 / Dự án 1)")
    original_bullet: str = Field(description="Câu mô tả gốc trích nguyên văn từ CV")
    improved_bullet: str = Field(description="Câu gợi ý viết lại theo Google XYZ, dùng [điền số liệu] nếu CV gốc thiếu số")
    target_keywords: List[str] = Field(default_factory=list, description="Từ khóa từ JD được lồng ghép tự nhiên")
    reason: str = Field(description="Lý do cách viết mới thuyết phục hơn với ATS và nhà tuyển dụng")


class CVCoachingResult(BaseModel):
    """Báo cáo đánh giá và gợi ý cải thiện CV từ AI cố vấn (không tự ý sửa đè CV)."""

    verdict_summary: str = Field(description="Nhận định tổng quan ngắn gọn về độ phù hợp giữa CV và JD")
    strengths: List[str] = Field(default_factory=list, description="Các điểm mạnh thực tế của CV so với JD")
    weaknesses: List[str] = Field(default_factory=list, description="Các lỗ hổng hoặc điểm yếu khiến điểm ATS chưa cao")
    score_explanation: str = Field(description="Giải thích rõ ràng lý do CV đạt mức điểm ATS hiện tại theo từng thành phần")
    priority_actions: List[PriorityAction] = Field(default_factory=list, description="3-5 hành động ưu tiên cần chỉnh sửa")
    bullet_rewrites: List[BulletRewriteSuggestion] = Field(default_factory=list, description="3-5 gợi ý viết lại câu mô tả yếu nhất")
    interview_focus_notes: List[str] = Field(default_factory=list, description="3-4 điểm cần chuẩn bị kỹ khi phỏng vấn cho phần kỹ năng còn thiếu")
