# FinSight AI — Multi-Agent Financial Decision Guardian

> **Trạng thái GitHub (30/11/2026):** nhánh `main` hiện chỉ có tệp README. Code của AI 1 đã chạy được trên máy của AI 1 nhưng **chưa được push**. Bản clone mới chưa chạy được các lệnh bên dưới cho tới khi phần code đó lên `main` (xem [Tiến độ](#tiến-độ-và-kết-quả)).

## FinSight làm gì?

> *"Nếu tôi chi 500 USD hôm nay, trong 7 ngày tới tài khoản có nguy cơ thiếu tiền không?"*

FinSight trả lời câu hỏi đó **trước khi** tiền rời tài khoản:

```
Lịch sử giao dịch đến hết hôm nay (ngày D)
  → dự báo dòng tiền ròng từng ngày D+1 … D+7 (USD)
  → chiếu số dư cuối ngày cho 2 phương án: giữ tiền / thanh toán
  → mô phỏng 1.000 kịch bản sai số → xác suất có ít nhất 1 ngày số dư âm, và mức tăng rủi ro
  → so sánh phương án, giải thích, hiển thị cho người dùng   (đang phát triển)
```

Ví dụ đầu ra thật của bản demo. Dữ liệu tổng hợp: tài khoản `A00000181`, D = 29/11/2026, số dư cuối ngày 1.284,81 USD, dự báo dòng tiền 7 ngày +18,36 USD.

| | Giữ tiền | Chi 500 USD |
|---|---:|---:|
| Số dư ngay sau quyết định | 1.284,81 USD | 784,81 USD |
| Số dư cuối ngày D+7 (dự báo điểm) | 1.303,17 USD | 803,17 USD |
| Xác suất có ≥ 1 ngày số dư âm trong 7 ngày | 0,0% | 6,3% |
| Số dư thấp nhất, phân vị 5% | 493,59 USD | −6,41 USD |

**Đã chạy được (trên máy AI 1):**
- Pipeline dữ liệu.
- Hai baseline thống kê.
- XGBoost train trên GPU, suy luận trên CPU.
- Mô phỏng rủi ro Monte Carlo.
- Hàm Python `assess_payment_risk` để bên khác gọi.

**Đang phát triển (chưa có code trong repo):**
- Phần mục tiêu người dùng, so sánh phương án và giải thích (AI 2).
- API, giao diện và tích hợp (Software Engineer).
- Lớp điều phối multi-agent.

## Ai làm gì?

| Vai trò | Phụ trách | Đầu ra bàn giao | Ai nhận |
|---|---|---|---|
| **AI 1** | Dữ liệu, dự báo dòng tiền, chiếu số dư, đánh giá rủi ro thiếu hụt | Hàm `predictive_ai.forecasting.cashflow.assess_payment_risk` trả dict JSON: 7 giá trị dòng tiền, đường số dư và xác suất cho 2 phương án, `status` cùng lý do khi thiếu dữ liệu. Kèm model, script tái lập và báo cáo đánh giá. Hợp đồng `0.2-proposed`, chưa được duyệt | AI 2, Software Engineer |
| **AI 2** | Mục tiêu người dùng, so sánh phương án (giữ tiền, thanh toán, phương án thay thế), giải thích | Module quyết định nhận JSON của AI 1 và trả khuyến nghị, phương án thay thế và lời giải thích kèm đúng số liệu đã dùng. Duyệt hợp đồng của AI 1. *Chưa có trong repo* | Software Engineer |
| **Software Engineer** | Giao diện, backend, tích hợp | API bọc hàm của AI 1 và lớp quyết định của AI 2, giao diện demo, hướng dẫn triển khai. *Chưa có trong repo* | Người dùng demo, cả team |

Các đầu ra của AI 2 và Software Engineer ở trên là đề xuất để team chốt.

## Chạy thử từ một bản clone mới

Các bước dưới đây đã chạy được trên working tree của AI 1 ngày 30/11/2026. Chúng chỉ dùng được từ bản clone khi code AI 1 đã lên `main`. Mọi lệnh chạy **từ thư mục gốc của repo**.

**1. Môi trường** (Conda, Python 3.11; tên env `finguard` được dùng trong toàn bộ tài liệu):

```bash
git clone https://github.com/Titannz/FinSight.git
cd FinSight
conda create -n finguard python=3.11 -y
conda activate finguard
python -m pip install -r requirements.txt
```

Dùng `requirements.txt`. Tệp `requirements-lock.txt` còn trỏ tới một đường dẫn build cục bộ ở dòng 74 nên chưa cài được.

**2. Dữ liệu** (không nằm trong Git, đã bị `.gitignore` loại). Đặt 8 tệp sau vào `data/raw/` và không sửa chúng:

```
data/raw/transactions.parquet   # bắt buộc: 1.670.033 bút toán, USD
data/raw/accounts.csv           # bắt buộc: initial_balance cho bảng số dư cuối ngày
data/raw/customers.csv  data/raw/loans.csv  data/raw/merchants.csv  data/raw/subscriptions.csv
data/raw/generation_report.json data/raw/source_commit.txt
```

**Chưa có hướng dẫn lấy dữ liệu.** Hiện tại cần xin AI 1 bản sao `data/raw/`.

- Dữ liệu được sinh bằng [mbazouz/synthetic-bank-dataset](https://github.com/mbazouz/synthetic-bank-dataset). Repo đó có commit `7418fa18…` như trong `source_commit.txt`, theo giấy phép PolyForm Noncommercial 1.0.0.
- `generation_report.json` ghi seed 42, `country: us`, 2.000 khách hàng.
- Lệnh sinh lại chính xác chưa được ghi lại, và việc sinh lại cho ra đúng bộ dữ liệu này chưa được kiểm chứng.

**3. Kiểm tra, tạo dữ liệu đã xử lý và model, chạy demo:**

```bash
python scripts/verify_env.py            # phụ thuộc, dữ liệu, smoke test XGBoost GPU → CPU
python scripts/build_features.py        # ~4 giây: panel ngày, feature, số dư cuối ngày
python scripts/train_cashflow_model.py  # ~35 giây: train XGBoost, chấm holdout, lưu model
python scripts/demo_payment_risk.py     # ~1 giây: 3 trường hợp demo, in JSON
python -m pytest -q -ra
ruff check .
```

- `data/processed/`, `data/features/` và `artifacts/` không có trong Git. Mỗi máy tự tạo chúng bằng hai lệnh `build_features.py` và `train_cashflow_model.py`.
- Train dùng GPU NVIDIA nếu có. Nếu không có, code tự chuyển sang CPU, nhưng đường này chưa được thử trên máy không có GPU. Demo và suy luận chỉ cần CPU.

**4. Gọi với tham số riêng:**

```bash
python scripts/demo_payment_risk.py --account-id A00000001 --as-of 2026-11-22 --amount 300 --balance 1000
```

```python
from predictive_ai.forecasting.cashflow import assess_payment_risk, load_risk_context

ctx = load_risk_context()  # nạp một lần: dữ liệu, model CPU, kho sai số
result = assess_payment_risk("A00000181", "2026-11-29", 500.0, current_balance=None, context=ctx)
print(result["status"], result["risk_change"])
```

- Hàm trả một trong ba `status`: `ok`, `insufficient_history` (dưới 28 ngày lịch sử) hoặc `balance_unavailable`.
- `balance_unavailable` xảy ra khi số dư trong dataset không khớp và caller không truyền `current_balance`. Khi đó hàm vẫn trả dự báo dòng tiền.
- Yêu cầu sai sẽ ném `ValueError`: số tiền âm, ngày sau 29/11/2026, phương pháp không tồn tại.

## Tiến độ và kết quả

| Hạng mục | Trạng thái | Trên GitHub `main` | Bằng chứng (trên máy AI 1) |
|---|---|---|---|
| README tiếng Việt | Xong | Có, sau khi nhánh `docs/readme-vi` được merge | Tệp này |
| Pipeline dữ liệu: dòng tiền ngày, 12 feature, số dư cuối ngày | Chạy được | Chưa: một phần đã stage, phần mới hơn chưa stage, chưa commit | `artifacts/metrics/feature_pipeline_report.json` |
| Baseline: tuần trước cùng thứ, trung bình 4 tuần cùng thứ | Chạy được | Chưa | `artifacts/metrics/cashflow_baseline_summary.csv` |
| XGBoost: train trên `cuda:0`, nạp lại trên CPU khớp tuyệt đối | Chạy được | Chưa | `artifacts/metrics/cashflow_model_report.json` |
| Monte Carlo và `assess_payment_risk` | Chạy được, hợp đồng chưa duyệt | Chưa | `artifacts/metrics/payment_risk_reliability.csv`, `scripts/demo_payment_risk.py` |
| Kiểm thử | 83 passed, 0 skipped; Ruff đạt (30/11/2026) | Chưa | `docs/ai1-handoff.md` mục 13 |
| Lớp AI 2, API, giao diện | Chưa bắt đầu trong repo | Không | — |

Các tệp trong `artifacts/` là đầu ra sinh ra (đã bị `.gitignore` loại). Sau khi có code, tạo lại chúng bằng các lệnh ở bước 3.

**Kết quả dự báo** (từ `cashflow_model_report.json`). Chỉ số là MAE của tổng dòng tiền ròng 7 ngày, đơn vị **USD**: cộng 7 dự báo và 7 giá trị thực của mỗi cặp tài khoản–tuần, rồi lấy sai số tuyệt đối. Mọi phương pháp được chấm trên cùng các cặp.

| Phương pháp | Holdout 02/11–29/11/2026 (13.317 cặp): MAE tổng 7 ngày | Holdout: MAE theo ngày | Validation 05/10–01/11/2026 (13.232 cặp): MAE tổng 7 ngày |
|---|---:|---:|---:|
| XGBoost (mặc định, chọn trên validation) | **427,04** | 200,52 | 582,76 |
| Trung bình 4 tuần cùng thứ | 1.211,73 | 291,07 | 1.072,21 |
| Tuần trước cùng thứ | 1.625,80 | 306,89 | 1.399,41 |

- **Baseline trên 8 tuần** 05/10–29/11/2026, 26.549 cặp, từ `cashflow_baseline_summary.csv`: MAE tổng 7 ngày là 1.142,19 USD với trung bình 4 tuần và 1.512,97 USD với tuần trước. Hai con số này không so trực tiếp được với cột holdout.
- **Holdout không phải test độc lập.** 4 tuần holdout đã xuất hiện khi so hai baseline. Một lần chạy XGBoost trước đó cũng đã in kết quả holdout, trước khi đổi tiêu chí early stopping. Dữ liệu là dữ liệu tổng hợp.
- **Rủi ro** (holdout, 6.139 cửa sổ có số dư đầu kỳ khớp): tỷ lệ thực tế có ít nhất một ngày số dư âm là 2,70%, xác suất dự báo trung bình là 2,81%. Brier score là 0,0019, so với 0,0264 nếu chỉ dùng tỷ lệ nền.
  - Phép đo này chỉ phủ nhóm tài khoản có số dư khớp, khoảng 46% số tài khoản. Đây là nhóm an toàn hơn mức chung.
  - Số dư trong dataset không đối soát được cho khoảng 54% tài khoản. Với các tài khoản đó, caller phải truyền số dư.

## Đọc tiếp ở đâu?

Các tài liệu dưới đây **chưa có trên GitHub**. Chúng nằm trong working tree của AI 1 và sẽ lên cùng phần code; khi đó cần đổi danh sách này thành link.

- `docs/ai1-handoff.md`: bàn giao AI 1. Gồm quy ước bài toán, luồng dữ liệu, hợp đồng gọi hàm (mục 8), các bảng kết quả và hạn chế.
- `docs/team-tasks.md`: bản nháp phân công AI 1, AI 2, Software Engineer kèm tiêu chí nghiệm thu. Chưa được team xác nhận.
- `docs/architecture.md`: cấu trúc module `predictive_ai/`. Tài liệu viết bằng tiếng Anh, còn dùng tên cũ FinGuard AI.
- `docs/foundation_fixes.md`, `docs/feature_engineering.md`, `docs/project_audit.md`: điều tra số dư, thiết kế feature, audit kỹ thuật.
- `AGENTS.md`: quy tắc làm việc và các lệnh đã xác minh.

**Mốc tiếp theo: đưa code AI 1 lên `main` và chốt hợp đồng 0.2.**

1. **AI 1:**
   - Mở PR đưa `predictive_ai/`, `scripts/`, `tests/`, `configs/`, `docs/` lên, không kèm `data/` hay `artifacts/`.
   - Nghiệm thu: một bản clone mới cùng `data/raw/` chạy xong bước 3 với 83 test đạt.
   - Sau đó đổi cột "Trên GitHub `main`" và mục này sang link tương đối.
2. **AI 2:**
   - Duyệt hợp đồng trong `docs/ai1-handoff.md` mục 8.
   - Chốt ngưỡng thiếu tiền (0 USD hay `−overdraft_limit`) và thời điểm trừ khoản chi.
3. **Software Engineer:** dựng khung API gọi `assess_payment_risk` cho 3 tài khoản của `scripts/demo_payment_risk.py`, đồng thời viết hướng dẫn lấy dữ liệu `data/raw/` cho cả team.
