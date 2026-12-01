# FinGuard-AI — Data Preprocessing và Feature Engineering cho XGBoost

**Ngày 30/11/2026 · AI Engineer 1.** Bước này tạo panel dòng tiền ngày, bảng feature dự báo trực tiếp 7 bước và kế hoạch chia tập theo thời gian. **Chưa train XGBoost.** Mọi số liệu dưới đây lấy từ lần chạy thật `python scripts/build_features.py` trong env `finguard` (Python 3.11.18). Báo cáo máy đọc được nằm ở `artifacts/metrics/feature_pipeline_report.json`.

## 1. Lệnh chạy lại

```
python scripts/build_features.py      # panel + features + kiểm tra, khoảng 3,4 giây
python -m pytest tests/test_feature_engineering.py
```

| Đầu ra | Nội dung | Kích thước |
|---|---|---:|
| `data/processed/daily_cashflow.parquet` | Panel ngày: `account_id, date, daily_net_cashflow, n_transactions` | 1.152.848 dòng, 3,26 MB |
| `data/features/cashflow_features.parquet` | Feature, target và `split` | 1.053.682 dòng × 19 cột, 21,3 MB |
| `artifacts/metrics/feature_pipeline_report.json` | Thống kê, kiểm tra, thời gian | — |

Cả hai Parquet nằm trong thư mục đã được `.gitignore` loại khỏi commit.

## 2. Preprocessing (`predictive_ai/data/loader.py`, `preprocessing.py`)

- `load_transactions(path, columns)` chỉ đọc 6 cột: `transaction_id, account_id, timestamp, amount, currency, transaction_type`. **Không đọc cột số dư nào.** `transaction_type` chỉ dùng để thống kê phí trong báo cáo.
- `preprocess_transactions` kiểm tra đầu vào và dừng với lỗi nếu gặp: thiếu cột, `account_id` rỗng, `amount` không hữu hạn, tiền tệ khác USD, `transaction_id` trùng, hoặc timestamp sai định dạng `%Y-%m-%dT%H:%M:%S`.
- Target `daily_net_cashflow` là tổng `amount` có dấu theo `account_id` và ngày lịch, đơn vị USD. Phép cộng dùng lại `aggregate_daily_cashflow`, hàm mà baseline đang dùng. Hàm này được chuyển sang `preprocessing.py` và `models/baseline.py` import lại cùng tên, nên chỉ còn một định nghĩa dòng tiền ngày.
- Mỗi tài khoản có một dòng cho mọi ngày từ **ngày giao dịch đầu tiên** đến ngày cuối của dữ liệu (29/11/2026). Ngày không giao dịch nhận 0, **không có dòng nào trước giao dịch đầu tiên**. Tài khoản chưa từng giao dịch (2.502 tài khoản) không xuất hiện trong panel.

**Kết quả trên dữ liệu thật**

| Chỉ số | Giá trị |
|---|---:|
| Giao dịch / tài khoản có giao dịch | 1.670.033 / 3.355 |
| Dòng panel | 1.152.848 |
| Ngày có giao dịch / ngày điền 0 | 499.141 / 653.707 (56,7%) |
| Tổng `n_transactions` | 1.670.033 (khớp số giao dịch) |
| Tổng `amount` thô / tổng target | 7.887.722,83 / 7.887.722,83 USD |
| Lệch lớn nhất của tổng theo tài khoản | 2,9·10⁻¹¹ USD (sai số dấu phẩy động) |
| Tài khoản có dòng trước giao dịch đầu tiên | 0 |
| Tài khoản không kết thúc ở 29/11/2026 | 0 |

**Hạn chế về phí.**
- Panel giữ toàn bộ **92.019 dòng phí, tổng −1.620.279,72 USD**.
- Theo `docs/foundation_fixes.md`, 56.407 dòng phí trong số đó (−1.007.974,33 USD) không làm đổi `balance_after_transaction`. Nguyên nhân chưa xác minh.
- Target vì vậy có thể âm hơn dòng tiền thực đã ghi sổ, ở các ngày tài khoản bị tính phí thấu chi hoặc NSF.
- Ảnh hưởng lên sai số mô hình chưa được đo. Baseline và XGBoost dùng cùng target nên phép so sánh vẫn công bằng.

## 3. Feature (`predictive_ai/features/engineering.py`)

**Dự báo trực tiếp nhiều bước.** Mỗi dòng là một bộ (tài khoản, origin O, horizon h = 1…7), với ngày mục tiêu T = O + h − 1. Mọi feature được chốt tại O, chỉ từ lịch sử của chính tài khoản đó **trước O**. Không đưa giá trị thực tương lai hay dự báo của bước trước vào làm feature (không đệ quy).

| Feature | Công thức | Ghi chú |
|---|---|---|
| `day_of_week`, `day_of_month`, `is_weekend` | Lịch của T (0 = thứ Hai; T7/CN = 1) | Biết trước, không phải leakage |
| `lag_1` | y[O − 1], giống nhau cho mọi h | Ngày quan sát gần nhất. Với h ≥ 2, y[T − 1] là ngày tương lai nên không dùng |
| `lag_7`, `lag_14`, `lag_28` | y[T − k] | Cùng thứ với T. Luôn trước O vì k ≥ 7 ≥ h. `lag_7` trùng dự báo "tuần trước cùng thứ" của baseline |
| `rolling_mean_{7,14,28}` | Trung bình y[O − w … O − 1] | Giống nhau cho mọi h |
| `rolling_std_{7,28}` | Độ lệch chuẩn mẫu (ddof = 1), cùng cửa sổ | Giống nhau cho mọi h |

- **Cột không phải feature:** `account_id, origin, horizon, target_date` là khóa, `history_days` là siêu dữ liệu, `daily_net_cashflow` là target, `split` là nhãn tập.
- **Đề xuất cho bước train:** thêm `horizon` vào tập feature của XGBoost. Một regressor dùng chung cho 7 bước, trong khi khoảng cách từ `lag_1` và các rolling đến T thay đổi theo h. Lượt này giữ đúng danh sách 12 feature đã yêu cầu.
- **Chặn horizon gây leakage:** nếu `horizon_days > 7`, `build_features` ném lỗi vì `lag_7` sẽ đọc ngày từ O trở đi.
- **Lịch sử tối thiểu:** mặc định chỉ giữ tài khoản có ≥ 28 ngày quan sát trước O, cùng quy tắc cohort với baseline. Khi đó mọi feature đều được định nghĩa. Với `drop_insufficient=False`, tài khoản thiếu lịch sử vẫn được giữ và các feature cần ngày trước giao dịch đầu tiên là NaN, không bao giờ là 0. Chỉ số ngoài lịch sử trả NaN, không wrap-around.
- **Origin:** theo tuần (`origin_step_days: 7`), cửa sổ cuối kết thúc 29/11/2026. Có 48 origin từ 29/12/2025 đến 23/11/2026, đều là thứ Hai. Số tài khoản mỗi origin từ 1.922 đến 3.334.

**Kết quả bảng feature:** 1.053.682 dòng, **0 ô NaN** trong 12 feature, 0 target NaN, không có cột chứa "balance".

| Cột | Trung bình | Độ lệch chuẩn | Min | Max |
|---|---:|---:|---:|---:|
| `lag_1` | −3,17 | 922,31 | −9.259,33 | 27.614,45 |
| `lag_7` | 7,85 | 904,68 | −43.761,76 | 36.984,54 |
| `lag_14` | 6,74 | 905,29 | −43.761,76 | 36.984,54 |
| `lag_28` | 4,56 | 908,25 | −43.761,76 | 36.984,54 |
| `rolling_mean_7` | 7,85 | 317,06 | −6.375,76 | 4.586,46 |
| `rolling_mean_14` | 7,29 | 189,56 | −3.324,63 | 2.958,17 |
| `rolling_mean_28` | 6,19 | 91,87 | −1.511,18 | 2.024,59 |
| `rolling_std_7` | 378,40 | 833,30 | 0,00 | 16.485,87 |
| `rolling_std_28` | 592,45 | 701,24 | 0,00 | 8.873,10 |
| `daily_net_cashflow` (target) | 8,74 | 902,59 | −43.761,76 | 36.984,54 |

Target có đuôi rất dày: độ lệch chuẩn khoảng 900 USD trong khi trung bình khoảng 9 USD. Khi train nên báo cả MAE và phân vị sai số, không chỉ RMSE.

## 4. Chia tập theo thời gian và backtest cuốn chiếu (`predictive_ai/models/evaluation.py`)

| Tập | Origin | Ngày mục tiêu | Số origin | Dòng |
|---|---|---|---:|---:|
| train | 29/12/2025 – 28/09/2026 | 29/12/2025 – 04/10/2026 | 40 | 867.839 |
| validation | 05/10 – 26/10/2026 (baseline cửa sổ 1–4) | 05/10 – 01/11/2026 | 4 | 92.624 |
| holdout | 02/11 – 23/11/2026 (baseline cửa sổ 5–8) | 02/11 – 29/11/2026 | 4 | 93.219 |

- `make_split_plan` tạo 8 cửa sổ 7 ngày không chồng lấn, kết thúc ở ngày cuối dữ liệu. Train chỉ gồm dòng có ngày mục tiêu trước origin validation đầu tiên.
- `rolling_backtest_folds` tạo các fold cửa sổ mở rộng. Với mỗi origin đánh giá O, fold train trên mọi dòng có `target_date < O` (nhãn đã biết tại O) và đánh giá 7 horizon của O.
- **Quy trình đề xuất:**
  1. Chọn feature và siêu tham số bằng các fold validation.
  2. Khóa cấu hình.
  3. Chạy holdout đúng một lần, mỗi cửa sổ huấn luyện lại trên dữ liệu trước nó.
- **Holdout không phải test độc lập** (`holdout_independent: false` trong `configs/model.yaml`). Cả 8 tuần đã được xem khi so hai baseline và chọn "trung bình 4 tuần" làm mốc. Holdout vẫn chưa được XGBoost dùng, nên chỉ độc lập với việc chọn cấu hình XGBoost.
  - Khi so sánh, báo cả hai baseline trên holdout, không chỉ baseline đã chọn.
  - Nêu rõ thiên lệch chọn mô hình nghiêng về phía baseline.
  - Dataset kết thúc 29/11/2026 nên không còn tuần nào chưa bị xem. Một test độc lập thật cần dữ liệu sau ngày này.

**Bằng chứng so sánh công bằng với baseline** (kiểm tra trên dữ liệu thật):
- Ngày đầu 8 cửa sổ trùng với `backtest_cashflow_baseline`.
- Số tài khoản mỗi cửa sổ trùng: 3.301, 3.303, 3.306, 3.322, 3.327, 3.327, 3.329, 3.334.
- Ghép theo tài khoản và ngày: không có dòng nào chỉ xuất hiện ở một phía. Target lệch actual của baseline tối đa 0,0. `lag_7` lệch dự báo "tuần trước cùng thứ" tối đa 0,0.
- Leakage trên dữ liệu thật: tính lại feature ở origin 02/11/2026 chỉ từ panel có `date < 02/11/2026` cho kết quả giống hệt.

## 5. Kiểm thử

`tests/test_feature_engineering.py` có 22 test:

| Nhóm | Test |
|---|---|
| Data leakage | Đổi hoặc xóa mọi ngày từ O trở đi chỉ làm đổi target. Với h ≥ 2, `lag_1` và rolling cố định tại O − 1. Cột balance trong đầu vào bị bỏ qua. Horizon > 7 bị từ chối |
| Lag và rolling | Tính tay chuỗi 1…60 cho h = 1 và h = 3. Đối chiếu mọi dòng với tham chiếu `shift`/`rolling` độc lập của pandas trên 4 tài khoản ngẫu nhiên |
| Thiếu lịch sử | Lịch sử 0, 7, 20, 27, 28 ngày: dưới 28 ngày bị loại. Khi giữ lại, feature thiếu là NaN, không phải 0. Cohort trùng `eligible_accounts` của baseline |
| Tổng dòng tiền | Tổng theo tài khoản, tổng chung và số giao dịch khớp dữ liệu thô, kể cả dòng phí. Ngày điền 0 có giá trị 0. Dữ liệu đầu vào sai bị từ chối |
| Độc lập giữa tài khoản | Thêm, đổi giá trị hoặc lùi ngày bắt đầu của tài khoản khác không làm đổi feature của A |
| Split | Các khối không chồng lấn. Fold chỉ train trên nhãn đã biết và cửa sổ train mở rộng dần |

Để kiểm tra chính bộ test, tôi cố ý cho rolling mean đọc cả ngày O. Kết quả: 4 test đỏ, trong đó có test leakage. Sau khi khôi phục code, 22/22 đạt lại.

**Kiểm tra toàn repo**

| Lệnh | Kết quả |
|---|---|
| `python -m pytest -rA -W error` | **51 passed** (29 cũ + 22 mới), 0 skipped, 0,99 giây, gồm cả smoke test GPU |
| `ruff check .` | All checks passed |
| `python -m pip check` | No broken requirements found |
| `python scripts/run_cashflow_baseline.py` | 3 artifact baseline trùng từng byte với bản trước thay đổi |
| `md5sum` 8 tệp `data/raw/` | Trùng trước và sau |

## 6. Thời gian xử lý (toàn bộ dataset)

| Bước | Giây |
|---|---:|
| Đọc Parquet (6 cột) | 0,05 |
| Preprocessing (kiểm tra + panel) | 0,70 |
| Feature + split | 0,42 |
| Ghi Parquet | 0,26 |
| Kiểm tra (gồm chạy lại backtest baseline) | 1,79 |
| **Tổng trong script / wall clock** | **3,22 / 3,42** |

Bộ nhớ đỉnh: 1,41 GB RSS.

## 7. Lỗi gặp khi phát triển (đã sửa)

- `Timestamp.dayofweek` phát `Pandas4Warning` trong pandas 3.1.1. Đã chuyển sang `day_of_week`.
- Một test giả định datetime đơn vị ns, trong khi pandas 3 dùng µs. Đã sửa thành so sánh `Timedelta`.
- Một test fixture gọi `.round` trên `float` Python. Đã sửa.

## 8. Hạn chế và việc tiếp theo

1. Origin theo tuần luôn là thứ Hai, nên `lag_1` luôn là Chủ nhật và mô hình chỉ học từ một kiểu origin. Có thể đặt `origin_step_days: 1` để có khoảng 7 lần số mẫu train, nhưng validation và holdout vẫn phải giữ origin thứ Hai để khớp baseline. Lựa chọn này chưa được đánh giá.
2. Khi train, nên cân nhắc thêm `horizon` vào feature, như đề xuất ở mục 3.
3. 56.407 dòng phí không làm đổi số dư vẫn chưa rõ nguyên nhân (mục 2).
4. Chưa có test độc lập thật (mục 4).
5. Vẫn là hàm khung: `validation.validate_transactions_schema`, `loader.load_reference_table`, `models/training.py`, `simulation/monte_carlo.py`. Kiểm tra đầu vào hiện nằm trong `preprocess_transactions`.
