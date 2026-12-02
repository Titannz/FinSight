# FinGuard-AI — Sửa lỗi nền tảng sau audit

**Ngày 30/11/2026 · Phạm vi AI Engineer 1.** Tài liệu này ghi các sửa lỗi P0 nền tảng theo `docs/project_audit.md`, kết quả kiểm tra thực tế và các điểm còn chặn. Lượt này không triển khai huấn luyện XGBoost, Monte Carlo hay loader/validation/preprocessing dùng chung.

## 1. Baseline: lịch sử không đủ

**Lỗi đã tái hiện trước khi sửa.**
- Dữ liệu chỉ có 20 ngày (giá trị 0…19) nhưng `predict_baseline` vẫn trả `[12.5, 8.5, …]`. Phép trừ lag `day - 28` cho chỉ số âm, NumPy lấy phần tử từ cuối mảng.
- Tài khoản có bút toán đầu tiên chỉ 7 ngày trước origin vẫn nhận dự báo `25.0`. Lý do: các ngày trước bút toán đầu tiên được điền 0 và bị coi như lịch sử đã quan sát.

**Cách sửa** (`predictive_ai/models/baseline.py`).
- Số ngày lịch sử của một tài khoản = số ngày từ bút toán đầu tiên tới `origin − 1`, tính cả hai đầu. Tài khoản chưa có bút toán nào trước origin có 0 ngày.
- Ngưỡng `required_history_days = max(min_history_days, 7 × số tuần lag)`. Với cấu hình hiện tại, ngưỡng là 28 cho cả hai cách, giống quy tắc cohort cũ.
- `predict_baseline` ném `InsufficientHistoryError` (lớp con của `ValueError`, thông điệp bắt đầu bằng `insufficient_history`) cho mọi tài khoản dưới ngưỡng, kể cả tài khoản chưa từng thấy. Thuộc tính `account_ids` và `required_days` cho biết tài khoản nào thiếu và thiếu so với ngưỡng nào. Không có fallback ngầm.
- Thêm một kiểm tra cuối: nếu chỉ số lag nằm ngoài lịch sử thì ném `RuntimeError`, không bao giờ wrap-around.
- `fit_baseline_forecaster` kiểm tra đủ cột, `date` là datetime ở mốc nửa đêm, không có NaT, giá trị hữu hạn, origin là một ngày lịch. Nếu không có dòng nào trước origin, hàm trả mô hình rỗng (không tài khoản nào đủ điều kiện) thay vì lỗi khó hiểu.
- Thứ tự thời gian: hàm chỉ dùng dòng có `date < origin`, và ngày dự báo phải nằm trong `[origin, origin + horizon)`. Thứ tự dòng đầu vào không ảnh hưởng kết quả vì phép tính dựa theo chỉ số ngày. Có test xác nhận xáo trộn dòng và thêm dòng tương lai không làm đổi dự báo.

**Horizon cấu hình được.** `fit_baseline_forecaster(..., horizon_days=7)` nhận thêm một tham số tùy chọn ở cuối. Bước `s` dùng cùng thứ trong (các) tuần quan sát gần nhất trước origin. Với `s` từ 0 đến 6, công thức trùng với công thức cũ. Với `s ≥ 7`, mẫu tuần được lặp lại, nên lag không bao giờ vượt `7 × số tuần lag` ngày. **Chỉ horizon 7 ngày đã được backtest.** Horizon dài hơn mới được kiểm tra về cơ chế bằng một test 14 ngày tính tay. Chưa có số liệu sai số nào cho 14 hoặc 30 ngày.

**Giữ nguyên kết quả backtest.** Sau khi sửa, chạy lại `python scripts/run_cashflow_baseline.py`. Ba tệp `artifacts/metrics/cashflow_baseline_{windows,summary}.csv` và `cashflow_baseline_report.json` **trùng từng byte** với bản sao lưu trước khi sửa (`cmp`). MAE gộp vẫn là 284,02 / 1.142,19 USD (trung bình 4 tuần) và 291,29 / 1.512,97 USD (tuần trước).

**Test mới** (`tests/test_baseline_history.py`).
- Lịch sử tài khoản 0, 7, 20, 27 ngày: chạy với cả hai cách, đều ra `insufficient_history`, ngưỡng báo là 28.
- Toàn bộ dữ liệu chỉ có 0, 7, 20, 27 ngày (ca tái hiện của audit): không còn wrap-around.
- Đúng 28 ngày (giá trị 1…28): trung bình 4 tuần cho `11,5 + s`, tuần trước cho `22 + s`, cả hai tính tay.

## 2. Tính toàn vẹn dữ liệu tài chính

Lệnh tái hiện: `python scripts/check_balance_integrity.py`. Script chỉ đọc `data/raw/` và ghi `artifacts/metrics/balance_integrity_report.json`. Checksum MD5 của 8 tệp trong `data/raw/` trùng trước và sau toàn bộ lượt làm việc.

**Ý nghĩa dấu của `amount`: nhất quán.**
- `ach_credit` (lương) dương 100%.
- `ach_debit`, `atm_withdrawal`, ba loại `card_payment*` và `fee` âm 100%.
- Không có `amount = 0`. Mọi dòng dùng USD, `fx_rate = 1`, `foreign_fee = 0`.
- `internal_transfer`: 13.869 dòng âm và 13.869 dòng dương ghép đủ 13.869 cặp. Mỗi cặp cùng khách hàng, cùng timestamp, số tiền đối nhau, khác tài khoản.

Kết luận: dùng tổng `amount` có dấu làm dòng tiền ròng theo tài khoản là hợp lệ. Chuyển khoản nội bộ là dòng tiền thật ở cấp tài khoản và triệt tiêu ở cấp khách hàng.

**Nguyên nhân chính của độ lệch số dư: thứ tự dòng.** Đây là kết luận từ bằng chứng, chưa được xác nhận từ bộ sinh dữ liệu.
- Nối chuỗi `balance_after_transaction` theo timestamp: 1.265.995 / 1.670.033 dòng lệch quá 0,011 USD. Số này khác nhẹ với số của audit vì cách đếm khác: ở đây dòng đầu tiên được nối với `initial_balance` và các timestamp trùng không bị loại.
- Nối theo **thứ tự dòng vật lý trong tệp Parquet**: chỉ còn 56.407 dòng lệch, và **tất cả đều là `fee`**. Mọi dòng không phải phí khớp `số dư trước + amount` với sai lệch tối đa 0,01 USD (làm tròn cent).
- Trong tệp, 563.463 cặp dòng liền kề bị đảo thời gian. 563.455 cặp nằm trong cùng một ngày. 8 cặp còn lại là phí ghi lúc khoảng 00:00–00:05 ngày hôm sau. Chỉ 1.350 / 3.355 tài khoản có thứ tự trong tệp trùng thứ tự thời gian.
- Dòng đầu mỗi tài khoản khớp `initial_balance + amount` ở 100% tài khoản. `accounts.current_balance` khớp `balance_after_transaction` của dòng cuối (theo thứ tự tệp) trong 0,005 USD ở mọi tài khoản. 2.502 tài khoản không có giao dịch có `current_balance = initial_balance`.
- Tỷ lệ lệch theo timestamp tập trung ở `checking` (76,5%) và `business_checking` (3,3%). `savings` và `money_market` là 0%.

Diễn giải: số dư dường như được tính theo thứ tự sinh dòng, còn giờ trong ngày được gán độc lập.

Hệ quả cho dự báo: tổng theo ngày không phụ thuộc thứ tự trong ngày. Vì vậy **dòng tiền ròng ngày từ `amount` không bị ảnh hưởng bởi lỗi này**, ngoại trừ 8 dòng phí sát nửa đêm có thể thuộc ngày trước theo chuỗi số dư.

**Bất thường còn lại, chưa rõ nguyên nhân.**
- 56.407 / 92.019 dòng `fee` (tổng −1.007.974,33 USD, khoảng 0,76% tổng chi 131.999.539,05 USD) có `amount` âm nhưng số dư không đổi.
- Quan sát: mọi phí không được trừ đều rơi vào lúc số dư trước phí cộng `overdraft_limit` không đủ trả phí. Ngược lại, 31.694 phí ở tình huống đó vẫn được trừ. Vì vậy đây không phải một quy tắc giải thích được hoàn toàn.
- Tỷ lệ không trừ khác nhau theo loại phí: phí NSF của Netflix, Spotify, Amazon Prime, Disney+ gần 100%, `OVERDRAFT FEE` 30,5%.
- Không có bằng chứng để chọn giữa hai cách hiểu: "phí được miễn hoặc đảo" hay "số dư bị ghi thiếu". Dữ liệu thô giữ nguyên.

Sau khi loại các phí này, chênh lệch `current − initial − tổng amount đã áp dụng` ở cấp tài khoản tối đa 0,85 USD (≤ 0,0044 USD mỗi giao dịch). Mức này khớp với việc làm tròn cent từng dòng trong khi `current_balance` không làm tròn. Còn 1.932 tài khoản vượt ngưỡng 0,011 USD, không tài khoản nào vượt 1 USD.

**Quyết định áp dụng.**
- Dự báo vẫn dùng mọi `amount` có dấu, kể cả các phí trên. Lựa chọn này thận trọng hơn (dòng tiền thấp hơn) và không giả định nguyên nhân. Ảnh hưởng của nó lên MAE chưa được đo.
- Không dựng lại số dư hiện tại từ `balance_after_transaction` hay `current_balance`.
- Số dư được nhận như đầu vào tường minh `confirmed_current_balance` do caller xác nhận.

## 3. Hợp đồng đề xuất cho AI Engineer 2 (`0.1-proposed`)

Đã triển khai thành `predictive_ai.forecasting.cashflow.forecast_balance_projection` để hai bên thử bằng fixture. **Hợp đồng chưa được AI Engineer 2 duyệt.** Hàm này mới, các hàm dùng chung hiện có giữ nguyên chữ ký.

**Đầu vào**

| Trường | Kiểu | Quy tắc |
|---|---|---|
| `account_id` | str | Khóa dự báo. Mô hình dự báo theo tài khoản. Cấp khách hàng (`customer_id`) chưa hỗ trợ vì cần gộp tài khoản và triệt tiêu chuyển khoản nội bộ. |
| `currency` | str | Chỉ nhận `"USD"`, đúng tiền tệ của dataset. Giá trị khác → `ValueError`. |
| `as_of_date` | ngày ISO | Ngày cuối cùng đã chốt sổ. Chỉ dùng lịch sử `date ≤ as_of_date`. |
| `confirmed_current_balance` | float USD | Số dư cuối ngày `as_of_date` do caller xác nhận, phải hữu hạn. Không suy ra từ dữ liệu lịch sử. |
| `purchase_amount` | float USD | Số dương, hữu hạn, trừ đúng một lần. |
| `purchase_date` | ngày ISO | Phải thuộc `as_of_date + 1 … as_of_date + horizon_days`. Tiền được trừ đầu ngày đó, trước dòng tiền của ngày. |
| `horizon_days` | int | Mặc định 7. Giá trị khác chạy được nhưng `horizon_validated = false`. |

Tham số mô hình (`method`, `min_history_days`, `mean_weeks`) lấy mặc định theo `configs/model.yaml`.

**Đầu ra** (dict JSON-serializable, tiền làm tròn tới cent)

| Trường | Ý nghĩa |
|---|---|
| `contract_version`, `method` | `0.1-proposed`, `mean_4_same_weekday` |
| `status` | `ok` hoặc `insufficient_history` |
| `account_id`, `currency`, `as_of_date`, `forecast_start_date`, `horizon_days`, `horizon_validated` | Lặp lại đầu vào và mốc thời gian |
| `observed_history_days`, `required_history_days` | Lịch sử quan sát được và ngưỡng (28) |
| `confirmed_current_balance`, `purchase_amount`, `purchase_date` | Lặp lại đầu vào |
| `daily[]` | Mỗi ngày gồm `date`, `net_cashflow_forecast`, `projected_balance_before_purchase`, `projected_balance_after_purchase` (số dư cuối ngày) |
| `balance_at_purchase_before`, `balance_at_purchase_after` | Số dư đầu ngày mua, trước và ngay sau khi trừ tiền |
| `end_balance_before_purchase`, `end_balance_after_purchase` | Số dư cuối horizon |
| `min_balance_after_purchase` | Nhỏ nhất giữa số dư ngay sau khi trừ và các số dư cuối ngày sau đó |

Khi `status = insufficient_history`: `daily = []` và mọi trường số dư dự báo là `null`. Đầu vào sai (tiền tệ, số tiền, ngày mua ngoài horizon) ném `ValueError` thay vì trả status.

**Ví dụ chạy trên dữ liệu thật.** Số dư 1.000 USD và khoản mua 300 USD là giá trị minh họa, không phải số dư thật. Tài khoản `A00000001`, `as_of_date = 2026-11-22`, ngày mua 2026-11-24.

| Ngày | Dòng tiền dự báo | Trước mua | Sau mua |
|---|---:|---:|---:|
| 23/11 | −129,09 | 870,91 | 870,91 |
| 24/11 | 239,74 | 1.110,65 | 810,65 |
| 25/11 | −32,29 | 1.078,37 | 778,37 |
| 26/11 | −4,50 | 1.073,87 | 773,87 |
| 27/11 | −15,04 | 1.058,83 | 758,83 |
| 28/11 | −23,19 | 1.035,64 | 735,64 |
| 29/11 | −44,47 | 991,18 | 691,18 |

Số dư ngay sau khi mua là 570,91 USD, cũng là `min_balance_after_purchase`. Bảy dự báo trùng với dự báo của backtest cửa sổ 8 cho cùng tài khoản. Tài khoản `A00000753` (bút toán đầu ngày 27/10/2026) có 27 ngày lịch sử nên trả `insufficient_history`.

**Cần AI Engineer 2 quyết định.**
1. Số dư caller có là số dư cuối ngày đã chốt hay số dư trong ngày? Nếu là số dư trong ngày, các bút toán còn lại của ngày hiện tại sẽ bị bỏ qua hoặc tính trùng.
2. Ngưỡng vi phạm là 0 USD hay `−overdraft_limit`?
3. Cần thêm cấp khách hàng không?
4. Trường đầu ra nào bắt buộc ở phía nhận?

## 4. GPU

| Kiểm tra | Kết quả |
|---|---|
| `nvidia-smi` | Driver 595.99.02, CUDA 13.2, **NVIDIA GeForce RTX 5070 Ti**, 16.303 MiB VRAM (689 MiB đang dùng bởi desktop) |
| Driver API trong env `finguard` | `cuInit(0) = 0`, `cuDeviceGetCount = 1` |
| `xgboost.build_info()` | XGBoost 3.2.0, `USE_CUDA = True`, CUDA 12.9 |
| Fit `XGBRegressor(device="cuda")`, đọc `save_config()` | Booster báo `device = cuda:0`, không có cảnh báo fallback |
| `tests/test_scaffold.py::test_xgboost_gpu_train_and_cpu_inference_smoke` | PASSED, chạy với `-W error::UserWarning` |
| `python scripts/verify_env.py` | Thành công |

Phiên audit trước không thấy GPU; phiên này thấy. Không cài lại CUDA, driver hay dependency. Lưu ý: smoke test hiện có không tự assert thiết bị, nên vẫn có thể đạt khi fallback CPU. Bằng chứng GPU ở đây đến từ phép kiểm tra cấu hình booster chạy riêng.

## 5. Kiểm tra (env `finguard`, Python 3.11.18)

| Lệnh | Kết quả |
|---|---|
| `python -m pytest -rA -W error::UserWarning` | **29 passed**, 0 skipped, 0 deselected, 0,80 giây |
| `ruff check .` | All checks passed |
| `python -m pip check` | No broken requirements found |
| `python scripts/run_cashflow_baseline.py` | Artifact baseline trùng từng byte với bản trước sửa |
| `python scripts/check_balance_integrity.py` | Ghi báo cáo, khoảng 3 giây |

Không có test nào bị bỏ qua.

## 6. Tệp đã sửa

- `predictive_ai/models/baseline.py`:
  - Thêm `InsufficientHistoryError`, `STATUS_OK`, `STATUS_INSUFFICIENT_HISTORY`.
  - Thêm kiểm tra đầu vào, số ngày lịch sử theo tài khoản và ngưỡng `required_history_days`.
  - Thêm `horizon_days` (tùy chọn, mặc định 7) và chặn wrap-around.
- `predictive_ai/forecasting/cashflow.py`: backtest truyền `horizon_days` vào `fit`. Thêm `forecast_balance_projection` cùng các hằng `DATASET_CURRENCY`, `CONTRACT_VERSION`, `VALIDATED_HORIZON_DAYS`.
- `tests/test_baseline_history.py` (mới): 24 test.
- `scripts/check_balance_integrity.py` (mới).
- `docs/foundation_fixes.md` (mới), `AGENTS.md` (cập nhật lệnh đã xác minh).
- Sinh lại: `artifacts/metrics/cashflow_baseline_*` (nội dung không đổi). Mới: `artifacts/metrics/balance_integrity_report.json`.

**Thay đổi hành vi cần biết.** Chữ ký các hàm cũ không đổi.
- `predict_baseline` trước đây ném `KeyError` với tài khoản chưa thấy và trả dự báo sai cho tài khoản thiếu lịch sử. Nay cả hai trường hợp ném `InsufficientHistoryError`.
- `fit_baseline_forecaster` nay từ chối dữ liệu ngày không hợp lệ.

Bản sao lưu trước khi sửa nằm ở `/tmp/finguard_backup_1796019492`, vì workspace không phải Git repo.

## 7. Việc còn chặn

1. Hợp đồng ở mục 3 chưa được AI Engineer 2 duyệt, còn bốn câu hỏi mở.
2. Nguyên nhân 56.407 dòng phí không làm đổi số dư chưa được xác minh với bộ sinh dữ liệu.
3. Horizon khác 7 ngày chưa được đánh giá. Không có số liệu sai số cho 30 ngày.
4. Smoke test GPU nên assert `device` của booster để fallback CPU không được tính là đạt (audit mục 6-C). Lượt này chỉ chạy, không sửa.
5. Ngoài phạm vi lượt này, vẫn là hàm khung:
   - `data/{loader,validation,preprocessing}.py`, `features/engineering.py`, `models/training.py`
   - `load_forecaster_for_cpu`, `simulation/monte_carlo.py`
6. Chưa sửa:
   - `evaluate_predictions` trả NaN với tập rỗng.
   - `requirements-lock.txt` dòng 74 vẫn trỏ `packaging @ file:///home/conda/...`.
7. Workspace không phải Git repo, chưa thể commit hay xem diff theo lịch sử.
