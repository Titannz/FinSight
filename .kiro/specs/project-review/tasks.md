# Implementation Plan: project-review

## Overview

Kế hoạch này gồm các hoạt động rà soát chỉ đọc. Mỗi nhiệm vụ tạo ra một mục của `docs/project_review.md` (Review_Report). Không nhiệm vụ nào được sửa mã, mô hình, artifact hay `data/raw/`. Thứ tự: biện pháp bảo vệ, xác minh lại trạng thái, các hạng mục mô hình và đánh giá (rò rỉ, holdout, hiệu chỉnh rủi ro, D chỉ Chủ nhật, kho sai số), phần còn lại của repo, khoảng trống spec, khuyến nghị A1-1..A1-4, rồi hợp nhất và kiểm tra an toàn lần cuối.

Quy ước chung cho mọi nhiệm vụ:
- Chỉ đọc. Phân tích bổ sung chạy trong `python -c` hoặc REPL, không gọi `to_csv`, `to_parquet`, `to_json`, `open(..., "w")`, không dùng `>` hoặc `tee` vào Protected_Paths. Mở `data/raw/` ở chế độ đọc.
- Không chạy `train_cashflow_model.py`, `build_features.py`, `run_cashflow_baseline.py` (chúng ghi artifact). Dùng artifact hiện có và ghi lý do vào mục "Phạm vi và phương pháp".
- Tệp duy nhất được tạo hoặc sửa là `docs/project_review.md`. Mỗi nhiệm vụ ghi mục của mình vào tệp này.
- Mỗi Finding có `id` (F-01, F-02, ...), `severity`, `requirement_refs`, `a1_ref` (khi trùng A1-1..A1-4), mô tả, Evidence (đường dẫn:dòng, artifact hoặc lệnh tái lập, ghi rõ "tính lại" hay "chép lại"), nhãn "đã xác minh" hoặc "suy luận chưa xác minh", tác động và Recommendation.
- Viết bằng tiếng Việt, giữ nguyên tên mã, tên tệp và thuật ngữ kỹ thuật tiếng Anh.

## Tasks

- [ ] 1. Biện pháp bảo vệ đầu phiên và khung báo cáo
  - [ ] 1.1 Chụp trạng thái trước khi rà soát
    - Chạy `git status --short -- data/raw predictive_ai scripts tests configs artifacts data/processed data/features docs` (lọc theo Protected_Paths) và lưu kết quả làm snapshot "trước" (nhiệm vụ 1.2 ghi snapshot này vào báo cáo, không ghi vào Protected_Paths).
    - Tính bảng digest SHA-256, mỗi Protected_Path một digest, bằng lệnh trong design.md mục "Safeguard Runner" > "Digest nội dung Protected_Paths" (bỏ qua `__pycache__/`, `*.pyc`, loại `docs/project_review.md`).
    - Chạy `md5sum` cho 8 tệp `data/raw/` (`accounts.csv`, `customers.csv`, `generation_report.json`, `loans.csv`, `merchants.csv`, `source_commit.txt`, `subscriptions.csv`, `transactions.parquet`) và đối chiếu với `docs/ai1-raw.sha256` (dùng thuật toán ghi trong tệp đó).
    - Nếu checksum khác hoặc có thay đổi bất thường trong Protected_Paths, dừng và báo cho người vận hành.
    - _Requirements: 1.2, 1.3, 1.4_

  - [ ] 1.2 Tạo khung `docs/project_review.md`
    - Tạo tệp với các mục theo thứ tự: Tóm tắt điều hành (để trống, điền ở nhiệm vụ 12), Phạm vi và phương pháp, Kết quả Status_Check, Định nghĩa Severity, Danh sách Finding, Khoảng trống của Existing_Spec, Danh sách Recommendation, Xác nhận an toàn.
    - Điền mục "Phạm vi và phương pháp": phạm vi toàn Repo, quy ước chỉ đọc, các lệnh không chạy (huấn luyện, build feature, baseline) cùng lý do.
    - Ghi snapshot "trước" từ 1.1 (`git status --short` đã lọc, bảng digest, checksum 8 tệp `data/raw/`) vào mục "Xác nhận an toàn" làm giá trị "Trước", không ghi vào mục "Phạm vi và phương pháp". Nếu phiên hiện tại không còn kết quả của 1.1, chạy lại các lệnh chỉ đọc đó trước khi tạo tệp.
    - Điền mục "Định nghĩa Severity" bằng bảng Critical/High/Medium/Low/Info và quy tắc gán trong design.md, đặt ngay trước danh sách Finding.
    - _Requirements: 1.1, 1.5, 10.1, 10.2, 10.5, 10.8_

- [ ] 2. Xác minh lại trạng thái thực tế
  - [ ] 2.1 Chạy Status_Check trong môi trường `finguard`
    - Từ gốc Repo chạy: `git status`, `python -m pytest -q -ra`, `ruff check .`, `python -m pip check`, `python scripts/verify_env.py`.
    - Ghi số test đạt, thất bại, bỏ qua; danh sách lỗi `ruff`; đầu ra `pip check` và `verify_env.py`; danh sách tệp chưa commit từ `git status`.
    - Nếu một lệnh không chạy được, ghi lệnh, thông báo lỗi nguyên văn và các hạng mục bị ảnh hưởng, rồi tiếp tục các phần không phụ thuộc.
    - _Requirements: 2.1, 2.2, 2.3, 2.5_

  - [ ] 2.2 Ghi mục Status_Check và đối chiếu với handoff
    - Ghi bảng lệnh → kết quả vào mục "Kết quả Status_Check".
    - So sánh với mục 13 của `docs/ai1-handoff.md` và với số liệu trong `AGENTS.md` (83 test, `ruff`, `pip check`, `verify_env.py`, CUDA/RTX 5070 Ti). Mỗi khác biệt thành một Finding.
    - Liệt kê các tệp chưa commit (nếu có) trong báo cáo.
    - _Requirements: 2.2, 2.3, 2.4, 12.1, 12.2_

- [ ] 3. Rà soát rò rỉ thông tin
  - [ ] 3.1 Đọc mã tạo feature, split và đầu vào mô hình
    - Đọc `predictive_ai/features/engineering.py` (`build_features`, `_column`, `_window`, kiểm tra `TARGET_LAGS >= horizon_days`) và xác định feature tại origin D có dùng thông tin sau cuối ngày D hay không.
    - Đọc logic split trong `predictive_ai/models/training.py` và xác nhận nhãn 7 ngày của mọi dòng train và validation kết thúc không muộn hơn ranh giới split.
    - Xác nhận các trường số dư không nằm trong danh sách cột đầu vào XGBoost (đọc `metadata.json` và mã).
    - Xác nhận `rolling_std_28` dùng để chia decile (Residual_Pool và tài khoản đang chấm) chỉ tính đến hết D.
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

  - [ ] 3.2 Kiểm tra số dư cuối ngày ghi nhận và ước lượng ảnh hưởng
    - Đọc `predictive_ai/data/preprocessing.py::build_daily_balances` và xác nhận `recorded_eod_balance` dùng thứ tự dòng trong file, không dùng `timestamp`.
    - Đọc `artifacts/metrics/balance_integrity_report.json` và `data/processed/daily_balances.parquet` (chỉ đọc) để ghi nhận ảnh hưởng của thứ tự dòng lên nhãn rủi ro thuộc Risk_Cohort.
    - Chạy `python -m pytest -k "leakage or split" -v` (hoặc đọc trực tiếp các test trong `tests/test_feature_engineering.py`) để đối chiếu các assertion chặn rò rỉ.
    - Khi có đường rò rỉ khả dĩ, ước lượng bằng số hướng và độ lớn ảnh hưởng lên MAE 7 ngày bằng phân tích chỉ đọc và ghi lệnh tái lập.
    - _Requirements: 3.5, 3.6, 3.7, 10.7, 12.4_

  - [ ] 3.3 Ghi mục Finding về rò rỉ
    - Thêm Finding cho từng đường rò rỉ khả dĩ. Với mỗi hạng mục không có rò rỉ, ghi "đã kiểm tra" kèm phương pháp.
    - Gán Severity theo rubric; hạng mục ảnh hưởng con số MAE 427,04 USD hoặc Brier 0,0019 tối thiểu High.
    - _Requirements: 3.6, 3.7, 10.3, 10.6, 12.1_

- [ ] 4. Rà soát tính độc lập của holdout
  - [ ] 4.1 Đối chiếu lịch sử chạy và tính lại số so sánh
    - Đọc `docs/ai1-handoff.md` mục 6 và xác định các lần Holdout đã được xem trước khi khóa cấu hình; ghi nhận `holdout_independent: false` và hệ quả đối với 427,04 USD.
    - Đọc `cashflow_model_candidates.csv`, `cashflow_model_comparison.csv`, `cashflow_model_report.json` bằng pandas (chỉ đọc). Tính lại MAE của XGBoost, `mean_4_same_weekday` (1.211,73 USD) và baseline 1.142,19 USD, và kiểm tra ba phương pháp cùng 13.317 cặp, cùng giá trị thực, cùng cohort tối thiểu 28 ngày.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 12.2, 12.3_

  - [ ] 4.2 Phân tích độ ổn định và phụ thuộc giữa các cặp
    - Tính MAE theo từng tuần trong 4 tuần Holdout (origin 02/11 đến 23/11/2026) và độ phân tán giữa các tuần.
    - Đo mức lặp của tài khoản trong Holdout và tương quan giữa các cặp cùng tài khoản; ước lượng khoảng tin cậy theo nhóm tài khoản (bootstrap theo tài khoản, chạy trong bộ nhớ).
    - Ghi lệnh tái lập cho mọi tính toán.
    - _Requirements: 4.5, 4.6, 10.7_

  - [ ] 4.3 Ghi mục Finding về holdout
    - Thêm Finding về holdout không độc lập, tập cặp so sánh (nếu khác), tính không độc lập giữa các cặp cùng tài khoản.
    - Thêm Recommendation về khoảng tin cậy theo nhóm tài khoản và về nguồn dữ liệu độc lập hoặc cửa sổ thời gian mới để chấm lại.
    - _Requirements: 4.2, 4.3, 4.6, 4.7, 10.3_

- [ ] 5. Rà soát thiên lệch cohort khi hiệu chỉnh rủi ro
  - [ ] 5.1 Xác minh tỷ lệ cohort và Brier
    - Đọc `artifacts/metrics/feature_pipeline_report.json` và xác minh 6,97% ngày âm ở ngày khớp và 75,42% ở ngày không khớp.
    - Xác minh Risk_Cohort loại 7.178 trong 13.317 cặp (còn 6.139) và tính tỷ lệ cặp bị loại theo nhóm tài khoản.
    - Tính lại phần đóng góp của 124 cửa sổ có số dư đầu kỳ âm (xác suất thực tế 1,0000) vào Brier 0,0019, và Brier của tập còn lại.
    - Khi so Brier của mô phỏng với Brier của tỷ lệ nền, kiểm tra tỷ lệ nền lấy từ validation trên cohort nào.
    - _Requirements: 5.1, 5.2, 5.3, 5.6, 12.2_

  - [ ] 5.2 Đánh giá bảng độ tin cậy và hợp đồng `assess_payment_risk`
    - Đọc `artifacts/metrics/payment_risk_reliability.csv`; ghi cỡ mẫu từng khoảng xác suất và chiều lệch giữa xác suất dự báo và tỷ lệ thực tế.
    - Đọc `predictive_ai/forecasting/cashflow.py::assess_payment_risk` và xác định hành vi với tài khoản có `balance_reconciled` bằng False hoặc `current_balance` do caller cung cấp.
    - _Requirements: 5.4, 5.5_

  - [ ] 5.3 Ghi mục Finding về hiệu chỉnh rủi ro
    - Thêm Finding kèm Severity cho việc áp dụng xác suất lên tài khoản ngoài Risk_Cohort, Brier bị chi phối bởi 124 cửa sổ âm, và cỡ mẫu nhỏ trong bảng độ tin cậy.
    - Thêm Recommendation đo hiệu chỉnh trên tài khoản rủi ro cao, không đổi mã; gắn `a1_ref` khi trùng phạm vi A1-1..A1-4.
    - _Requirements: 5.5, 5.7, 10.3, 11.4_

- [ ] 6. Rà soát giới hạn D chỉ là Chủ nhật
  - [ ] 6.1 Xác nhận phạm vi origin và hành vi với D khác Chủ nhật
    - Xác nhận trong mã (`predictive_ai/models/training.py`, `predictive_ai/features/engineering.py`) và `metadata.json` rằng origin của train, validation và Holdout chỉ rơi vào Chủ nhật.
    - Trong REPL (không sửa mã, không thêm test), gọi `assess_payment_risk` với vài `as_of_date` không phải Chủ nhật bằng dữ liệu hiện có; quan sát `evaluation_flags.as_of_weekday_evaluated` và mọi cảnh báo trả về. Ghi đoạn mã đã dùng.
    - Đánh giá mức độ chẩn đoán theo thứ trong mục 6 của `docs/ai1-handoff.md` (validation, 22 origin) thay thế được đánh giá chính thức.
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 10.7_

  - [ ] 6.2 Ghi mục Finding về D chỉ là Chủ nhật
    - Thêm Finding mô tả hành vi thực tế của hàm và tín hiệu cảnh báo cho caller khi D không phải Chủ nhật.
    - Thêm Recommendation train và chấm với origin mọi thứ trong tuần, ghi chi phí và rủi ro rò rỉ giữa các origin chồng lấn.
    - _Requirements: 6.4, 6.5, 10.3_

- [ ] 7. Rà soát kho sai số theo decile
  - [ ] 7.1 Đo thống kê Residual_Pool
    - Đọc `artifacts/models/cashflow_forecaster/residual_pool.parquet` (chỉ đọc). Với mỗi trong 10 decile, tính số vector, các phân vị (P05, P25, P50, P75, P95) và chỉ số độ dày đuôi.
    - Kiểm tra ví dụ trong `docs/ai1-handoff.md` (tài khoản `A00000181`, decile 0, 1.249 vector) và xác định đuôi dày của decile thấp nhất có làm P05 xa trung vị cho tài khoản ít biến động hay không.
    - Kiểm tra pool chỉ chứa sai số có ngày kết thúc không muộn hơn 01/11/2026, và hệ quả cho các D trước 01/11/2026 qua `risk_residuals_precede_as_of`.
    - _Requirements: 7.1, 7.2, 7.3, 12.2_

  - [ ] 7.2 Đánh giá rút mẫu và ghi mục Finding
    - Đánh giá việc rút mẫu có hoàn nguyên vector 7 ngày (`predictive_ai/simulation/monte_carlo.py`) so với giả định độc lập giữa tài khoản và giữa các tuần.
    - Thêm Finding về kho decile thô, và Recommendation chia nhóm mịn hơn hoặc theo thang tỷ lệ kèm đánh đổi giữa độ mịn và cỡ mẫu mỗi nhóm.
    - _Requirements: 7.4, 7.5, 10.3_

- [ ] 8. Checkpoint - Rà soát phần mô hình và đánh giá
  - Mở `docs/project_review.md` và xác nhận các mục từ nhiệm vụ 2 đến 7 đã đủ Finding, Evidence, Severity. Chạy lại `git status --short` đã lọc theo Protected_Paths và bảng digest, rồi so với giá trị "Trước" trong mục "Xác nhận an toàn": mọi digest phải khớp và `git status --short` đã lọc chỉ được khác ở `docs/project_review.md`. Nếu không, dừng và báo người dùng, không hoàn tác bất kỳ thay đổi nào. Hỏi người dùng nếu có thắc mắc.

- [ ] 9. Rà soát phần còn lại của repo
  - [ ] 9.1 Rà soát mã và cấu hình
    - Đọc `predictive_ai/data/`, `predictive_ai/models/`, `predictive_ai/simulation/`, `predictive_ai/forecasting/`, `scripts/` về tính đúng, xử lý lỗi và nhất quán với `docs/architecture.md`.
    - Đối chiếu `configs/project.yaml` và `configs/model.yaml` với giá trị mã thực sự dùng (grep từng khóa YAML trong mã).
    - Đánh dấu `validate_transactions_schema` và các hàm khung chưa nằm trên luồng chính (Finding mức Info hoặc Low).
    - _Requirements: 8.1, 8.2, 8.6_

  - [ ] 9.2 Rà soát test, vệ sinh git và nhất quán tài liệu
    - Đánh giá độ phủ ý nghĩa của `tests/`, gồm test chặn rò rỉ và test nhãn không vượt split; liệt kê hành vi chưa có test.
    - Chạy `git check-ignore -v` cho `data/`, `artifacts/` và tệp môi trường; chạy `git log --all --stat` (chỉ đọc) để tìm bí mật hoặc dữ liệu thô trong lịch sử đang theo dõi.
    - Đối chiếu `README.md`, `AGENTS.md`, `docs/*.md` với trạng thái thực tế (số test, đường dẫn, tên lệnh).
    - _Requirements: 8.3, 8.4, 8.5_

  - [ ] 9.3 Ghi mục Finding về phần còn lại của repo
    - Thêm Finding cho từng vấn đề từ 9.1 và 9.2, Severity tối đa Medium trừ khi ảnh hưởng số liệu đã công bố, đặt sau các Finding mô hình và đánh giá cùng mức Severity.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 10.3, 10.4_

- [ ] 10. Rà soát khoảng trống của Existing_Spec
  - [ ] 10.1 So sánh spec hiện có với mã và handoff, ghi mục riêng
    - Đọc `.kiro/specs/ai1-cashflow-forecast/requirements.md` và so với mã và `docs/ai1-handoff.md`.
    - Ghi nhận thiếu `design.md`, `tasks.md`, tệp cấu hình spec và định dạng EARS.
    - Kiểm tra các nội dung chưa được yêu cầu: rủi ro thiếu hụt, hợp đồng `assess_payment_risk`, xác nhận holdout độc lập, thứ trong tuần của D, tiêu chí hiệu chỉnh.
    - Ghi vào mục "Khoảng trống của Existing_Spec" kèm Recommendation cho từng điểm thiếu. Không sửa Existing_Spec.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_

- [ ] 11. Ghi khuyến nghị A1-1 đến A1-4
  - [ ] 11.1 Lập mục Recommendation cho A1-1..A1-4
    - Đọc `docs/ai1-handoff.md` và `docs/team-tasks.md` để lấy mô tả A1-1..A1-4 và câu trả lời J-1..J-5.
    - Với mỗi A1-n, ghi một Recommendation gồm các Finding liên quan (mã F-xx) và phụ thuộc vào J-n tương ứng. Không triển khai, không thử nghiệm bằng sửa mã, không đổi hợp đồng `0.2-proposed`.
    - Thêm `a1_ref` vào các Finding trùng phạm vi A1-1..A1-4 đã ghi ở các mục trước.
    - _Requirements: 11.1, 11.2, 11.3, 11.4_

- [ ] 12. Hợp nhất báo cáo và biện pháp bảo vệ cuối phiên
  - [ ] 12.1 Hợp nhất và sắp xếp Finding
    - Sắp xếp Finding theo Severity giảm dần; trong cùng Severity, Finding thuộc Requirement 3-7 đứng trước Finding thuộc Requirement 8-9. Đánh lại mã F-01, F-02, ... duy nhất và cập nhật mọi tham chiếu chéo (kể cả trong mục Recommendation và A1-n).
    - Kiểm tra mỗi Finding có Evidence, nhãn đã xác minh hoặc suy luận, tác động và Recommendation; mỗi con số trích từ handoff ghi rõ tính lại hay chép lại.
    - Viết "Tóm tắt điều hành" (các Finding Critical và High, kết luận về độ tin cậy của MAE 427,04 USD và Brier 0,0019).
    - Tổng hợp mục "Danh sách Recommendation" từ các Finding và A1-1..A1-4.
    - _Requirements: 10.2, 10.3, 10.4, 10.6, 12.1, 12.2, 12.3_

  - [ ] 12.2 Kiểm tra an toàn cuối phiên và ghi xác nhận
    - Chạy lại `git status --short` đã lọc theo Protected_Paths, bảng digest và checksum 8 tệp `data/raw/`; so với giá trị "Trước" trong mục "Xác nhận an toàn" và với `docs/ai1-raw.sha256`.
    - Xác nhận mọi digest khớp và `git status --short` đã lọc chỉ khác giá trị "Trước" ở `docs/project_review.md`. Nếu phát hiện thay đổi ngoài ý muốn, dừng và báo người vận hành, không tự hoàn tác.
    - Ghi giá trị "Trước" và "Sau" vào mục "Xác nhận an toàn".
    - _Requirements: 1.2, 1.3, 1.4_

  - [ ] 12.3 Kiểm tra cấu trúc báo cáo
    - Xác nhận `docs/project_review.md` có đủ 8 mục theo thứ tự trong design.md, bảng Severity đặt ngay trước danh sách Finding, mỗi dòng Status_Check có kết quả, báo cáo viết bằng tiếng Việt.
    - _Requirements: 10.1, 10.2, 10.5, 10.8_

- [ ] 13. Final checkpoint - Xác nhận hoàn tất
  - Không sửa mã hay test để test đạt; test thất bại ở nhiệm vụ 2 đã được ghi thành Finding. Chạy lại `git status --short` (lọc theo Protected_Paths) và bảng digest, xác nhận chỉ `docs/project_review.md` khác snapshot "Trước". Hỏi người dùng nếu có thắc mắc, rồi báo cáo kết quả.

## Notes

- Spec này không có Correctness Properties dựa trên input ngẫu nhiên nên không có nhiệm vụ property-based test. Kiểm tra "đúng" nằm ở nhiệm vụ 1.1, 12.2 và 12.3 (an toàn, cấu trúc, Status_Check).
- Mọi nhiệm vụ ghi vào cùng một tệp `docs/project_review.md`, nên chúng chạy tuần tự, mỗi nhiệm vụ một wave.
- Các nhiệm vụ này là hoạt động rà soát, không phải thay đổi mã. Không nhiệm vụ nào được triển khai Recommendation.
- `__pycache__/`, `.pytest_cache/` và `.ruff_cache/` do Python tạo ra nằm trong `.gitignore` và không tính là thay đổi trong Protected_Paths.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["2.1"] },
    { "id": 3, "tasks": ["2.2"] },
    { "id": 4, "tasks": ["3.1"] },
    { "id": 5, "tasks": ["3.2"] },
    { "id": 6, "tasks": ["3.3"] },
    { "id": 7, "tasks": ["4.1"] },
    { "id": 8, "tasks": ["4.2"] },
    { "id": 9, "tasks": ["4.3"] },
    { "id": 10, "tasks": ["5.1"] },
    { "id": 11, "tasks": ["5.2"] },
    { "id": 12, "tasks": ["5.3"] },
    { "id": 13, "tasks": ["6.1"] },
    { "id": 14, "tasks": ["6.2"] },
    { "id": 15, "tasks": ["7.1"] },
    { "id": 16, "tasks": ["7.2"] },
    { "id": 17, "tasks": ["8"] },
    { "id": 18, "tasks": ["9.1"] },
    { "id": 19, "tasks": ["9.2"] },
    { "id": 20, "tasks": ["9.3"] },
    { "id": 21, "tasks": ["10.1"] },
    { "id": 22, "tasks": ["11.1"] },
    { "id": 23, "tasks": ["12.1"] },
    { "id": 24, "tasks": ["12.2"] },
    { "id": 25, "tasks": ["12.3"] },
    { "id": 26, "tasks": ["13"] }
  ]
}
```
