# Kế hoạch theo dõi công việc - AI Career Assistant (v2)

> Định hướng v2: Hệ thống chẩn đoán CV theo Job Description (JD) bắt buộc do người dùng yêu cầu. Kết hợp PDF/DOCX sang Markdown, LLM (Gemini) bóc tách cấu trúc CV/JD, bộ chấm điểm ATS tất định 5 thành phần kiểu Resume Matcher (tối ưu song ngữ Việt-Anh), và AI cố vấn đánh giá cùng gợi ý cải thiện (không sửa đè/xuất lại CV).
> Quy tắc vận hành: Luôn yêu cầu `GEMINI_API_KEY`; loại bỏ hoàn toàn phân loại ngành ML (`DomainClassifier`), bộ từ điển ngành (`config/taxonomies/`), `models/` và nhánh IT-lite.
> Quy trình Git: Commit từng task trực tiếp vào nhánh `main`.

---

## Tổng quan 4 Giai đoạn (Phiên bản v2)

```text
main
  |-- Giai đoạn 1: Dọn kiến trúc cũ & Xây tầng Input / Schemas / LLM Parser
  |-- Giai đoạn 2: Engine Chấm điểm ATS (5 thành phần) & Tầng AI Đánh giá / Cố vấn
  |-- Giai đoạn 3: Nâng cấp SQLite History/Cache & Giao diện Web Streamlit
  +-- Giai đoạn 4: Đồng bộ tài liệu (README, CONTEXT) & Dọn repo cuối
```

---

## Giai đoạn 1 - Dọn dẹp kiến trúc cũ & Xây tầng Input / Schemas / LLM Parser

- [x] **Task 1.1 - Dọn dẹp toàn bộ file/folder/model không còn dùng và tối gọn `requirements.txt`**
  - Xóa `config/`, `models/`, 5 module `core/` cũ (`domain_classifier.py`, `section_parser.py`, `skills_extractor.py`, `career_transitions.py`, `resume_schema.py`) và 10 tệp test cũ lỗi thời.
  - Dọn file cục bộ không còn dùng (`tests/output/`, `data/analysis_history.db`, `dataset/career_transitions/`, `dataset/domain_resumes/`).
  - Tối gọn `requirements.txt` (chỉ giữ `pymupdf`, `python-docx`, `pydantic`, `google-genai`, `streamlit`, `python-dotenv`) và cài `python-dotenv` vào `venv`.
- [x] **Task 1.2 - Xây `core/schemas.py` và nâng cấp `core/intake.py` (PDF/DOCX sang Markdown + ATS Parse Check)**
  - Tạo `core/schemas.py` chứa toàn bộ Pydantic v2 models (`ParsedResume`, `JobRequirements`, `ATSParseReport`, `ATSScoreResult`, `CVCoachingResult`), không dùng `Dict[...]` để tương thích 100% Gemini Structured Output.
  - Nâng cấp `core/intake.py` đọc cả PDF (`pymupdf`) và DOCX (`python-docx`) sang Markdown sạch (giữ heading, bullet, bảng, xử lý 2 cột), kèm 5 tiêu chí `ATSParseReport`.
- [x] **Task 1.3 - Xây `core/llm_client.py` và `core/parsers.py` kèm unit test Giai đoạn 1**
  - Tạo `core/llm_client.py` bắt buộc `GEMINI_API_KEY` (qua env/`.env`/UI), hỗ trợ fallback model (`gemini-flash-latest`, `gemini-flash-lite-latest`, `gemini-2.5-flash`) và lọc chuỗi chống prompt injection.
  - Tạo `core/parsers.py` dùng Gemini bóc tách CV Markdown -> `ParsedResume` và JD -> `JobRequirements` kèm cơ chế khóa băm SHA-256 phục vụ cache SQLite.
  - Viết mới `tests/test_intake.py` và `tests/test_parsers.py`; chạy `flake8` (0 lỗi) và `pytest` (10/10 passed).

---

## Giai đoạn 2 - Engine Chấm điểm ATS (kiểu Resume Matcher) & AI Đánh giá

- [x] **Task 2.1 - Viết lại `core/ats_scorer.py` (5 thành phần chuẩn Resume Matcher + đồng nghĩa Việt/Anh + chống Keyword Stuffing + Writing Quality)**
  - Tính điểm 5 trụ cột chuẩn Resume Matcher (`keyword_match 40%`, `skills_coverage 20%`, `title_match 15%`, `section_completeness 15%`, `date_consistency 10%`) với tự động phân bổ lại trọng số nếu mục nào không áp dụng được.
  - Hỗ trợ `skill_aliases` 2 chiều Việt-Anh, kiểm tra ranh giới từ kỹ thuật (`C++`, `.NET`, `Java` vs `JavaScript`), 5 mẫu ngày tháng Việt/Anh, cảnh báo Keyword Stuffing (`unverified_skills`), kỹ năng quên liệt kê (`unlisted_evidence_skills`) và đánh giá hành văn (`evaluate_writing_quality`).
- [x] **Task 2.2 - Viết lại `core/llm_advisor.py` (AI Đánh giá & Gợi ý cải thiện Google XYZ, không bịa kinh nghiệm/số liệu)**
  - Viết lại `core/llm_advisor.py` chỉ còn 1 luồng thống nhất (`generate_cv_coaching`, `format_coaching_markdown`), bỏ hoàn toàn nhánh IT-lite và offline fallback.
  - Ép AI cố vấn giải thích đúng bộ điểm ATS tất định, gợi ý viết lại câu yếu theo Google XYZ dùng `[điền số liệu]` khi thiếu số liệu, và xuất báo cáo Markdown sạch.
- [x] **Task 2.3 - Viết bộ Unit Test Giai đoạn 2 (`tests/test_ats_scorer.py`, `tests/test_llm_advisor.py`)**
  - Viết 7 bài kiểm thử `tests/test_ats_scorer.py` (boundary + alias Việt/Anh, strong match 100đ, chống Keyword Stuffing & kỹ năng quên ghi, tái phân bổ trọng số khi thiếu title/date, ngày tháng Việt/Anh, title partial match, hành văn).
  - Viết `tests/test_llm_advisor.py` kiểm thử truyền ngữ cảnh ATS, quy tắc `[điền số liệu]`, và xuất báo cáo Markdown sạch.
  - Chạy `flake8` (0 lỗi) và `pytest` Giai đoạn 1-2: **18 passed**.

---

## Giai đoạn 3 - Nâng cấp SQLite Cache/History & Giao diện Web Streamlit

- [x] **Task 3.1 - Cập nhật `core/database.py` (Lịch sử CV-JD + Cache LLM theo hash) & `tests/test_database.py`**
  - Thiết kế lại `core/database.py` (`data/career_assistant.db`) với 2 bảng `cv_jd_analyses` (5 điểm thành phần ATS, Parse Report, Coaching, JSON/Markdown) và `llm_cache` (cache theo SHA-256).
  - Đảm bảo mọi hàm đọc (`list_analyses`, `get_analysis_by_id`, `get_cached_payload`) không tự tạo tệp DB khi chưa tồn tại.
  - Viết mới `tests/test_database.py` kiểm thử CRUD + cache hit/miss trên `tmp_path` (`flake8` 0 lỗi, `pytest` 3/3 passed).
- [x] **Task 3.2 - Xây lại Web Dashboard Streamlit (`app.py`)**
  - Xây dựng tầng điều phối thuần Python (`BUILTIN_SAMPLE_JDS`, `load_sample_jds`, `run_cv_jd_evaluation`, `record_to_view_payload`) hỗ trợ PDF/DOCX, JD bắt buộc, `GEMINI_API_KEY` bắt buộc và cache SQLite.
  - Xây dựng giao diện Streamlit gồm Sidebar (nhập/kiểm tra `GEMINI_API_KEY`, upload PDF/DOCX, chọn nhanh 19 JD mẫu đa ngành, ô JD bắt buộc, lịch sử SQLite Xem/Xóa) và 3 Tab (Điểm ATS 5 thành phần & Parse Check + Hành văn, AI Coach Google XYZ, Xuất `.md`/`.json` + JSON/Markdown bóc tách).
  - Kiểm chứng `flake8` (0 lỗi), clean chars OK, và `AppTest` render sạch không exception.
- [x] **Task 3.3 - Viết E2E test (`tests/test_e2e_app.py`), chạy kiểm chứng toàn bộ (`flake8`, `pytest`, Live Gemini Smoke Test) và dừng để đánh giá**
  - Viết mới `tests/test_e2e_app.py` (5 test: E2E PDF + cache SQLite, E2E DOCX, guardrails thiếu JD / file hỏng / thiếu API key, `AppTest` cả trạng thái khởi đầu & kết quả, và `test_e2e_live_gemini_optional`).
  - Cập nhật model mặc định `gemini-3.5-flash` (và chuỗi dự phòng model hiện hành) trong `core/llm_client.py` sau khi phát hiện `gemini-2.5-flash` trả 404.
  - Kiểm chứng thực tế: `flake8` (0 lỗi), clean chars 17 tệp OK, `pytest -v` (**25 passed, 1 skipped**), Live Gemini thật (`RUN_LIVE_LLM_TEST=true`) **PASSED** (`score=62.4/100 Moderate Match`, `model=gemini-3.5-flash`, `rewrites=5`).

---

## Giai đoạn 4 - Đồng bộ Tài liệu & Chốt dự án (Chờ sau khi nghiệm thu Giai đoạn 3)

- [ ] **Task 4.1 - Cập nhật đồng bộ `README.md`, `CONTEXT.md` và xử lý tệp `.docx` báo cáo cũ**
