# Design Document

## Overview

Review_Process là một quy trình chỉ đọc, không phải một cấu phần phần mềm mới. Nó đọc mã nguồn, cấu hình, artifact và tài liệu hiện có trong Repo, chạy lại một số phép tính bằng lệnh đọc hoặc script không ghi, rồi tạo ra **một sản phẩm duy nhất**: `docs/project_review.md`. Không có mã sản xuất nào được thêm vào `predictive_ai/`, `scripts/` hay `tests/`. Thiết kế này mô tả cấu trúc của Review_Report, cách từng Requirement được kiểm tra, khung mức độ nghiêm trọng, định dạng bằng chứng và các biện pháp bảo vệ chống ghi đè.

## Architecture

```
docs/ai1-handoff.md ──┐
docs/team-tasks.md ───┼─► Review_Process (đọc) ─► docs/project_review.md
.kiro/specs/*/requirements.md ──┤        │
predictive_ai/, scripts/, tests/ ─┤        ├─ Status_Check (pytest, ruff, pip check, verify_env.py)
configs/*.yaml ───────┤        ├─ Lệnh/script đọc bổ sung (pandas, không write)
artifacts/, data/processed/, data/features/ ─┘        └─ Safeguard: checksum data/raw/,
                                                                    digest Protected_Paths,
                                                                    git status đã lọc
```

Review_Process không có trạng thái lưu giữ giữa các lần chạy ngoài Review_Report. Mỗi lần chạy lại là độc lập và có thể cho kết quả khác nếu Repo đã thay đổi — khi đó Review_Report phản ánh trạng thái tại thời điểm chạy, theo Requirement 2.

## Components and Interfaces

### 1. Safeguard Runner (trước và sau review)

Chạy khi bắt đầu phiên, tại các checkpoint và ngay trước khi kết thúc. Lần chạy đầu tiên, trước khi đọc Repo, tạo snapshot "trước"; các lần sau đối chiếu với snapshot đó.

- **Snapshot Protected_Paths**: `git status --short -- data/raw predictive_ai scripts tests configs artifacts data/processed data/features docs` (pathspec chỉ gồm Protected_Paths) để lưu trạng thái "trước".
- **Digest nội dung Protected_Paths**: `git status --short` không thấy được (a) ghi vào các tệp bị `.gitignore` bỏ qua trong `artifacts/`, `data/raw/`, `data/processed/`, `data/features/`, và (b) sửa thêm trên tệp mà working tree đã khác index hoặc chưa được theo dõi từ trước đợt review (hiện là các tệp `AM` và `??`, ví dụ `predictive_ai/forecasting/cashflow.py`, `scripts/train_cashflow_model.py`), vì mã trạng thái của chúng không đổi. Vì vậy mỗi Protected_Path được tóm thành một digest SHA-256 trên đường dẫn và nội dung mọi tệp, bỏ qua `__pycache__/`, `*.pyc` và `docs/project_review.md`:

  ```bash
  for p in data/raw predictive_ai scripts tests configs artifacts data/processed data/features docs; do
    printf '%s ' "$p"
    find "$p" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' ! -path 'docs/project_review.md' -print0 \
      | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1
  done
  ```

  Locale cố định `LC_ALL=C` giữ thứ tự tệp, và do đó các digest, ổn định giữa lần chạy "trước" và "sau".

- **Checksum raw data**: `md5sum data/raw/accounts.csv data/raw/customers.csv data/raw/generation_report.json data/raw/loans.csv data/raw/merchants.csv data/raw/source_commit.txt data/raw/subscriptions.csv data/raw/transactions.parquet`, đối chiếu với `docs/ai1-raw.sha256` (dùng thuật toán ghi trong tệp đó) hoặc với snapshot "trước".
- **Nơi lưu snapshot "trước"**: output `git status --short` đã lọc, bảng digest và checksum `data/raw/` được ghi vào mục "Xác nhận an toàn" của Review_Report ngay khi tạo khung báo cáo, vì các nhiệm vụ sau có thể chạy ở phiên khác. Không ghi tệp snapshot ở nơi nào khác.
- **Diff cuối phiên**: chạy lại snapshot và digest; mọi digest phải bằng giá trị "trước", và `git status --short` đã lọc chỉ được khác snapshot "trước" ở `docs/project_review.md`.

Mọi lệnh ở bước này là lệnh đọc (`git status`, `find`, `md5sum`/`sha256sum`, `git diff --stat`). Không dùng `git add`, `git commit`, `git checkout`, hay bất kỳ lệnh ghi.

### 2. Status_Check Runner

Chạy từ gốc Repo trong Conda env `finguard`:

```bash
git status
python -m pytest -q -ra
ruff check .
python -m pip check
python scripts/verify_env.py
```

Mỗi lệnh ở trên chỉ đọc mã và môi trường; không ghi vào Protected_Paths. Chạy Python (pytest, `verify_env.py`, REPL, `python -c`) có thể tạo hoặc cập nhật `__pycache__/` trong `predictive_ai/`, `scripts/`, `tests/`, cùng `.pytest_cache/` và `.ruff_cache/`; cả ba nằm trong `.gitignore`, không chứa dữ liệu nghiệp vụ và được loại khỏi mọi phép so sánh Protected_Paths. Kết quả (số test đạt/thất bại/bỏ qua, danh sách lỗi `ruff`, output `pip check`, output `verify_env.py`) được chép nguyên văn hoặc tóm tắt có số liệu vào Review_Report, cùng so sánh với mục 13 của `docs/ai1-handoff.md` (Requirement 2).

Nếu một lệnh thất bại khởi chạy (ví dụ thiếu `data/raw/transactions.parquet`), Review_Process ghi lệnh, thông báo lỗi, và phần đánh giá bị ảnh hưởng, rồi tiếp tục các phần không phụ thuộc (Requirement 2.5).

### 3. Phân tích theo Requirement (3–9)

Mỗi Requirement 3–9 được kiểm tra bằng tổ hợp: đọc mã nguồn tại đường dẫn cụ thể, đọc artifact JSON/CSV/Parquet hiện có (chỉ đọc, không ghi lại), và khi cần tính lại một con số thì chạy một đoạn Python ngắn trong `python -c` hoặc REPL mà **không gọi bất kỳ hàm `to_csv`/`to_parquet`/`to_json`/`open(..., "w")`**. Mỗi phân tích bổ sung được ghi lại dưới dạng lệnh tái lập trong Evidence, theo Requirement 12.4 và 10.7.

| Requirement | Mã nguồn / artifact đọc | Cách kiểm tra (chỉ đọc) |
|---|---|---|
| 3 (rò rỉ) | `predictive_ai/features/engineering.py` (`build_features`, `_column`, `_window`), `predictive_ai/data/preprocessing.py`, `tests/test_feature_engineering.py` | Đọc logic lag/rolling trong `build_features` (đã tự giới hạn `TARGET_LAGS >= horizon_days` ở dòng kiểm tra `if min(TARGET_LAGS) < horizon_days`); đối chiếu với assertion trong test hiện có bằng `pytest -k leakage -v` hoặc đọc trực tiếp; kiểm `recorded_eod_balance` trong `preprocessing.py::build_daily_balances` dùng thứ tự dòng file, không `timestamp` |
| 4 (holdout) | `docs/ai1-handoff.md` mục 6, `artifacts/metrics/cashflow_model_{candidates,comparison}.csv`, `cashflow_model_report.json` | Đọc CSV/JSON bằng pandas (`pd.read_csv`, `pd.read_json`), tính lại MAE tổng theo tuần/cặp bằng `groupby` và so với số đã công bố, không ghi lại tệp |
| 5 (cohort rủi ro) | `artifacts/metrics/feature_pipeline_report.json`, `artifacts/metrics/payment_risk_reliability.csv`, `artifacts/models/cashflow_forecaster/residual_pool.parquet` | Đọc JSON/CSV/Parquet bằng pandas ở chế độ đọc; tính lại tỷ lệ loại cohort và Brier theo nhóm `balance_reconciled` |
| 6 (D chỉ Chủ nhật) | `predictive_ai/forecasting/cashflow.py::assess_payment_risk`, `metadata.json` (`serving`) | Gọi `assess_payment_risk` trong REPL với vài `as_of_date` không phải Chủ nhật bằng dữ liệu đã có (không sửa mã), quan sát `evaluation_flags.as_of_weekday_evaluated`; đây là thăm dò có log, không phải test mới thêm vào `tests/` |
| 7 (decile sai số) | `artifacts/models/cashflow_forecaster/residual_pool.parquet` | Đọc Parquet, tính phân vị theo decile bằng pandas, không viết lại pool |
| 8 (phần còn lại) | `predictive_ai/data/`, `models/`, `simulation/`, `forecasting/`, `scripts/`, `configs/*.yaml`, `.gitignore`, `git log --all --stat` (chỉ đọc lịch sử) | Đọc mã, đối chiếu cấu hình với usage thực (`grep` giá trị YAML trong mã), kiểm `.gitignore` bằng `git check-ignore` |
| 9 (khoảng trống spec) | `.kiro/specs/ai1-cashflow-forecast/requirements.md` | So sánh thủ công với mã và `docs/ai1-handoff.md` |

### 4. Review_Report Writer

Khung `docs/project_review.md` được tạo trước, gồm cả snapshot "trước" trong mục "Xác nhận an toàn"; các nhiệm vụ sau điền vào mục của riêng mình. `docs/project_review.md` vẫn là tệp duy nhất được tạo hoặc sửa, bằng `fs_write` hoặc editor tương đương. Không ghi đè bất kỳ tệp nào khác.

## Data Models

### Finding (một mục trong Review_Report)

```
id: string            # ví dụ "F-01", duy nhất, tăng dần theo thứ tự xuất hiện
title: string
severity: Critical | High | Medium | Low | Info
requirement_refs: string[]   # ví dụ ["3.4", "7.2"]
a1_ref: string | null        # "A1-1".."A1-4" nếu trùng phạm vi, theo Requirement 11.4
description: string          # tiếng Việt, giữ tên mã/tệp/thuật ngữ kỹ thuật tiếng Anh
evidence: Evidence[]         # ít nhất 1, theo Requirement 12.1
verified: "đã xác minh bằng lệnh/đọc mã" | "suy luận chưa xác minh"
impact: string
recommendation: string       # không triển khai trong đợt review
```

### Evidence

```
kind: file_line | artifact | command_output
file_path: string | null     # ví dụ "predictive_ai/features/engineering.py:52-54"
artifact_name: string | null # ví dụ "artifacts/metrics/feature_pipeline_report.json"
command: string | null       # lệnh tái lập, ví dụ "python -m pytest -k leakage -q"
recomputed: bool             # true nếu con số được tính lại, false nếu chỉ chép từ handoff
value: string | null         # con số/kết quả quan sát được
```

### Review_Report (cấu trúc tài liệu)

1. Tóm tắt điều hành
2. Phạm vi và phương pháp (bao gồm liệt kê các lệnh không được chạy và lý do, theo 1.5)
3. Kết quả Status_Check (bảng lệnh → kết quả, so với mục 13 `ai1-handoff.md`)
4. Định nghĩa các mức Severity (đặt ngay trước danh sách Finding, theo 10.5)
5. Danh sách Finding, sắp xếp Severity giảm dần; trong cùng Severity, Finding thuộc Requirement 3–7 (mô hình/đánh giá) đứng trước Finding thuộc Requirement 8–9
6. Khoảng trống của Existing_Spec (mục riêng, theo Requirement 9.1)
7. Danh sách Recommendation (bao gồm A1-1..A1-4 dưới dạng khuyến nghị, theo Requirement 11.1)
8. Xác nhận an toàn: `git status --short` đã lọc theo Protected_Paths, bảng digest theo từng Protected_Path và checksum 8 tệp `data/raw/`, mỗi mục có giá trị "Trước" và "Sau" (Requirement 1.3, 1.4)

## Severity Rubric

| Mức | Tiêu chí |
|---|---|
| **Critical** | Sai lệch làm con số hiệu năng chính (MAE 7 ngày, Brier) bị diễn giải sai theo hướng lạc quan, hoặc có rò rỉ thông tin thực sự làm mô hình thấy dữ liệu tương lai |
| **High** | Hạn chế đã biết nhưng chưa được nêu rõ ràng trong hợp đồng/tài liệu phục vụ (serving), có thể dẫn đến quyết định sai nếu người dùng hạ nguồn không biết (ví dụ: hiệu chỉnh chỉ đúng cho cohort số dư khớp, holdout không độc lập) |
| **Medium** | Hạn chế đã được ghi nhận trong `docs/ai1-handoff.md` nhưng thiếu định lượng đầy đủ hoặc thiếu kiểm tra xác nhận độc lập (ví dụ: chẩn đoán theo thứ trong tuần chỉ có trên validation) |
| **Low** | Vấn đề về chất lượng mã, test coverage, hoặc tính nhất quán tài liệu không ảnh hưởng số liệu đã công bố |
| **Info** | Mã khung (scaffold) chưa trên luồng chính, ghi chú mang tính tham khảo, hoặc quan sát không cần hành động |

Quy tắc gán: nếu một Finding ảnh hưởng trực tiếp đến con số đã công bố cho người ra quyết định (MAE 427,04 USD, Brier 0,0019, xác suất rủi ro) → tối thiểu High. Nếu chỉ ảnh hưởng đến khả năng tái lập hoặc vệ sinh mã → tối đa Medium.

## Error Handling

- **Lệnh Status_Check thất bại khởi chạy** (thiếu dữ liệu, thiếu biến môi trường): ghi lệnh, thông báo lỗi nguyên văn, và liệt kê rõ các Requirement/Finding không thể đánh giá vì lý do này (Requirement 2.5).
- **Con số trong `docs/ai1-handoff.md` không tái lập được** từ artifact hiện có: tự nó trở thành một Finding với giá trị tính lại kèm theo, severity tối thiểu Medium (Requirement 12.3).
- **Một lệnh có khả năng ghi** (ví dụ chạy lại `scripts/train_cashflow_model.py` sẽ ghi đè `artifacts/`): không chạy; ghi vào mục "Phạm vi và phương pháp" lý do không chạy và dùng artifact đã có thay thế (Requirement 1.5).
- **Phát hiện thay đổi ngoài ý muốn trong Protected_Paths** khi kiểm tra an toàn cuối phiên: dừng ghi Review_Report, báo cáo khác biệt cho người vận hành trước khi tiếp tục (không tự động hoàn tác).

## Safeguards (chi tiết)

1. **MD5/SHA256 trước–sau cho `data/raw/`**: chạy checksum ngay khi bắt đầu và ngay trước khi kết thúc; nếu khác, Review_Process không tự sửa mà báo cho người vận hành và ghi vào Review_Report rằng an toàn dữ liệu không được xác nhận.
2. **Không ghi đè artifact**: mọi phân tích bổ sung dùng biến tạm trong tiến trình Python (REPL/`python -c`) hoặc đọc trực tiếp; không gọi hàm có hậu tố `to_*` ghi file, không dùng `>` hoặc `tee` ra các thư mục Protected_Paths.
3. **Giới hạn thư mục ghi**: Review_Process chỉ được tạo/sửa đúng một tệp, `docs/project_review.md`. Mọi công cụ chỉnh sửa tệp trong phiên review phải nhằm vào đường dẫn này.
4. **Xác nhận digest và `git status` cuối phiên**: bảng digest Protected_Paths không đổi so với snapshot "trước", và `git status --short` đã lọc theo Protected_Paths chỉ khác snapshot "trước" ở `docs/project_review.md`. Các tệp của chính spec này trong `.kiro/specs/project-review/` không thuộc Protected_Paths nên nằm ngoài cả hai phép so sánh.
5. **Không chạy lệnh huấn luyện hoặc build ghi artifact** (`train_cashflow_model.py`, `build_features.py`, `run_cashflow_baseline.py`) trong đợt review trừ khi chạy ở một checkout tạm/read-only riêng biệt ngoài Repo chính; mặc định Review_Process dùng artifact đã có.

## Testing Strategy

Spec này tạo ra một tài liệu, không phải mã nguồn với hành vi lặp lại trên nhiều input ngẫu nhiên; không có hàm thuần mới nào để áp dụng property-based testing (xem mục Correctness Properties). Việc kiểm tra "đúng" của Review_Process là kiểm tra theo ví dụ/checklist một lần trên chính sản phẩm (`docs/project_review.md`) và trên môi trường thực:

- **Kiểm tra cấu trúc tài liệu** (ví dụ, một lần): mở `docs/project_review.md` sau khi tạo, xác nhận đủ 8 phần ở mục "Review_Report (cấu trúc tài liệu)", mỗi Finding có `id`, `severity`, `evidence`, `recommendation`.
- **Kiểm tra an toàn** (ví dụ, một lần, nhưng chạy cả trước và sau): bảng digest Protected_Paths trước/sau trùng nhau; `git status --short` đã lọc trước/sau chỉ khác ở `docs/project_review.md`; checksum 8 tệp `data/raw/` không đổi.
- **Kiểm tra Status_Check** (ví dụ, một lần): mỗi lệnh trong Status_Check có một dòng kết quả tương ứng trong Review_Report.

Không viết property-based test mới vào `tests/` cho spec này, vì không có hành vi phần mềm mới dưới kiểm thử — xem phần tiếp theo.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system. Properties formalize what the system should do so they can be checked systematically.*

Phần prework (xem acceptance criteria 1.1–12.4) cho thấy spec này mô tả một quy trình rà soát tạo ra một tài liệu duy nhất, không phải một hàm thuần với không gian input lớn. Không có acceptance criterion nào phù hợp với "for all input X, property P(X) holds" theo đúng nghĩa property-based testing — mọi phân tích (holdout, cohort rủi ro, decile sai số) chạy trên một bộ dữ liệu cố định đã có, và yêu cầu về định dạng báo cáo áp dụng cho một tài liệu được tạo một lần.

Do đó, thay cho các property kiểm bằng dữ liệu sinh ngẫu nhiên, các ràng buộc có thể kiểm tra được của spec này được biểu diễn như "for all" trên **tập hữu hạn đã biết** (các tệp Protected_Paths, các Finding trong một Review_Report, các dòng Status_Check) — áp dụng cho đúng một lần chạy của Review_Process, kiểm bằng checklist một lần (xem Testing Strategy), không bằng property-based test lặp với input ngẫu nhiên:

### Property 1: Không có ghi ngoài phạm vi

Với mọi Protected_Path, digest nội dung sau khi Review_Process kết thúc bằng digest trước khi bắt đầu (bỏ qua `__pycache__/`, `*.pyc` và `docs/project_review.md`), và `git status --short` đã lọc theo Protected_Paths chỉ khác snapshot "trước" ở `docs/project_review.md`.

**Validates: Requirements 1.2, 1.3**

### Property 2: Raw data bất biến

Với mọi tệp trong 8 tệp của `data/raw/`, checksum của tệp đó sau khi Review_Process kết thúc bằng checksum trước khi bắt đầu (hoặc bằng giá trị trong `docs/ai1-raw.sha256`).

**Validates: Requirements 1.4**

### Property 3: Mọi Finding có bằng chứng truy vết được

Với mọi Finding trong Review_Report, Finding đó có ít nhất một Evidence hợp lệ (đường dẫn tệp, tên artifact, hoặc lệnh đã chạy), và với mọi Evidence trích một con số từ `docs/ai1-handoff.md`, Evidence đó ghi rõ con số là tính lại hay chỉ chép lại.

**Validates: Requirements 10.3, 12.1, 12.2**

### Property 4: Sắp xếp Finding nhất quán

Với mọi cặp Finding (A, B) trong Review_Report, nếu Severity của A cao hơn Severity của B thì A xuất hiện trước B; với mọi cặp Finding cùng Severity mà A tham chiếu Requirement 3–7 và B tham chiếu Requirement 8–9, A xuất hiện trước B.

**Validates: Requirements 10.4**
