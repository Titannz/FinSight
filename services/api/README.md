# FinSight API (SE-1, SE-5, SE-6)

HTTP API bọc hàm `predictive_ai.forecasting.cashflow.assess_payment_risk` của AI 1 (hợp đồng `0.2-proposed`, [docs/ai1-handoff.md](../../docs/ai1-handoff.md) mục 8). API chỉ gọi hàm công khai đó, không đọc Parquet hay model trực tiếp.

- Context (panel, số dư, model CPU, kho sai số) được nạp **một lần** khi khởi động.
- Suy luận chỉ dùng CPU: `start.sh` đặt `CUDA_VISIBLE_DEVICES=""`.
- FastAPI và uvicorn là phụ thuộc mới. Chúng nằm trong `services/api/requirements*.txt`, không đổi `requirements.txt` của `predictive_ai`.

## Endpoint

| Method | Đường dẫn | Mô tả |
|---|---|---|
| `POST` | `/v1/payment-risk` | Đánh giá rủi ro một khoản chi |
| `GET` | `/v1/meta` | Phiên bản hợp đồng, ngày cuối có dữ liệu (`data_end_date`, cũng là `as_of_date` muộn nhất), các phương pháp |
| `GET` | `/healthz` | Liveness. Server chỉ nhận request sau khi đã nạp xong engine |
| `GET` | `/docs`, `/openapi.json` | Tài liệu OpenAPI sinh tự động |

Request của `POST /v1/payment-risk` dùng đúng các tham số của hàm:

```json
{"account_id": "A00000181", "as_of_date": "2026-11-29", "payment_amount": 500, "current_balance": null, "method": null, "payment_date": null}
```

- `account_id`: bắt buộc, 1–64 ký tự, khoảng trắng hai đầu được bỏ.
- `as_of_date`: bắt buộc, chuỗi `YYYY-MM-DD`.
- `payment_amount`: bắt buộc, là số (không nhận chuỗi), từ 0 đến 1e12 USD.
- `current_balance`: tùy chọn, là số. `null` hoặc không gửi thì dùng số dư dataset khi số dư đó đối soát được.
- `method`: tùy chọn, `null` thì dùng phương pháp mặc định.
- `payment_date` (A1-2, dùng cho A2-6): tùy chọn, chuỗi `YYYY-MM-DD` từ D+1 đến D+7.
  - Khoản chi bị trừ đúng một lần, ở đầu ngày đó, trước dòng tiền của ngày đó.
  - `null` hoặc không gửi thì trừ ngay sau khi D kết thúc. Kết quả giống hệt khi gửi D+1.
  - Ngày ngoài khoảng trên trả 400, kèm thông báo của engine, ví dụ `payment_date must be a calendar day from 2026-11-30 to 2026-12-06`.
- Trường lạ bị từ chối, ví dụ gõ nhầm `paymentAmount`.

**Phản hồi 200** là đúng dict của engine, kiểm tra qua schema Pydantic trong `finsight_api/schemas.py`. Mọi khóa luôn có mặt. Khóa nào engine bỏ qua, ví dụ `daily_net_cashflow_usd` khi thiếu lịch sử, có giá trị `null`.

Các trường của ngày trả (ý nghĩa đầy đủ ở `docs/ai1-handoff.md` mục 8):
- `payment.date`: ngày trừ tiền, là D+1 khi request không có `payment_date`.
- `payment.days_observed_from_payment_date`: số ngày dự báo tính từ ngày trừ, gồm cả ngày trừ.
- `payment.timing`: một trong hai giá trị cố định, cho biết khoản chi trừ sau ngày D hay hoãn tới `payment_date`.
- Trong `scenarios.no_payment` và `.with_payment`: `balance_at_payment_time_usd`, `negative_at_payment_time` và `prob_negative_at_payment_time`.
  - Khi hoãn, cặp `*_after_decision` vẫn là số dư cuối ngày D, lúc chưa trừ tiền. Tín hiệu “âm ngay sau khi trả” là `negative_at_payment_time` và `prob_negative_at_payment_time`.
  - Trả càng muộn thì càng ít ngày được quan sát sau khi trả, nên xác suất có ngày âm không bao giờ tăng khi hoãn. So sánh các ngày trả phải xét kèm `days_observed_from_payment_date`.

Mã HTTP:

| Tình huống | HTTP |
|---|---|
| `status` là `ok`, `insufficient_history`, `balance_unavailable` hoặc `artifact_unavailable` (kèm `reasons`) | 200 |
| Request sai schema, JSON hỏng, số NaN/Infinity, hoặc engine ném `ValueError` (ví dụ ngày sau `data_end_date`) | 400 |
| Đường dẫn hoặc method sai | 404 / 405 |
| Lỗi không lường trước, kể cả khi engine trả NaN hay thiếu trường | 500 |

Mọi lỗi có cùng dạng `{"error": {"code", "message", "details": [{"field", "message"}]}}`. Lỗi kiểm tra dữ liệu vào trả 400 (FastAPI mặc định trả 422). Phản hồi không bao giờ chứa NaN: schema chặn số không hữu hạn, rồi JSON được ghi với `allow_nan=False`.

Mẫu phản hồi thật nằm trong `samples/` (kèm request): mỗi `status` một mẫu, thêm mẫu J-5 trả ngày 03/12/2026 (`payment_risk_ok_payment_date.json`). Phần phản hồi của mẫu này trùng `tests/fixtures/ok_full_payment_date.json` của AI 1. Test API và test giao diện dùng các mẫu này. Sinh lại bằng `python services/api/scripts/export_samples.py`, hoặc thêm `--check` để chỉ so sánh. Script dừng nếu engine trả `status` khác mong đợi. Ví dụ, engine cũ chưa có `artifact_unavailable`.

Gọi với ngày trả:

```bash
curl -s -X POST localhost:8000/v1/payment-risk -H 'Content-Type: application/json' \
    -d '{"account_id":"A00000181","as_of_date":"2026-11-29","payment_amount":500,"payment_date":"2026-12-03"}'
```

## Chạy

Từ thư mục gốc repo, trong môi trường Python 3.11 đã cài phụ thuộc. Cần có `data/processed/` và `artifacts/models/cashflow_forecaster/` (tạo bằng `scripts/build_features.py` và `scripts/train_cashflow_model.py`, hoặc chạy `scripts/setup_pipeline.sh --with-api`).

```bash
python -m pip install -r requirements.txt -r services/api/requirements-dev.txt \
    -c requirements-lock.txt -c services/api/requirements-lock.txt
services/api/start.sh                        # 127.0.0.1:8000, 1 worker
services/api/start.sh --host 0.0.0.0 --port 8000 --workers 2
curl -s -X POST localhost:8000/v1/payment-risk -H 'Content-Type: application/json' \
    -d '{"account_id":"A00000181","as_of_date":"2026-11-29","payment_amount":500}'
```

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `FINSIGHT_API_HOST`, `FINSIGHT_API_PORT` | `127.0.0.1`, `8000` | Địa chỉ lắng nghe (tham số `--host`, `--port` ghi đè) |
| `FINSIGHT_API_WORKERS` | `1` | Số tiến trình. Mỗi worker nạp context riêng, khoảng 0,6 giây |
| `FINSIGHT_API_CORS_ORIGINS` | rỗng | Danh sách origin, phân cách bằng dấu phẩy, được gọi API từ domain khác. Rỗng nghĩa là chỉ cùng origin |
| `OMP_NUM_THREADS` | `1` | Mỗi request chỉ dự báo 7 dòng. OpenMP đa luồng chỉ làm tăng độ trễ đuôi. Muốn tăng thông lượng thì tăng `--workers` |

Nếu thiếu artifact, server dừng ngay khi khởi động và in lệnh cần chạy.

## Kiểm thử

```bash
python -m pytest -q -ra services/api/tests
ruff check .
```

- `test_api_contract.py` dùng engine giả trả các mẫu trong `samples/`, nên chạy được cả trong CI không có dữ liệu. Phần này kiểm tra:
  - Bốn `status` trả 200 và khớp mẫu. `payment_date` được chuyển đúng cho engine; ngày sai định dạng trả 400.
  - Fixture engine thật của AI 1 (`tests/fixtures/ok_full*.json`) đi qua schema mà không mất hay đổi trường nào. Nếu engine thêm trường mà schema chưa có, CI báo đỏ ngay, không cần dữ liệu.
  - Các lỗi 400, 404, 405 và 500 có đúng dạng.
  - NaN không lọt ra phản hồi. CORS chỉ bật khi được cấu hình. OpenAPI ghi 400 thay cho 422.
  - Hằng số của schema (phiên bản, phương pháp, `payment.timing`) khớp engine. Bản copy fixture ở frontend giống hệt `samples/`.
- `test_api_integration.py` (SE-5) chạy engine thật, cần dữ liệu và artifact. Phần này kiểm tra:
  - 3 tài khoản demo của `scripts/demo_payment_risk.py`.
  - Phản hồi API trùng với lời gọi trực tiếp engine, và schema không bỏ sót trường nào.
  - Cùng request cho JSON giống hệt từng byte, kể cả sau khi nạp lại engine (seed 42).
  - Xác suất không giảm khi số tiền tăng, là tính chất mà A2-3 cần.
  - Số dư do caller truyền mở được phần rủi ro cho tài khoản không đối soát.
  - `payment_date`: gửi D+1 cho kết quả giống hệt khi không gửi. Trả ngày 03/12 thì đường số dư chỉ thấp hơn 500 USD từ ngày đó, và phản hồi trùng lời gọi trực tiếp engine. Ngày D hoặc D+8 trả 400.
- Thiếu artifact thì phần integration báo lỗi kèm hướng dẫn. CI đặt `FINSIGHT_ALLOW_MISSING_DATA=1` để bỏ qua có lý do.

## Độ trễ (SE-5)

`python services/api/scripts/benchmark_latency.py` đo 50 tài khoản đủ 28 ngày lịch sử, ngày 29/11/2026, chi 500 USD, số dư 1.000 USD. Mọi lời gọi chạy đủ 1.000 kịch bản. Kết quả ghi vào `artifacts/metrics/api_latency_report.json`.

Đo ngày 02/12/2026 trên Intel Core Ultra 5 250K Plus (18 luồng), Python 3.11.18, XGBoost 3.2.0, CPU, `OMP_NUM_THREADS=1`:

| Cách gọi | Số lần | Trung vị (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|
| Engine trực tiếp, lần đầu mỗi tài khoản | 50 | 12,59 | 13,77 | 15,44 |
| Engine trực tiếp, đã nạp tài khoản | 150 | 7,24 | 7,48 | 33,43 |
| API trong tiến trình (TestClient) | 150 | 10,10 | 10,79 | 11,05 |
| API qua HTTP (uvicorn, 1 worker) | 150 | 9,34 | 9,71 | 35,24 |

- Số đo tham chiếu ở `docs/team-tasks.md` mục 1 là trung vị 8–16 ms, p95 32–45 ms mỗi lời gọi.
- Gọi qua HTTP vẫn nằm trong khoảng đó, và p95 thấp hơn nhiều.
- Lần chạy cùng script với `OMP_NUM_THREADS=18`:
  - Engine trực tiếp có trung vị 22,0 ms và p95 40,4 ms. Độ trễ đuôi trong số tham chiếu đến từ OpenMP.
  - Qua HTTP, trung vị là 9,69 ms và p95 là 10,71 ms.
- Kết quả với 1 hay 18 luồng giống hệt nhau: `export_samples.py --check` đạt với `OMP_NUM_THREADS=1`.
- Khởi động: import engine 0,47 giây, `load_risk_context()` 0,10 giây, server HTTP sẵn sàng sau 0,73 giây.

## Triển khai (SE-6, phần ứng dụng)

Phần hạ tầng AWS do SE của team phụ trách. Phía ứng dụng đã có sẵn:

- **Khởi động:** chạy `services/api/start.sh --host 0.0.0.0 --port <cổng> --workers <n>`, không cần GPU hay CUDA.
  - Đã kiểm tra với `CUDA_VISIBLE_DEVICES=""`: tiến trình API không xuất hiện trong `nvidia-smi`.
  - Đã chạy thử với 2 worker.
- **Health check:** `GET /healthz`.
- **Định tuyến:** để giao diện và API cùng origin, chuyển `/v1/*` tới API. Nếu khác origin thì đặt `FINSIGHT_API_CORS_ORIGINS` bằng domain của giao diện.
- **Dữ liệu và artifact:** khi chạy, API chỉ đọc `data/processed/daily_cashflow.parquet`, `data/processed/daily_balances.parquet` và `artifacts/models/cashflow_forecaster/`. Có hai cách để có chúng:
  - Chạy `scripts/setup_pipeline.sh --with-api` trên máy có `data/raw/`.
  - Chép các tệp đó từ máy đã train.
- **Chưa làm:** xác thực, giới hạn tần suất, log tập trung, image container. Phần này để ở lớp hạ tầng.
