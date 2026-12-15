# Báo cáo Tiến độ Dự án - AI Career Assistant

- **Nhánh Git thực hiện:** `main` (commit tuần tự từng task trực tiếp vào `main`)
- **Mục tiêu tổng thể:** Hoàn thiện lõi phân tích và chấm điểm CV thống nhất theo **thang chuẩn Công nghệ thông tin (CNTT)** (Giai đoạn 1), sau đó xây dựng tầng **Cố vấn AI 2 nhánh** sử dụng dữ liệu JobHop/ESCO và LinkedIn IT JDs để đánh giá CV CNTT và hiệu chỉnh nhận xét công bằng cho CV trái ngành (Giai đoạn 2).
- **Tệp theo dõi kế hoạch:** [`TASKS_TRACKER.md`](../TASKS_TRACKER.md)

---

## 1. Bảng theo dõi các Task trong Giai đoạn 1

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **1.1** | Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo | Hoàn thành | `flake8` 2 tệp nền đạt 0 lỗi; đã gộp fast-forward vào `main`; stash Giai đoạn 2 an toàn |
| **1.2** | Thống nhất thang chấm CNTT và gắn ngữ cảnh trái ngành trong Core Engine | Hoàn thành | `flake8` toàn repo đạt **0 lỗi** (xử lý hết 4 lỗi `F821`) |
| **1.3** | Đồng bộ toàn bộ bộ kiểm thử Chặng 1-4 và kịch bản IT vs Trái ngành | Hoàn thành | `flake8` 0 lỗi; `pytest -v` đạt **30 passed, 1 skipped** |
| **1.4** | Kiểm chứng tổng thể CI local và chốt báo cáo Giai đoạn 1 | Hoàn thành | `flake8` 0 lỗi; `pytest -v` 30 passed / 1 skipped; benchmark 8 CV đạt **76.5 / 100** |

---

## 2. Nhật ký thực hiện chi tiết từng Task

### Task 1.1 - Tách phạm vi Giai đoạn 1, gom nền Chặng 2.5 và khởi tạo báo cáo
- **Vấn đề trước khi làm:** Trên working tree đang lẫn code của Giai đoạn 2 (`core/career_transitions.py` đã bị stage nhầm, cùng `core/llm_advisor.py`, `tests/test_career_transition_advisor.py` và `CONTEXT.md`), khiến việc tách commit theo từng task và kiểm chứng độc lập CI bị vướng.
- **Công việc đã thực hiện:**
  1. Gỡ `core/career_transitions.py` khỏi vùng staging bằng `git restore --staged core/career_transitions.py`.
  2. Đóng gói tạm 4 tệp thuộc Giai đoạn 2/4 vào Git stash `stash@{0}` (`wip-stage2-career-transition-and-context`) để bảo toàn toàn bộ code đã viết mà vẫn giữ Giai đoạn 1 sạch sẽ.
  3. Gom các thành phần nền Chặng 1-2.5 và gộp fast-forward vào `main`:
     - `core/section_parser.py`: mở rộng bộ lọc độ dài tiêu đề tối đa 65 ký tự, cho phép tiêu đề dãn chữ vỡ font của Canva/TopCV (độ dài token trung bình <= 2.5) đi qua bộ lọc số từ.
     - `core/domain_classifier.py` và `models/`: tích hợp bộ phân loại 8 nhóm ngành (`IT`, `ECONOMICS`, `HEALTHCARE`, `EDUCATION`, `ENGINEERING`, `DESIGN_MEDIA`, `HR_ADMIN`, `OTHER`) dùng TF-IDF + LogisticRegression kết hợp từ khóa song ngữ Việt-Anh (chỉ số lưu tại `models/domain_classifier_metrics.json`: holdout accuracy 0.7223, macro-F1 0.7099 trên 2.481 CV).
     - `requirements.txt`: bổ sung `scikit-learn>=1.4.0`, `joblib>=1.3.0`, `python-docx>=1.1.0`.
  4. Cập nhật kế hoạch 4 giai đoạn vào `TASKS_TRACKER.md` và khởi tạo báo cáo tại `docs/bao_cao_tien_do.md`.
- **Kiểm chứng Task 1.1:**
  - Chạy `flake8` trên `core/section_parser.py` và `core/domain_classifier.py` với bộ chọn `E9,F63,F7,F82`: đạt **0 lỗi**.
  - Kiểm tra `git stash list` xác nhận có đúng 1 stash `wip-stage2-career-transition-and-context`; đã chuyển sang `main` và fast-forward thành công.

### Task 1.2 - Thống nhất thang chấm CNTT và gắn ngữ cảnh trái ngành (Core Engine)
- **Vấn đề trước khi làm:** `core/ats_scorer.py` còn 4 lỗi `flake8 F821` do giữ nhánh gọi `COMPANY_ARCHETYPES`/`ARCHETYPE_CORE_SKILLS` sau khi xóa `backend.py`, tham số `archetype` không còn trong `ATSScoreResult` gây nguy cơ `TypeError`, và `core/resume_schema.py` còn đọc `ats_res.archetype`. Hệ thống chưa tách rõ điểm nền tảng CV với độ sẵn sàng CNTT khi chấm CV trái ngành trên cùng thang CNTT.
- **Công việc đã thực hiện:**
  1. **Cập nhật `core/skills_extractor.py`:**
     - Bổ sung `origin_domain: str = "it"` và `origin_domain_skills: Optional[Dict[str, List[str]]] = None` vào `SkillExtractionResult`.
     - Mở rộng `analyze_cv_skills(sections, domain="it", origin_domain=None)` để tự động trích thêm kỹ năng ngành gốc khi `origin_key != domain_key`, đồng thời bổ sung hàm tiện ích `analyze_cv_for_it_scale()`.
  2. **Cập nhật `core/ats_scorer.py`:**
     - Xóa sạch `BACKEND_TECHNICAL_TERMS`, `extract_backend_terms()`, tham số `archetype` và nhánh `COMPANY_ARCHETYPES`/`ARCHETYPE_CORE_SKILLS`; chuẩn hóa tham số mặc định `domain="it"` ở tất cả các hàm.
     - Bổ sung vào `ATSScoreResult` các trường ngữ cảnh trái ngành: `detected_domain`, `is_cross_domain`, `foundation_score` (Cấu trúc /20 + Tác động /25 = /45), `it_readiness_score` (Kỹ năng /40 + Trình bày /15 = /55) và `origin_domain_skills`.
     - Trong `score_skill_coverage()`: dùng đồng nhất trọng số/core skills từ `get_domain_config(domain_key)`.
     - Trong `score_impact_and_metrics()`: khi có `origin_domain` khác ngành đánh giá, hợp nhất thuật ngữ chuyên môn và động từ hành động của cả ngành gốc lẫn CNTT để chấm công bằng cột Nền tảng CV (không phạt oan CV trái ngành).
     - Trong `score_presentation_and_consistency()` và `evaluate_cv_ats()`: nới lỏng kiểm tra link GitHub bắt buộc khi `is_cross_domain=True`, phản hồi rõ khi mục Skills chưa có từ khóa CNTT, phân loại mức sẵn sàng (`High IT Readiness`, `Moderate IT Readiness`, `Early Transition (Cross-Domain)`) và bảo toàn tên 8 nhóm ngành ở `detected_domain`.
  3. **Cập nhật `core/resume_schema.py`:**
     - Xóa `"archetype": ats_res.archetype`; đồng bộ `foundation_score`, `it_readiness_score`, `detected_domain`, `is_cross_domain`, `origin_domain_skills` và `transferable_skills` vào JSON Resume.
     - Trong `build_markdown_resume()`: bổ sung mục `## Kỹ năng Chuyển đổi (Transferable Skills)` khi có dữ liệu để truyền ngữ cảnh cho tầng AI ở Giai đoạn 2.
- **Kiểm chứng Task 1.2:**
  - Chạy `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics`: đạt **0 lỗi** (đã xử lý dứt điểm 4 lỗi `F821`).

### Task 1.3 - Đồng bộ bộ kiểm thử Chặng 1-4 và kiểm thử kịch bản IT vs Trái ngành
- **Vấn đề trước khi làm:** `pytest -v` lỗi collection tại `tests/test_unit_core.py` (do import `config.taxonomies.backend` đã xóa); các tệp kiểm thử khác còn truyền tham số `archetype`, `domain="backend"` hoặc kiểm tra 9 nhóm kỹ năng Backend cũ.
- **Công việc đã thực hiện:**
  1. **Cập nhật bộ Unit Test và Taxonomy (`tests/test_unit_core.py`, `tests/test_taxonomies.py`):**
     - Bỏ toàn bộ import `config.taxonomies.backend`, chuyển sang kiểm tra `DOMAIN_REGISTRY`, `IT_GENERAL_TAXONOMY` và 4 nhóm kỹ năng CNTT mới (`software_and_data`, `engineering_and_concepts`, `cloud_devops_security`, `systems_and_support`).
     - Xác nhận danh sách 5 nhóm domain hỗ trợ (`it`, `economics`, `healthcare`, `education`, `other`) và alias `backend -> it`.
  2. **Cập nhật luồng đa ngành và kiểm thử end-to-end (`tests/test_multidomain_pipeline.py`):**
     - Bổ sung bài test `test_it_scale_cross_domain_calibration_flow()` kiểm thử trọn chuỗi: `DomainClassifier` nhận diện CV Kinh tế thiếu mục Projects -> `analyze_cv_for_it_scale()` -> `evaluate_cv_ats()` chấm trên thang CNTT -> `build_structured_resume()`, xác nhận cờ `is_cross_domain=True`, `used_experience_fallback=True`, `foundation_score >= 40.0`, nhãn mức độ thuộc nhóm IT Readiness và không còn khóa `archetype`.
  3. **Đồng bộ báo cáo CLI các chặng và tương thích chữ ký hàm (`test_skills_extractor.py`, `test_ats_scorer.py`, `test_resume_schema.py`, `test_utils.py`, `test_llm_advisor.py`, `test_single_cv.py`):**
     - Bỏ `archetype` và `tests/backend`; cập nhật bảng thống kê kỹ năng theo 4 nhóm CNTT và bảng so sánh điểm thang CNTT mặc định vs Custom IT JD kèm tách điểm Nền tảng (/45) và Sẵn sàng IT (/55).
     - Gỡ bỏ các ký tự trang trí/emoji trong các tệp đã chỉnh sửa.
- **Kiểm chứng Task 1.3:**
  - `flake8` toàn repo: **0 lỗi**.
  - `pytest -v`: **30 passed, 1 skipped** (`test_stage5_samples` bỏ qua mặc định khi `RUN_LIVE_LLM_TEST != "true"`).

### Task 1.4 - Kiểm chứng tổng thể CI local và chốt Giai đoạn 1
- **Công việc đã thực hiện:**
  1. Chạy kiểm chứng toàn bộ bộ công cụ CI và kịch bản thực nghiệm trên nhánh `main` (không thực hiện `git push`).
  2. Kiểm tra trạng thái Git và xác nhận `stash@{0}` (`wip-stage2-career-transition-and-context`) còn nguyên vẹn cho Giai đoạn 2.
  3. Tổng hợp số liệu thực tế vào bảng dưới đây để người dùng rà soát trước khi sang Giai đoạn 2.

---

## 3. Bảng tổng hợp kết quả kiểm chứng Giai đoạn 1

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả đo được thực tế |
| :--- | :--- | :--- |
| Kiểm tra cú pháp & biến lỗi | `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics` | **0 lỗi** (exit code 0) |
| Bộ kiểm thử tự động toàn repo | `.\venv\Scripts\python.exe -m pytest -v` | **30 passed, 1 skipped** (`test_stage5_samples` bỏ qua mặc định khi chưa bật `RUN_LIVE_LLM_TEST=true`) |
| Kiểm thử bảng điểm thang CNTT trên 8 CV mẫu | `.\venv\Scripts\python.exe -m tests.test_ats_scorer` | **76.5 / 100 điểm** trung bình (8/8 CV chạy thành công; 4/8 CV đạt >= 80 điểm) |
| Bảo toàn công việc Giai đoạn 2 | `git stash list` | Còn nguyên `stash@{0}: On feature/multidomain-core: wip-stage2-career-transition-and-context` |

### Danh sách commit trên nhánh `main` (chưa push lên `origin/main`)
1. `029c4bf` - Bo Taxonomy moi, da nganh
2. `6b53da6` - chore(core): tach pham vi giai doan 1, bo sung router nganh va khoi tao bao cao
3. `9580ccd` - refactor(ats): thong nhat thang cham CNTT va gan ngu canh trai nganh
4. `18f4f28` - test(core): dong bo bo test chang 1-4 theo thang cham CNTT va trai nganh
5. Commit Task 1.4 hiện tại - `docs(report): tong hop ket qua kiem chung va chot giai doan 1`

### Lưu ý ghi nhận sau khi chạy `tests.test_ats_scorer` trên 8 CV mẫu
- Trong 8 CV phần mềm mẫu (`tests/CV Test/`), có 4 CV (`CV_Backend_Developer.pdf`, `CV_Computer_Science_AI_Backend.pdf`, `CV_Fullstack_Web_Developer.pdf`, `CV_Software_Engineer_Java.pdf`) được bộ phân loại TF-IDF ở Chặng 2.5 gán nhãn `ENGINEERING` thay vì `IT` (do đặc trưng dữ liệu huấn luyện tiếng Anh giữa nhóm Kỹ sư/Software và Engineering).
- Nhờ cơ chế chấm thống nhất trên thang CNTT (`domain="it"`), 4 CV này vẫn được chấm đúng năng lực CNTT (`85.0`, `69.3`, `80.0`, `85.0`), nhưng có thể cân nhắc bổ sung hậu kiểm quy tắc từ khóa IT trong `DomainClassifier` ở bước tinh chỉnh nếu muốn giảm nhầm lẫn `IT` <-> `ENGINEERING`.


---

## 4. Giai đoạn 2 - Cố vấn AI 2 nhánh hiệu chỉnh từ Dataset

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **2.1** | Khôi phục `core/career_transitions.py` và kết nối benchmark JD CNTT từ `dataset/` | Hoàn thành | `flake8` 0 lỗi; đọc đủ 2.965 nghề ESCO và 22 JD Data Analyst cục bộ + fallback CI |
| **2.2** | Thiết kế bộ điều phối nhận xét 2 nhánh trong `core/llm_advisor.py` | Hoàn thành | `flake8` 0 lỗi; `GenerateContentConfig` hợp lệ với cả 2 schema `CVAdviceResult` & `CareerTransitionAdviceResult` |
| **2.3** | Hoàn thiện bộ kiểm thử Chặng 5 và chốt Giai đoạn 2 | Hoàn thành | `flake8` 0 lỗi; `pytest -v` đạt **37 passed, 1 skipped**; smoke test offline OK |

### Task 2.1 - Khôi phục `core/career_transitions.py` và kết nối dữ liệu benchmark JD IT
- **Công việc đã thực hiện:**
  1. Khôi phục `core/career_transitions.py` từ `stash@{0}` giữ nguyên tầng tri thức chuyển nghề JobHop/ESCO (1.344 cặp lộ trình, 2.965 nghề chuẩn ESCO, 33 vai trò IT-lite, khớp song ngữ Việt-Anh và `BUILTIN_TRANSITION_SUMMARY` fallback khi chạy trên CI).
  2. Bổ sung tầng tra cứu benchmark JD CNTT từ `dataset/linkedin_jds/jds_clean.csv` kèm `BUILTIN_IT_JD_BENCHMARKS` cho CI:
     - `IT_JD_TRACK_PATTERNS` cho 6 nhóm vị trí (`Data Analyst`, `Business Analyst`, `QA / QC Tester`, `IT Support / Helpdesk`, `IT Project / Product Manager`, `Software Developer`).
     - `ITJDBenchmark`, `_resolve_jd_track()`, `_load_jd_benchmarks_from_csv()` (dùng cache theo đường dẫn), `get_it_jd_benchmark()` và `format_jd_benchmark_block()`.
- **Kiểm chứng Task 2.1:**
  - `flake8` trên `core/career_transitions.py`: đạt **0 lỗi**.
  - Kiểm thử trực tiếp bằng Python: `CareerTransitionKnowledgeBase()` nạp thành công `dataset_files` (2.965 nhãn ESCO); `get_it_jd_benchmark("Data Analyst")` đọc thành công 22 JD từ `linkedin_jds` cục bộ và tự động fallback sang `builtin_jd_benchmark` khi thiếu thư mục `dataset/`.

### Task 2.2 - Thiết kế bộ điều phối nhận xét 2 nhánh trong `core/llm_advisor.py`
- **Vấn đề trước khi làm:** `core/llm_advisor.py` vẫn giữ `suggest_architecture_upgrades()` thuần Backend/Archetype (gợi ý Redis/Docker cứng cho mọi CV) và chưa kết hợp ngữ cảnh điểm tách Giai đoạn 1 (`foundation_score` vs `it_readiness_score`) hay dữ liệu LinkedIn IT JDs khi nhận xét.
- **Công việc đã thực hiện:**
  1. Xóa sạch phần Backend/Archetype cũ (`ArchitectureUpgradeItem`, `ArchitectureAdviceResult`, `suggest_architecture_upgrades()`, `_fallback_career_advice()`).
  2. Xây dựng **Nhánh A (`advise_it_cv` -> `CVAdviceResult`)**: đánh giá CV ngành CNTT trên thang chuẩn CNTT, kết nối `get_it_jd_benchmark("Software Developer")`, lý giải 4 trụ cột và viết lại bullet theo công thức Google XYZ (`ExperienceBulletRewrite`) từ dòng thật của CV (cả Online Gemini lẫn Offline Fallback).
  3. Nâng cấp **Nhánh B (`advise_cross_domain_cv` -> `CareerTransitionAdviceResult`)**: nạp điểm tách Giai đoạn 1 (`foundation_score` /45, `it_readiness_score` /55, `detected_domain`, `origin_domain_skills`), nhúng cả bằng chứng `JobHop/ESCO` và `format_jd_benchmark_block()` từ LinkedIn IT JDs vào prompt lẫn fallback, đồng thời hiệu chỉnh công thức `readiness_score` bằng `max(ats_base, foundation * 1.45)` để đánh giá công bằng cho người trái ngành.
  4. Bổ sung bộ điều phối thống nhất `advise(...)` tự động định tuyến theo cờ `is_cross_domain` của `ATSScoreResult`.
- **Kiểm chứng Task 2.2:**
  - `flake8` toàn repo: đạt **0 lỗi**.
  - `types.GenerateContentConfig` kiểm tra hợp lệ với cả `CVAdviceResult` và `CareerTransitionAdviceResult` trên `google-genai`.

### Task 2.3 - Hoàn thiện Test Chặng 5, kiểm chứng CI và chốt Giai đoạn 2
- **Công việc đã thực hiện:**
  1. Khôi phục và nâng cấp `tests/test_career_transition_advisor.py`:
     - Cập nhật `test_end_to_end_non_it_transition_with_experience_fallback()` đi trọn luồng `DomainClassifier` -> `analyze_cv_for_it_scale()` -> `evaluate_cv_ats()` -> `advisor.advise(..., use_llm=False)`.
     - Bổ sung `test_it_jd_benchmark_and_ci_fallback()` kiểm tra đọc `dataset/linkedin_jds/jds_clean.csv` cục bộ và tự động fallback `builtin_jd_benchmark` khi thiếu dataset.
     - Bổ sung `test_advisor_two_branch_routing_offline()` kiểm chứng định tuyến 2 nhánh độc lập (CV IT -> `CVAdviceResult`, CV trái ngành -> `CareerTransitionAdviceResult`), không còn nội dung Backend/Redis lỗi thời.
  2. Đồng bộ `tests/test_llm_advisor.py` và `tests/test_single_cv.py`:
     - Chuyển sang luồng `DomainClassifier` + `analyze_cv_for_it_scale()` + `evaluate_cv_ats()` + `advisor.advise()`, hỗ trợ hiển thị cả 2 kiểu kết quả.
     - Thêm cờ `--offline` trong `tests/test_single_cv.py` để chạy smoke test không cần gọi mạng, giữ `@skip_live_llm` mặc định cho `test_stage5_samples()`, đồng thời xóa sạch emoji và ký tự trang trí lạ.
- **Kiểm chứng Task 2.3 và tổng kết Giai đoạn 2:**
  - `flake8` toàn repo: **0 lỗi**.
  - `pytest -v`: **37 passed, 1 skipped** (`test_stage5_samples` bỏ qua mặc định khi `RUN_LIVE_LLM_TEST != "true"`).
  - `python -m tests.test_single_cv 0 --offline`: chạy thành công trên `CV_backend_1.pdf` (`85.0 / 100 d`, nhánh `IT Advisor`, đối chiếu 32 JD `Software Developer` từ `linkedin_jds`).

| Hạng mục kiểm tra Giai đoạn 2 | Lệnh thực thi | Kết quả đo được thực tế |
| :--- | :--- | :--- |
| Kiểm tra cú pháp & biến lỗi | `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics` | **0 lỗi** (exit code 0) |
| Bộ kiểm thử tự động toàn repo | `.\venv\Scripts\python.exe -m pytest -v` | **37 passed, 1 skipped** (+7 bài test Giai đoạn 2 mới) |
| Smoke test phân tích 1 CV offline | `.\venv\Scripts\python.exe -m tests.test_single_cv 0 --offline` | Thành công (85.0/100 điểm, đối chiếu 32 JD `linkedin_jds`) |

### Danh sách commit Giai đoạn 2 trên nhánh `main` (chưa push)
1. `e01c846` - feat(dataset): khoi phuc career_transitions va ket noi benchmark JD IT
2. `74241b1` - feat(advisor): xay dung co van AI 2 nhanh IT va hieu chinh trai nganh theo dataset
3. Commit Task 2.3 hiện tại - `test(advisor): hoan thien kiem thu co van AI 2 nhanh va chot giai doan 2`

### Lưu ý quan trọng ghi nhận khi chạy thử nghiệm Giai đoạn 2
- Trong chế độ Offline của `CV_backend_1.pdf`, hàm tách dòng theo `\n` ở `_extract_candidate_lines` đôi khi tách 1 câu mô tả PDF dài xuống dòng thành 2 mảnh (chế độ Gemini Online không bị do đọc toàn khối Structured Markdown). Có thể ghép dòng gãy câu ở bước tinh chỉnh sau nếu cần nâng chất lượng fallback offline.


---

## 5. Giai đoạn 3 - Lưu lịch sử SQLite & Giao diện Web Streamlit

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **3.1** | Xây dựng tầng lưu lịch sử phân tích SQLite (`core/database.py`) và Unit Tests | Hoàn thành | `flake8` 0 lỗi; `pytest tests/test_database.py -v` đạt **2 passed** |
| **3.2** | Xây dựng Dashboard Web Streamlit (`app.py`) | Hoàn thành | `flake8` 0 lỗi; import sạch và nạp thành công 10 JD mẫu (4 builtin + 6 LinkedIn JDs) |
| **3.3** | Kiểm thử E2E (Offline + UI AppTest + Live tùy chọn) và chốt Giai đoạn 3 | Hoàn thành | `flake8` 0 lỗi; `pytest -v` đạt **43 passed, 2 skipped**; smoke test E2E CV thật IT & ngoài IT OK |

### Task 3.1 - Xây dựng tầng lưu lịch sử phân tích SQLite (`core/database.py`)
- **Công việc đã thực hiện:**
  1. Cập nhật `.gitignore` bỏ qua tệp cơ sở dữ liệu runtime (`*.db`, `*.sqlite`, `*.sqlite3`, `data/`).
  2. Xây dựng `core/database.py` (chỉ dùng thư viện chuẩn `sqlite3`, `json`, `datetime`, `pathlib`, `dataclasses`):
     - Thiết kế dataclass `AnalysisRecord` và bảng `analysis_history` lưu đủ metadata thang CNTT (`detected_domain`, `is_cross_domain`, `total_score`, `foundation_score`, `it_readiness_score`, `match_level`, `used_experience_fallback`, `has_jd`, `advice_mode`) cùng nội dung JSON Resume, Structured Markdown và kết quả tư vấn AI (`advice_data`).
     - Viết đầy đủ các hàm `init_db()`, `save_analysis()`, `list_analyses()`, `get_analysis_by_id()`, `delete_analysis()`, `clear_analyses()`; đóng kết nối an toàn và không tạo tệp `.db` khi chưa có bản ghi nào.
  3. Tạo `tests/test_database.py` kiểm thử lưu/đọc/xóa cho cả CV ngành CNTT (`CVAdviceResult`) và CV trái ngành (`CareerTransitionAdviceResult`) trên `tmp_path`.
- **Kiểm chứng Task 3.1:**
  - `flake8` trên `core/database.py` và `tests/test_database.py`: đạt **0 lỗi**.
  - `pytest tests/test_database.py -v`: đạt **2 passed**.

### Task 3.2 - Xây dựng Dashboard Web Streamlit (`app.py`)
- **Công việc đã thực hiện:**
  1. Thiết kế tầng điều phối thuần Python trong `app.py` (`BUILTIN_SAMPLE_IT_JDS`, `load_sample_it_jds()`, `run_cv_analysis_pipeline()`, `record_to_view_payload()`) tách biệt khỏi các lệnh vẽ UI `st.*` để tái sử dụng cho cả giao diện lẫn kiểm thử E2E.
  2. Xây dựng giao diện Dashboard Streamlit (`main()`):
     - **Sidebar:** Upload PDF (1-5 trang), tùy chọn nhóm ngành (`Tự động` hoặc chọn tay 8 nhóm), chọn JD CNTT mẫu (kết hợp 4 mẫu builtin + 6 mẫu trích từ `dataset/linkedin_jds/jds_clean.csv`) hoặc dán JD riêng, chọn vị trí IT-lite ưu tiên, công tắc bật/tắt Gemini Live API (tự động nhận diện `GEMINI_API_KEY` từ `.env` hoặc chạy Offline Fallback), cùng danh sách lịch sử SQLite hỗ trợ Xem lại và Xóa từng phiên.
     - **Khu vực kết quả chính:** Hiển thị 4 thẻ `st.metric` (Điểm tổng thang CNTT, Xếp loại, Nền tảng CV `/45`, Sẵn sàng CNTT `/55`), thông báo tự động khi nhận diện CV trái ngành hoặc kích hoạt Experience Fallback.
     - **Tab 1 - Điểm ATS & Kỹ năng CNTT:** Biểu đồ cột 4 trụ cột (`st.bar_chart`), kỹ năng CNTT khai báo/ẩn, Transferable Skills, kỹ năng ngành gốc (nếu trái ngành), Skill Gap, phản hồi hệ thống và 2 nút tải `resume.json` / `resume.md`.
     - **Tab 2 - Nhận xét & Tối ưu AI:** Tự động hiển thị giao diện chuyên biệt cho **CV CNTT** (`verdict_summary`, điểm mạnh/trừ, bảng đề xuất hành động, thẻ viết lại Google XYZ kèm nút copy trên `st.code`) hoặc **CV trái ngành** (điểm sẵn sàng chuyển ngành, bằng chứng JobHop/ESCO + LinkedIn IT JDs, Top vị trí IT-lite kèm mã ESCO, Re-framing kinh nghiệm, Đồ án Capstone, Lộ trình 90 ngày).
- **Kiểm chứng Task 3.2:**
  - `flake8` trên `app.py`: đạt **0 lỗi**.
  - Kiểm tra import `app.load_sample_it_jds()`: nạp thành công **10 JD mẫu** (4 mẫu builtin + 6 mẫu đại diện các vị trí CNTT từ `linkedin_jds`), không phát sinh ký tự trang trí/emoji.

### Task 3.3 - Kiểm thử E2E (Offline + UI AppTest + Live tùy chọn) và chốt Giai đoạn 3
- **Công việc đã thực hiện:**
  1. Xây dựng `tests/test_e2e_app.py` gồm 5 bài kiểm thử:
     - `test_e2e_pipeline_it_pdf_and_sqlite_history`: kiểm thử trọn luồng PDF CNTT -> lưu & đọc lại từ SQLite.
     - `test_e2e_pipeline_non_it_pdf_experience_fallback`: kiểm thử PDF Kinh tế thiếu mục Projects -> tự động kích hoạt Experience Fallback, `advice_mode="cross_domain"`, xuất mã ESCO và bằng chứng LinkedIn JDs.
     - `test_e2e_pipeline_invalid_pdf_guardrail`: kiểm thử chặn tệp PDF hỏng và không ghi bản ghi rác vào SQLite.
     - `test_streamlit_app_renders_without_exception`: dùng `streamlit.testing.v1.AppTest` chạy `app.py` xác minh giao diện render không phát sinh ngoại lệ hay tệp `.db` dư thừa.
     - `test_e2e_live_gemini_optional`: gắn cờ `@pytest.mark.skipif(os.getenv("RUN_LIVE_LLM_TEST") != "true")` cho kiểm thử Gemini Live tùy chọn.
  2. Chạy kiểm chứng thực tế trên 2 CV PDF thật (từ `tests/CV Test/` và `dataset/vn_real_pdfs/non_it_domain/`) cùng toàn bộ bộ test CI.
- **Kiểm chứng Task 3.3 và tổng kết Giai đoạn 3:**
  - `flake8` toàn repo: **0 lỗi**.
  - `pytest -v`: **43 passed, 2 skipped** (`test_stage5_samples` và `test_e2e_live_gemini_optional` bỏ qua mặc định khi `RUN_LIVE_LLM_TEST != "true"`).
  - Kiểm thử thực tế trên 2 PDF thật (chế độ Offline):
    - `tests/CV Test/CV_backend_1.pdf`: `mode=it`, `domain=it`, tổng điểm **85.0 / 100** (Nền tảng `45.0/45`, Sẵn sàng CNTT `40.0/55`).
    - `dataset/vn_real_pdfs/non_it_domain/001b0f5d-5fa7-470c-a66d-a6af91577d57.pdf`: `mode=cross_domain`, `domain=economics`, tổng điểm **38.5 / 100** (Nền tảng `35.5/45`, Sẵn sàng CNTT `3.0/55`, `fallback=True`), AI hiệu chỉnh gợi ý vai trò `Data Analyst (Phân tích Dữ liệu)`.
  - Không phát sinh tệp `.db` hay thư mục `data/` rác trong workspace sau khi chạy toàn bộ test.

| Hạng mục kiểm tra Giai đoạn 3 | Lệnh thực thi | Kết quả đo được thực tế |
| :--- | :--- | :--- |
| Kiểm tra cú pháp & biến lỗi | `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics` | **0 lỗi** (exit code 0) |
| Bộ kiểm thử tự động toàn repo | `.\venv\Scripts\python.exe -m pytest -v` | **43 passed, 2 skipped** (+7 bài test mới ở Giai đoạn 3) |
| Khởi chạy giao diện người dùng | `.\venv\Scripts\streamlit.exe run app.py` | Sẵn sàng mở trực tiếp trên trình duyệt (đã xác minh qua `AppTest`) |

### Danh sách commit Giai đoạn 3 trên nhánh `main` (chưa push)
1. `d95aad4` - feat(db): xay dung tang luu lich su phan tich CV bang SQLite
2. `2ac90c7` - feat(ui): xay dung dashboard Streamlit cham diem CNTT va hieu chinh trai nganh
3. Commit Task 3.3 hiện tại - `test(e2e): bo sung kiem thu E2E pipeline UI va chot giai doan 3`


---

## 6. Phiên bản v2 - Tái cấu trúc sang Markdown + LLM Parse + ATS theo JD

- **Định hướng mới:** Loại bỏ hoàn toàn nhánh IT-lite, thang ép CNTT, `DomainClassifier`, bộ từ điển ngành (`config/taxonomies/`) và mô hình ML cục bộ (`models/`). Chuyển sang đánh giá CV đa ngành bất kỳ theo **Job Description (JD) bắt buộc** do người dùng cung cấp:
  - PDF/DOCX -> Markdown + `ATS Parse Check`.
  - Gemini LLM (`GEMINI_API_KEY` bắt buộc) tách cấu trúc `ParsedResume` và trích yêu cầu `JobRequirements`.
  - Bộ chấm ATS tất định 5 thành phần chuẩn Resume Matcher (tối ưu song ngữ Việt-Anh, `skill_aliases`, chống Keyword Stuffing, kiểm tra hành văn `Writing Quality`).
  - AI Cố vấn xuất đánh giá và gợi ý cải thiện Google XYZ (không sửa đè/xuất file CV).

### Bảng theo dõi Giai đoạn 1 (v2) - Dọn kiến trúc cũ & Xây tầng Input / Schemas / Parser

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **1.1** | Dọn kiến trúc cũ, bỏ `config/` + `models/` và tối gọn `requirements.txt` | Hoàn thành | Đã gỡ toàn bộ module/test cũ, cài `python-dotenv`, kiểm tra import 6 thư viện lõi OK |
| **1.2** | Xây `core/schemas.py` và nâng cấp `core/intake.py` (PDF/DOCX -> Markdown + ATS Parse Check) | Hoàn thành | `flake8` 0 lỗi; `GenerateContentConfig` hợp lệ cho 3 schema Gemini; đọc `CV_backend_1.pdf` sang Markdown sạch + `ATSParseReport` |
| **1.3** | Xây `core/llm_client.py` và `core/parsers.py` kèm unit test Giai đoạn 1 | Hoàn thành | `flake8` 0 lỗi; `pytest tests/test_intake.py tests/test_parsers.py -v` đạt **10 passed** |

### Task 1.1 (v2) - Dọn dẹp kiến trúc cũ và tối gọn `requirements.txt`
- **Công việc đã thực hiện:**
  1. Gỡ khỏi Git toàn bộ thư mục `config/` (`config/taxonomies/*`), thư mục `models/`, 5 module `core/` cũ (`domain_classifier.py`, `section_parser.py`, `skills_extractor.py`, `career_transitions.py`, `resume_schema.py`) và 10 tệp test cũ gắn với kiến trúc đa ngành/IT-lite.
  2. Dọn sạch dữ liệu cục bộ không còn dùng: `tests/output/`, `data/analysis_history.db`, `dataset/career_transitions/`, `dataset/domain_resumes/` (giữ nguyên `dataset/linkedin_jds/`, `dataset/vn_real_pdfs/`, `dataset/ats_fit_benchmark/`).
  3. Tối gọn `requirements.txt` còn 6 thư viện cốt lõi (`pymupdf`, `python-docx`, `pydantic`, `google-genai`, `streamlit`, `python-dotenv`) và cài đặt `python-dotenv` vào `venv`.
- **Kiểm chứng Task 1.1:**
  - Chạy kiểm tra import `dotenv`, `fitz`, `docx`, `pydantic`, `google.genai`, `streamlit` trong `venv`: thành công (`All core deps OK`).

### Task 1.2 (v2) - Xây `core/schemas.py` và nâng cấp `core/intake.py`
- **Công việc đã thực hiện:**
  1. Tạo mới `core/schemas.py` chuẩn hóa toàn bộ Pydantic v2 models (`PersonalInfo`, `ExperienceItem`, `ProjectItem`, `EducationItem`, `ParsedResume`, `SkillAlias`, `JobRequirements`, `ATSParseReport`, `WritingQualityReport`, `ATSSubScores`, `ATSScoreResult`, `CVCoachingResult`), không sử dụng `Dict[...]` để tương thích trực tiếp với `response_schema` của `google-genai`.
  2. Nâng cấp `core/intake.py`:
     - Hỗ trợ cả **PDF** (`pymupdf`) và **DOCX** (`python-docx`, giữ Heading, danh sách và nội dung bảng).
     - Xuất **Markdown sạch** (tính cỡ chữ thân bài để gắn `#`/`##`, đọc Header -> Cột trái -> Cột phải cho bố cục 2 cột, chuẩn hóa gạch đầu dòng và lọc glyph PUA vỡ font).
     - Xây dựng bộ kiểm tra **ATS Parse Check** 5 tiêu chí (`text_layer`, `garbled_glyphs`, `layout_complexity`, `page_count`, `contact_signals`).
- **Kiểm chứng Task 1.2:**
  - `flake8` trên `core/schemas.py`, `core/intake.py`: **0 lỗi**.
  - Kiểm tra `types.GenerateContentConfig(response_mime_type='application/json', response_schema=...)` hợp lệ cho cả 3 schema Gemini (`ParsedResume`, `JobRequirements`, `CVCoachingResult`).
  - Đọc thử `tests/CV Test/CV_backend_1.pdf`: `is_valid=True`, `page_count=2`, `has_two_columns=True`, tách chuẩn `# Tran Van A`, `## THÔNG TIN CÁ NHÂN`, `## KỸ NĂNG`.

### Task 1.3 (v2) - Xây `core/llm_client.py`, `core/parsers.py` và kiểm thử Giai đoạn 1
- **Công việc đã thực hiện:**
  1. Xây dựng `core/llm_client.py`:
     - Bắt buộc cấu hình `GEMINI_API_KEY` (đọc từ tham số, biến môi trường hoặc `.env` qua `python-dotenv`), ném `MissingAPIKeyError` khi thiếu khóa.
     - Hỗ trợ `sanitize_prompt_text()` chống prompt injection và gọi `google-genai` Structured Output (`response_mime_type="application/json"`) kèm chuỗi model dự phòng (`gemini-flash-latest`, `gemini-flash-lite-latest`, `gemini-2.5-flash`).
  2. Xây dựng `core/parsers.py`:
     - Triển khai `parse_resume_markdown()` và `extract_jd_requirements()` hỗ trợ đối chiếu cache qua mã băm SHA-256 (`compute_text_hash()`).
     - Ép JD phải có nội dung tối thiểu 20 ký tự; trích sẵn `skill_aliases` để hỗ trợ từ viết tắt và song ngữ Việt-Anh ở tầng chấm điểm.
  3. Viết bộ unit test Giai đoạn 1 tại `tests/test_intake.py` (4 test: làm sạch chuỗi, đọc PDF thật, đọc DOCX có bảng + bullet, guardrail PDF scan/rỗng) và `tests/test_parsers.py` (6 test: thiếu API key, sanitize prompt, parser + cache hit, JD rỗng, hash, tương thích `types.GenerateContentConfig`).
- **Kiểm chứng Task 1.3 & Giai đoạn 1 (v2):**
  - `flake8` trên 6 tệp Giai đoạn 1: **0 lỗi**.
  - `.\venv\Scripts\python.exe -m pytest tests/test_intake.py tests/test_parsers.py -v`: **10 passed**.

---

## 7. Giai đoạn 2 (v2) - Engine Chấm điểm ATS & Tầng AI Đánh giá

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **2.1** | Viết lại `core/ats_scorer.py` theo 5 trụ cột chuẩn Resume Matcher & Writing Quality | Hoàn thành | `flake8` 0 lỗi; đủ 5 trụ cột + tái phân bổ trọng số + `evaluate_writing_quality` |
| **2.2** | Viết lại `core/llm_advisor.py` (AI Đánh giá & Gợi ý cải thiện Google XYZ) | Hoàn thành | `flake8` 0 lỗi; chỉ còn 1 luồng coaching gắn trực tiếp điểm ATS tất định & cấm bịa số liệu |
| **2.3** | Viết bộ Unit Test Giai đoạn 2 (`test_ats_scorer.py`, `test_llm_advisor.py`) | Hoàn thành | `flake8` 0 lỗi; `pytest` 4 tệp Giai đoạn 1-2 đạt **18 passed** |

### Task 2.1 (v2) - Viết lại `core/ats_scorer.py`
- **Công việc đã thực hiện:**
  1. Triển khai bộ chấm điểm tất định 5 thành phần chuẩn Resume Matcher (`keyword_match 40%`, `skills_coverage 20%`, `title_match 15%`, `section_completeness 15%`, `date_consistency 10%`), tự động chia lại trọng số khi có thành phần trả về `None`.
  2. Hỗ trợ tra cứu `skill_aliases` 2 chiều từ JD (viết tắt và thuật ngữ Việt-Anh), so khớp nguyên từ tôn trọng ranh giới từ (`C++`, `.NET`, không khớp nhầm `Java` trong `JavaScript`), nhận diện 5 định dạng ngày tháng Việt/Anh.
  3. Giữ cơ chế chống Keyword Stuffing (`unverified_skills`), phát hiện kỹ năng thực chứng bị quên ghi ở mục Skills (`unlisted_evidence_skills`) và đánh giá hành văn từng bullet qua `evaluate_writing_quality()`.
- **Kiểm chứng Task 2.1:**
  - `flake8` trên `core/ats_scorer.py`: **0 lỗi**.

### Task 2.2 (v2) - Viết lại `core/llm_advisor.py`
- **Công việc đã thực hiện:**
  1. Đơn giản hóa toàn bộ `core/llm_advisor.py` về một luồng cố vấn duy nhất `generate_cv_coaching()` trả về `CVCoachingResult`.
  2. Truyền đầy đủ ngữ cảnh CV thực tế (các bullet kinh nghiệm/dự án), yêu cầu JD, 5 điểm thành phần ATS, danh sách kỹ năng thiếu/Keyword Stuffing, `ATSParseReport` và `WritingQualityReport` vào Gemini, kèm quy tắc cấm tự đổi điểm ATS hoặc bịa thêm kinh nghiệm/số liệu (`[điền số liệu]`).
  3. Viết hàm `format_coaching_markdown()` xuất báo cáo đánh giá chuẩn Markdown để người dùng tải về từ Dashboard.
- **Kiểm chứng Task 2.2:**
  - `flake8` trên `core/llm_advisor.py`: **0 lỗi**.

### Task 2.3 (v2) - Hoàn thiện Unit Test Giai đoạn 2 và chốt tầng Core & AI Coaching
- **Công việc đã thực hiện:**
  1. Viết mới `tests/test_ats_scorer.py` gồm 7 bài kiểm thử: đối chiếu ranh giới từ (`Java` vs `JavaScript`, `C++`, `.NET`) + `skill_aliases` song ngữ Việt-Anh, chấm điểm đầy đủ 5 thành phần, phát hiện Keyword Stuffing & kỹ năng quên ghi, tái phân bổ trọng số khi thiếu chức danh/ngày, định dạng ngày Việt/Anh, trùng một phần chức danh và `evaluate_writing_quality()`.
  2. Viết mới `tests/test_llm_advisor.py` kiểm thử truyền đủ ngữ cảnh ATS/Parse Check, quy tắc `[điền số liệu]` và xuất báo cáo Markdown sạch không chứa ký tự trang trí.
- **Kiểm chứng Task 2.3 & Giai đoạn 2 (v2):**
  - `flake8` trên toàn bộ mã nguồn Giai đoạn 1-2: **0 lỗi**.
  - `.\venv\Scripts\python.exe -m pytest tests/test_intake.py tests/test_parsers.py tests/test_ats_scorer.py tests/test_llm_advisor.py -v`: **18 passed**.

---

## 8. Giai đoạn 3 (v2) - SQLite History/Cache & Giao diện Web Streamlit

| Mã Task | Nội dung chính | Trạng thái | Kết quả kiểm chứng |
| :---: | :--- | :--- | :--- |
| **3.1** | Nâng cấp `core/database.py` (Lịch sử CV-JD + `llm_cache`) & `tests/test_database.py` | Hoàn thành | `flake8` 0 lỗi; `pytest tests/test_database.py -v` đạt **3 passed** |
| **3.2** | Xây lại Web Dashboard Streamlit (`app.py`) | Hoàn thành | `flake8` 0 lỗi; nạp **19 JD mẫu đa ngành** (5 VI + 14 LinkedIn); `AppTest` render sạch |
| **3.3** | Viết E2E test (`tests/test_e2e_app.py`), kiểm chứng toàn diện & Live Gemini Smoke Test | Hoàn thành | `flake8` 0 lỗi; `pytest -v` **25 passed, 1 skipped**; Live Gemini thật **PASSED** (`62.4/100`) |

### Task 3.1 (v2) - Nâng cấp `core/database.py` và `tests/test_database.py`
- **Công việc đã thực hiện:**
  1. Cập nhật `core/database.py` sử dụng tệp mặc định `data/career_assistant.db` với 2 bảng `cv_jd_analyses` (lưu đủ 5 điểm thành phần ATS, `writing_score`, `parse_report`, `coaching`, `parsed_resume`, `jd_requirements`, `markdown_resume`) và `llm_cache` (lưu kết quả parse CV/JD theo mã SHA-256).
  2. Bảo toàn quy tắc mọi thao tác đọc/xóa trên DB chưa tồn tại đều trả về rỗng/False mà không tự sinh tệp rác.
  3. Viết mới `tests/test_database.py` (3 test: DB missing guard, `llm_cache` roundtrip, CRUD `cv_jd_analyses`).
- **Kiểm chứng Task 3.1:**
  - `flake8` trên `core/database.py`, `tests/test_database.py`: **0 lỗi**.
  - `.\venv\Scripts\python.exe -m pytest tests/test_database.py -v`: **3 passed**.

### Task 3.2 (v2) - Xây lại Web Dashboard Streamlit (`app.py`)
- **Công việc đã thực hiện:**
  1. Tách riêng tầng xử lý thuần Python (`BUILTIN_SAMPLE_JDS`, `load_sample_jds()`, `run_cv_jd_evaluation()`, `record_to_view_payload()`) để dễ tái sử dụng cho cả Streamlit và kiểm thử E2E.
  2. Xây dựng giao diện `app.py`:
     - **Sidebar:** Kiểm tra/nhập `GEMINI_API_KEY` bắt buộc, tải CV PDF hoặc DOCX, chọn nhanh 19 JD mẫu đa ngành (5 mẫu tiếng Việt + 14 mẫu từ `dataset/linkedin_jds/sample_jds_by_domain.json`), ô nhập JD mục tiêu bắt buộc, và lịch sử SQLite (Xem/Xóa).
     - **Khu vực kết quả chính:** 4 thẻ `st.metric` (Điểm ATS tổng, Xếp loại, Khớp từ khóa JD, Hành văn CV), cảnh báo ATS Parse Check nếu có và 3 Tab: Điểm ATS 5 thành phần + Parse Check + Hành văn; AI Coach & gợi ý viết lại Google XYZ; Xuất báo cáo `.md`/`.json` + xem Markdown/JSON bóc tách.
- **Kiểm chứng Task 3.2:**
  - `flake8` trên `app.py`: **0 lỗi**.
  - Kiểm tra `load_sample_jds()`: nạp thành công **19 JD mẫu**, không chứa ký tự trang trí.
  - Chạy `AppTest.from_file('app.py')`: render trang khởi đầu thành công (**0 exception**).

### Task 3.3 (v2) - Kiểm thử E2E, xác minh Live Gemini API và chốt Giai đoạn 3
- **Công việc đã thực hiện:**
  1. Xây dựng `tests/test_e2e_app.py` gồm 5 bài kiểm thử:
     - `test_e2e_pipeline_pdf_with_mock_llm_and_cache`: chạy trọn pipeline trên `tests/CV Test/CV_backend_1.pdf`, kiểm tra lưu/đọc SQLite và xác nhận lần chạy 2 trúng cache parse CV/JD.
     - `test_e2e_pipeline_docx_support`: kiểm tra pipeline với tệp `.docx` ngành Kế toán tạo bằng `python-docx`.
     - `test_e2e_guardrails_missing_jd_invalid_file_missing_key`: xác nhận chặn JD rỗng, PDF hỏng và thiếu `GEMINI_API_KEY` (không sinh DB rác).
     - `test_streamlit_app_renders_landing_and_result_view`: dùng `streamlit.testing.v1.AppTest` kiểm chứng giao diện `app.py` render sạch ở cả màn hình hướng dẫn lẫn màn hình kết quả 3 Tab.
     - `test_e2e_live_gemini_optional`: kiểm thử trực tiếp trên Gemini Live API khi bật `RUN_LIVE_LLM_TEST=true`.
  2. Khi chạy kiểm chứng thực tế với Gemini API, phát hiện model dự phòng `gemini-2.5-flash` trả mã `404 NOT_FOUND` (đã ngừng cấp cho tài khoản mới); cập nhật `DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"` cùng chuỗi dự phòng mới (`gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-flash-latest`, `gemini-flash-lite-latest`, `gemini-3.8-flash`) trong `core/llm_client.py`.
- **Kiểm chứng tổng thể đến hết Giai đoạn 3 (v2):**
  - `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics`: **0 lỗi**.
  - Kiểm tra ký tự trang trí/emoji trên toàn bộ **17 tệp** mã nguồn, test và tài liệu: **0 vi phạm**.
  - `.\venv\Scripts\python.exe -m pytest -v` (chế độ CI mặc định): **25 passed, 1 skipped** (`test_e2e_live_gemini_optional`).
  - Live Gemini Smoke Test (`RUN_LIVE_LLM_TEST=true` trên `tests/CV Test/CV_backend_1.pdf` + JD Backend Developer): **1 passed** (`role=Backend Developer (Fresher - Junior)`, `model=gemini-3.5-flash`, `score=62.4/100 - Moderate Match`, `rewrites=5`).
  - Không phát sinh tệp `.db` runtime trong `data/`.

| Hạng mục kiểm tra v2 (đến Giai đoạn 3) | Lệnh thực thi | Kết quả đo được thực tế |
| :--- | :--- | :--- |
| Kiểm tra cú pháp & biến lỗi | `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics` | **0 lỗi** |
| Bộ kiểm thử tự động toàn repo | `.\venv\Scripts\python.exe -m pytest -v` | **25 passed, 1 skipped** |
| Kiểm chứng Gemini Live thật | `RUN_LIVE_LLM_TEST=true` + `pytest tests/test_e2e_app.py -k live -v -s` | **1 passed** (`62.4/100`, `gemini-3.5-flash`, 5 gợi ý viết lại) |
| Khởi chạy Web Dashboard | `.\venv\Scripts\python.exe -m streamlit run app.py` | Sẵn sàng sử dụng (đã xác minh `AppTest` cả landing & 3 Tab kết quả) |

### Danh sách commit v2 trên nhánh `main` (chưa push)
1. `3d70a26` - chore(cleanup): don dep kien truc cu bo taxonomies models va toi gon requirements
2. `dfe1685` - feat(intake): xay dung schemas va chuan hoa bo doc PDF DOCX sang Markdown kem ATS Parse Check
3. `2101412` - feat(parser): xay dung GeminiClient va LLM parser cho CV Markdown va JD kem unit test
4. `c1f8ea4` - feat(ats): xay dung bo cham diem ATS 5 thanh phan kieu Resume Matcher va kiem tra hanh van
5. `aed574b` - feat(advisor): xay dung tang AI danh gia CV theo JD va goi y cai thien Google XYZ
6. `bda8c0d` - test(core): bo sung unit test cho ATS scorer va AI coaching giai doan 2
7. `5ad7e2b` - feat(db): nang cap SQLite luu lich su CV-JD va cache ket qua parse LLM
8. `b471e20` - feat(ui): xay dung web dashboard Streamlit danh gia CV theo JD va goi y cai thien
9. `6fa39cf` - test(e2e): bo sung kiem thu E2E pipeline Streamlit va chot giai doan 3

---

## 9. Chuẩn hóa hệ thống 3 lớp phản hồi, bỏ JD mẫu & Đồng bộ tài liệu (Giai đoạn 4)

Sau khi hoàn tất Giai đoạn 3 (`6fa39cf`), dự án tiếp tục được tinh chỉnh để tập trung tuyệt đối vào **3 lớp phản hồi cốt lõi**, khắc phục các điểm yếu về tương thích dữ liệu/JD thực tế và đồng bộ toàn bộ tài liệu kho mã nguồn.

### 9.1. Chuẩn hóa kiến trúc Lai về đúng 3 lớp phản hồi
1. **Lớp 1 - Điểm thành phần (`Breakdown Score` & 6 trụ cột ATS)**:
   - Mở rộng `core/ats_scorer.py` với `ATS_WEIGHTS` gồm 6 thành phần (`keyword_match` 40%, `skills_coverage` 20%, `title_match` 15%, `section_completeness` 10%, `date_consistency` 5%, `writing_quality` 10%, tự tái phân phối trọng số động khi thiếu dữ liệu).
   - Quy đổi thành 3 nhóm `BreakdownScores`: **Khớp JD (`jd_match_score`, 75%)**, **ATS Kỹ thuật (`ats_score`, 15%)**, **Nội dung (`content_score`, 10%)** và sinh lộ trình tăng điểm `score_improvements` không chồng lấn.
   - Tích hợp phát hiện Keyword Stuffing (phạt hệ số `0.75`), thống kê `unlisted_evidence_skills`, và bộ kiểm tra hành văn (`missing_metric` kèm `metric_hint`, `weak_opener`, `first_person`, `too_long > 40 words`, `date_format`, vấn đề Summary, tư vấn Học vấn, `lack_metrics_penalty` khi < 50% bullet có số liệu).
2. **Lớp 2 - Đánh dấu lỗi trực tiếp (`Line-by-line Highlight`)**:
   - Bổ sung mô-đun `core/cv_highlighter.py` (`build_cv_highlight_report`, `render_cv_highlight_html`) đối chiếu bản CV Markdown và hiển thị HTML xem trước an toàn (`html.escape(..., quote=True)`) với 3 nhóm màu `hl-too-long`, `hl-missing-metric`, `hl-format-issue` cùng cảnh báo từ `ATSParseReport`.
3. **Lớp 3 - Gợi ý viết lại (`AI Rewrite - STAR / Google XYZ`)**:
   - Thu gọn `core/llm_advisor.py` và `CVCoachingResult` (`ConfigDict(extra="ignore")`) chỉ trả về `improved_summary` và `bullet_rewrites` theo STAR / Google XYZ (dùng `[điền số liệu: ...]` + `metric_hint` khi CV gốc thiếu số liệu); loại bỏ hoàn toàn các phân tích ngoài 3 lớp.
4. **Gia cố LLM & Parser (`core/llm_client.py`, `core/parsers.py`)**:
   - Đặt model mặc định `gemini-3.6-flash` cùng chuỗi fallback 8 model (`FALLBACK_GEMINI_MODELS`), `DEFAULT_TIMEOUT_MS = 45_000`, `sanitize_prompt_text()`, fail-fast 401/403, retry ngắn `1.5s` với lỗi tạm thời.
   - Chuẩn hóa thuật ngữ kèm chú thích trong ngoặc dạng `"Cụm từ (Alias)"` thành `SkillAlias` trong `core/parsers.py` (`jd_v3:`).
5. **Loại bỏ JD mẫu & Đồng bộ tài liệu (Task 4.1)**:
   - Xóa bỏ toàn bộ JD mẫu trong `app.py`, `tests/test_e2e_app.py`, `tests/test_acceptance_3layer.py` (commit `d64fdc7`); yêu cầu người dùng luôn nhập JD thực tế (`>= 20` ký tự).
   - Viết lại `README.md`, `CONTEXT.md`, cập nhật `TASKS_TRACKER.md`, lưu trữ `Bao_cao_tien_do_du_an.docx` và `Bao_cao_buoc_1_du_lieu_hoa_core_engine.docx` vào `docs/archive/` (được cấu hình trong `.gitignore`).

### 9.2. Kết quả kiểm chứng sau khi hoàn thiện Giai đoạn 4

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả thực tế |
| :--- | :--- | :--- |
| Kiểm tra cú pháp & biến lỗi | `.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics` | **0 lỗi** |
| Bộ kiểm thử tự động toàn repo (8 tệp `tests/`) | `.\venv\Scripts\python.exe -m pytest -v` | **38 passed, 1 skipped** (`test_e2e_live_gemini_optional` mặc định bỏ qua khi tắt `RUN_LIVE_LLM_TEST`) |
| Kiểm tra ký tự trang trí/emoji | Quét `.py`, `.md`, `.gitignore` theo regex cấm | **0 vi phạm** |

### 9.3. Các commit Giai đoạn 4 tiếp nối sau `6fa39cf`
1. `3217f46` - `feat(requirements)`: chuẩn hóa 3 lớp phản hồi, ATS 6 trụ cột, `core/cv_highlighter.py` và gia cố `GeminiClient`/`parsers`
2. `f22e8d4` - `test(verification)`: cập nhật unit test và kiểm thử lớp đánh dấu lỗi trực tiếp
3. `c9dec42` - `test(acceptance)`: bổ sung bộ kiểm thử nghiệm thu `tests/test_acceptance_3layer.py`
4. `d64fdc7` - `refactor(ui): remove sample JDs and require user-provided JD`
5. Commit Task 4.1 hiện tại - đồng bộ `README.md`, `CONTEXT.md`, `TASKS_TRACKER.md`, `docs/bao_cao_tien_do.md` và lưu trữ hai tệp `.docx` cũ vào `docs/archive/`


---

## 10. Thực nghiệm Định lượng Phiên bản v2 + 3 Lớp Phản hồi

- **Môi trường & Kịch bản thực nghiệm:** Python `3.14.8` trên Windows, toàn bộ mã thực nghiệm tái lập tại [`scripts/benchmark_v2.py`](../scripts/benchmark_v2.py) và kết quả gốc lưu tại [`docs/benchmark_v2_results.json`](./benchmark_v2_results.json) (chạy ngày `2026-12-12`).
- **Model Gemini sử dụng thực tế qua cơ chế dự phòng của `GeminiClient`:** `gemini-3.6-flash` và `gemini-3.5-flash-lite`.

---

### 10.1. Thực nghiệm Nhóm 1 - Tầng Intake (`core/intake.py`) trên 934 PDF Việt Nam

#### Bảng 10.1 - Thống kê đọc và kiểm tra ATS Parse Check trên 934 CV PDF Việt Nam (`dataset/vn_real_pdfs/`)

Đo toàn bộ `934` tệp CV PDF thật trong `dataset/vn_real_pdfs/` (`515` IT + `419` Non-IT) nhằm kiểm chứng hiệu năng bóc tách Markdown, xử lý bố cục 2 cột và phát hiện lỗi ATS Parse Check:

| Chỉ số đo đạc | `it_domain` (515 PDF) | `non_it_domain` (419 PDF) | Tổng hợp (934 PDF) |
| :--- | :---: | :---: | :---: |
| Số tệp đọc hợp lệ (`is_valid`) | **515 / 515 (100.00%)** | **419 / 419 (100.00%)** | **934 / 934 (100.00%)** |
| Tỷ lệ đạt `ATS Parse Check` (`is_parseable`) | 497 / 515 (96.50%) | 408 / 419 (97.37%) | **905 / 934 (96.90%)** |
| Tỷ lệ phát hiện bố cục 2 cột (`has_two_columns`) | 390 / 515 (75.73%) | **348 / 419 (83.05%)** | **738 / 934 (79.01%)** |
| Tỷ lệ cảnh báo glyph/icon lạ (`garbled_glyphs`) | 245 / 515 (47.57%) | 215 / 419 (51.31%) | **460 / 934 (49.25%)** |
| Tỷ lệ cảnh báo CV dài `> 2` trang (`page_count`) | 261 / 515 (50.68%) | 108 / 419 (25.78%) | 369 / 934 (39.51%) |
| Tỷ lệ nhận diện tín hiệu liên hệ (Email/SĐT) | 354 / 515 (68.74%) | 369 / 419 (88.07%) | 723 / 934 (77.41%) |
| Số trang trung bình | 2.69 trang | 2.08 trang | 2.42 trang |
| Độ dài Markdown trung bình | 4,104.40 ký tự | 2,850.92 ký tự | 3,542.08 ký tự |
| Độ trễ trung bình (`Mean`) | 61.91 ms/CV | 180.62 ms/CV | **115.16 ms/CV** |
| Độ trễ trung vị (`P50`) / `P95` / `Max` | 24.48 / 252.45 / 1,384.79 ms | 68.48 / 742.98 / 4,297.10 ms | **37.71 / 477.54 / 4,297.10 ms** |

**Nhận xét khoa học tầng Intake:**
1. **Bảo vệ thiết kế đọc 2 cột + lọc PUA trước khi đưa vào LLM:** Có tới **79.01%** CV PDF thật của người Việt dùng bố cục 2 cột (nhóm Non-IT lên tới **83.05%**) và **49.25%** chứa glyph/icon font đặc thù (PUA/emoji từ Canva/TopCV). Việc sắp xếp lại block theo tọa độ Header -> Cột trái -> Cột phải và làm sạch PUA ở `core/intake.py` là điều kiện bắt buộc để tránh dính chữ giữa 2 cột trước khi Gemini bóc tách JSON.
2. **Giá trị của ATS Parse Check:** Có `29 / 934` PDF (`3.10%`) không đạt `is_parseable` do tỷ lệ glyph lỗi font vượt ngưỡng `2%`, và `22.59%` CV thiếu tín hiệu email/SĐT dạng text thuần (một phần do tập dữ liệu gốc che thông tin cá nhân hoặc đặt icon liên hệ dạng ảnh).

---

### 10.2. Thực nghiệm Nhóm 2 - Tầng ATS Scorer (Lớp 1), Ánh xạ lỗi (Lớp 2) và Tính tất định

#### Bảng 10.2A - Kết quả trên 12 kịch bản kiểm soát đa ngành (Backend, Data Analyst, Digital Marketing - 4 nhóm x 3 cặp)

| Nhóm kịch bản | Số cặp | Điểm Tổng TB (Min - Max) | Điểm Khớp JD (75%) | Điểm ATS (15%) | Điểm Nội dung (10%) | Skills Coverage TB | Kỹ năng nhồi TB (`unverified`) | Khớp Highlight Lớp 2 | Độ lệch lặp 10 lần |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `strong_match` (Đúng ngành, đủ số liệu) | 3 | **98.67** (98.0 - 100.0) | 98.20 | 100.00 | 100.00 | 93.33 | 0.0 | 1 / 1 (100.0%) | **0.0** |
| `missing_metrics_weak_writing` (Thiếu số, câu yếu) | 3 | **64.90** (64.4 - 65.2) | 66.53 | 88.90 | **16.67** | 81.10 | 0.0 | 31 / 31 (100.0%) | **0.0** |
| `keyword_stuffing` (Nhồi kỹ năng ở mục Skills) | 3 | **91.23** (89.7 - 93.0) | 92.63 | 100.00 | 67.23 | **72.50** | **6.0** | 11 / 11 (100.0%) | **0.0** |
| `cross_domain_mismatch` (Trái ngành hoàn toàn) | 3 | **24.50** (24.5 - 24.5) | **0.00** | 100.00 | 95.00 | 0.00 | 0.0 | 4 / 4 (100.0%) | **0.0** |

#### Bảng 10.2B - Kết quả phân tầng trên 12 cặp thực tế từ `dataset/ats_fit_benchmark/test.csv` (`seed=42`, parse qua GeminiClient)

| Nhãn thực tế (Ground Truth) | Số cặp | Điểm Tổng TB (Min - Max) | Điểm Khớp JD (75%) | Điểm ATS (15%) | Điểm Nội dung (10%) | Keyword Match TB | Skills Coverage TB | Khớp Highlight Lớp 2 | Độ lệch lặp 10 lần |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `No Fit` | 4 | **12.12** (2.4 - 23.1) | **1.75** | 57.30 | 53.75 | 1.55% | 3.50% | 59 / 59 (100.0%) | **0.0** |
| `Potential Fit` | 4 | **29.02** (20.2 - 50.1) | **10.32** | 78.80 | 57.00 | 1.50% | 2.03% | 125 / 125 (100.0%) | **0.0** |
| `Good Fit` | 4 | **34.00** (20.1 - 50.3) | **20.72** | 86.70 | 54.12 | 23.32% | 20.20% | 109 / 109 (100.0%) | **0.0** |

**Nhận xét khoa học tầng ATS Scorer & Highlight Lớp 2:**
1. **Tính tất định và độ chính xác ánh xạ đạt tuyệt đối:** Trên toàn bộ `24` cặp CV-JD lặp lại `10` lần (`240` lượt chấm), sai số lặp tối đa bằng **`0.0` điểm**. Bộ `cv_highlighter.py` (Lớp 2) ánh xạ chính xác **`340 / 340` lỗi (100.0%)** lên đúng từng dòng CV (`47/47` ở Bộ 2A và `293/293` ở Bộ 2B).
2. **Xu hướng phân tách rõ trên tập dữ liệu thực tế ngoài:** Điểm tổng tăng đơn điệu theo đúng nhãn thực tế (`12.12 -> 29.02 -> 34.00`), riêng nhóm **Điểm Khớp JD** tăng gấp **11.8 lần** từ `No Fit (1.75)` lên `Good Fit (20.72)`. Ở Bộ 2A, nhóm trái ngành có trình bày tốt được tách rõ giữa hình thức (`ATS=100.0`, `Content=95.0`) và mức độ phù hợp công việc (`JD Match=0.0`).
   - *Lưu ý minh bạch về mẫu `Potential Fit`:* Trong 4 cặp được chọn ngẫu nhiên, cặp `b3b05e268cbf_5413a7faee5b` trích xuất rỗng danh sách `keywords`/`skills` (`null`), khiến `core/ats_scorer.py` tự động kích hoạt tái phân phối trọng số động mà không tính 2 trụ cột này (đẩy điểm tổng lên `50.1`), đồng thời giá trị trung bình `Keyword Match (1.50%)` và `Skills Coverage (2.03%)` của nhóm này được tính trên 3 cặp hợp lệ còn lại.
3. **Hai hạn chế phát hiện trung thực từ thực nghiệm (cơ sở cải tiến tiếp theo):**
   - Trong `keyword_stuffing`, bộ đếm phát hiện chính xác trung bình `6.0` kỹ năng bị nhồi mỗi CV và trừ `skills_coverage` từ `93.33` xuống `72.50`, nhưng trụ cột `keyword_match` (40%) vẫn tính khớp nguyên từ trên toàn văn bản (`100.0%`) khiến tổng điểm còn cao (`91.23`). Có thể bổ sung hệ số giảm điểm ngay tại `keyword_match` nếu từ khóa chỉ nằm ở mục Skills.
   - Trên `ats_fit_benchmark`, điểm tuyệt đối nhóm `Good Fit` mới đạt TB `34.00` do văn bản gốc bị mất định dạng tiêu đề/cấu trúc và nguyên tắc so khớp nguyên từ theo ranh giới từ (exact word-boundary) chấm khắt khe đúng phong cách ATS truyền thống hơn so với độ tương đồng ngữ nghĩa mềm.

---

### 10.3. Thực nghiệm Nhóm 3 - Hiệu năng Cache (`llm_cache`) & Kiểm định Chất lượng AI Rewrite (Lớp 3)

Đo trực tiếp trên **6 tệp CV PDF thật** đa ngành, song ngữ Việt-Anh (Lượt 1 chạy trên SQLite DB tạm rỗng hoàn toàn để đo **Cache Miss**, Lượt 2 chạy lại trên chính DB đó để đo **Cache Hit** tại tầng Parse):

#### Bảng 10.3A - Hiệu năng Cache SQLite SHA-256 trên 6 CV PDF thật (đơn vị: ms)

| Mã CV & Ngành | Điểm ATS | Intake | Parse CV+JD (Miss) | Parse CV+JD (Hit) | Tốc độ Parse | L1+L2 | Rewrite L3 (Miss) | Tổng (Miss -> Hit) | Giảm tổng độ trễ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `cv1_backend_vi` (IT Backend, VI) | 61.4 | 420.75 | 9,640.18 | 4.84 | 1,993.1x | 50.50 | 3,178.73 | 13,290.18 -> 4,257.55 | -67.96% |
| `cv2_fullstack_en` (Fullstack, EN) | 56.3 | 131.35 | 4,350.14 | 5.81 | 749.1x | 25.38 | 3,034.87 | 7,541.76 -> 3,427.60 | -54.55% |
| `cv3_java_backend_en` (Java, EN) | 81.9 | 100.48 | 18,077.83 | 6.17 | 2,929.6x | 21.19 | 3,644.43 | 21,843.93 -> 3,602.56 | -83.51% |
| `cv4_cs_ai_to_da` (AI -> Data, EN) | 41.1 | 69.66 | 4,525.57 | 5.04 | 898.7x | 26.83 | 3,390.46 | 8,012.53 -> 3,482.65 | -56.54% |
| `cv5_ketoan_vi` (Kế toán, VI) | 43.0 | 25.99 | 4,377.93 | 5.11 | 856.7x | 12.25 | 2,741.91 | 7,158.08 -> 3,000.51 | -58.08% |
| `cv6_marketing_vi` (Marketing, VI) | 20.5 | 442.96 | 3,521.72 | 3.89 | 904.9x | 11.44 | 2,659.28 | 6,635.39 -> 3,178.52 | -52.10% |
| **Trung bình (6 CV thật)** | **50.70** | **198.53** | **7,415.56** | **5.14** | **1,442.7x** | **24.60** | **3,108.28** | **10,746.98 -> 3,491.57** | **-67.51%** |

> *Ghi chú phạm vi cache:* `llm_cache` chỉ áp dụng cho tầng Parse CV/JD (`core/parsers.py`), trong khi tầng `AI Rewrite` (`core/llm_advisor.py`) vẫn gọi Gemini trực tiếp ở cả hai lượt (đạt TB `3,108.28 ms` ở lượt Miss và `3,282.16 ms` ở lượt Hit), giải thích vì sao thời gian tổng lượt Hit là `3,491.57 ms` (`Intake + Parse Hit + L1+L2 + Rewrite Hit`).

#### Bảng 10.3B - Kiểm định thủ công chất lượng AI Rewrite Lớp 3 (6 đoạn `improved_summary` + 23 câu `bullet_rewrites`)

| Tiêu chí kiểm định | Số đạt / Tổng | Tỷ lệ | Chi tiết kiểm duyệt thủ công từng trường hợp |
| :--- | :---: | :---: | :--- |
| Khai báo và tuân thủ cấu trúc `STAR` / `Google XYZ` | **23 / 23** | **100.00%** | `17` câu `Google XYZ`, `6` câu `STAR`; `0` câu mở đầu thụ động; `0` câu dùng ngôi thứ nhất; `23/23` có `metric_hint` |
| Không bịa đặt số liệu mới trong `bullet_rewrites` | **23 / 23** | **100.00%** | Tự động gắn cờ 1 câu (`cv2_fullstack_en` #1 dùng số `6`); kiểm duyệt thủ công xác nhận câu gốc liệt kê đúng 6 hệ sinh thái (`TOGASHI, PET, KALIB, GOT, YOBO, SAIKEN`), không phải số bịa |
| Dùng thẻ placeholder khi câu gốc thiếu số liệu | **18 / 18** | **100.00%** | `17/18` dùng đúng tiền tố `[điền số liệu: ...]` (`94.44%`), `1/18` biến thể `[điền số lượng: ...]` (`cv6_marketing_vi` #1). Ghi nhận `3/18` câu có kèm số ví dụ minh họa bên trong ngoặc (`95%`, `100%`) |
| Đoạn Tóm tắt (`improved_summary`) không ngôi thứ nhất & không bịa số | **6 / 6** | **100.00%** | Không xuất hiện đại từ `Tôi/Mình/I`; không có con số mới ngoài CV gốc |
| Đoạn Tóm tắt (`improved_summary`) bám sát tuyệt đối kỹ năng thật | **5 / 6** | **83.33%** | `1/6` trường hợp trái ngành (`cv6_marketing_vi`, điểm ATS `20.5/100`) đưa cụm định hướng *"hướng tới việc ứng dụng các kỹ năng Digital Marketing, Facebook Ads, Google Ads và SEO"* theo JD, cần lưu ý không để người đọc hiểu nhầm đã có sẵn |

**Kết luận thực nghiệm v2 + 3 lớp:**
- Cơ chế `llm_cache` bằng mã SHA-256 trong SQLite giảm **99.93%** độ trễ ở tầng Parse (`7,415.56 ms -> 5.14 ms`, nhanh hơn **1,442.7 lần**), giúp rút ngắn **67.51%** thời gian chờ toàn quy trình khi người dùng thay đổi JD hoặc đối chiếu lại CV.
- Toàn bộ thuật toán Lớp 1 và Lớp 2 chạy trung bình chỉ **`24.60 ms/CV`**, đạt độ chính xác ánh xạ **`100.0%`** và độ lệch lặp **`0.0`**.
- AI Rewrite Lớp 3 tuân thủ **`100.0%`** cấu trúc STAR/Google XYZ và **`100.0%`** không bịa số liệu mới trên 23 câu kiểm tra thực tế.

---

## 11. Hoàn thiện trước nộp tổng kết: Nhóm kỹ năng OR (`SkillGroup`), Đồng bộ môi trường & Hạn chế - Hướng phát triển

### 11.1. Các cải tiến kỹ thuật bổ sung
1. **Hỗ trợ nhóm kỹ năng thay thế dạng OR (`SkillGroup`) cho các yêu cầu lựa chọn (ví dụ `Python / C++ / Java`, `PostgreSQL hoặc MySQL`):**
   - Bổ sung mô hình `SkillGroup(label, options, min_match)` cùng 2 trường mặc định rỗng `required_skill_groups`, `preferred_skill_groups` vào `JobRequirements` (`core/schemas.py`), giữ tương thích ngược hoàn toàn với bản ghi SQLite cũ và `response_schema` của Gemini SDK.
   - Cập nhật `_JD_SYSTEM_PROMPT`, bổ sung `_clean_skill_groups()` / `_clean_job_requirements()` và nâng tiền tố cache JD lên `jd_v4:` trong `core/parsers.py` để tách riêng nhóm lựa chọn OR, tự động hạ nhóm 1 phần tử về kỹ năng độc lập và loại bỏ phần tử trùng khỏi `required_skills` / `preferred_skills` / `keywords`.
   - Cập nhật `core/ats_scorer.py` (`score_keyword_match`, `score_skills_coverage`, `evaluate_writing_quality`, `_build_score_improvements`) và `core/llm_advisor.py` để chấm mỗi `SkillGroup` như 1 đơn vị yêu cầu (chỉ cần đạt `>= min_match` lựa chọn), không trừ điểm oan các lựa chọn còn lại, không báo sai `summary_jd_mismatch` và không cộng đúp mức tăng dự kiến `+điểm` khi `min_match >= 2`.
   - Phạm vi JD đầu vào được quy ước rõ là **1 JD cho 1 vị trí mục tiêu cụ thể** do người dùng nhập trực tiếp (bổ sung nhắc ngắn ngay tại ô nhập JD trên `app.py`).
2. **Đồng bộ phiên bản phụ thuộc cài đặt (`requirements.txt`):**
   - Nâng ràng buộc tối thiểu từ `streamlit>=1.35.0` lên `streamlit>=1.50.0` (đồng bộ với tham số `width="stretch"` trên `st.altair_chart` và `st.container(key=...)` trong `app.py`), tránh lỗi `TypeError` khi cài mới trên máy khác.
3. **Kiểm chứng sau cập nhật:**
   - `flake8` theo cấu hình CI (`E9,F63,F7,F82`): **0 lỗi**.
   - `pytest -v`: **50 passed, 1 skipped** (bổ sung kiểm thử `SkillGroup` OR/AND, `min_match=2`, alias trong nhóm OR, `jd_v4:` cache key và hạ nhóm 1 phần tử tại `tests/test_ats_scorer.py`, `tests/test_parsers.py`).

### 11.2. Tổng hợp Hạn chế còn tồn tại & Hướng phát triển tiếp theo (phục vụ Báo cáo tổng kết & Vấn đáp)

| STT | Hạn chế thực tế ghi nhận | Nguyên nhân / Ngữ cảnh | Hướng phát triển tiếp theo |
| :---: | :--- | :--- | :--- |
| **1** | **Keyword Stuffing chưa giảm điểm trực tiếp ở trụ cột `keyword_match` (40%)** | `score_keyword_match()` đối chiếu trên toàn văn bản CV gồm cả mục `Skills`, trong khi hệ số phạt `0.75` mới áp dụng ở `skills_coverage` (20%). | Đồng bộ áp dụng hệ số giảm tín dụng cho từ khóa chỉ xuất hiện ở mục `Skills` (không có bằng chứng Kinh nghiệm/Dự án) ngay tại `keyword_match`. |
| **2** | **Chưa hỗ trợ đọc CV dạng ảnh hoặc PDF scan** | `core/intake.py` yêu cầu lớp văn bản tối thiểu `50` ký tự để tránh dữ liệu rác nên từ chối PDF dạng ảnh phẳng (Canva/Photoshop xuất ảnh). | Tích hợp mô-đun OCR (Tesseract hoặc PaddleOCR) làm nhánh dự phòng khi `visible_chars < 50`. |
| **3** | **So khớp nguyên từ (`exact word-boundary`) có thể bỏ sót biến thể viết tắt/dấu câu ngoài `SkillAlias`** | Biểu thức `(?<!\w)<term>(?!\w)` bảo vệ độ chính xác cao nhưng dễ trượt các cặp như `ReactJS` vs `React.js`, `NodeJS` vs `Node.js`, hoặc `.NET` nằm trong `ASP.NET` nếu LLM không sinh đủ alias. | Bổ sung bộ chuẩn hóa ký hiệu công nghệ phổ biến kết hợp tầng so khớp ngữ nghĩa nhẹ (vector embedding) làm tín hiệu bổ trợ. |
| **4** | **Tách bố cục PDF 2 cột dùng ngưỡng cắt ngang cố định `split_x = page_width * 0.38`** | Tối ưu cho đa số mẫu CV sidebar trái 1/3 (TopCV/Canva), nhưng có thể cắt lệch với mẫu CV chia tỷ lệ 50/50 hoặc đặt cột phụ bên phải. | Ước lượng động ranh giới cột dựa trên phân tích phân bố khoảng trống ngang (horizontal whitespace projection) của các bounding box trên từng trang. |
| **5** | **Lưu trữ SQLite cục bộ dùng chung (`data/career_assistant.db`), chưa phân tách người dùng** | Phù hợp triển khai chạy `localhost` cá nhân; tuy nhiên nếu đưa lên môi trường đám mây công khai nhiều người dùng, lịch sử CV (chứa email/SĐT) sẽ hiển thị chung ở Sidebar. | Bổ sung cơ chế xác thực/phân tách dữ liệu theo tài khoản hoặc phiên (session isolation) và chuyển sang CSDL máy chủ (PostgreSQL) khi đóng gói Docker triển khai công khai. |
| **6** | **Phụ thuộc bước LLM Parse cho Lớp 2 và xu hướng gợi ý hướng JD ở Summary trái ngành sâu** | Lớp 2 dựng bản xem trước HTML từ `ParsedResume`; ở 1/6 mẫu trái ngành sâu kiểm duyệt, Summary gợi ý đưa cụm từ định hướng kỹ năng theo JD. | Bổ sung hậu kiểm tự động đối chiếu kỹ năng xuất hiện trong `improved_summary` với danh sách kỹ năng thật của CV và cảnh báo nếu tỷ lệ bao phủ parse thấp. |
