# Ke hoach theo doi cong viec - AI Career Assistant

> Dinh huong: Cham diem va danh gia CV theo thang Chuan CNTT (IT Readiness / IT ATS Scale), dong thoi nhan dien CV trai nganh o Chang 2.5 de tang AI su dung du lieu dataset hieu chinh nhan xet chuan xac va cong bang hon.

---

## Tong quan 4 Giai doan theo nhanh Git

```text
main (e475e41)
  |-- Giai doan 1: feature/multidomain-core    (Thang cham CNTT thong nhat + Router nganh)
  |-- Giai doan 2: feat/dataset-grounded-advisor (Co van AI 2 nhanh IT vs Trai nganh tu Dataset)
  |-- Giai doan 3: feat/streamlit-app          (SQLite lich su + Dashboard Streamlit)
  +-- Giai doan 4: docs/final-sync             (Dong bo README, CONTEXT va don repo)
```

---

## Giai doan 1 - Nhanh `feature/multidomain-core`

- [x] **Task 1.1 - Tach pham vi Giai doan 1, gom nen Chang 2.5 va khoi tao bao cao live**
  - Go `core/career_transitions.py` khoi stage va cat tam 4 file Giai doan 2/4 (`core/career_transitions.py`, `core/llm_advisor.py`, `tests/test_career_transition_advisor.py`, `CONTEXT.md`) vao stash `wip-stage2-career-transition-and-context`.
  - Gom nen Chang 2.5 va Parser (`core/section_parser.py`, `core/domain_classifier.py`, `models/`, `requirements.txt`), khoi tao `docs/bao_cao_tien_do.md`.
- [ ] **Task 1.2 - Thong nhat thang cham CNTT va gan ngu canh trai nganh (Core Engine)**
  - Cap nhat `core/skills_extractor.py`, `core/ats_scorer.py`, `core/resume_schema.py`: xoa `backend`/`archetype`, cham tren thang CNTT thong nhat, gan `detected_domain`, `is_cross_domain`, tach diem `foundation_score` (/45) vs `it_readiness_score` (/55), trich song song `origin_domain_skills`.
- [ ] **Task 1.3 - Dong bo bo Test Chang 1-4 va kiem thu kich ban IT vs Trai nganh**
  - Cap nhat `test_unit_core.py`, `test_taxonomies.py`, `test_multidomain_pipeline.py`, `test_skills_extractor.py`, `test_ats_scorer.py`, `test_resume_schema.py`, `test_utils.py`, `test_llm_advisor.py`, `test_single_cv.py`.
- [ ] **Task 1.4 - Kiem chung tong the CI local va chot bao cao Giai doan 1**
  - Chay `flake8`, `pytest -v`, `python -m tests.test_ats_scorer`, chot so lieu thuc te vao `docs/bao_cao_tien_do.md` (khong tu y push).

---

## Giai doan 2 - Nhanh `feat/dataset-grounded-advisor`

- [ ] **Task 2.1 - Khoi phuc `core/career_transitions.py` va ket noi du lieu JD IT mau tu `dataset/`**
- [ ] **Task 2.2 - Thiet ke bo dieu phoi nhan xet 2 nhanh (`advise_it_cv` vs `advise_cross_domain_cv`) trong `core/llm_advisor.py`**
- [ ] **Task 2.3 - Hoan thien Test Chang 5 (Offline + Live Gemini), kiem chung CI va mo PR**

---

## Giai doan 3 - Nhanh `feat/streamlit-app`

- [ ] **Task 3.1 - Xay dung tang luu lich su phan tich SQLite (`core/database.py`)**
- [ ] **Task 3.2 - Xay dung Dashboard Streamlit (`app.py`) hien thi thang CNTT va hieu chinh trai nganh**
- [ ] **Task 3.3 - Kiem thu E2E (Offline + Live Gemini), chot PR**

---

## Giai doan 4 - Nhanh `docs/final-sync`

- [ ] **Task 4.1 - Cap nhat `README.md` va `CONTEXT.md` theo kien truc moi**
- [ ] **Task 4.2 - Don file `.docx`, `TASKS_TRACKER.md`, cau hinh `.gitignore` va kiem tra cuoi**
