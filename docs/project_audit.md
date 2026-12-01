# FinGuard-AI — Báo cáo audit kỹ thuật

**Ngày kiểm tra 30/11/2026 · Phạm vi AI Engineer 1 · Deadline 3 ngày**

**Repo đã có dự báo dòng tiền ròng 7 ngày bằng hai baseline và backtest thực tế. MVP đánh giá một khoản thanh toán chưa chạy được từ đầu đến cuối.** Ba điểm chặn là đường huấn luyện GPU → artifact → suy luận CPU còn trống, số dư lịch sử không đối soát được theo thời gian, và chưa có engine tính rủi ro hay hợp đồng bàn giao cho AI Engineer 2. Có thể phát triển engine bằng baseline ngay ngày đầu trong khi xử lý nhánh XGBoost.

## 1. Kiến trúc và mức sẵn sàng

Mức trạng thái dưới đây áp dụng cho phạm vi ghi ở từng dòng. DONE nghĩa là có mã và bằng chứng kiểm thử, PARTIAL là mới đáp ứng một phần, PLACEHOLDER là hàm khung, MISSING là chưa tìm thấy thành phần, BROKEN là lỗi quan sát được. P0 chặn nghiệm thu, P1 nên xử lý nếu còn thời gian, P2 có thể để sau. REMOVE chỉ các công việc nên bỏ khỏi phạm vi ba ngày.

| Thành phần | Trạng thái | Căn cứ và tác động |
|---|---|---|
| Cấu trúc và đọc YAML | DONE cho việc nạp cấu hình | Các thư mục trong `docs/architecture.md` tách rõ dữ liệu, mô hình, dự báo và mô phỏng. `predictive_ai/config.py` dùng `safe_load`, kiểm tra kiểu mapping. Test đọc cả hai YAML đạt. Chưa kiểm tra miền giá trị. |
| Loader, validation, preprocessing dùng chung | PLACEHOLDER · P0 | Cả bốn hàm trong `predictive_ai/data/` đều ném `NotImplementedError`. Riêng script baseline đọc được Parquet trực tiếp và đã có hàm tổng hợp ngày. |
| Hai baseline và backtest mặc định | DONE | `models/baseline.py` tính tổng có dấu theo tài khoản/ngày, lấy cùng thứ tuần trước hoặc trung bình 4 tuần. `forecasting/cashflow.py` lọc lịch sử trước origin và tài khoản đủ 28 ngày. Test tính tay kiểm cả hai MAE, ngày trống và biên đủ lịch sử. |
| Dự báo trực tiếp cho tài khoản ít lịch sử | BROKEN · P0 khi tích hợp | `predict_baseline` chặn ID lạ và ngày ngoài horizon nhưng không tự kiểm tra eligibility. Với 20 ngày lịch sử 0…19, tài khoản không đủ điều kiện vẫn cho dự báo 12,5 do NumPy nhận chỉ số âm. Backtest mặc định đã lọc tài khoản trước khi gọi. |
| Feature engineering XGBoost | PLACEHOLDER · P0 | `features/engineering.py::build_features` chỉ có chữ ký. Các lag của baseline đã có trong mã riêng. |
| XGBoost, lưu và nạp mô hình | PLACEHOLDER · P0 | `models/training.py` có hai stub. `forecasting/cashflow.py::load_forecaster_for_cpu` cũng là stub. `artifacts/models/` chỉ có tệp giữ thư mục. |
| Chia tập và đánh giá | PARTIAL · P0 | Có rolling-origin và MAE cho baseline, JSON/CSV theo cửa sổ. Chưa có split train/validation/test cho XGBoost, đánh giá rủi ro hay quy tắc chọn mô hình. `evaluation.metrics` trong YAML rỗng. |
| Forecast Engine | PARTIAL · P0 | `forecast_cashflow` trả `account_id, date, forecast` bằng baseline. Chưa có đường dự báo dùng artifact XGBoost, thời điểm chốt số dư hay xử lý cold start cho caller. |
| Monte Carlo | PLACEHOLDER · P0 | `simulation/monte_carlo.py` có tham số dòng tiền, biến động, số dư và số tiền thanh toán. Chưa thực hiện phép tính nào. |
| Bàn giao AI Engineer 2 | MISSING · P0 | Không tìm thấy hợp đồng yêu cầu/phản hồi hoặc test xuyên suốt thanh toán → dự báo → xác suất. Chưa thể xác minh tính tương thích với hệ thống phía nhận. |
| Kiểm thử và công cụ | PARTIAL | Ruff và các test an toàn cho audit đạt. Một test xác nhận stub ném lỗi. Smoke test GPU có thể đạt cả khi XGBoost chuyển sang CPU. |
| Khả năng tái tạo môi trường | PARTIAL; tham chiếu trong lock BROKEN · P1 | Có seed và lock phiên bản. Dòng `packaging @ file:///home/conda/…` trong `requirements-lock.txt` trỏ tới thư mục build không tồn tại tại đây. |

**KISS/DRY.** Cấu trúc hiện tại đủ cho MVP, chưa cần thêm tầng dịch vụ. Khi triển khai preprocessing, chuyển hoặc tái sử dụng `aggregate_daily_cashflow` để có duy nhất một định nghĩa dòng tiền ngày. `verify_env.py` và test scaffold cùng viết một smoke test XGBoost nhưng cả hai chỉ kiểm dự đoán cuối cùng. Nên dùng chung một phép xác minh thiết bị thực. Các thư mục rỗng có vai trò lưu đầu ra hoặc thử nghiệm, chưa có căn cứ xóa module.

## 2. Môi trường và kiểm thử thực tế

Các phép kiểm tra dự án dùng `/home/thien/miniconda3/envs/finguard/bin/python` **3.11.18**. Shell mặc định trỏ tới `/home/thien/miniconda3/bin/python` **3.14.7**. Khi tái hiện kết quả, chọn Conda env trước khi chạy. Kiểm tra ở chế độ chỉ đọc với bytecode và cache kiểm thử tắt.

| Lệnh hoặc phép thử | Kết quả quan sát |
|---|---|
| `python -m pip check`; so phiên bản bằng `importlib.metadata` với `requirements.txt` | Không phát hiện xung đột dependency đã khai báo. Cả 13 gói trực tiếp thỏa ràng buộc, gồm XGBoost 3.2.0, NumPy 2.4.6, pandas 3.1.1, PyArrow 26.0.1, scikit-learn 1.9.1. |
| `nvidia-smi`, CUDA Driver API `cuInit(0)`, `xgboost.build_info()` | NVIDIA-SMI không kết nối được driver; CUDA trả mã 100 (không thấy thiết bị). XGBoost được build với CUDA 12.9. Audit không xác nhận được RTX 5070 Ti, VRAM hoặc khả năng train trên máy đích từ phiên này. |
| `Booster(device="cpu", base_score=0.5)` với DMatrix hai dòng, gọi `predict` | Thiết bị trong config là CPU, 0 vòng boost, kết quả [0.5, 0.5]. Xác minh runtime CPU. Việc nạp artifact đã train và so khớp dự đoán còn chờ artifact thật. |
| `python -m pytest -p no:cacheprovider -q -k 'not test_xgboost_gpu_train_and_cpu_inference_smoke'` | **4 passed, 1 deselected**. Test baseline dùng phép tra lịch sử trên fixture tính tay. Test bị loại gọi `XGBRegressor.fit()`; vì yêu cầu không train mới, cũng không chạy `verify_env.py` đầy đủ. |
| `ruff check --no-cache .` | **All checks passed**. Repo chưa đặt ngưỡng coverage. |
| PyArrow đọc schema; pandas quét các cột giao dịch, join tài khoản, đối soát theo giao dịch/ngày | Các kết quả định lượng ở mục 3. Chỉ đọc báo cáo baseline có sẵn trong `artifacts/metrics/`; không chạy script ghi đè artifact. |

## 3. Dữ liệu, chất lượng và rò rỉ thông tin

`transactions.parquet` có **1.670.033 bút toán, 27 cột**, khớp `generation_report.json` (dữ liệu tổng hợp, seed 42). Mỗi dòng có một `transaction_id` duy nhất. `timestamp` là chuỗi ISO không ghi múi giờ, parse được toàn bộ, từ 00:01:26 ngày 30/11/2025 đến 23:59:55 ngày 29/11/2026. `account_id`, `customer_id`, `currency` là chuỗi; `amount` có dấu và `balance_after_transaction` là double. Cả bảy trường trên không thiếu giá trị, hai trường tiền đều hữu hạn, mọi dòng dùng USD.

Đọc thực tế được 2.000 khách hàng, 5.857 tài khoản, 13.600 subscription, 650 khoản vay, 79 merchant từ năm CSV. Khóa đầu mỗi bảng duy nhất. Có giao dịch ở 3.355 tài khoản của 2.000 khách hàng; 2.502 tài khoản không có giao dịch. Tất cả giao dịch khớp tài khoản và chủ tài khoản, không có giao dịch trước ngày mở. Báo cáo sinh dữ liệu còn liệt kê cards, CSV giao dịch và categories ngoài bộ tệp hiện có. Baseline hiện chỉ cần Parquet. Schema có mô tả nghiệp vụ `label` và các cờ như `is_salary`; chưa có nhãn xác nhận gian lận hoặc quyết định chấp nhận/từ chối từng yêu cầu thanh toán.

**P0 — Chọn nguồn số dư cho mô phỏng.** Sắp theo tài khoản, thời gian, rồi ID để phá hòa. Có 152 dòng trùng thời điểm trong cùng tài khoản. Sau khi loại các cặp có thời điểm hòa ở một trong hai đầu, **1.264.574 / 1.666.450** cặp có `|số dư sau − số dư trước − amount| > 0,011 USD`. Ở mức ngày, **397.452 / 495.786** chênh lệch giữa hai số dư cuối ngày có giao dịch lệch khỏi tổng giao dịch của ngày sau theo cùng ngưỡng. Đối soát độc lập trên toàn kỳ cũng thấy **2.083 / 5.857** tài khoản lệch giữa `current_balance − initial_balance` và tổng `amount`. Chưa xác minh được nguyên nhân từ bộ sinh dữ liệu. Có thể dùng tổng giao dịch làm mục tiêu dự báo. Với mô phỏng trước thanh toán, cần nhận số dư đã xác nhận từ caller tại thời điểm quyết định và công bố giới hạn kiểm chứng bằng lịch sử.

**P0 — Ranh giới thời gian.** Baseline hiện lấy dữ liệu trước ngày dự báo, gộp giao dịch nội bộ theo từng tài khoản và giữ dấu tiền. Với XGBoost, chốt feature tại origin cho cả 7 ngày; mọi rolling/lag, chọn tài khoản và ước lượng sai số chỉ lấy phần quá khứ. Không đưa số dư sau giao dịch cần chấm, snapshot cuối kỳ `accounts.current_balance`, trạng thái khoản vay cuối kỳ hay các giao dịch thực tương lai vào đầu vào. Phân biệt ngày trống trong lịch sử quan sát với tài khoản chưa có lịch sử. Vì baseline là mô hình theo ngày, hợp đồng thanh toán trong ngày phải xác định khi nào bắt đầu tính dòng tiền tương lai để tránh tính lại các bút toán đã phản ánh trong số dư.

## 4. Đánh giá ML và logic tài chính

Số liệu **đã lưu** trong `artifacts/metrics/cashflow_baseline_summary.csv` và `cashflow_baseline_windows.csv` bao phủ 8 cửa sổ tuần từ 05/10 đến 29/11/2026, tổng 26.549 tài khoản-tuần trên mỗi phương pháp. Test hiện tại kiểm lại công thức trên fixture. Trong bảng, MAE 7 ngày được tính sau khi cộng 7 dự báo và 7 giá trị thực theo tài khoản.

| Phương pháp | MAE ngày (USD) | MAE tổng 7 ngày (USD) |
|---|---:|---:|
| Trung bình 4 tuần cùng thứ | 284,02 | 1.142,19 |
| Tuần trước cùng thứ | 291,29 | 1.512,97 |

Dùng trung bình 4 tuần làm mốc so sánh. MAE tuần của phương pháp này dao động từ 360,00 đến 2.394,33 USD, nên cần xem theo từng cửa sổ cùng với số gộp. Tám tuần trên đã được quan sát khi so baseline. Nếu dành các tuần cuối làm test XGBoost, cần ghi rõ lịch sử sử dụng và khóa trước quyết định chọn feature/model. MAE dòng tiền đo được trên dữ liệu tổng hợp; độ chính xác của quyết định trước thanh toán vẫn chưa được đo.

**Định nghĩa đề xuất để AI Engineer 2 duyệt.** Trừ số tiền đề nghị đúng một lần ở thời điểm quyết định. Với mỗi kịch bản, bắt đầu từ số dư sau khoản chi, cộng dồn dòng tiền tương lai trong 7 ngày; ghi nhận vi phạm nếu số dư ngay sau chi hoặc ở cuối bất kỳ ngày nào thấp hơn ngưỡng đã thống nhất. Dùng 0 USD để đo nguy cơ âm số dư, hoặc `−overdraft_limit` nếu sản phẩm xét vượt hạn mức. Hai biến cố cần được đặt tên rõ. Độ phân giải ngày chỉ đo rủi ro tại các mốc này. Lấy mẫu các đường sai số 7 ngày ngoài mẫu trên phần lịch sử dành cho hiệu chỉnh để giữ phụ thuộc giữa các ngày. Xác suất trả về là tỷ lệ kịch bản vi phạm theo các giả định đó; chưa có căn cứ gọi đây là xác suất ngân hàng từ chối.

## 5. Chất lượng mã, bảo mật và cấu hình

- **Tham số và lỗi đầu vào.** YAML có horizon 7, lịch sử 28, seed 42 và 1.000 kịch bản. Giá trị mặc định cũng nằm trong chữ ký hàm. Backtest nhận horizon tùy ý còn `predict_baseline` chặn cứng ở 7 ngày. MVP nên xác nhận horizon 7, lịch sử đủ cho số lag, origin hợp lệ và chính sách cho ID mới ngay ở biên gọi. `evaluate_predictions` kiểm shape nhưng cho NaN với tập rỗng; cần chặn metric không hữu hạn trước khi ghi JSON.
- **Độ đơn giản và lỗi vận hành.** Script baseline đọc path từ YAML nhưng tự thêm root vào `sys.path`, đọc Parquet ngoài loader và ghi CSV trước khi tạo thư mục đầu ra. Luồng hiện chạy với thư mục metrics có sẵn. Chuẩn hóa bước chuẩn bị thư mục và giữ một entry point khi thêm pipeline. Các interface chính có docstring/type hint, Ruff đạt.
- **Tái lập.** YAML có seed cho train/mô phỏng, dữ liệu có report và `source_commit.txt`. Baseline có fixture và artifact theo cửa sổ. Đối với XGBoost còn thiếu feature schema, mốc chia tập, phiên bản dữ liệu/model kèm artifact. Sửa tham chiếu cục bộ trong lock trước khi bàn giao máy khác. Cập nhật `AGENTS.md` vì hiện có cả ghi chú 4 test và 5 test thuộc hai thời điểm.
- **Bảo mật.** Đọc source thấy YAML dùng `safe_load`. CSV chứa tên, ngày sinh, IBAN; bảng giao dịch có tài khoản và đối tác. Dù là dữ liệu tổng hợp, log/API demo chỉ cần ID kỹ thuật và số liệu tổng hợp. `.gitignore` đã loại dữ liệu, artifact, cache, `.env*`. `git status` không nhận diện được Git repo trong workspace này, nên chưa xác minh tệp đã track hoặc lịch sử secret. Khi triển khai loader mô hình, dùng artifact XGBoost JSON/UBJ do pipeline tạo từ thư mục cấu hình.
- **REMOVE khỏi sprint:** Optuna tuning, dashboard, thiết kế thêm dịch vụ, dựng lại generator hoặc làm bộ phân loại gian lận. Luồng baseline không dùng chúng; mục tiêu ba ngày chỉ cần forecast và risk. **P2:** notebook trực quan, mở rộng horizon hoặc nhiều tiền tệ sau khi có dữ liệu và nhu cầu.

## 6. Roadmap ba ngày và tiêu chí nghiệm thu

Các việc dưới đây là đề xuất triển khai sau audit. AI Engineer 1 sở hữu pipeline, artifact và tính toán rủi ro. AI Engineer 2 có thể tích hợp bằng fixture ngay sau khi hai bên chốt giao diện.

| Ngày / mức | Việc, tệp cần tinh chỉnh | Phụ thuộc | Tiêu chí nghiệm thu |
|---|---|---|---|
| 1 · P0 · A | Chốt hợp đồng thanh toán và đường thời gian trong `docs/architecture.md`. Đầu vào gồm account, as-of, số dư trước chi, khoản chi, USD và ngưỡng. Đầu ra gồm ngày dự báo, 7 dòng tiền, xác suất, phiên bản phương pháp và trạng thái thiếu lịch sử. | Hai engineer thống nhất biên ngày, cách xử lý phần còn lại của ngày hiện tại và ngưỡng. | Hai bên dùng cùng fixture với kết quả tính tay; số dư gắn với thời điểm; có tình huống ngay sau trả đã âm. |
| 1 · P0 · B | Hoàn thiện phần cần dùng trong `data/{loader,validation,preprocessing}.py`; tái dùng phép tổng hợp từ `models/baseline.py`. | Có thể làm song song A. | Đọc được Parquet, thống kê khớp mục 3, từ chối ID trùng/tiền không hữu hạn, đối chiếu tổng ngày với giao dịch. Chặn lịch sử ngắn ở đường dự báo trực tiếp. |
| 1 · P0 · C | Xác minh máy train, sửa smoke check trong `scripts/verify_env.py` và `tests/test_scaffold.py`. | Máy đích có driver/GPU truy cập được. | Ghi nhận GPU và VRAM bằng driver. Trong lượt train được phép kế tiếp, booster thật báo `cuda`; fallback CPU không được tính đạt GPU. Nếu bị chặn, tiếp tục demo bằng baseline và ghi yêu cầu GPU chưa đạt. |
| 1–2 · P0 · D | Tạo đặc trưng trong `features/engineering.py` và cố định split thời gian trong cấu hình. Dùng lag cùng thứ, trung bình 4 tuần, thứ trong tuần, bước dự báo 1–7; dùng chung một regressor. | A, B | Khóa mốc train/validation/test; toàn bộ đích 7 ngày của một mẫu nằm trong split tương ứng. Thay dữ liệu sau origin không làm đổi feature. Baseline và XGBoost dùng cùng cohort và mốc. |
| 2 · P0 · E | Nối `models/{training,evaluation}.py`, `forecasting/cashflow.py`, YAML và script chạy. Lưu booster, danh sách feature có thứ tự, seed, split và phiên bản. | C, D | Chạy train GPU trên máy đích; nạp artifact trên CPU, trả đủ 7 giá trị hữu hạn; dự đoán trước/sau lưu khớp trong sai số định trước. Báo cáo hai MAE cạnh baseline trên cùng test. Nếu XGBoost kém, giữ baseline phục vụ demo và ghi kết quả thật. |
| 2 · P0 · F | Hiện thực `simulation/monte_carlo.py` bằng forecast và residual ngoài mẫu của baseline trước, cấu hình seed/số đường từ YAML. | A, B và residual lịch sử trước mốc test; độc lập với E. | Trả xác suất trong [0,1]; cùng seed lặp lại được; không biến động khớp tính tay; tăng tiền chi trên cùng đường mô phỏng không làm giảm xác suất; tiền chỉ trừ một lần. |
| 3 · P0 · G | Ghép forecast CPU với risk và caller của AI Engineer 2; thay các assertion chờ stub bằng test hành vi trong `tests/`. | A, E, F; có thể kiểm giao diện sớm bằng baseline. | Một yêu cầu hợp lệ chạy xuyên suốt trên CPU, có test tài khoản mới, thiếu số dư, khoản chi không hợp lệ và tình huống vi phạm ngày đầu. Bàn giao lệnh tái hiện, payload mẫu, báo cáo MAE và trạng thái GPU thực tế. |
| 3 · P1 · H | Sửa lock, thống nhất tài liệu chạy; báo thêm coverage tài khoản và kiểm tra độ tin cậy của risk. | B, F, G | Lock không còn đường dẫn build cục bộ; báo tỷ lệ đủ lịch sử. Nếu có số dư đầu kỳ tin cậy, so xác suất theo nhóm với tần suất vi phạm trên đường dòng tiền giữ lại, ghi rõ đây là kiểm tra kịch bản tổng hợp. |

**Điều kiện bàn giao.** Có thể demo baseline + mô phỏng sau A, B, F và một test tích hợp. Để nghiệm thu đủ yêu cầu XGBoost GPU cần thêm C, D, E và bằng chứng chạy CPU từ artifact thật. Kết luận về rủi ro vẫn phụ thuộc nguồn số dư, ngưỡng và độ phân giải thời gian đã thống nhất với phía thanh toán.
