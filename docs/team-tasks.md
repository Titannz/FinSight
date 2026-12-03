# FinSight — Phân công nhiệm vụ MVP

**Trạng thái: đề xuất của AI 1 ngày 30/11/2026. Team cần xác nhận người nhận và hạn chót.** Mỗi người cập nhật cột trạng thái của mình (`TODO`, `IN_PROGRESS`, `DONE`, `BLOCKED`) ngay trong tệp này hoặc chuyển từng dòng thành GitHub Issue.

## 1. Đã có gì để bắt đầu

Phần AI 1 đã chạy được từ đầu đến cuối trên dữ liệu tổng hợp. Chi tiết, số liệu và hợp đồng ở [`docs/ai1-handoff.md`](ai1-handoff.md).

- Hàm gọi: `predictive_ai.forecasting.cashflow.assess_payment_risk(account_id, as_of_date, payment_amount, current_balance=None, *, context=None, method=None)`.
- Hàm trả dict JSON gồm:
  - Dự báo dòng tiền 7 ngày.
  - Đường số dư khi không chi và khi có chi.
  - Xác suất có ít nhất một ngày số dư cuối ngày âm, và mức tăng theo điểm phần trăm.
  - Phân vị số dư, trạng thái và lý do.
- Hợp đồng là `0.2-proposed`, **chưa được AI 2 duyệt**.
- Kết quả holdout 4 tuần trên 13.317 cặp tài khoản–tuần: XGBoost có MAE tổng 7 ngày 427,04 USD. Baseline trung bình 4 tuần là 1.211,73 USD.
- Hiệu năng đo trên máy dev (CPU, 50 tài khoản): import gói 0,47 giây, `load_risk_context()` 0,15 giây, mỗi lần gọi trung vị 8–16 ms, p95 32–45 ms.
- Chạy thử ngay:

```
conda activate finguard
python scripts/build_features.py && python scripts/train_cashflow_model.py
python scripts/demo_payment_risk.py
```

Raw data không nằm trong Git. Mỗi người phải nhận bộ `data/raw/` qua kênh nội bộ của team, rồi chạy hai lệnh đầu để tạo `data/processed/`, `data/features/` và `artifacts/models/`.

## 2. Ranh giới trách nhiệm

| Lớp | Chủ sở hữu | Thư mục đề xuất |
|---|---|---|
| Dữ liệu, dự báo, chiếu số dư, rủi ro (`predictive_ai/`) | AI 1 | `predictive_ai/`, `scripts/`, `tests/` |
| Quyết định, phương án thay thế, multi-agent, giải thích | AI 2 | `agents/` (gói mới) |
| API, giao diện, triển khai, CI | Software Engineer | `services/api/`, `frontend/`, `.github/workflows/` |

Quy tắc chung:
- AI 2 và SE chỉ gọi `assess_payment_risk` và đọc các trường trong hợp đồng. Không đọc trực tiếp Parquet hay model.
- Cần trường mới hoặc cần đổi hành vi thì mở yêu cầu cho AI 1. Không sửa `predictive_ai/` riêng lẻ.
- Không commit `data/`, `artifacts/` hay tệp môi trường. `.gitignore` đã loại các thư mục này.
- Mỗi việc làm trên một nhánh riêng, mở PR vào `main`, ghi kết quả test trong PR. Không force push vào `main`.

## 3. Quyết định chung cần chốt trước (P0)

| ID | Câu hỏi | Mặc định hiện tại | Người chốt |
|---|---|---|---|
| J-1 | Biến cố thiếu tiền tính theo 0 USD hay `−overdraft_limit`? | 0 USD | AI 2 + AI 1 |
| J-2 | Khoản chi bị trừ khi nào? | Ngay sau khi D kết thúc, trước dòng tiền D+1 | AI 2 |
| J-3 | Trong sản phẩm, số dư lấy từ đâu? | Caller truyền `current_balance` (bắt buộc với khoảng 54% tài khoản có số dư không khớp) | SE + AI 2 |
| J-4 | Trường nào của đầu ra là bắt buộc với API và UI? | Toàn bộ hợp đồng 0.2 | SE + AI 2 |
| J-5 | Kịch bản demo: tài khoản, ngày D, khoản chi | `A00000181`, 29/11/2026, 500 USD | Cả team |

Khi J-1 đến J-4 được chốt, AI 1 nâng hợp đồng lên `0.2` (bỏ hậu tố `-proposed`) và ghi lại trong `docs/ai1-handoff.md`.

## 4. AI 2 — lớp quyết định và multi-agent

| ID | Ưu tiên | Việc | Phụ thuộc | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|
| A2-1 | P0 | Duyệt hợp đồng `0.2-proposed` (mục 8 của `ai1-handoff.md`), trả lời J-1 đến J-4 | — | Có danh sách thay đổi hoặc chữ ký đồng ý trong PR/issue | IN_PROGRESS |
| A2-2 | P0 | Chính sách quyết định: từ `status`, `prob_any_eod_negative_7d`, `prob_any_eod_negative_7d_increase_pp` và `negative_immediately_after_decision`, suy ra khuyến nghị (ví dụ: an toàn / cân nhắc / nên hoãn) | A2-1 | Bảng quy tắc rõ ràng. Test bằng JSON mẫu cho cả 3 trạng thái `ok`, `insufficient_history`, `balance_unavailable`. Không đưa ra khuyến nghị khi thiếu dữ liệu | DONE |
| A2-3 | P0 | Phương án thay thế bằng counterfactual: tìm số tiền lớn nhất mà rủi ro vẫn dưới ngưỡng, bằng cách gọi lại `assess_payment_risk` với các số tiền khác nhau | A2-2 | Tìm nhị phân theo số tiền; engine đảm bảo rủi ro không giảm khi số tiền tăng nếu giữ cùng seed. Mỗi đề xuất kèm đúng số liệu engine trả về | DONE |
| A2-4 | P1 | Multi-agent: agent dự báo/rủi ro (gọi AI 1), agent mục tiêu (ngân sách, tiết kiệm), agent giải thích; phân tích xung đột giữa các mục tiêu | A2-2 | Luồng chạy được cho kịch bản demo J-5, có log quyết định của từng agent | DONE |
| A2-5 | P1 | Giải thích cho người dùng | A2-2 | Mọi con số trong lời giải thích lấy nguyên từ kết quả. Nêu rõ giới hạn khi `evaluation_flags` có giá trị `false` | DONE |
| A2-6 | P1 | Đề xuất hoãn thanh toán sang ngày khác | A1-2 | Cần AI 1 mở rộng hợp đồng (xem A1-2) | BLOCKED |

Bằng chứng A2-1: Phản hồi của AI 2 có tại `docs/ai2-contract-response.md` và AI 1 đã trả lời ngày 02/12/2026; chưa ghi nhận phê duyệt chung J-1 đến J-5 và các ngưỡng, nên hợp đồng vẫn là `0.2-proposed`.
Bằng chứng A2-2: Quy tắc tại `docs/ai2-decision-rules.md` được kiểm tra với fixture và engine giả trong `tests/test_decision_ai_recommend.py`; các ngưỡng là PLACEHOLDER, chưa được team duyệt.
Bằng chứng A2-3: Tìm kiếm tại `decision_ai/counterfactual.py` được kiểm tra với fixture và engine giả trong `tests/test_decision_ai_counterfactual.py`; các ngưỡng là PLACEHOLDER, chưa được team duyệt.
Bằng chứng A2-4: Luồng tại `decision_ai/orchestrator.py` được kiểm tra với fixture và engine giả trong `tests/test_decision_ai_orchestrator.py`; các ngưỡng là PLACEHOLDER, chưa được team duyệt.
Bằng chứng A2-5: Giải thích tại `docs/ai2-decision-rules.md` được kiểm tra với fixture và engine giả trong `tests/test_decision_ai_orchestrator.py` và `tests/test_decision_ai_chat.py`; các ngưỡng là PLACEHOLDER, chưa được team duyệt.
Ghi chú cho AI 2:
- Xác suất trả về là tỷ lệ kịch bản mô phỏng có ngày số dư âm, dưới các giả định đã ghi. Đây không phải xác suất ngân hàng từ chối giao dịch.
- Hiệu chỉnh xác suất mới được đo trên nhóm tài khoản có số dư khớp, là nhóm an toàn hơn.
- Dữ liệu không có nhãn gian lận, nên chưa có cơ sở cho tính năng chống lừa đảo.

## 5. Software Engineer — API, giao diện, triển khai

| ID | Ưu tiên | Việc | Phụ thuộc | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|
| SE-1 | P0 | API bọc `assess_payment_risk`, ví dụ `POST /v1/payment-risk`. Nạp context một lần khi khởi động. `ValueError` → HTTP 400. Các `status` dữ liệu trả HTTP 200 kèm trường `status` | A2-1 (schema) | Schema API khớp hợp đồng. Gọi thành công 3 tài khoản demo trong `scripts/demo_payment_risk.py`. Phản hồi không chứa NaN | DONE (theo `0.2-proposed`, chờ A2-1) |
| SE-2 | P0 | Giao diện demo: nhập tài khoản, ngày, số tiền, số dư (tùy chọn). Hiển thị hai đường số dư, dải p05–p95, xác suất trước và sau, thông báo trạng thái | SE-1 | Hiển thị đúng cả 3 trạng thái. Khi `balance_unavailable`, yêu cầu người dùng nhập số dư | DONE |
| SE-3 | P0 | Môi trường tái lập: sửa `requirements-lock.txt` dòng 74 (đường dẫn build cục bộ của `packaging`), viết hướng dẫn hoặc script nhận `data/raw/` và chạy pipeline | — | Một máy sạch cài được từ lock, chạy được `build_features.py`, `train_cashflow_model.py`, `pytest` | DONE |
| SE-4 | P1 | CI trên GitHub Actions: `ruff check .` và `pytest` | SE-3 | Test cần `data/raw/` phải được đánh dấu để bỏ qua có lý do khi CI không có dữ liệu. Phối hợp với AI 1 trước khi sửa test | DONE (chờ lần chạy đầu trên GitHub) |
| SE-5 | P1 | Test tích hợp đầu-cuối API → engine, cố định seed; đo độ trễ | SE-1 | Kết quả lặp lại được. So độ trễ với số đo ở mục 1 | DONE |
| SE-6 | P2 | Đóng gói triển khai, chỉ chạy suy luận CPU | SE-3 | Image hoặc script khởi động không cần GPU | DONE phần ứng dụng; image/AWS do SE hạ tầng |

Ghi chú cho SE:
- Server chỉ cần CPU. GPU chỉ dùng khi train.
- Thêm framework web (ví dụ FastAPI) là phụ thuộc mới. Đặt nó trong requirements riêng của service để không ảnh hưởng `predictive_ai`, và báo team.
- `as_of_date` không được muộn hơn ngày cuối có dữ liệu (29/11/2026), nếu không hàm ném `ValueError`.

Kết quả SE (02/12/2026, kiểm tra trên code của `origin/main` cộng phần SE). Chi tiết ở `services/api/README.md` và `frontend/README.md`.

- **Báo team: có phụ thuộc mới.** FastAPI 0.165, uvicorn 0.55 và httpx2 (dùng cho test) nằm trong `services/api/requirements*.txt`. Khi cài, dùng kèm `-c requirements-lock.txt -c services/api/requirements-lock.txt`. Các gói của `predictive_ai` không đổi phiên bản.
- **SE-1:**
  - Endpoint gồm `POST /v1/payment-risk`, `GET /v1/meta` và `GET /healthz`.
  - Cả 4 `status` (kể cả `artifact_unavailable` mới trên `main`) trả 200.
  - Sai schema và mọi `ValueError` trả 400 với dạng `{"error": {...}}`. Phản hồi không bao giờ chứa NaN.
  - Mẫu thật cho từng trạng thái nằm ở `services/api/samples/`. AI 2 có thể dùng chúng trong lúc chờ A1-4.
  - 03/12/2026: API nhận `payment_date` (A1-2) và trả đủ các trường mới: `payment.date`, `payment.days_observed_from_payment_date`, và `balance_at_payment_time_usd`, `negative_at_payment_time`, `prob_negative_at_payment_time` trong từng kịch bản. A2-6 có thể gọi qua API hoặc gọi thẳng hàm Python. Mẫu: `services/api/samples/payment_risk_ok_payment_date.json`, trùng `tests/fixtures/ok_full_payment_date.json`. Giao diện chưa gửi `payment_date`.
- **SE-2:** `frontend/` dùng Vite, React 19, TypeScript và Tailwind, theo quy ước MVC trong spec của Khả Nam.
  - Có 47 test.
  - Đã chạy thử trên Chrome với API thật qua đủ 4 trạng thái. Khi `balance_unavailable`, giao diện yêu cầu nhập số dư.
- **SE-3:**
  - Dòng 74 của lock đã được sửa từ trước, nay là `packaging==26.4`.
  - Lệnh mới `AI1_RAW_DIR=<thư mục raw> scripts/setup_pipeline.sh --with-api` làm các bước: cài từ lock, chép các tệp raw còn thiếu (không ghi đè), kiểm tra sha256, build feature, train, rồi chạy test.
  - Đã chạy trong một env Python 3.11 trống: 95 + 53 test đạt, mẫu API tái tạo khớp từng byte.
- **SE-4:**
  - `.github/workflows/ci.yml` gồm job Python (pip check, ruff, pytest engine và API) và job frontend (lint, test, build).
  - Test cần `data/raw/` hoặc artifact được bỏ qua có lý do khi `FINSIGHT_ALLOW_MISSING_DATA=1`. Thay đổi duy nhất ở test AI 1 là marker `requires_raw_data` trong `tests/test_scaffold.py`.
  - Workflow đạt actionlint. Đã chạy giả lập không có dữ liệu ở local: 93 đạt + 2 bỏ qua, và 41 đạt + 12 bỏ qua.
- **SE-5:**
  - Test tích hợp xác nhận cùng request trả JSON giống hệt, kể cả sau khi nạp lại engine, và rủi ro không giảm khi số tiền tăng.
  - Độ trễ qua HTTP: trung vị 9,34 ms, p95 9,71 ms. Số tham chiếu ở mục 1 là trung vị 8–16 ms, p95 32–45 ms.
- **SE-6:**
  - `services/api/start.sh` chạy hoàn toàn trên CPU (`CUDA_VISIBLE_DEVICES=""`, `OMP_NUM_THREADS=1`). Đã thử với 2 worker.
  - Image và hạ tầng AWS do SE của team làm.

## 6. AI 1 — việc còn lại để hỗ trợ tích hợp

| ID | Ưu tiên | Việc | Phụ thuộc | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|
| A1-1 | P0 | Áp dụng quyết định J-1 đến J-4 vào hợp đồng (ví dụ thêm tham số ngưỡng), giữ tương thích ngược | J-1..J-4 | Test cũ đạt, có test mới cho tham số mới, tài liệu cập nhật | BLOCKED (chờ SE chốt J-4) |
| A1-2 | P1 | Cho phép ngày trả tiền nằm trong 7 ngày dự báo (phục vụ A2-6) | A1-1 | Khoản chi vẫn trừ đúng một lần. Test hai kịch bản dùng cùng các đường mô phỏng | DONE (chờ review) |
| A1-3 | P1 | Đo hiệu chỉnh rủi ro trên tài khoản rủi ro cao. Cân nhắc refit trên train + validation, và train với origin mọi thứ trong tuần | — | Có số liệu đánh giá trước khi đổi model mặc định | TODO |
| A1-4 | P1 | Xuất các tệp JSON mẫu cho AI 2 và SE phát triển khi chưa có dữ liệu | — | 3 tệp mẫu ứng với 3 trạng thái, tạo từ chính hàm `assess_payment_risk` | IN_PROGRESS |

## 7. Thứ tự đề xuất trong 3 ngày

| Ngày | AI 1 | AI 2 | Software Engineer |
|---|---|---|---|
| 1 | A1-4, hỗ trợ setup | A2-1, chốt J-1..J-5 | SE-3, khung SE-1 |
| 2 | A1-1, A1-2 | A2-2, A2-3 | SE-1 hoàn chỉnh, SE-2 |
| 3 | A1-3 nếu còn thời gian, sửa lỗi tích hợp | A2-4, A2-5 | SE-4, SE-5, chạy thử demo J-5 |

**Điều kiện demo:** SE-1, SE-2, A2-2 và A2-3 chạy được trên kịch bản J-5, bằng model và dữ liệu tạo từ các lệnh ở mục 1.
