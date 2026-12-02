# FinSight — Bàn giao AI 1 (dữ liệu, dự báo dòng tiền, rủi ro thiếu hụt)

Đây là tài liệu bàn giao duy nhất của AI 1. Mọi phiên cập nhật tại đây. Cập nhật lần cuối: 02/12/2026.

## 1. Cách dùng

Khi người dùng nói "làm tiếp phần AI 1":

1. Đọc `AGENTS.md`, tài liệu này, rồi docs ở mục 13.
2. Xác minh trạng thái thật: `git status` (staged và unstaged), `python -m pytest -q -ra`, `ruff check .`, các tệp trong `artifacts/`. Nếu repo đã tiến xa hơn tài liệu, cập nhật tài liệu trước.
3. Làm mốc kế tiếp ở mục 12. Không làm lại phần đã xong.
4. Cuối phiên cập nhật mục 5, 11 và 12.

## 2. Sản phẩm và vai trò

- **FinSight** là trợ lý hỗ trợ quyết định trước thanh toán. Câu hỏi cần trả lời: "Nếu tôi chi khoản này hôm nay, số dư 7 ngày tới thay đổi thế nào và khả năng thiếu tiền tăng bao nhiêu?"
- Repo: <https://github.com/Titannz/FinSight.git>. Thư mục local là `~/Projects/FinGuard-AI`, Conda env là `finguard`. Giữ nguyên cả hai tên.
- Team có 2 AI và 1 Software Engineer. Phân công chi tiết của AI 2 và Software Engineer chưa được cung cấp.
- **AI 1** phụ trách dữ liệu, dự báo dòng tiền theo tài khoản, chiếu số dư và định lượng rủi ro thiếu hụt. AI 2 và backend gọi kết quả của AI 1 để so sánh phương án và giải thích cho người dùng.
- **Ngoài phạm vi AI 1:** UI, API server, điều phối agent.
- **Không làm chống lừa đảo:** cột `label` là mô tả giao dịch (tên merchant, loại phí), không phải nhãn gian lận.

## 3. Quy ước bài toán

- Đứng ở **cuối ngày D** (`as_of_date`), chỉ dùng dữ liệu đến hết D để dự báo dòng tiền ròng **từng ngày D+1…D+7**, đơn vị USD.
- Dòng tiền ròng của một ngày là tổng `amount` có dấu: tiền vào dương, tiền ra âm.
- Tổng 7 ngày bằng tổng 7 giá trị ngày. Trong đầu ra, tổng được cộng từ các giá trị đã làm tròn tới cent.
- Mô hình dự báo trực tiếp từng ngày, không chia đều tổng tuần.
- **Metric chính:** MAE của tổng 7 ngày. Với mỗi cặp tài khoản–tuần, cộng 7 dự báo và 7 giá trị thực, lấy sai số tuyệt đối, rồi lấy trung bình trên các cặp. Có báo kèm MAE theo ngày.
- **Điều kiện dự báo:** tài khoản có ít nhất 28 ngày quan sát trước D+1, tính từ bút toán đầu tiên. Dưới ngưỡng thì trả `insufficient_history`. Ngày không có giao dịch trong khoảng đã quan sát có giá trị 0. Trước bút toán đầu tiên không có dòng nào. Tài khoản chưa từng giao dịch không đủ điều kiện.
- **Khoản chi giả định** bị trừ đúng một lần, ngay sau khi D kết thúc và trước dòng tiền của D+1. Đây là khoản bổ sung, chưa có trong dòng tiền dự báo. Team chưa chốt quy ước nào khác.
- **Biến cố rủi ro:** số dư cuối ngày < 0 USD ở ít nhất một ngày trong D+1…D+7. "Âm ngay sau khi trả" được báo riêng. Hạn mức thấu chi chưa được dùng.

## 4. Luồng dữ liệu

```
data/raw/transactions.parquet (1.670.033 bút toán, chỉ đọc)
  ├─ amount có dấu ──► data/processed/daily_cashflow.parquet    (1.152.848 tài khoản–ngày)
  │                      └─► data/features/cashflow_features.parquet (1.053.682 dòng, 12 feature)
  └─ balance_after_transaction, theo thứ tự dòng trong file
       + accounts.csv/initial_balance ──► data/processed/daily_balances.parquet
                                           (số dư cuối ngày point-in-time + balance_reconciled)

features ─► XGBoost (GPU) ─► artifacts/models/cashflow_forecaster/{model.ubj, metadata.json}
validation errors ─► artifacts/models/cashflow_forecaster/residual_pool.parquet
assess_payment_risk(account_id, D, payment, balance?) ─► dict JSON (contract 0.2-proposed)
```

**Hai đại lượng tách riêng.**
- *Dòng tiền ròng* là tổng `amount`. Đây là target dự báo.
- *Số dư cuối ngày ghi nhận* (`recorded_eod_balance`) là `balance_after_transaction` của dòng ghi sổ sau cùng trong số các dòng có ngày ≤ D, theo thứ tự dòng trong file. Không lấy theo thứ tự `timestamp`. Không bao giờ dùng snapshot sau D.
- `ledger_eod_balance = initial_balance + cộng dồn amount`.
- `balance_reconciled` là True khi hai giá trị lệch nhau không quá 1 USD.

Số đo trên dữ liệu thật (`feature_pipeline_report.json`, khối `balances`):
- 619.962 / 1.152.848 tài khoản–ngày (53,8%) khớp.
- Ngày khớp lệch tối đa 0,49 USD (làm tròn cent). Ngày không khớp lệch ít nhất 8,01 USD, trung vị 229,71 USD.
- Có 1.544 / 3.355 tài khoản khớp trong mọi ngày. Phần còn lại lệch từ dòng phí đầu tiên không làm đổi số dư (56.407 dòng, xem `docs/foundation_fixes.md`), và 8 ngày có dòng của ngày hôm sau được ghi trước.
- Ở cuối dữ liệu, `recorded_eod_balance` khớp `accounts.current_balance` trong 0,005 USD.
- **Thiên lệch:** tỷ lệ ngày cuối ngày âm là 6,97% ở các ngày khớp và 75,42% ở các ngày không khớp. Tài khoản đối soát được là nhóm an toàn hơn nhiều.

**Không trừ hai lần.** Phí vẫn nằm trong `amount` và trong dự báo. Khoản chi giả định chỉ trừ trong kịch bản `with_payment`. Số dư không bao giờ được dựng lại từ trường balance khi trường đó không khớp.

## 5. Trạng thái đã xác minh

| Hạng mục | Trạng thái | Bằng chứng |
|---|---|---|
| Loader `load_transactions`, `load_reference_table` | DONE | `data/loader.py`, test |
| Panel dòng tiền ngày | DONE | `data/preprocessing.py::preprocess_transactions`, tổng khớp raw |
| Bảng số dư cuối ngày point-in-time | DONE | `preprocessing.py::build_daily_balances`, `tests/test_payment_risk.py` |
| 12 feature, dự báo trực tiếp 7 bước | DONE | `features/engineering.py` |
| Split theo thời gian, nhãn 7 ngày không vượt split | DONE | `_check_split` trong script train, `test_real_split_windows_do_not_cross` |
| Hai baseline | DONE | `models/baseline.py`, artifact baseline không đổi |
| XGBoost train GPU, chọn trên validation | DONE | `models/training.py`, `scripts/train_cashflow_model.py`, booster báo `cuda:0` |
| Lưu artifact và nạp CPU khớp dự báo | DONE | `load_forecaster_for_cpu`, chênh 0,0 trên 93.219 dòng |
| Monte Carlo lấy mẫu lại vector sai số 7 ngày | DONE | `simulation/monte_carlo.py` |
| Hiệu chỉnh xác suất trên holdout | DONE | mục 7, `payment_risk_reliability.csv` |
| Hàm công khai `assess_payment_risk` và demo | DONE (hợp đồng `0.2-proposed`, chưa được AI 2 duyệt) | `forecasting/cashflow.py`, `scripts/demo_payment_risk.py` |
| `forecast_balance_projection` (hợp đồng 0.1, chỉ baseline) | Giữ nguyên để không đổi interface | dùng `assess_payment_risk` cho luồng mới |
| `validate_transactions_schema` | SCAFFOLD, không nằm trên luồng | kiểm tra đầu vào nằm trong `preprocess_transactions` |
| Xuất bản GitHub | DONE | PR #1 (README) và PR #2 (code AI 1) đã merge vào `main` ngày 01/12/2026. `data/` và `artifacts/` không lên Git |
| Ngày trả trong 7 ngày (`payment_date`, A1-2) | DONE, chờ review | `assess_payment_risk(payment_date=...)`, `simulate_cashflow_paths(payment_day_index=...)`, nhánh `feature/ai1-payment-date` |
| Fixture JSON từ engine thật cho J-5 | DONE | `tests/fixtures/ok_full.json`, `ok_full_payment_date.json`, `scripts/export_contract_fixtures.py` |

## 6. Kết quả dự báo (chạy 30/11/2026)

**Chọn mô hình chỉ trên validation.**
- Validation gồm 4 tuần, origin 05/10–26/10/2026, 13.232 cặp tài khoản–tuần.
- Train gồm 40 origin thứ Hai, ngày mục tiêu đến 04/10/2026, 867.839 dòng.
- Đã thử 6 cấu hình XGBoost: `learning_rate` 0,05, `subsample` 0,8, `colsample_bytree` 0,9, `min_child_weight` 50, seed 42. Early stopping theo MAE tổng 7 ngày trên validation, tối đa 3.000 vòng, dừng sau 100 vòng không cải thiện.

| objective | max_depth | vòng | MAE ngày | MAE 7 ngày |
|---|---:|---:|---:|---:|
| `reg:squarederror` | 6 | 302 | 191,31 | 588,36 |
| **`reg:squarederror`** | **8** | **147** | **185,60** | **582,76** |
| `reg:pseudohubererror` | 6 | 433 | 154,97 | 771,88 |
| `reg:pseudohubererror` | 8 | 603 | 154,86 | 763,65 |
| `reg:absoluteerror` | 6 | 91 | 152,47 | 792,27 |
| `reg:absoluteerror` | 8 | 146 | 151,49 | 785,22 |

**Kết quả trên validation:** XGBoost 582,76 USD, trung bình 4 tuần 1.072,21 USD, tuần trước 1.399,41 USD. **Phương pháp mặc định là `xgboost`.** Mô hình dùng 13 feature: 12 feature đã có cộng `horizon`.

**Holdout:** 4 tuần, origin 02/11–23/11/2026, cùng 13.317 cặp, cùng actual và cùng cohort ≥ 28 ngày cho cả ba phương pháp. Script dừng nếu các cặp lệch nhau.

| Phương pháp | Cặp | MAE ngày | **MAE 7 ngày** | Trung vị \|sai số 7 ngày\| | P90 |
|---|---:|---:|---:|---:|---:|
| `xgboost` | 13.317 | 200,52 | **427,04** | 74,67 | 995,21 |
| `mean_4_same_weekday` | 13.317 | 291,07 | 1.211,73 | 261,47 | 3.686,10 |
| `last_week_same_weekday` | 13.317 | 306,89 | 1.625,80 | 460,60 | 4.653,87 |

MAE 7 ngày theo từng tuần holdout:

| Ngày bắt đầu tuần | Cặp | xgboost | mean 4 tuần | tuần trước |
|---|---:|---:|---:|---:|
| 02/11 | 3.327 | 435,11 | 1.474,61 | 2.563,12 |
| 09/11 | 3.327 | 333,56 | 615,98 | 1.082,21 |
| 16/11 | 3.329 | 102,44 | 360,00 | 421,75 |
| 23/11 | 3.334 | 836,38 | 2.394,33 | 2.435,13 |

**Lưu ý về tính độc lập của holdout.**
- Số 1.142,19 USD trước đây là MAE của baseline 4 tuần trên **26.549 cặp của cả 8 tuần**. Trên đúng 4 tuần holdout, con số tính lại là **1.211,73 USD**.
- 4 tuần holdout **đã xuất hiện** khi so hai baseline trước đó, nên đây không phải test độc lập (`holdout_independent: false`). Dataset kết thúc 29/11/2026.
- Trong phiên này, lần chạy đầu dùng early stopping theo MAE ngày và **có in kết quả holdout**: XGBoost 797,75 USD. Sau đó tôi đổi early stopping sang metric chính (MAE 7 ngày) cho khớp tiêu chí chọn, và validation giảm từ 764,34 xuống 582,76 USD. Lựa chọn này dựa trên validation, nhưng holdout không còn "chưa từng xem" với người chạy.
- Chênh lệch giữa XGBoost và baseline xuất hiện ở cả 4 tuần.

**Chẩn đoán theo thứ của ngày D** (validation, 22 origin từ 05/10 đến 26/10, MAE 7 ngày):
- XGBoost từ 482,24 USD (thứ Sáu) đến 599,49 USD (thứ Ba).
- Trung bình 4 tuần từ 854,69 USD đến 1.132,95 USD.

Model chỉ được train và chấm chính thức với D là Chủ nhật. Trường `evaluation_flags.as_of_weekday_evaluated` cho biết điều này.

**Artifact.**
- Train trên `cuda:0`. Nạp lại trên CPU (`device=cpu`) cho dự báo trùng tuyệt đối với model CPU trong bộ nhớ trên 93.219 dòng holdout (chênh 0,0).
- So với dự báo trên GPU, chênh tối đa 0,00098 USD (float32).
- Model được dùng là model train trên tập train, không refit thêm validation. Nhờ vậy sai số validation vẫn là sai số ngoài mẫu cho kho sai số rủi ro.

## 7. Kết quả rủi ro (holdout, 1.000 mô phỏng)

**Cách mô phỏng.**
- Sai số của mỗi phương pháp là vector 7 ngày `actual − forecast` trên 4 tuần validation (13.232 vector, kết thúc 01/11/2026). Kho sai số này có trước holdout. Không dùng sai số của chính kỳ đang chấm.
- Các vector được chia theo 10 decile của `rolling_std_28` tại origin. Mỗi tài khoản được rút mẫu có hoàn lại cả vector, trong đúng decile của nó.
- Hai kịch bản dùng **cùng** các đường mô phỏng.
- Seed của mỗi cửa sổ đánh giá là 42 + chỉ số cửa sổ. API mặc định seed 42.

**Cohort.** Gồm 13.317 cặp holdout. Có 6.139 cặp có số dư đầu kỳ (cuối D) khớp. Bị loại 7.178 cặp vì số dư đầu kỳ không khớp. Nhãn là số dư cuối ngày ghi nhận < 0 ở ít nhất một ngày. Nhãn này trùng 100% với nhãn tính từ số dư đầu kỳ cộng `amount` thực tế. Tỷ lệ nền (climatology) lấy từ validation: 0,0349 trên 6.154 cửa sổ.

| Phương pháp | Nhóm | Cửa sổ | Tỷ lệ thực tế | P dự báo TB | Brier mô phỏng | Brier dự báo điểm 0/1 | Brier tỷ lệ nền |
|---|---|---:|---:|---:|---:|---:|---:|
| xgboost | tất cả | 6.139 | 0,0270 | 0,0281 | **0,0019** | 0,0026 | 0,0264 |
| xgboost | đầu kỳ ≥ 0 | 6.015 | 0,0070 | 0,0081 | **0,0020** | 0,0027 | 0,0077 |
| xgboost | đầu kỳ < 0 | 124 | 1,0000 | 0,9983 | 0,0000 | 0,0000 | 0,9313 |
| mean 4 tuần | tất cả | 6.139 | 0,0270 | 0,0284 | 0,0029 | 0,0050 | 0,0264 |
| tuần trước | tất cả | 6.139 | 0,0270 | 0,0291 | 0,0044 | 0,0060 | 0,0264 |

**Độ tin cậy theo khoảng xác suất (xgboost).**

| Khoảng P | Số cửa sổ | P dự báo TB | Tỷ lệ thực tế |
|---|---:|---:|---:|
| [0; 0,05] | 5.892 | 0,0003 | 0,0002 |
| (0,05; 0,2] | 51 | 0,127 | 0,059 |
| (0,2; 0,5] | 37 | 0,317 | 0,216 |
| (0,5; 0,8] | 13 | 0,627 | 0,615 |
| (0,8; 0,95] | 8 | 0,893 | 1,000 |
| (0,95; 1] | 138 | 0,997 | 1,000 |

Các khoảng giữa có ít mẫu và nghiêng về dự báo cao hơn thực tế. Chi tiết của cả ba phương pháp nằm trong `artifacts/metrics/payment_risk_reliability.csv`.

**Kịch bản có khoản chi** là phản thực tế: không có nhãn thật, chỉ kiểm tra tính nhất quán.
- Với khoản chi 0, 250 và 1.000 USD, xác suất trung bình lần lượt là 0,0281; 0,0301; 0,0360.
- Xác suất không giảm khi khoản chi tăng, đúng trên mọi cửa sổ.
- Tỷ lệ cửa sổ có xác suất tăng so với khoản chi 0: 3,57% với 250 USD và 5,28% với 1.000 USD.

## 8. Hợp đồng gọi hàm (`0.2-proposed`, chờ SE chốt J-4 trước khi nâng lên `0.2`)

```python
from predictive_ai.forecasting.cashflow import assess_payment_risk, load_risk_context

ctx = load_risk_context()  # nạp một lần: panel, số dư, model CPU, kho sai số
result = assess_payment_risk(
    "A00000181", "2026-11-29", 500.0,  # account_id, as_of_date (D), payment USD
    current_balance=None,               # số dư cuối D đã xác nhận; None = tra dataset
    context=ctx,                        # bỏ qua thì dùng default_risk_context() có cache
    method=None,                        # None = default_method ("xgboost") trong artifact
    payment_date=None,                  # None = trừ ngay sau D; hoặc một ngày D+1..D+7
)
```

**Đầu vào.**
- `payment_amount` hữu hạn, ≥ 0.
- `current_balance` nếu truyền thì phải hữu hạn.
- `payment_date` (tùy chọn) là một ngày lịch trong D+1…D+7; ngoài khoảng đó hàm ném `ValueError`. Xem phần "Ngày trả trong 7 ngày" bên dưới.
- `as_of_date` là một ngày lịch, không muộn hơn ngày cuối có dữ liệu.
- `method` thuộc `xgboost`, `mean_4_same_weekday`, `last_week_same_weekday`.
- Trước khi có đủ nhãn để chọn mô hình, hàm trả `artifact_unavailable` và `forecast = null` cho XGBoost hoặc phương pháp mặc định. Nếu caller chọn đích danh một baseline, hàm vẫn dự báo từ lịch sử. Khi kho sai số chưa sẵn sàng, kết quả không có xác suất rủi ro. Ngày cutoff tính đến hết ngày D, bao gồm chính ngày đó.
- Yêu cầu sai sẽ ném `ValueError`. Hạn chế về dữ liệu được báo qua `status`.

**Nguồn số dư.**
- Nếu caller truyền `current_balance`: `source = "caller"`. Đây là đường dùng trong sản phẩm.
- Nếu không truyền: chỉ dùng `recorded_eod_balance` của chính ngày D khi `balance_reconciled`, với `source = "dataset_reconciled_eod"`.
- Ngược lại: `status = "balance_unavailable"`, kèm lý do `balance_not_reconciled`, `no_balance_record` hoặc `no_balance_table`. Dự báo dòng tiền vẫn được trả.
- Không điền số dư giả. Không lấy số dư cuối dataset cho một D trong quá khứ.

**Trạng thái.**
- `ok`
- `insufficient_history`, với lý do `insufficient_history` hoặc `no_transaction_history`. Không có giá trị dự báo.
- `balance_unavailable`

**Đầu ra.** Dict JSON hợp lệ, `json.dumps(..., allow_nan=False)` chạy được. Tiền làm tròn tới cent, xác suất làm tròn tới 4 chữ số. Giá trị thiếu là `null`.

| Trường | Nội dung |
|---|---|
| `contract_version`, `status`, `reasons[{code, message}]` | |
| `account_id`, `currency` (`USD`), `as_of_date`, `forecast_dates[7]` | |
| `payment.amount_usd`, `payment.timing`, `payment.date`, `payment.days_observed_from_payment_date` | Số tiền, cách trừ, ngày trừ, số ngày dự báo tính từ ngày trừ (gồm ngày trừ) |
| `forecast.method`, `daily_net_cashflow_usd[7]`, `total_7d_net_cashflow_usd`, `observed_history_days`, `required_history_days` | |
| `opening_balance.value_usd`, `.source`, `.negative` | |
| `scenarios.no_payment` / `.with_payment` | Xem dòng tiếp theo |
| `balance_after_decision_usd`, `negative_immediately_after_decision` | Số dư ngay sau quyết định (cuối ngày D) |
| `balance_at_payment_time_usd`, `negative_at_payment_time`, `prob_negative_at_payment_time` | Số dư ngay sau khi trừ tiền (dự báo điểm) và xác suất âm tại thời điểm đó. Với `no_payment`: cùng thời điểm, không trừ |
| `projected_eod_balance_usd[7]`, `projected_any_eod_negative` | Đường số dư theo dự báo điểm |
| `prob_any_eod_negative_7d` | Xác suất có ít nhất một ngày cuối ngày âm |
| `eod_balance_p05/p50/p95_usd[7]`, `min_eod_balance_7d_p05/p50/p95_usd` | Phân vị từ mô phỏng |
| `risk_change.prob_any_eod_negative_7d_increase_pp` | Mức tăng rủi ro, theo điểm phần trăm |
| `simulation.*` | Số mô phỏng, seed, nguồn sai số, khoảng ngày, decile, số vector trong decile |
| `evaluation_flags.*` | `horizon_validated`, `as_of_weekday_evaluated`, `forecast_out_of_sample` (D ≥ 01/11/2026 với XGBoost hoặc phương pháp mặc định), `risk_residuals_precede_as_of` (D ≥ 01/11/2026) |

**Đầu ra thực tế của `python scripts/demo_payment_risk.py`** (D = 29/11/2026, khoản chi 500 USD):

- `A00000181`: `status = ok`, số dư đầu kỳ 1.284,81 USD từ `dataset_reconciled_eod`.
  - Dự báo `[29,17, −7,40, −3,35, −1,10, 0,18, −0,38, 1,24]`, tổng 7 ngày 18,36 USD.
  - **Không chi:** số dư sau quyết định 1.284,81. Đường dự báo điểm 1.313,98 → 1.303,17. Xác suất âm 0,0. P05 của số dư thấp nhất là 493,59 USD.
  - **Chi 500 USD:** số dư sau quyết định 784,81. Đường dự báo điểm 813,98 → 803,17, không ngày nào âm. Xác suất âm 0,063. P05 của số dư thấp nhất là −6,41 USD.
  - Rủi ro tăng **6,3 điểm phần trăm**. Kho sai số: decile 0, 1.249 vector.
- `A00001058`: `status = insufficient_history`, có 2 ngày lịch sử trên 28 ngày cần.
- `A00000001`: `status = balance_unavailable` (`balance_not_reconciled`). Vẫn có dự báo 7 ngày, tổng −391,65 USD.

**Ngày trả trong 7 ngày (`payment_date`, A1-2, 02/12/2026).**
- Khoản chi bị trừ đúng một lần, ở đầu ngày `payment_date`, trước dòng tiền của ngày đó. Bỏ trống thì kết quả giống hệt trước: trừ ngay sau khi D kết thúc, tức đầu ngày D+1.
- Hai kịch bản vẫn dùng cùng các đường mô phỏng. Ngoài 3 trường `*_at_payment_time`, khối `no_payment` không đổi theo ngày trả.
- `balance_after_decision_usd` và `negative_immediately_after_decision` giữ nghĩa cũ (ngay sau cuối ngày D). Khi hoãn, `with_payment` chưa bị trừ ở thời điểm đó, nên tín hiệu "âm ngay sau khi trả" (J-2) là `negative_at_payment_time` và `prob_negative_at_payment_time`. Khi không hoãn, hai cặp trường trùng nhau.
- **Khi so sánh ngày trả:** biến cố chỉ đo đến D+7. Trả càng muộn thì càng ít ngày sau khi trả được quan sát, nên xác suất không bao giờ tăng khi hoãn. Không chọn ngày chỉ vì xác suất thấp hơn; xem `days_observed_from_payment_date`.

Ví dụ J-5 (`A00000181`, D = 29/11/2026, 500 USD, engine thật, xác suất khi không chi là 0,0):

| Ngày trả | Số ngày quan sát | P(có ngày cuối ngày âm) | Tăng (điểm %) | P(âm ngay sau khi trả) |
|---|---:|---:|---:|---:|
| 30/11 (mặc định) | 7 | 0,063 | 6,3 | 0,000 |
| 01/12 | 6 | 0,063 | 6,3 | 0,000 |
| 02/12 | 5 | 0,063 | 6,3 | 0,000 |
| 03/12 | 4 | 0,063 | 6,3 | 0,053 |
| 04/12 | 3 | 0,046 | 4,6 | 0,063 |
| 05/12 | 2 | 0,003 | 0,3 | 0,046 |
| 06/12 | 1 | 0,003 | 0,3 | 0,003 |

**Fixture từ engine thật.** `tests/fixtures/ok_full.json` (J-5) và `tests/fixtures/ok_full_payment_date.json` (J-5, trả 03/12/2026), tạo bằng `python scripts/export_contract_fixtures.py`. Khi máy có dữ liệu và model, `test_real_fixtures_match_engine` so lại từng tệp với engine.

**Kiểm chứng J-5 với code AI 2** (nhánh `feature/ai2-multi-agent` @ `211846c`, gọi `decision_ai.chat.handle_payment_risk("user_01", "chi 500 USD")` với engine thật, 02/12/2026):
- Output engine trùng `ok_full.json`. Mảng biểu đồ và xác suất trong widget trùng mảng của engine.
- Khuyến nghị `caution` (tăng 6,3 điểm phần trăm, ngưỡng tạm 2/10/10). Tìm kiếm counterfactual gọi engine 18 lần, ra khoản tối đa 481,46 USD (tăng 0,6 điểm phần trăm, `proceed`).

**Ví dụ có số dư do caller cung cấp:**

```
python scripts/demo_payment_risk.py --account-id A00000001 --as-of 2026-11-22 --amount 300 --balance 1000
```

Kết quả: `ok`, dự báo tổng +695,01 USD (tuần có lương). Xác suất âm là 0,123 khi không chi và 0,148 khi chi 300 USD, tăng 2,5 điểm phần trăm.

## 9. Lệnh tái lập (env `finguard`, từ thư mục gốc)

**Thiết lập từ một bản clone mới (Linux, Python 3.11).** Lấy mã nguồn từ repo:

```bash
git clone https://github.com/Titannz/FinSight.git
cd FinSight
conda create -n finguard python=3.11 -y
conda activate finguard
python -m pip install -r requirements.txt -c requirements-lock.txt
```

Xin bản sao thư mục `data/raw/` của AI 1 qua kênh nội bộ của team. Đặt `AI1_RAW_DIR` thành đường dẫn đến thư mục đã nhận (chứa trực tiếp `transactions.parquet` và `accounts.csv`). Từ gốc bản clone, chép dữ liệu và đối chiếu đủ tám tệp với bộ dùng để đánh giá:

```bash
mkdir -p data/raw
cp -R "${AI1_RAW_DIR:?Hãy đặt đường dẫn tới thư mục raw đã nhận}/." data/raw/
sha256sum --check docs/ai1-raw.sha256
```

Khi cả tám tệp báo `OK`, chạy các lệnh bên dưới. Hai lệnh đầu tạo dữ liệu đã xử lý, mô hình và kho sai số mà demo cần.

```
python scripts/build_features.py          # panel, feature, số dư cuối ngày; khoảng 4,4 giây
python scripts/train_cashflow_model.py    # train GPU, chọn, chấm holdout, lưu model, rủi ro; khoảng 35 giây
python scripts/demo_payment_risk.py       # 3 trường hợp demo; khoảng 1 giây
python scripts/export_contract_fixtures.py  # ghi lại tests/fixtures/ok_full*.json từ engine thật
python scripts/run_cashflow_baseline.py   # backtest baseline 8 tuần (artifact không đổi)
python scripts/check_balance_integrity.py
python scripts/verify_env.py
python -m pip check && python -m pytest -q -ra && ruff check .
```

`train_cashflow_model.py` cho kết quả lặp lại: chạy hai lần liên tiếp, mọi metric, lựa chọn và kết quả rủi ro trùng nhau, chỉ thời gian chạy khác. Script tự chuyển sang CPU nếu không thấy CUDA (`cuda_fallback_to_cpu` trong metadata).

## 10. Artifact

| Đường dẫn | Nội dung |
|---|---|
| `data/processed/daily_cashflow.parquet`, `daily_balances.parquet` | Panel dòng tiền và số dư cuối ngày |
| `data/features/cashflow_features.parquet` | Feature kèm cột `split` |
| `artifacts/models/cashflow_forecaster/model.ubj` | Booster XGBoost 3.2.0 |
| `artifacts/models/cashflow_forecaster/metadata.json` | Thứ tự feature, tham số, thiết bị, `serving`, sha256 của feature, `source_commit` |
| `artifacts/models/cashflow_forecaster/residual_pool.parquet` | Vector sai số validation của ba phương pháp |
| `artifacts/metrics/cashflow_model_report.json` | Báo cáo đầy đủ |
| `artifacts/metrics/cashflow_model_{candidates,comparison}.csv`, `payment_risk_reliability.csv` | Bảng kết quả |

Tất cả nằm trong thư mục đã bị `.gitignore` loại khỏi commit. Máy khác phải chạy lại lệnh ở mục 9.

## 11. Hạn chế và điều bên tích hợp cần biết

- **Dữ liệu tổng hợp.** Chưa có test độc lập (mục 6).
- **Số dư dataset chỉ dùng được cho khoảng 46% tài khoản**: 1.544 / 3.355 ở ngày cuối dữ liệu. Các tài khoản còn lại cần caller truyền số dư.
- **Hiệu chỉnh rủi ro chỉ đo trên cohort số dư khớp,** là nhóm an toàn hơn. Độ tin cậy với tài khoản hay thấu chi chưa được kiểm chứng.
- Kho sai số theo decile còn thô. Decile thấp nhất vẫn có đuôi dày, nên tài khoản ít biến động vẫn có thể nhận P05 xa trung vị (ví dụ `A00000181`).
- XGBoost chỉ được train và chấm với D là Chủ nhật. Các thứ khác mới có chẩn đoán trên validation.
- Mô hình được train đến ngày mục tiêu 04/10/2026, chưa refit thêm validation. Quá trình chọn mô hình dùng nhãn đến 01/11/2026, nên mô hình này chỉ phục vụ từ cuối ngày đó.
- Khoản chi giả định phải là khoản mới. Nếu caller đưa vào một khoản định kỳ mà mô hình đã học (ví dụ tiền nhà), khoản đó sẽ bị tính hai lần.
- Biến cố tính theo ngưỡng 0 USD và độ phân giải ngày. Chưa dùng `overdraft_limit`. Chưa xét các bút toán còn lại trong ngày D sau thời điểm quyết định.
- Chỉ USD, cấp tài khoản, horizon 7 ngày. Phí được giữ trong `amount`.
- Bộ dữ liệu nguồn được bàn giao riêng trong team. Mục 9 hướng dẫn kiểm tra phiên bản đã nhận.
- Với `payment_date`, rủi ro chỉ đo đến D+7: không đo được hậu quả sau D+7 của khoản trả muộn (mục 8).

## 12. Nhật ký và mốc kế tiếp

| Ngày | Nội dung | Người cập nhật |
|---|---|---|
| 30/11/2026 | Tạo tài liệu bàn giao. 51 test đạt | Kiro |
| 30/11/2026 | Thêm bảng số dư point-in-time; train XGBoost GPU và chọn trên validation; so trên holdout; lưu và nạp CPU; Monte Carlo và hiệu chỉnh; viết `assess_payment_risk` và demo; 83 test đạt | Kiro |
| 02/12/2026 | A1-2: thêm `payment_date`; xuất fixture J-5 từ engine thật; chạy J-5 với code AI 2; ghi xác nhận J-1 đến J-3 của AI 1 lên PR; 110 test đạt | Kiro |

**Việc AI 1.** AI 2 đã phản hồi J-1 đến J-4 trong `docs/ai2-contract-response.md` (PR #4). AI 1 xác nhận J-1 đến J-3 vì engine đã chạy đúng như vậy; J-4 chờ Software Engineer.

| ID | Việc | Trạng thái |
|---|---|---|
| A1-1 | Áp dụng quyết định về ngưỡng, thời điểm trừ tiền, nguồn số dư và trường bắt buộc vào hợp đồng, giữ tương thích ngược | CHỜ SE (J-4). J-1 đến J-3 không cần sửa engine. Nâng `RISK_CONTRACT_VERSION` lên `0.2` khi SE chốt J-4 |
| A1-2 | Cho phép ngày trả tiền nằm trong 7 ngày dự báo | DONE, chờ review (nhánh `feature/ai1-payment-date`) |
| A1-3 | Đo hiệu chỉnh rủi ro trên tài khoản rủi ro cao; cân nhắc refit train + validation và origin mọi thứ trong tuần | TODO |
| A1-4 | Xuất 3 tệp JSON mẫu (3 trạng thái) cho AI 2 và SE | MỘT PHẦN: `ok_full.json`, `ok_full_payment_date.json` từ engine thật; fixture các trạng thái khác AI 2 đã có |

**Mốc kế tiếp:** SE chốt J-4, rồi AI 1 nâng hợp đồng lên `0.2`; team duyệt ba ngưỡng 2/10/10; AI 2 dùng `payment_date` cho A2-6.

## 13. Kết quả kiểm tra lần này (30/11/2026, Python 3.11.18, env `finguard`)

| Lệnh | Kết quả |
|---|---|
| `python -m pytest -q -ra` (02/12/2026, nhánh `feature/ai1-payment-date`) | **110 passed**, 0 failed, 0 skipped; `ruff check .` đạt |
| Kiểm tra chéo A1-2 (02/12/2026) | Cố ý bỏ qua ngày trả, rút mẫu mới theo ngày trả, lấy số dư sau dòng tiền của ngày trả: mỗi lỗi làm test báo đỏ. Sau khi khôi phục, 110/110 đạt |
| `python -m pytest -q -ra` | **83 passed**, 0 failed, 0 skipped |
| `ruff check .` | All checks passed |
| `python -m pip check` | No broken requirements found |
| `python scripts/verify_env.py` | Thành công |
| Kiểm tra chéo bộ test | Cố ý chèn lỗi vào code: trừ khoản chi hai lần, rút mẫu mới cho kịch bản có chi, lấy số dư cuối dataset, lấy dòng cuối theo `timestamp`. Mỗi lỗi làm ít nhất một test báo đỏ. Sau khi khôi phục, 83/83 đạt |
| Raw data | MD5 của 8 tệp trong `data/raw/` không đổi |
| Bản clone sạch của nhánh PR, làm theo mục 9 | Chép dữ liệu local, `sha256sum --check` đạt 8/8. Đều thành công: `verify_env.py`, `build_features.py` (4,4 giây), `train_cashflow_model.py` (35,0 giây), `demo_payment_risk.py`, `run_cashflow_baseline.py`, `check_balance_integrity.py`, `pip check`, `pytest` (83 passed), `ruff`. Metric, feature, JSON demo và artifact baseline trùng với bản gốc. **Chưa chạy:** tạo env Conda mới và cài gói thật. Chỉ chạy `pip install -r requirements.txt -c requirements-lock.txt --dry-run` trong env `finguard`: không có gói nào cần cài. Chưa thử trên máy không có GPU |

Lần trước có 51 test đạt. Lượt này thêm 32 test trong `tests/test_payment_risk.py`. Trong `tests/test_scaffold.py`, ba kiểm tra hàm khung đã được triển khai bị bỏ, và smoke test GPU giờ assert `cuda` khi có GPU.

Tài liệu liên quan: `docs/foundation_fixes.md` (toàn vẹn số dư, hợp đồng 0.1), `docs/feature_engineering.md` (feature, split), `docs/project_audit.md`, `docs/architecture.md`.


### Kiểm tra từ bản clone sạch ngày 01/12/2026

Đã cài dependency thực sự vào môi trường Python 3.11 trống bằng
`python -m pip install -r requirements.txt -c requirements-lock.txt`. Bản clone nhận bản sao
`data/raw/` của AI 1 và `sha256sum -c docs/ai1-raw.sha256` khớp cả tám tệp.

- `python scripts/build_features.py` và `python scripts/train_cashflow_model.py` tạo lại panel, đặc trưng, booster và kho sai số. Phiên này dùng CPU dự phòng. Sau khi nạp lại booster, dự báo khớp trên 93.219 dòng holdout.
- `python -m pytest -q -ra` đạt 94 test, bỏ qua một test cần CUDA. `ruff check .` và `python -m pip check` đều đạt. `python scripts/verify_env.py` báo thiết bị train là CPU.
- `python scripts/demo_payment_risk.py` in JSON hợp lệ cho ba trường hợp mẫu. Gọi riêng ngày 11/10/2026 trả `artifact_unavailable` vì việc chọn mô hình sử dụng dữ liệu đến hết 01/11/2026.
