# Repository Guidelines

## Làm việc với Codex

- Khi nhận tính năng, đọc mã, cấu hình và test liên quan, triển khai rồi chạy kiểm tra trong phạm vi yêu cầu. Chỉ hỏi lại khi quyết định có thể đổi mục tiêu hoặc gây mất dữ liệu.
- Tận dụng module và cấu hình hiện có. Giữ thay đổi tập trung vào tính năng được giao.
- Ghi vào tài liệu repo các lệnh chạy và test đã xác minh. Sau mỗi thay đổi, báo ngắn gọn tệp đã sửa, lệnh đã chạy và kết quả. Nêu rõ kiểm tra nào bị chặn hoặc chạy với cấu hình dự phòng.

## Vai trò AI 1

- Trong nhóm FinSight, AI 1 phụ trách dự báo dòng tiền. Khi người dùng nói “làm tiếp phần AI 1”, mục tiêu là dự báo tổng dòng tiền ròng trong 7 ngày tới cho từng tài khoản.
- Phạm vi gồm chuẩn bị dữ liệu, tạo đặc trưng, xây dựng baseline, huấn luyện mô hình và đánh giá theo thời gian.
- Trước khi làm tiếp, đối chiếu mã nguồn với kết quả hiện có để xác định bước còn thiếu.
- Bối cảnh, tiến độ đã xác minh và mốc kế tiếp của AI 1 nằm ở `docs/ai1-handoff.md`. Đọc tài liệu đó trước khi làm tiếp, xác minh trạng thái thực tế (`git status`, test, artifact) và cập nhật nó cuối phiên.

## Cấu trúc và dữ liệu

- Xem `docs/architecture.md` để chọn module trong `predictive_ai/`. Dùng `configs/project.yaml` cho đường dẫn và `configs/model.yaml` cho tham số. Đặt script trong `scripts/`, mã thử nghiệm trong `notebooks/` và test trong `tests/`.
- Giữ nguyên `data/raw/`. Kiểm tra tên cột và kiểu dữ liệu thực tế trước khi viết logic xử lý. Khi dự báo, chỉ dùng thông tin có sẵn tại thời điểm dự đoán.
- Ghi dữ liệu sạch vào `data/processed/`, đặc trưng vào `data/features/` và đầu ra vào `artifacts/{models,metrics,plots}/`. Loại dữ liệu, đầu ra sinh tự động và tệp môi trường khỏi commit.

## Phong cách và kiểm tra

- Dùng Python 3.11, thụt 4 dấu cách, tối đa 100 ký tự mỗi dòng, đặt tên module và hàm theo `snake_case`. Thêm chú thích kiểu và docstring ngắn cho hàm công khai.
- Đặt test theo mẫu `tests/test_*.py` và hàm `test_*`. Khi triển khai một hàm khung, cập nhật test đang chờ `NotImplementedError`. Repo hiện chưa đặt ngưỡng coverage.
- Từ thư mục gốc, dùng môi trường Conda `finguard`. Cài phụ thuộc bằng `python -m pip install -r requirements.txt` khi thiết lập môi trường.
- Lệnh đã xác minh trong `finguard` (30/11/2026, xem `docs/foundation_fixes.md`): `python -m pytest` chạy 83 test, `ruff check .`, `python -m pip check` và `python scripts/verify_env.py` đều thành công. Bộ test cần `data/raw/transactions.parquet`. XGBoost huấn luyện trên CUDA và suy luận trên CPU; lần xác minh này thấy RTX 5070 Ti và booster báo `cuda:0`.

- Baseline dòng tiền ròng 7 ngày (trung bình 4 tuần cùng thứ và tuần trước cùng thứ, backtest 8 cửa sổ): chạy `python scripts/run_cashflow_baseline.py` trong `finguard`, kết quả ghi vào `artifacts/metrics/cashflow_baseline_*.{csv,json}`. Test: `python -m pytest tests/test_cashflow_baseline.py tests/test_baseline_history.py`. Script chạy khoảng 2 giây.
- Kiểm tra dấu `amount` và chuỗi số dư (chỉ đọc `data/raw/`): `python scripts/check_balance_integrity.py`, ghi `artifacts/metrics/balance_integrity_report.json`.
- Panel dòng tiền ngày và feature XGBoost (không train): `python scripts/build_features.py`, ghi `data/processed/daily_cashflow.parquet`, `data/features/cashflow_features.parquet` và `artifacts/metrics/feature_pipeline_report.json`, khoảng 3,4 giây. Test: `python -m pytest tests/test_feature_engineering.py`. Thiết kế và kết quả: `docs/feature_engineering.md`.
- Dự báo XGBoost và rủi ro thanh toán: `python scripts/train_cashflow_model.py` (train GPU, chọn trên validation, chấm holdout, ghi `artifacts/models/cashflow_forecaster/` và `artifacts/metrics/cashflow_model_*`, khoảng 35 giây), rồi `python scripts/demo_payment_risk.py`. Hàm gọi cho AI 2/backend: `predictive_ai.forecasting.cashflow.assess_payment_risk`. Test: `python -m pytest tests/test_payment_risk.py`. Chi tiết ở `docs/ai1-handoff.md`.
- Phần Software Engineer, đã xác minh 02/12/2026 trên `origin/main` cộng phần SE (trạng thái và số liệu ở `docs/team-tasks.md` mục 5):
  - Máy mới: trong một env Python 3.11, chạy `AI1_RAW_DIR=<thư mục raw> scripts/setup_pipeline.sh --with-api`. Lệnh này cài từ lock, chép các tệp raw còn thiếu, kiểm tra sha256, build, train và chạy test.
  - API (`services/api/README.md`):
    - Cài: `python -m pip install -r requirements.txt -r services/api/requirements-dev.txt -c requirements-lock.txt -c services/api/requirements-lock.txt`.
    - Chạy: `services/api/start.sh`, CPU, mặc định `127.0.0.1:8000`.
    - Test: `python -m pytest -q -ra services/api/tests`.
    - Đo độ trễ: `python services/api/scripts/benchmark_latency.py`.
    - Kiểm tra mẫu phản hồi: `python services/api/scripts/export_samples.py --check`.
  - Giao diện (`frontend/README.md`): trong `frontend/` chạy `npm ci`, rồi `npm run dev` (proxy `/v1` tới API), `npm run test`, `npm run lint` và `npm run build`.
  - CI chạy `.github/workflows/ci.yml` với `FINSIGHT_ALLOW_MISSING_DATA=1`: test cần `data/raw/` hoặc artifact sẽ bị bỏ qua có lý do. Không đặt biến này trên máy có dữ liệu.
## Commit và pull request

- Viết tiêu đề commit ngắn, bắt đầu bằng động từ. Trong PR, tóm tắt thay đổi, liên kết issue nếu có và ghi kết quả kiểm tra. Đính kèm biểu đồ hoặc số liệu so sánh nếu giúp đánh giá thay đổi mô hình.

## agents/ (TypeScript)

- From the repository root, run `npm ci`, `npm test`, and `npm run typecheck`.
- The Python rules above apply only to `predictive_ai/`.

## decision_ai/ (Python)

- Chạy ví dụ từ thư mục gốc: `python -c "import json; from pathlib import Path; from decision_ai import recommend; print(recommend(json.loads(Path('tests/fixtures/ok.json').read_text(encoding='utf-8'))).message)"`.
- Kiểm tra riêng AI 2 bằng `python -m pytest -q tests/test_decision_ai_recommend.py tests/test_decision_ai_counterfactual.py`. Kiểm tra toàn repo bằng `python -m pytest -q -ra` và `ruff check .`.
- Toàn bộ test Python AI 2: `python -m pytest -q tests -k decision_ai`. Demo fixture: `python -m decision_ai.demo`.
- Đối chiếu bản TypeScript bằng `npm run typecheck` và `npm test`. Nếu Vitest gặp `spawn EPERM`, dùng `npm test -- --pool=threads`.
