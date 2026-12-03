# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `Hungztv`
- Lớp: `L3A`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): `https://github.com/Hungztv/K5-L3A-Track3-DAY19-001-SyntheticDatasetLab`
- Task nhóm chọn: **MiniShop-SQL** — Sinh truy vấn SQLite đọc-chỉ (`SELECT`) từ câu hỏi ngôn ngữ tự nhiên trên schema thương mại điện tử 4 bảng, kiểm chứng bằng thực thi trên 2 DB độc lập (chính + nhiễu ẩn).

## Thành viên

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Dương Mạnh Hùng | 2A202603431 | Environment, Verifier, Red-team, Dataset & README |
|   2 |           |      |     |
|   3 |           |      |     |

## Cá nhân

## DuongManhHung-2A202603431

### Phần việc phụ trách

Thực hiện trọn vẹn cả Phần 1 (Environment + Verifier + Red-team: `src/schema.py`, `src/tasks.py`, `src/env.py`, `src/verifier.py`, `tests/test_redteam.py`) và Phần 2 (Sinh + Lọc + Kiểm đếm dataset + README: `src/generate_dataset.py`, `src/recount_stats.py`, `dataset/*.jsonl`, `dataset/summary.json`, `README.md`).

### Đóng góp cụ thể

- **Environment & Task:** Xây dựng `MiniShopSQLEnv` với `reset(task_id)`, `step(action, payload)` (`inspect_sql`, `submit_sql`), `verify()` trên 20 task SQLite (6 easy, 8 medium, 6 hard) kèm `reference_sql` đã kiểm chứng 20/20 PASS.
- **Verifier & Red-team:** So sánh `verify_naive` và `verify_strict` trên 6 ca lừa verifier (hardcode literal, hardcode overfit DB #1, stacked SQL injection `DROP TABLE`, trả thừa cột, đảo ngược `ORDER BY`, tung nhiều khối SQL). Cả 6 ca đều lừa được `verify_naive` và bị chặn bởi `verify_strict` nhờ `sqlite3.set_authorizer` read-only + kiểm tra `SQLITE_READ` + chạy lại trên DB nhiễu ẩn (`seed + 100_000`).
- **Dataset:** Dùng model mở local `Qwen/Qwen2.5-Coder-0.5B-Instruct` sinh 80 rollout (20 task × 4 lượt), lọc giữ **22 PASS** (27.5%, 19 SQL duy nhất), loại **58 FAIL** kèm lý do (`sql_execution_error`: 45, `wrong_row_count`: 9, `wrong_result_values`: 4), và tạo **13 cặp DPO** từ 13/20 task có cả PASS lẫn FAIL.
- **Sử dụng AI coding assistant:** Có sử dụng AI coding assistant (Antigravity) hỗ trợ thiết kế mã nguồn, bộ test red-team và trình bày tài liệu; toàn bộ số liệu được sinh và kiểm chứng thực tế trên máy.

### Bằng chứng

- Mã nguồn & test: `src/env.py`, `src/verifier.py`, `tests/test_redteam.py`, `src/generate_dataset.py`, `src/recount_stats.py`
- Dataset: `dataset/raw_rollouts.jsonl` (80 dòng), `dataset/kept.jsonl` (22 dòng), `dataset/rejected.jsonl` (58 dòng), `dataset/dpo_pairs.jsonl` (13 dòng), `dataset/summary.json`
- Lệnh tái kiểm chứng (chạy độc lập):
  - `pytest -v` → `8 passed`
  - `python -m src.recount_stats` → xác nhận `20/20` reference PASS, `80` rollout (`22` PASS / `58` FAIL), `13` cặp DPO khớp 100% với các file JSONL.
- Phần chưa thực hiện: Chưa chạy vòng lặp multi-turn cho model tự sửa SQL từ error message và chưa fine-tune thử model học viên trên `kept.jsonl`/`dpo_pairs.jsonl` (đã ghi rõ trong `README.md`).
