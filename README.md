# AI Career Assistant - Hệ thống Chẩn đoán & Cải thiện CV theo JD (v2)

**AI Career Assistant** là ứng dụng web Streamlit hỗ trợ đánh giá CV (PDF/DOCX) theo **Job Description (JD) bắt buộc do người dùng cung cấp**, hoạt động theo **kiến trúc Lai (Hybrid)** song ngữ Việt-Anh: kết hợp mô-đun chấm điểm ATS tất định có thể kiểm chứng với tầng bóc tách ngữ nghĩa và viết lại câu bằng Gemini AI.

> Hệ thống chỉ tập trung vào đúng **3 lớp phản hồi cốt lõi** (Điểm thành phần, Đánh dấu lỗi trực tiếp trên CV, Gợi ý viết lại theo STAR/Google XYZ) và không phát sinh các phân tích ngoài phạm vi.

---

## 1. Kiến trúc hệ thống & 3 Lớp phản hồi

Quy trình xử lý gồm 6 bước khép kín từ lúc tải CV đến lúc hiển thị trên giao diện Streamlit:

```text
CV (PDF/DOCX) + JD (>= 20 ky tu, bat buoc)
  |
  +--> [1. Intake]       core/intake.py       : Doc PDF/DOCX sang Markdown sach + 5 ATS Parse Checks
  +--> [2. LLM Parse]    core/parsers.py      : Dung GeminiClient (core/llm_client.py) boc tach CV & JD JSON
  +--> [3. ATS Scorer]   core/ats_scorer.py   : Cham 6 tru cot tat dinh -> quy doi 3 nhom Breakdown Score
  +--> [4. Highlighter]  core/cv_highlighter.py : To mau loi tung dong tren ban xem truoc CV HTML (tu ParsedResume)
  +--> [5. AI Rewrite]   core/llm_advisor.py  : Goi y viet lai Summary & bullet theo Google XYZ / STAR
  +--> [6. UI & Cache]   app.py + database.py : Hien thi 3 Tab phan hoi, tai bao cao (.md/.json), luu SQLite
```

### Lớp 1 - Điểm thành phần (`Breakdown Score` + 6 trụ cột ATS)

Tổng điểm phù hợp `0-100` (phân loại `Strong Match` / `Moderate Match` / `Needs Improvement`) được tính từ **6 trụ cột tất định** (`ATS_WEIGHTS` trong `core/ats_scorer.py`), có tái phân phối trọng số động khi thiếu dữ liệu ở một thành phần:

| Nhóm Breakdown (`BreakdownScores`) | Tỷ trọng nhóm | Trụ cột ATS bên trong (`ATSSubScores`) | Trọng số gốc | Nội dung kiểm tra chính |
| :--- | :---: | :--- | :---: | :--- |
| **Khớp JD (`jd_match_score`)** | **75%** | `keyword_match`, `skills_coverage`, `title_match` | 40% + 20% + 15% | So khớp từ khóa bắt buộc/ưu tiên (hỗ trợ song ngữ, alias và nhóm kỹ năng lựa chọn `SkillGroup` kiểu OR như `Python / C++ / Java`), bằng chứng kỹ năng (phạt Keyword Stuffing hệ số `0.75`), khớp chức danh mục tiêu |
| **ATS Kỹ thuật (`ats_score`)** | **15%** | `section_completeness`, `date_consistency` | 10% + 5% | Độ đầy đủ 5 phần chuẩn CV, tính nhất quán định dạng ngày tháng |
| **Nội dung (`content_score`)** | **10%** | `writing_quality` | 10% | Đo lường KPI/số liệu (`lack_metrics_penalty` khi < 50% bullet có số liệu), động từ mở đầu, độ dài câu, đại từ ngôi thứ nhất |

Ngoài ra, Lớp 1 còn hiển thị:
- **Lộ trình tăng điểm (`score_improvements`)**: danh sách các điểm cộng ước tính `+X.X` không chồng lấn, có tổng đúng bằng phần điểm còn thiếu tới 100.
- **ATS Parse Check 5 hạng mục (`ATSParseReport`)**: kiểm tra `text_layer`, `garbled_glyphs`, `layout_complexity`, `page_count` (tối đa 10 trang) và `contact_signals`.

### Lớp 2 - Đánh dấu lỗi trực tiếp (`Line-by-line Highlight`)

Mô-đun `core/cv_highlighter.py` dùng Python thuần ánh xạ danh sách lỗi từ `WritingQualityReport` lên từng phần/dòng của cấu trúc `ParsedResume` và xuất HTML xem trước đã thoát ký tự an toàn (`html.escape(..., quote=True)`):
- **`too_long` (`hl-too-long`)**: Gạch đầu dòng quá dài (> 40 từ).
- **`missing_metric` (`hl-missing-metric`)**: Gạch đầu dòng thiếu số liệu đo lường/KPI, kèm gợi ý hướng bổ sung (`metric_hint`).
- **`format_issue` (`hl-format-issue`)**: Động từ mở đầu yếu (`weak_opener`), dùng ngôi thứ nhất (`first_person`), sai/lệch định dạng ngày tháng (`date_format`), vấn đề phần Summary hoặc thiếu chi tiết/định lượng ở Học vấn (tư vấn), cùng cảnh báo từ `ATSParseReport`.

### Lớp 3 - Gợi ý viết lại (`AI Rewrite - STAR / Google XYZ`)

Mô-đun `core/llm_advisor.py` gọi Gemini để trả về đúng `CVCoachingResult` gồm 2 phần:
- **`improved_summary`**: Đề xuất đoạn Summary mới bám sát JD dựa trên dữ liệu thực tế trong CV.
- **`bullet_rewrites`**: Gợi ý viết lại từng bullet yếu theo công thức **Google XYZ** hoặc **STAR**, gắn từ khóa JD phù hợp (`target_keywords`), lý do chỉnh sửa (`reason`), và dùng placeholder ngữ cảnh `[điền số liệu: ...]` (kèm `metric_hint`) khi CV gốc thiếu số liệu, không tự bịa con số.

---

## 2. Công nghệ sử dụng

- **Ngôn ngữ & Môi trường**: Python 3.11+
- **Đọc tài liệu**: `pymupdf>=1.24.0` (PDF tối đa 10 trang, nhận diện bố cục 2 cột `split_x = page_width * 0.38`), `python-docx>=1.1.0` (heading, danh sách, bảng)
- **Validation & Schema**: `pydantic>=2.7.0`
- **AI / LLM**: `google-genai>=1.0.0`, `python-dotenv>=1.0.0` (model mặc định `gemini-3.6-flash` cùng chuỗi fallback 8 model trong `FALLBACK_GEMINI_MODELS`, timeout `45_000 ms`, bắt buộc `GEMINI_API_KEY`)
- **Lưu trữ & Giao diện**: SQLite (`data/career_assistant.db`), `streamlit>=1.50.0`, `pandas>=2.0.0`, `altair>=5.0.0`
- **Kiểm thử & Chất lượng mã nguồn**: `pytest`, `flake8` (tích hợp GitHub Actions CI tại `.github/workflows/ci.yml`)

---

## 3. Cấu trúc dự án

```text
.
|-- app.py                          # Giao dien Web Streamlit (3 Tab chuan: Tab 2 gop Highlight & sua CV 1 cham)
|-- requirements.txt                # Cac thu vien chinh thuc cua v2
|-- pytest.ini                      # Cau hinh pytest
|-- .env.example                    # Mau cau hinh bien moi truong (sao chep thanh .env)
|-- .github/workflows/ci.yml        # GitHub Actions CI: flake8 + pytest tren Python 3.11
|-- core/
|   |-- schemas.py                  # Pydantic models cho CV, JD, ATS Parse, Breakdown, Highlight, Coaching
|   |-- intake.py                   # Doc PDF/DOCX sang Markdown + 5 ATS Parse Checks (<= 15 MB, >= 50 ky tu)
|   |-- llm_client.py               # GeminiClient, sanitize prompt, retry loi tam thoi, fail-fast auth 401/403
|   |-- parsers.py                  # LLM parser cho CV (resume_v2) va JD (jd_v4) kem chuan hoa alias va nhom OR SkillGroup
|   |-- ats_scorer.py               # Bo cham diem ATS 6 tru cot (AND + nhom OR SkillGroup), 3 nhom Breakdown & score_improvements
|   |-- cv_highlighter.py           # Bo danh dau loi tung dong & render HTML xem truoc CV an toan
|   |-- cv_editor.py                # Ap dung de xuat sua 1 cham (Apply/Skip/Undo), tai cham diem & xuat DOCX
|   |-- language.py                 # Nhan dien ngon ngu CV (Viet/Anh) va kiem tra lech ngon ngu khi sua CV
|   |-- llm_advisor.py              # Tang AI Rewrite (STAR / Google XYZ) va xuat bao cao Markdown 3 lop
|   `-- database.py                 # SQLite cache LLM (llm_cache) va lich su phan tich (cv_jd_analyses)
|-- tests/
|   |-- pdf_fixtures.py             # Nap CV mau tu dataset/sample_cvs/ hoac tu sinh PDF in-memory cho CI
|   |-- test_intake.py              # Unit test doc PDF/DOCX va ATS Parse Check
|   |-- test_parsers.py             # Unit test GeminiClient, parser CV/JD va alias trong ngoac
|   |-- test_ats_scorer.py          # Unit test 6 tru cot ATS, Keyword Stuffing va hanh van
|   |-- test_cv_highlighter.py      # Unit test danh dau loi Lop 2 va HTML escaping
|   |-- test_cv_editor.py           # Unit test ap dung de xuat sua CV, hoan tac va xuat DOCX
|   |-- test_llm_advisor.py         # Unit test Lop 3 AI Rewrite va xuat Markdown 3 lop
|   |-- test_database.py            # Unit test SQLite cache va lich su khong lam hong file goc
|   |-- test_e2e_app.py             # E2E Streamlit AppTest + tuy chon live Gemini test
|   `-- test_acceptance_3layer.py   # Kiem thu nghiem thu he thong 3 lop phan hoi
|-- scripts/
|   `-- benchmark_v2.py             # Kich ban thuc nghiem dinh luong 3 nhom cho v2 + 3 lop
`-- docs/
    |-- bao_cao_tien_do.md          # Bao cao tien do du an theo tung giai doan
    |-- benchmark_v2_results.json   # Ket qua thuc nghiem dinh luong v2 (3 nhom)
    `-- archive/                    # Luu tru cuc bo cac ban thao .docx cu (duoc gitignore)
```

---

## 4. Cài đặt và Chạy ứng dụng

### Bước 1: Tạo môi trường ảo và cài đặt thư viện

Trên Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Bước 2: Cấu hình `GEMINI_API_KEY`

Sao chép `.env.example` thành `.env` ở thư mục gốc (`.env` đã được liệt kê trong `.gitignore`):

```powershell
Copy-Item .env.example .env
```

Sau đó điền khóa của bạn vào `.env`:

```env
GEMINI_API_KEY=your_gemini_api_key_here
# Tuy chon: ghi de model mac dinh
# GEMINI_MODEL=gemini-3.6-flash
```

### Bước 3: Khởi chạy giao diện Web Streamlit

```powershell
.\venv\Scripts\python.exe -m streamlit run app.py
```

Trên giao diện web: tải lên CV (`.pdf` hoặc `.docx`), **dán JD thực tế của 1 vị trí cụ thể cần ứng tuyển** (tối thiểu 20 ký tự; hệ thống không dùng JD mẫu), sau đó nhấn nút phân tích để xem 3 Tab phản hồi và tải báo cáo `.md` / `.json`.

---

## 5. Kiểm thử và Kiểm tra chất lượng mã nguồn

Chạy toàn bộ bộ kiểm thử tự động (test live Gemini mặc định được bỏ qua nếu không bật biến môi trường):

```powershell
.\venv\Scripts\python.exe -m pytest -v
```

Kiểm tra lỗi cú pháp/biến theo đúng cấu hình GitHub Actions CI:

```powershell
.\venv\Scripts\flake8.exe . --exclude=venv,.git,dataset,.pytest_cache --count --select=E9,F63,F7,F82 --show-source --statistics
```

Chạy kiểm thử E2E với Gemini API thật (tốn quota API):

```powershell
$env:RUN_LIVE_LLM_TEST="true"
.\venv\Scripts\python.exe -m pytest tests/test_e2e_app.py -k live -v -s
```

---

## 6. Kết quả thực nghiệm định lượng (v2 + 3 lớp)

Hệ thống được đánh giá định lượng qua 3 nhóm thực nghiệm tại `scripts/benchmark_v2.py` (kết quả gốc trong `docs/benchmark_v2_results.json` và phân tích chi tiết ở `docs/bao_cao_tien_do.md` Mục 10):

- **Nhóm 1 - Tầng Intake (`core/intake.py`, toàn bộ 934 PDF Việt Nam trong `dataset/vn_real_pdfs/`: 515 IT + 419 Non-IT)**:
  - `934 / 934` (`100.00%`) đọc hợp lệ; `905 / 934` (`96.90%`) đạt `ATS Parse Check`; **`738 / 934` (`79.01%`)** phát hiện bố cục 2 cột (`75.73%` IT, `83.05%` Non-IT); `460 / 934` (`49.25%`) cảnh báo glyph/icon lạ.
  - Độ trễ xử lý trung bình **`115.16 ms/CV`**, trung vị `P50 = 37.71 ms`, `P95 = 477.54 ms`, `Max = 4,297.10 ms`.
- **Nhóm 2 - Tầng ATS Scorer Lớp 1 & Highlight Lớp 2 (24 cặp CV-JD, lặp 10 lần = 240 lượt chấm)**:
  - Độ lệch lặp = **`0.0`** trên toàn bộ `24` cặp; ánh xạ Highlight Lớp 2 chính xác **`340 / 340` lỗi (`100.0%`)**.
  - Bộ 12 kịch bản kiểm soát đa ngành: `strong_match` TB **`98.67`**, `keyword_stuffing` TB `91.23` (bắt `6.0` kỹ năng nhồi/CV), `missing_metrics_weak_writing` TB **`64.90`** (`content_score = 16.67`), `cross_domain_mismatch` TB **`24.50`** (`jd_match_score = 0.00`).
  - Bộ phân tầng 12 cặp thực tế từ `dataset/ats_fit_benchmark/test.csv` (`seed=42`): điểm tổng tăng đơn điệu **`12.12` (`No Fit`) -> `29.02` (`Potential Fit`) -> `34.00` (`Good Fit`)**, riêng **Khớp JD** tăng `1.75 -> 10.32 -> 20.72` (gấp `11.8` lần giữa `No Fit` và `Good Fit`).
- **Nhóm 3 - Hiệu năng Cache SQLite (`llm_cache`) & Chất lượng AI Rewrite Lớp 3 (6 CV PDF thật)**:
  - Cache Hit giúp giảm **`99.93%`** độ trễ Parse CV+JD (`7,415.56 ms -> 5.14 ms`, nhanh hơn **`1,442.7x`**) và rút ngắn **`67.51%`** tổng thời gian quy trình (`10,746.98 ms -> 3,491.57 ms`, do bước `AI Rewrite` vẫn gọi Gemini trực tiếp ở mỗi lượt).
  - Kiểm duyệt thủ công `6` đoạn `improved_summary` và `23` câu `bullet_rewrites`: **`23 / 23` (`100.00%`)** tuân thủ STAR / Google XYZ và không bịa số liệu mới, **`18 / 18` (`100.00%`)** câu gốc thiếu số có placeholder hướng dẫn điền số liệu, `6 / 6` Tóm tắt không ngôi thứ nhất & không bịa số (`5 / 6` bám sát hoàn toàn kỹ năng thật).

Tái lập thực nghiệm:

```powershell
# Chay Nhom 1 (khong ton quota LLM)
.\venv\Scripts\python.exe scripts/benchmark_v2.py --group 1

# Chay day du ca 3 nhom (yeu cau GEMINI_API_KEY)
.\venv\Scripts\python.exe scripts/benchmark_v2.py --group all
```
