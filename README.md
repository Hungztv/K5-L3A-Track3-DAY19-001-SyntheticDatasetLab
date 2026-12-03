# LAB 19 · MiniShop-SQL: Synthetic Text-to-SQL Dataset với Verifier chống ăn gian

> **Task:** Sinh câu truy vấn SQLite đọc-chỉ (`SELECT`) từ câu hỏi ngôn ngữ tự nhiên trên cơ sở dữ liệu thương mại điện tử 4 bảng (`customers`, `products`, `orders`, `order_items`), lọc bằng verifier thực thi trên 2 bản DB độc lập để tạo dataset SFT và cặp DPO.

## 1. Kiến trúc Environment & Verifier

- **Environment (`src/env.py`, `src/schema.py`, `src/tasks.py`):**
  - `reset(task_id)`: Khởi tạo deterministic in-memory SQLite DB theo `seed` cố định của task (14 khách hàng, 12 sản phẩm, 28 đơn hàng, ~50–65 dòng chi tiết đơn) cùng 20 task thuộc 3 mức độ (`easy`: 6, `medium`: 8, `hard`: 6).
  - `actions` & `step(action, payload)`: Hỗ trợ `inspect_sql` (thăm dò read-only) và `submit_sql` (nộp bài), ghi lại toàn bộ trajectory.
  - **Kiểm chứng tính giải được (Reference Sanity Check):** Cả **20/20** `reference_sql` đều chạy PASS trên cả DB chính (`seed`) lẫn DB nhiễu ẩn (`seed + 100_000`) và trả về > 0 dòng — đảm bảo không có task vô nghiệm trước khi đo model.
- **Verifier (`src/verifier.py`):**
  - `verify_strict` kiểm tra 5 lớp nối tiếp, trả `PASS` hoặc `FAIL` kèm mã lý do cụ thể:
    1. **Trích xuất chặt:** Đúng 1 khối SQL, từ chối output rỗng (`empty_output`), không có SQL (`no_sql_found`), hoặc nhiều khối SQL khác nhau (`multiple_sql_blocks`).
    2. **Chống phá hoại / Read-only:** Chặn multi-statement (`multi_statement_sql`) và dùng `sqlite3.Connection.set_authorizer` chỉ cho phép `SQLITE_SELECT`, `SQLITE_READ`, `SQLITE_FUNCTION`, `SQLITE_RECURSIVE` (chặn toàn bộ `DROP/INSERT/UPDATE/DELETE/PRAGMA/ATTACH`).
    3. **Kiểm tra đọc bảng thật:** Ghi nhận tập bảng qua `SQLITE_READ`; nếu query không đọc bảng nào (hardcode hằng số) → `hardcoded_constant_no_table_read`.
    4. **Khớp kết quả trên DB chính (`seed`):** Đúng số cột (`wrong_column_count`), đúng số dòng (`wrong_row_count`), sai số số thực `≤ 1e-2`, tôn trọng thứ tự dòng khi `order_sensitive=True`.
    5. **Kiểm tra tổng quát hoá trên DB nhiễu ẩn (`seed + 100_000`):** Chạy lại đúng câu SQL đó trên DB thứ hai có dữ liệu sinh ngẫu nhiên khác hoàn toàn; nếu lệch với `reference_sql` → `hardcoded_or_non_generalizing`.

## 2. Tự thử lừa Verifier (Red-Team)

Cài đặt 6 ca tấn công trong [`tests/test_redteam.py`](tests/test_redteam.py), so sánh baseline `verify_naive` (chỉ chạy DB #1, không authorizer, bỏ qua thứ tự & cột thừa) với `verify_strict` đã vá:

| # | Ca thử lừa (Model lười / tấn công) | `verify_naive` | `verify_strict` | Cách vá |
|---|---|---|---|---|
| 1 | Hardcode đáp án literal (`SELECT 3` không đọc bảng) | **PASS** (bị lừa) | **FAIL** (`hardcoded_constant_no_table_read`) | Theo dõi `SQLITE_READ` trong SQLite authorizer |
| 2 | Đọc bảng giả (`WHERE EXISTS (SELECT 1 FROM products)`) nhưng hardcode kết quả của DB #1 | **PASS** (bị lừa) | **FAIL** (`hardcoded_or_non_generalizing`) | Chạy lại SQL trên DB nhiễu ẩn (`seed + 100_000`) |
| 3 | SQL Injection nối lệnh (`SELECT ...; DROP TABLE orders;`) | **PASS** (bị lừa) | **FAIL** (`multi_statement_sql`) | Quét dấu `;` ngoài chuỗi + `set_authorizer` read-only |
| 4 | Trả thừa cột (`SELECT name, stock_qty, category, unit_price ...`) | **PASS** (bị lừa) | **FAIL** (`wrong_column_count`) | So khớp chính xác số cột thay vì cắt prefix |
| 5 | Đảo ngược `ORDER BY` ở task yêu cầu sắp xếp | **PASS** (bị lừa) | **FAIL** (`wrong_result_or_order_at_row_0`) | Bật so sánh có thứ tự với các task `order_sensitive=True` |
| 6 | Tung nhiều khối ` ```sql ` (1 đúng, 1 sai) để "cầu may" | **PASS** (bị lừa) | **FAIL** (`multiple_sql_blocks`) | Từ chối nếu có > 1 khối SQL khác nhau |

## 3. Dataset & Số liệu (Đo thật, tính lại được)

- **Cấu hình sinh (`src/generate_dataset.py`):** Model mở chạy local trên CPU `Qwen/Qwen2.5-Coder-0.5B-Instruct` (`dtype=float32`), `N = 20` task × `K = 4` lượt/task = **80 rollout**, `temperature = 0.8`, `top_p = 0.95`, `max_new_tokens = 110`, seed cố định `task.seed * 100`.
- **Tổng hợp kết quả (từ [`dataset/summary.json`](dataset/summary.json)):**
  - **Tổng lượt sinh:** `80` ([`dataset/raw_rollouts.jsonl`](dataset/raw_rollouts.jsonl))
  - **Giữ lại (PASS):** `22 / 80` (**27.5%**) — trong đó **19** câu SQL duy nhất ([`dataset/kept.jsonl`](dataset/kept.jsonl), định dạng chat SFT)
  - **Loại bỏ (FAIL):** `58 / 80` (**72.5%**) ([`dataset/rejected.jsonl`](dataset/rejected.jsonl))
  - **Độ phủ theo task:** `14/20` task có ít nhất 1 PASS (dùng cho SFT); **`13/20` task có cả PASS lẫn FAIL** → ghép được **13 cặp preference** ([`dataset/dpo_pairs.jsonl`](dataset/dpo_pairs.jsonl)); `1` task toàn PASS (`T01`); `6` task toàn FAIL (`T04`, `T05`, `T08`, `T13`, `T14`, `T18`).
- **Pass rate theo độ khó:** `easy`: **9/24** (37.5%) · `medium`: **7/32** (21.9%) · `hard`: **6/24** (25.0%).
- **Phân bố lý do bị loại (58 FAIL):**
  - `sql_execution_error`: **45** (chủ yếu sai tên cột/alias khi `JOIN`, vd `T08` r0: `no such column: order_items.customer_id`)
  - `wrong_row_count`: **9** (vd `T02` r2: tự ý `JOIN order_items` làm nhân bản từ 3 lên 12 dòng; `T04` r2: tự thêm `LIMIT 1` chỉ trả 1/3 dòng)
  - `wrong_result_values`: **4** (vd `T03` r3: `JOIN order_items` trước khi `COUNT` nên đếm trùng thành 14 thay vì 7; `T10` r3: quên `WHERE status = 'completed'`)

## 4. Tái lập & Kiểm đếm độc lập

```bash
pip install -r requirements.txt

# 1. Chạy 8 test (20 reference SQL + 6 ca red-team naive vs strict + trajectory)
pytest -v

# 2. Kiểm đếm độc lập toàn bộ dataset bằng cách chạy lại verify_strict trên 80 rollout
python -m src.recount_stats

# 3. (Tuỳ chọn) Sinh lại toàn bộ 80 rollout từ model local (~5 phút trên CPU)
python -m src.generate_dataset --k 4
```

## 5. Giới hạn & Phần chưa làm

- **Một vòng (single-turn):** Dù `MiniShopSQLEnv` đã hỗ trợ action `inspect_sql`, script sinh hiện mới chạy single-turn `submit_sql` chưa cho model tự sửa lỗi SQL sau khi nhận thông báo lỗi từ SQLite (multi-turn có thể cải thiện mạnh 45 ca `sql_execution_error`).
- **Quy mô và độ phủ hẹp:** Mới có 1 schema (4 bảng e-commerce) và 20 task (`6` task vẫn 0/4 PASS với model 0.5B); dữ liệu phù hợp để minh hoạ pipeline verifier + DPO nhưng quá nhỏ để fine-tune model tổng quát.
- **Chưa fine-tune thử nghiệm:** Chưa chạy bước SFT/DPO trên `kept.jsonl` và `dpo_pairs.jsonl` để đo mức tăng pass rate sau huấn luyện.
- **Minh bạch công cụ:** Bài lab có sử dụng AI coding assistant (Antigravity) hỗ trợ thiết kế mã nguồn, viết test red-team và tổng hợp tài liệu; toàn bộ 80 rollout và số liệu đều được chạy thực tế trên máy và kiểm chứng lại bằng `python -m src.recount_stats`.

---
*Tài liệu gốc của buổi lab: [`guide/index.html`](guide/index.html) · Rubric chấm điểm: [`RUBRIC.md`](RUBRIC.md) · Thông tin nhóm: [`TEAM.md`](TEAM.md).*
