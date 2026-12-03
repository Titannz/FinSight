# Requirements Document

## Introduction

Spec này mô tả một đợt rà soát chỉ đọc (review-only) toàn bộ repo FinGuard-AI (FinSight, phần AI 1: dự báo dòng tiền ròng 7 ngày và rủi ro thiếu hụt số dư). Ưu tiên cao nhất là tính đúng của mô hình và đánh giá: rò rỉ thông tin, holdout không độc lập, thiên lệch cohort khi hiệu chỉnh rủi ro, mô hình chỉ được train và chấm với D là Chủ nhật, và kho sai số decile còn thô. Sản phẩm duy nhất là một báo cáo phát hiện trong `docs/project_review.md`, có mức độ nghiêm trọng và khuyến nghị. Đợt rà soát không sửa mã, mô hình, artifact hay `data/raw/`. Các việc cải tiến A1-1 đến A1-4 trong `docs/ai1-handoff.md` chỉ xuất hiện dưới dạng khuyến nghị.

## Glossary

- **Review_Process**: Quy trình rà soát chỉ đọc do người thực hiện (con người hoặc agent) chạy theo spec này.
- **Repo**: Thư mục `~/Projects/FinGuard-AI`, gồm `predictive_ai/`, `scripts/`, `tests/`, `configs/`, `docs/`, `data/`, `artifacts/`, `.kiro/`.
- **Review_Report**: Tệp `docs/project_review.md`, sản phẩm duy nhất của Review_Process.
- **Finding**: Một phát hiện trong Review_Report, gồm mã định danh, mô tả, bằng chứng, mức độ nghiêm trọng và khuyến nghị.
- **Severity**: Mức độ nghiêm trọng của Finding, một trong `Critical`, `High`, `Medium`, `Low`, `Info`.
- **Recommendation**: Đề xuất sửa cho một Finding. Recommendation không được thực hiện trong đợt rà soát.
- **Evidence**: Tham chiếu tệp và dòng, đầu ra lệnh hoặc con số trong artifact hỗ trợ một Finding.
- **Status_Check**: Bộ lệnh `git status`, `python -m pytest`, `ruff check .`, `python -m pip check`, `python scripts/verify_env.py` chạy trong môi trường Conda `finguard`.
- **Holdout**: 4 tuần có origin từ 02/11/2026 đến 23/11/2026 dùng để chấm XGBoost và hai baseline.
- **Residual_Pool**: Tệp `artifacts/models/cashflow_forecaster/residual_pool.parquet`, chứa vector sai số 7 ngày trên validation, chia theo decile của `rolling_std_28`.
- **Risk_Cohort**: Tập 6.139 cặp tài khoản–tuần của Holdout có số dư đầu kỳ khớp (`balance_reconciled`), dùng để hiệu chỉnh xác suất rủi ro.
- **Existing_Spec**: Spec `.kiro/specs/ai1-cashflow-forecast/requirements.md`.
- **Protected_Paths**: `data/raw/`, `predictive_ai/`, `scripts/`, `tests/`, `configs/`, `artifacts/`, `data/processed/`, `data/features/` và `docs/` ngoại trừ Review_Report.

## Requirements

### Requirement 1: Phạm vi chỉ đọc

**User Story:** As a team lead, I want the review limited to reading and reporting, so that no code, model, artifact or raw data changes during the review.

#### Acceptance Criteria

1. THE Review_Process SHALL rà soát toàn bộ Repo, gồm mã nguồn, script, test, cấu hình, tài liệu, spec và artifact.
2. THE Review_Process SHALL ghi mọi Finding và Recommendation vào Review_Report và không sửa tệp nào trong Protected_Paths.
3. WHEN Review_Process kết thúc, THE Review_Process SHALL xác nhận rằng `git status` không cho thấy thay đổi nào trong Protected_Paths so với trạng thái trước khi rà soát.
4. WHEN Review_Process kết thúc, THE Review_Process SHALL xác nhận rằng MD5 của 8 tệp trong `data/raw/` trùng với giá trị trước khi rà soát hoặc với `docs/ai1-raw.sha256`.
5. IF một lệnh kiểm tra có thể ghi vào Protected_Paths, THEN THE Review_Process SHALL không chạy lệnh đó và ghi lý do vào Review_Report.

### Requirement 2: Xác minh lại trạng thái

**User Story:** As a maintainer, I want the real status of the repo re-verified, so that the review rests on current facts rather than on the handoff document.

#### Acceptance Criteria

1. WHEN Review_Process bắt đầu, THE Review_Process SHALL chạy Status_Check trong môi trường Conda `finguard` từ thư mục gốc Repo.
2. THE Review_Process SHALL ghi vào Review_Report kết quả của từng lệnh trong Status_Check, gồm số test đạt, thất bại và bị bỏ qua.
3. WHEN `git status` cho thấy thay đổi chưa commit, THE Review_Process SHALL liệt kê các tệp đó trong Review_Report.
4. WHEN kết quả Status_Check khác với mục 13 của `docs/ai1-handoff.md`, THE Review_Process SHALL ghi sự khác biệt thành một Finding.
5. IF một lệnh trong Status_Check không chạy được, THEN THE Review_Process SHALL ghi lệnh, thông báo lỗi và phần đánh giá bị ảnh hưởng vào Review_Report.

### Requirement 3: Rò rỉ thông tin

**User Story:** As a model owner, I want leakage checked across data, features, split and serving, so that reported metrics reflect only information available at prediction time.

#### Acceptance Criteria

1. THE Review_Process SHALL kiểm tra từng bước tạo feature trong `predictive_ai/features/engineering.py` để xác định liệu feature tại origin D có dùng thông tin sau cuối ngày D.
2. THE Review_Process SHALL kiểm tra rằng nhãn 7 ngày của mọi dòng train và validation kết thúc không muộn hơn ranh giới split của dòng đó.
3. THE Review_Process SHALL kiểm tra rằng các trường số dư không nằm trong đầu vào của mô hình XGBoost.
4. THE Review_Process SHALL kiểm tra rằng `rolling_std_28` dùng để chia decile cho Residual_Pool và cho tài khoản đang chấm chỉ tính từ dữ liệu đến hết D.
5. THE Review_Process SHALL kiểm tra rằng số dư cuối ngày ghi nhận dùng thứ tự dòng trong file, và ghi nhận ảnh hưởng của thứ tự này lên nhãn rủi ro thuộc Risk_Cohort.
6. WHEN một đường rò rỉ khả dĩ được xác định, THE Review_Process SHALL ghi Finding kèm Evidence và, khi có thể, ước lượng bằng số hướng và độ lớn ảnh hưởng lên MAE 7 ngày.
7. IF Review_Process không tìm thấy rò rỉ ở một hạng mục, THEN THE Review_Process SHALL ghi hạng mục đó là đã kiểm tra và nêu phương pháp kiểm tra.

### Requirement 4: Tính độc lập của holdout

**User Story:** As a model owner, I want the independence of the holdout assessed, so that the stated gains of XGBoost over the baselines are not overstated.

#### Acceptance Criteria

1. THE Review_Process SHALL đối chiếu lịch sử chạy được ghi trong `docs/ai1-handoff.md` mục 6 với Holdout để xác định các lần Holdout đã được xem trước khi khóa cấu hình.
2. THE Review_Process SHALL ghi nhận rằng Holdout có `holdout_independent: false` và nêu hệ quả đối với cách diễn giải con số 427,04 USD.
3. THE Review_Process SHALL kiểm tra rằng số 1.211,73 USD của baseline `mean_4_same_weekday` và số 1.142,19 USD được so trên cùng tập cặp, và ghi sự khác nhau về tập cặp nếu có.
4. THE Review_Process SHALL kiểm tra rằng ba phương pháp được chấm trên cùng 13.317 cặp, cùng giá trị thực và cùng cohort tối thiểu 28 ngày.
5. THE Review_Process SHALL đánh giá tính ổn định của kết quả trên 4 tuần Holdout, gồm độ phân tán giữa các tuần và tương quan giữa các cặp cùng tài khoản.
6. WHEN các cặp tài khoản–tuần của cùng một tài khoản xuất hiện nhiều lần trong Holdout, THE Review_Process SHALL ghi Finding về tính không độc lập giữa các cặp và Recommendation về khoảng tin cậy theo nhóm tài khoản.
7. THE Review_Process SHALL đưa ra Recommendation về nguồn dữ liệu độc lập hoặc cửa sổ thời gian mới để chấm lại.

### Requirement 5: Thiên lệch cohort khi hiệu chỉnh rủi ro

**User Story:** As a risk consumer, I want cohort bias in risk calibration identified, so that the probabilities are not trusted for accounts they were never validated on.

#### Acceptance Criteria

1. THE Review_Process SHALL xác minh từ `artifacts/metrics/feature_pipeline_report.json` các tỷ lệ ngày âm 6,97% ở ngày khớp và 75,42% ở ngày không khớp.
2. THE Review_Process SHALL xác minh rằng Risk_Cohort loại 7.178 trong 13.317 cặp Holdout và tính tỷ lệ cặp bị loại theo nhóm tài khoản.
3. THE Review_Process SHALL đánh giá mức độ mà Brier score 0,0019 phản ánh các cửa sổ có số dư đầu kỳ âm (124 cửa sổ có xác suất thực tế 1,0000) thay vì khả năng phân biệt thực sự.
4. THE Review_Process SHALL đánh giá bảng độ tin cậy trong `artifacts/metrics/payment_risk_reliability.csv` về cỡ mẫu từng khoảng xác suất và chiều lệch giữa xác suất dự báo và tỷ lệ thực tế.
5. THE Review_Process SHALL ghi mức Severity cho rủi ro rằng xác suất của `assess_payment_risk` bị áp dụng cho tài khoản có `balance_reconciled` bằng False hoặc cho tài khoản dùng `current_balance` do caller cung cấp.
6. WHEN so sánh Brier của mô phỏng với Brier của tỷ lệ nền, THE Review_Process SHALL nêu rõ rằng tỷ lệ nền lấy từ validation trên cohort khác nhóm đang chấm nếu có khác biệt.
7. THE Review_Process SHALL đưa ra Recommendation về cách đo hiệu chỉnh trên tài khoản rủi ro cao mà không thay đổi mã trong đợt rà soát.

### Requirement 6: Giới hạn D chỉ là Chủ nhật

**User Story:** As a model owner, I want the Sunday-only as-of weekday limitation assessed, so that the serving contract does not promise validated behaviour for other weekdays.

#### Acceptance Criteria

1. THE Review_Process SHALL xác nhận trong mã và metadata rằng origin của train, validation và Holdout chỉ rơi vào Chủ nhật.
2. THE Review_Process SHALL kiểm tra giá trị `evaluation_flags.as_of_weekday_evaluated` trong đầu ra của `assess_payment_risk` có phản ánh đúng thứ của D hay không.
3. THE Review_Process SHALL đánh giá mức độ mà chẩn đoán theo thứ trong mục 6 của `docs/ai1-handoff.md` (validation, 22 origin) thay thế được cho đánh giá chính thức.
4. IF `assess_payment_risk` nhận D không phải Chủ nhật, THEN THE Review_Process SHALL ghi Finding mô tả hành vi thực tế của hàm và tín hiệu cảnh báo cho caller.
5. THE Review_Process SHALL đưa ra Recommendation về việc train và chấm với origin mọi thứ trong tuần, ghi rõ chi phí và rủi ro rò rỉ giữa các origin chồng lấn.

### Requirement 7: Kho sai số theo decile

**User Story:** As a model owner, I want the decile-based residual pool reviewed, so that simulated risk is not misleading for low-volatility and heavy-tailed accounts.

#### Acceptance Criteria

1. THE Review_Process SHALL đo số vector, phân vị và độ dày đuôi của sai số trong từng trong 10 decile của Residual_Pool.
2. THE Review_Process SHALL kiểm tra các ví dụ trong `docs/ai1-handoff.md` (tài khoản `A00000181`, decile 0, 1.249 vector) để xác định liệu đuôi dày của decile thấp nhất làm P05 xa trung vị cho tài khoản ít biến động.
3. THE Review_Process SHALL kiểm tra rằng Residual_Pool chỉ chứa sai số có ngày kết thúc không muộn hơn 01/11/2026, và ghi nhận hệ quả cho các D trước 01/11/2026 qua `risk_residuals_precede_as_of`.
4. THE Review_Process SHALL đánh giá việc rút mẫu có hoàn nguyên vector 7 ngày so với giả định độc lập giữa các tài khoản và giữa các tuần.
5. THE Review_Process SHALL đưa ra Recommendation về cách chia nhóm mịn hơn hoặc theo thang tỷ lệ, kèm đánh đổi giữa độ mịn và cỡ mẫu mỗi nhóm.

### Requirement 8: Phần còn lại của repo

**User Story:** As a maintainer, I want the rest of the repo reviewed after the model and evaluation areas, so that data handling, code quality, tests and hygiene are covered.

#### Acceptance Criteria

1. THE Review_Process SHALL rà soát `predictive_ai/data/`, `predictive_ai/models/`, `predictive_ai/simulation/`, `predictive_ai/forecasting/` và `scripts/` về tính đúng, xử lý lỗi và nhất quán với `docs/architecture.md`.
2. THE Review_Process SHALL đối chiếu `configs/project.yaml` và `configs/model.yaml` với giá trị được mã nguồn thực sự dùng.
3. THE Review_Process SHALL đánh giá độ phủ ý nghĩa của bộ test hiện có, gồm các test chặn rò rỉ và test xác nhận nhãn không vượt split, và ghi các hành vi chưa có test.
4. THE Review_Process SHALL kiểm tra `.gitignore` loại `data/`, `artifacts/` và tệp môi trường khỏi commit và không có bí mật hay dữ liệu thô nằm trong lịch sử git đang theo dõi.
5. THE Review_Process SHALL kiểm tra tính nhất quán giữa `README.md`, `AGENTS.md`, `docs/*.md` và trạng thái thực tế, gồm số test, đường dẫn và tên lệnh.
6. THE Review_Process SHALL đánh dấu `validate_transactions_schema` và các hàm khung khác chưa nằm trên luồng chính thành Finding mức `Info` hoặc `Low`.

### Requirement 9: Khoảng trống của spec hiện có

**User Story:** As a spec owner, I want gaps in the existing spec noted, so that later work can close them without rewriting the spec now.

#### Acceptance Criteria

1. THE Review_Process SHALL so sánh Existing_Spec với mã và `docs/ai1-handoff.md` và ghi các điểm thiếu hoặc lệch vào một mục riêng của Review_Report.
2. THE Review_Process SHALL ghi nhận rằng Existing_Spec chưa có `design.md`, `tasks.md`, tệp cấu hình spec và định dạng EARS.
3. THE Review_Process SHALL kiểm tra Existing_Spec về các nội dung chưa được yêu cầu, gồm yêu cầu về rủi ro thiếu hụt, hợp đồng `assess_payment_risk`, xác nhận holdout độc lập, thứ trong tuần của D và tiêu chí hiệu chỉnh.
4. THE Review_Process SHALL không sửa Existing_Spec trong đợt rà soát.
5. THE Review_Process SHALL đưa ra Recommendation cho từng điểm thiếu trong Existing_Spec.

### Requirement 10: Báo cáo phát hiện

**User Story:** As a decision maker, I want findings with severity and recommendations in one report, so that I can prioritise follow-up work.

#### Acceptance Criteria

1. THE Review_Process SHALL tạo Review_Report tại `docs/project_review.md`.
2. THE Review_Report SHALL gồm tóm tắt điều hành, phạm vi và phương pháp, kết quả Status_Check, danh sách Finding, mục ghi điểm thiếu của Existing_Spec và danh sách Recommendation.
3. THE Review_Report SHALL gán cho mỗi Finding một mã định danh duy nhất, một Severity, Evidence, tác động và một Recommendation.
4. THE Review_Report SHALL sắp xếp các Finding theo Severity giảm dần, và trong cùng Severity thì các Finding về mô hình và đánh giá đứng trước các Finding khác.
5. THE Review_Report SHALL định nghĩa ý nghĩa từng mức Severity ở đầu danh sách Finding.
6. THE Review_Report SHALL ghi tách rõ phần đã xác minh bằng lệnh hoặc đọc mã với phần suy luận chưa xác minh.
7. WHERE Review_Process chạy một phân tích bổ sung chỉ đọc, THE Review_Report SHALL ghi lệnh hoặc đoạn mã đã dùng để người khác tái lập.
8. THE Review_Report SHALL viết bằng tiếng Việt, phù hợp với các tài liệu hiện có trong `docs/`, và giữ nguyên tên mã, tên tệp và thuật ngữ kỹ thuật tiếng Anh.

### Requirement 11: Cải tiến A1-1 đến A1-4 chỉ là khuyến nghị

**User Story:** As an AI 1 owner, I want the pending improvements A1-1 to A1-4 treated as recommendations only, so that the review does not start work that depends on AI 2's answers.

#### Acceptance Criteria

1. THE Review_Process SHALL liệt kê A1-1, A1-2, A1-3 và A1-4 trong Review_Report dưới dạng Recommendation.
2. THE Review_Process SHALL ghi cho mỗi Recommendation A1-1 đến A1-4 các Finding liên quan và phụ thuộc vào câu trả lời J-1 đến J-5 trong `docs/team-tasks.md`.
3. THE Review_Process SHALL không triển khai, không thử nghiệm bằng cách sửa mã và không thay đổi hợp đồng `0.2-proposed` cho A1-1 đến A1-4.
4. WHEN một Finding trùng với phạm vi của A1-1 đến A1-4, THE Review_Report SHALL tham chiếu mã A1 tương ứng.

### Requirement 12: Truy vết bằng chứng

**User Story:** As a reader of the report, I want every claim traceable to evidence, so that findings can be reproduced and challenged.

#### Acceptance Criteria

1. THE Review_Report SHALL kèm cho mỗi Finding ít nhất một Evidence gồm đường dẫn tệp (và số dòng khi áp dụng), tên artifact hoặc lệnh đã chạy.
2. WHEN Review_Report trích một con số từ `docs/ai1-handoff.md`, THE Review_Report SHALL ghi rõ con số đó đã được tính lại từ artifact hoặc dữ liệu hay chỉ được chép lại.
3. IF một con số trong `docs/ai1-handoff.md` không tái lập được từ artifact hiện có, THEN THE Review_Report SHALL ghi con số đó thành một Finding kèm giá trị tính lại.
4. WHERE phân tích bổ sung cần đọc `data/raw/`, THE Review_Process SHALL chỉ mở tệp ở chế độ đọc.
