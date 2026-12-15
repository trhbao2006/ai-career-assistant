# Kế hoạch theo dõi công việc - AI Career Assistant (v2)

> Định hướng v2: Hệ thống chẩn đoán CV theo Job Description (JD) bắt buộc do người dùng nhập trực tiếp (>= 20 ký tự, không có JD mẫu). Kết hợp PDF/DOCX sang Markdown, Gemini LLM bóc tách cấu trúc CV/JD, bộ chấm điểm ATS tất định 6 trụ cột quy đổi 3 nhóm Breakdown (`jd_match_score` 75%, `ats_score` 15%, `content_score` 10%, tối ưu song ngữ Việt-Anh), đánh dấu lỗi trực tiếp trên bản xem trước CV HTML (`core/cv_highlighter.py`) và AI viết lại theo STAR / Google XYZ (`core/llm_advisor.py`), tập trung đúng 3 lớp phản hồi.
> Quy tắc vận hành: Luôn yêu cầu `GEMINI_API_KEY`; loại bỏ hoàn toàn phân loại ngành ML (`DomainClassifier`), bộ từ điển ngành (`config/taxonomies/`), `models/`, nhánh IT-lite và JD mẫu.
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

## Giai đoạn 4 - Chuẩn hóa 3 lớp phản hồi, bỏ JD mẫu & Đồng bộ Tài liệu

- [x] **Task 4.0 - Chuẩn hóa hệ thống về đúng 3 lớp phản hồi, nâng cấp ATS 6 trụ cột & loại bỏ JD mẫu (`3217f46`, `f22e8d4`, `c9dec42`, `d64fdc7`)**
  - Nâng cấp `core/ats_scorer.py` lên 6 trụ cột (`keyword_match` 40%, `skills_coverage` 20%, `title_match` 15%, `section_completeness` 10%, `date_consistency` 5%, `writing_quality` 10% với tái phân phối trọng số động) và quy đổi 3 nhóm Breakdown (`jd_match_score`, `ats_score`, `content_score`), kèm lộ trình `score_improvements`, phạt Keyword Stuffing (`0.75`), cảnh báo hành văn và `metric_hint`.
  - Xây dựng Lớp 2 `core/cv_highlighter.py` (`build_cv_highlight_report`, `render_cv_highlight_html`) tô màu lỗi từng dòng trực tiếp trên bản xem trước CV HTML an toàn (`too_long`, `missing_metric`, `format_issue`).
  - Tinh gọn Lớp 3 `core/llm_advisor.py` về đúng `improved_summary` và `bullet_rewrites` theo STAR / Google XYZ (`ConfigDict(extra="ignore")` tương thích ngược dữ liệu SQLite cũ), loại bỏ phân tích ngoài phạm vi 3 lớp.
  - Gia cố `core/llm_client.py` (`gemini-3.6-flash`, fallback 8 model, timeout `45_000 ms`, fail-fast 401/403) và chuẩn hóa alias trong ngoặc ở `core/parsers.py` (`jd_v3`).
  - Loại bỏ toàn bộ JD mẫu trong `app.py`, `tests/test_e2e_app.py`, `tests/test_acceptance_3layer.py` (commit `d64fdc7`), yêu cầu người dùng tự nhập JD (`>= 20` ký tự).

- [x] **Task 4.1 - Cập nhật đồng bộ `README.md`, `CONTEXT.md`, `TASKS_TRACKER.md`, `docs/bao_cao_tien_do.md` và xử lý tệp `.docx` báo cáo cũ**
  - Viết lại `README.md` và `CONTEXT.md` phản ánh đúng kiến trúc Lai 3 lớp v2 hiện tại (`app.py`, 8 mô-đun `core/`, 8 tệp kiểm thử `tests/`).
  - Lưu trữ `Bao_cao_tien_do_du_an.docx` và `Bao_cao_buoc_1_du_lieu_hoa_core_engine.docx` vào `docs/archive/` và thêm `docs/archive/` vào `.gitignore`.
  - Bổ sung Mục 9 vào `docs/bao_cao_tien_do.md` (giữ nguyên toàn bộ lịch sử Mục 1-8).


---

## Bổ sung: Thực nghiệm Định lượng Phiên bản v2 + 3 Lớp Phản hồi

- [x] **Xây dựng kịch bản & chạy thực nghiệm 3 nhóm số liệu khoa học (`scripts/benchmark_v2.py`, `docs/benchmark_v2_results.json`)**
  - **Nhóm 1 (Tầng Intake - 934 PDF Việt Nam):** 934/934 (100.00%) đọc hợp lệ, 96.90% đạt `ATS Parse Check`, **79.01% bố cục 2 cột** (Non-IT 83.05%), 49.25% cảnh báo glyph/icon lạ, độ trễ TB **115.16 ms/CV** (P50 37.71 ms).
  - **Nhóm 2 (Tầng ATS Scorer + Highlight Lớp 2 - 24 cặp CV-JD):** Bộ kiểm soát 12 kịch bản phân tách rõ `strong_match` (98.67) / `missing_metrics` (64.90) / `keyword_stuffing` (91.23, bắt 6.0 kỹ năng nhồi/CV) / `cross_domain` (24.50, JD Match 0.0); bộ thực tế 12 cặp `ats_fit_benchmark` tăng đơn điệu `No Fit` (12.12) -> `Potential Fit` (29.02) -> `Good Fit` (34.00); ánh xạ Lớp 2 đạt **340/340 (100.0%)** và độ lệch lặp 10 lần = **0.0**.
  - **Nhóm 3 (Cache SQLite + Kiểm định thủ công AI Rewrite Lớp 3 - 6 CV PDF thật):** Cache Hit giảm **99.93%** độ trễ Parse (7,415.56 ms -> 5.14 ms, nhanh hơn **1,442.7x**), giảm **67.51%** tổng thời gian; kiểm duyệt 23 câu viết lại đạt **23/23 (100.0%)** tuân thủ STAR/Google XYZ và **23/23 (100.0%)** không bịa số liệu, 18/18 câu thiếu số có placeholder.
  - Bổ sung đầy đủ Bảng 10.1, 10.2A, 10.2B, 10.3A, 10.3B và phân tích phản biện vào `docs/bao_cao_tien_do.md`.

- [x] **Hoàn thiện xử lý nhóm kỹ năng lựa chọn (`SkillGroup` - logic OR), đồng bộ `streamlit>=1.50.0` & chốt mục Hạn chế - Hướng phát triển**
  - Bổ sung `SkillGroup` (`label`, `options`, `min_match`) vào `core/schemas.py`, nâng cache JD lên `jd_v4:` và cập nhật prompt/chuẩn hóa AND vs OR ở `core/parsers.py` (`_clean_skill_groups`, `_clean_job_requirements`).
  - Nâng cấp `core/ats_scorer.py` (`_valid_skill_groups`, `_group_option_keys`, `score_keyword_match`, `score_skills_coverage`, `evaluate_writing_quality`, `_build_score_improvements`) và `core/llm_advisor.py` để chấm nhóm thay thế (ví dụ `Python / C++ / Java`) như 1 đơn vị yêu cầu, không trừ điểm các lựa chọn còn lại và không cộng đúp điểm dự kiến `+điểm`.
  - Đồng bộ `streamlit>=1.50.0` trong `requirements.txt` (khớp `width="stretch"` và `st.container(key=...)`), bổ sung nhắc nhập JD cho 1 vị trí cụ thể tại `app.py`.
  - Bổ sung kiểm thử `SkillGroup` tại `tests/test_ats_scorer.py` và `tests/test_parsers.py` (`pytest -v`: **50 passed, 1 skipped**, `flake8`: **0 lỗi**).
  - Cập nhật đồng bộ mục **Hạn chế & Hướng phát triển** (đầy đủ 5 nhóm thực tế: Keyword Stuffing trên `keyword_match`, OCR cho PDF ảnh/scan, biến thể viết tắt/dấu câu ngoài `SkillAlias`, ngưỡng cố định `split_x = 0.38W` cho PDF 2 cột, và phân tách dữ liệu người dùng cho SQLite khi triển khai công khai) trong `docs/bao_cao_tien_do.md` và `docs/Bao_cao_tong_hop.docx`.
