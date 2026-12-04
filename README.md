# Đồ án Nhập môn Khoa học Dữ liệu — arXiv Crawling & Matching

> ⚠️ **Quyển Jupyter Book chính thức nằm ở repo riêng:**
> https://github.com/introds-arxiv-book/introds-arxiv-book
> Bản dựng: https://introds-arxiv-book.github.io/introds-arxiv-book/

## Dataset Hugging Face (6 bảng Parquet, public)

| MSSV | Thành viên | Dataset |
|---|---|---|
| 24120053 | Đặng Ngọc Hoàng | https://huggingface.co/datasets/dnhoang-2006/introds-arxiv-24120053 |
| 24120144 | Dương Ngọc Minh Thư | https://huggingface.co/datasets/dnmthuw/introds-arxiv-24120144 |
| 24120152 | Trần Ngọc Thanh Tú | https://huggingface.co/datasets/TusTran/introds-arxiv-24120152 |
| 24120153 | Nguyễn Lê Anh Tuấn | https://huggingface.co/datasets/CattoMeowz/introds-arxiv-group04-24120153 |
| 24120177 | Cáp Hửu Duy | https://huggingface.co/datasets/Huu-Duy/introds-arxiv-24120177 |

Định dạng nhãn: xem [`docs/schema_m3.md` mục 1](docs/schema_m3.md).  
Nhãn gốc nằm trong `labels/` — đây là ngoại lệ có chủ ý so với quy định "repo chỉ chứa source file" của đề, lý do ghi trong [`labels/README.md`](labels/README.md).

Repo mã nguồn dùng chung cho cả 3 milestone. Lịch sử commit được tích lũy xuyên suốt.

---

## 1. Yêu cầu môi trường

- **Python ≥ 3.10** (thư viện `arxiv` 4.x bắt buộc)
- Kết nối internet tới `export.arxiv.org` và `api.semanticscholar.org`

Kiểm tra phiên bản:

```bash
python --version          # phải là 3.10 trở lên
```

## 2. Cài đặt

### Dùng venv (khuyến nghị khi chạy máy cá nhân)

```bash
git clone <link-repo>
cd <ten-repo>

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r src/requirements.txt
```

### Dùng conda

```bash
conda create -n introds python=3.11 -y
conda activate introds
pip install -r src/requirements.txt
```

### Chạy trên Google Colab (testbed chính thức của môn)

```python
!git clone <link-repo> && cd <ten-repo> && pip install -q -r src/requirements.txt
```

## 3. Cấu hình trước khi chạy

Mở `src/config.py`, sửa 2 dòng đầu cho đúng nhóm mình:

```python
GROUP_NAME    = "IntroDS-Group-04"
CONTACT_EMAIL = "24120053@student.hcmus.edu.vn"
```

Hai giá trị này ghép thành header `User-Agent`. arXiv yêu cầu User-Agent mô tả rõ
danh tính; để nguyên giá trị mặc định có thể bị chặn.

Đường dẫn ghi dữ liệu có thể đổi bằng biến môi trường (tiện khi chạy Colab, muốn ghi
thẳng lên Google Drive):

```bash
export CORPUS_ROOT=/content/drive/MyDrive/introds/corpus
export LOGS_ROOT=/content/drive/MyDrive/introds/logs
```

Bước crawl reference chạy được khi không có key nhưng dễ bị giới hạn tốc độ (HTTP 429).
Nên xin API key miễn phí của Semantic Scholar rồi đặt vào biến môi trường
(chỉ đặt trong phiên làm việc, **không commit key vào repo**):

```bash
export SEMANTIC_SCHOLAR_API_KEY=<key-cua-ban>       # Linux, macOS, Git Bash
$env:SEMANTIC_SCHOLAR_API_KEY = "<key-cua-ban>"     # Windows PowerShell
```

Trên Colab: `import os; os.environ["SEMANTIC_SCHOLAR_API_KEY"] = "<key-cua-ban>"`.

## 4. Chuẩn bị danh sách ID

Mỗi thành viên có khoảng ID riêng (cột H–K trên sheet đăng ký). Đặt file của mình
trong `ids/`, tên theo MSSV, một ID mỗi dòng:

```
ids/24120053.txt
```

```
2310.12345
2310.12346
# dòng bắt đầu bằng # là comment
hep-th/9901001
```

Không kèm hậu tố version — `discovery.py` sẽ tự xác định số version.

## 5. Chạy

### Bước 1 — Entry Discovery

```bash
# Chạy thử 5 ID đầu trước khi chạy full
python src/discovery.py --ids ids/24120053.txt --limit 5

# Chạy toàn bộ khoảng ID
python src/discovery.py --ids ids/24120053.txt

# Truyền thẳng vài ID để kiểm tra nhanh
python src/discovery.py --ids 1706.03762,2310.06825
```

Kết quả:
- `corpus/<pub_key>/paper_meta.json` cho mỗi bài
- `logs/discovery.csv` ghi lại mọi lần thử

Tùy chọn:

| Cờ | Tác dụng |
|---|---|
| `--limit N` | Chỉ xử lý N ID đầu |
| `--overwrite` | Ghi đè `paper_meta.json` đã có (mặc định bỏ qua) |
| `--quiet` | Không in từng dòng tiến trình |

### Bước 2 trở đi

| Bước | Lệnh | Người phụ trách |
|---|---|---|
| 2. Tải source mọi version | `python src/downloader.py --ids ids/<mssv>.txt` | Minh Thư |
| 3. Giải nén + dựng corpus | `python src/corpus_builder.py --ids ids/<mssv>.txt` | Thanh Tú |
| 4. Crawl reference | `python src/semantic_scholar.py --ids ids/<mssv>.txt` | Hửu Duy |
| 5. Đo hiệu năng | `python src/benchmark.py` | Anh Tuấn |
| 6. Chạy cả pipeline | `python src/main.py --ids ids/<mssv>.txt` | Nhóm trưởng (tuần 2) |

Corpus builder gọi extractor để tự tìm archive trong `raw/`, chỉ dựng các
version chưa có output, và ghi kết quả vào `logs/extract.csv`.

Có thể chạy thử một phần trước:

```bash
python src/corpus_builder.py --ids ids/<mssv>.txt --limit 5
```

### Bước 7 — Parse (Milestone 2)

Bọc bằng `benchmark.py` để lần parse này ghi luôn một dòng hiệu năng, khỏi phải
chạy lại lần nữa chỉ để đo:

```bash
python src/benchmark.py --stage parse --paper-id all_5000_papers \
  --disk-path parsed --csv logs/benchmark_runs.csv \
  -- python src/parse_main.py --ids ids/<mssv>.txt --overwrite --workers 4
```

`--overwrite` để parse lại cả publication đã parse trước đó; thiếu cờ này thì
`parse_main.py` bỏ qua mọi publication đã có `elements.jsonl` (ghi `skipped`).

Thầy chốt ở Q&A Milestone 1 câu 16: **final benchmark phải chạy trên trọn bộ dữ
liệu của tất cả thành viên**, không phải trên mẫu. Câu 9 và câu 22.3: các số đo
phải lấy trên **Google Colab**, không phải máy cá nhân. Nên mỗi người chạy lệnh
trên cho dải của mình trên Colab rồi gộp `benchmark_runs.csv` lại.

### Bước 7b — Gán nhãn reference matching (Milestone 3)

Quy ước ở `docs/schema_m3.md`. Làm SAU khi đã parse lại (Bước 7) để `citation_key`
khớp bảng `bibtex` cuối. Thứ tự: gán tay trước, rồi matcher tự động loại các bài đã
gán tay (mục 4: hai tập không giao nhau).

```bash
# 1. Gợi ý bài đủ điều kiện (>= 25 reference có arXiv ID), chọn 5 bài khác lĩnh vực
python scripts/manual_label.py --mssv <MSSV> --suggest

# 2. Gán tay 5 bài -> labels/manual/<MSSV>.jsonl (gõ q để dừng, chạy lại là làm tiếp)
python scripts/manual_label.py --mssv <MSSV> --pubs <id1>,<id2>,<id3>,<id4>,<id5>

# 3. Matcher tự động 500 bài còn lại -> labels/auto/<MSSV>.jsonl (+ .pubs.json thống kê)
python src/matching/auto_label.py --ids ids/<MSSV>.txt --mssv <MSSV> --n 500 --seed 42 \
  --exclude labels/manual/<MSSV>.jsonl --overwrite

# 4. Đo độ chính xác matcher trên nhãn tay của mình
python src/matching/auto_label.py --eval --gold labels/manual/<MSSV>.jsonl

# 5. Kiểm hai file nhãn đọc được và dựng được candidate matrix
python src/matching/label_io.py --ids ids/<MSSV>.txt --stats
```

Công cụ gán tay chỉ gợi ý 5 reference có tiêu đề giống nhất, **không đánh dấu sẵn đáp
án**: người gán tự đối chiếu tiêu đề/tác giả/năm rồi chọn, hoặc gõ `0` nếu không khớp
(entry vẫn có dòng, ghi `null`). Mỗi bài cần >= 20 nhãn khác null, công cụ báo khi thiếu.

Matcher tự động dùng các luật ở `schema_m3.md` mục 5, dừng ở luật đầu tiên khớp: arXiv ID
trong `url`/`journal`, rồi `doi`, rồi độ giống tiêu đề (họ tác giả đầu và năm chỉ để lọc
ứng viên). Mỗi dòng ghi thêm hai trường
`rule` (`arxiv_url` | `doi` | `title`, hoặc `null` khi không khớp) và `score` (`1.0` với
`arxiv_url`/`doi`, độ giống tiêu đề với `title`, `null` khi không khớp). Thêm `--dry-run`
để xem thống kê mà không ghi file.

### Bước 7c — Đặc trưng và model (Milestone 3)

```bash
# 1. Số liệu biện minh từng đặc trưng, in ra bảng Markdown
python scripts/feature_report.py

# 2. Baseline bắt buộc có, để biết model có học được gì thật không
python src/match_main.py --model baseline --n-test 1 --n-valid 1

# 3. Model
python src/match_main.py --model logreg

# 4. Kết quả phụ: che định danh (thầy duyệt ở Q&A M3 câu 7)
python src/match_main.py --model logreg --mask-ids
```

Không cần truyền `--n-test` / `--n-valid`: mặc định đã là **1**, và đó là con số
**mỗi thành viên**. Đề mục Data Modeling ghi Test và Validation mỗi tập gồm 1
publication gán tay + 1 publication gán tự động, và *"the one-publication counts
... are per-member quantities"*. `split_publications()` chia theo từng cặp (nguồn
nhãn, thành viên), nên nhóm 5 người tự ra 5 + 5 mỗi tập như bảng `docs/schema_m3.md`
mục 6, **và mỗi người đúng một bài mỗi loại**.

Đừng gộp chung cả nhóm rồi bốc 5 bài: đo thật trên nhãn của cả 5 người, cách đó cho
Test có **0 bài gán tay của 24120053 và 3 bài của 24120153** — tổng vẫn 5 nhưng sai
yêu cầu "per-member" của đề.

#### Bài toán được phát biểu thành dạng gì

Đề yêu cầu chọn một dạng học có giám sát cụ thể. Nhóm chọn **phân loại nhị phân trên
từng cặp (entry, reference), rồi dùng xác suất dự đoán để xếp hạng**.

Một publication có `m` entry BibTeX và `n` reference có arXiv ID sinh ma trận `m × n`.
Mỗi entry đã gán nhãn cho **một hàng** gồm `n` cặp, trong đó nhiều nhất một cặp mang
nhãn 1. Entry không khớp reference nào cho hàng toàn 0 — vẫn là dữ liệu huấn luyện hợp
lệ. Entry chưa gán nhãn không sinh hàng nào.

Khi đánh giá, `n` cặp của một entry được chấm điểm rồi sắp giảm dần, lấy 5 cái đầu làm
`cand_1`…`cand_5`. Chọn phân loại thay vì học xếp hạng trực tiếp vì số ứng viên mỗi
entry rất lệch nhau — trung vị 13, trung bình 20, cao nhất 177 — nên một mô hình chấm
điểm từng cặp độc lập xử lý gọn hơn.

`class_weight="balanced"` là **bắt buộc**: tỉ lệ cặp dương chỉ vài phần trăm, nên đoán
"không khớp" cho mọi hàng đã đạt hơn 93% accuracy mà MRR bằng 0.

#### 12 đặc trưng và lý do có mặt

Thứ tự trong `FEATURE_NAMES` (`src/matching/features.py`) là **cố định** — đổi thứ tự
thì model đã lưu đọc sai đặc trưng.

| Đặc trưng | Ý tưởng | Vì sao cần |
|---|---|---|
| `title_sim` | `SequenceMatcher` trên tiêu đề đã chuẩn hoá | Tín hiệu mạnh nhất. Chịu được sai khác nhỏ về dấu và viết hoa. |
| `title_jaccard` | giao / hợp tập từ | Bỏ qua thứ tự từ, nên không bị phạt khi `.bbl` đảo cụm từ |
| `title_containment` | giao / tập nhỏ hơn | Entry bóc từ `.bbl` **hay bị cắt cụt tiêu đề**; tiêu đề ngắn nằm trọn trong tiêu đề dài vẫn là dấu hiệu khớp mạnh, mà Jaccard lại phạt nặng ca này |
| `title_missing` | cờ thiếu tiêu đề | Ba đặc trưng trên bằng 0 vì "không giống" khác hẳn vì "không có dữ liệu". Không tách ra thì model học nhầm. |
| `first_author_match` | `clean.first_author_matches()` | Phân biệt các bài cùng chủ đề, cùng hội nghị, tiêu đề na ná |
| `author_overlap` | giao / tập nhỏ hơn, trên khoá tác giả | Danh sách tác giả hay bị cắt bằng `et al.`, nên chia cho bên nhỏ hơn |
| `author_missing` | cờ thiếu tác giả | như `title_missing` |
| `year_match` | năm trùng khít | Rẻ, và loại nhanh các bản in lại |
| `year_diff` | `min(\|Δ\|, 5) / 5` | Preprint và bản tạp chí thường lệch 1 năm; chặn ở 5 vì lệch hơn thế thì mức độ không còn ý nghĩa |
| `year_missing` | cờ thiếu năm | như trên |
| `arxiv_in_url` | arXiv ID của ứng viên nằm trong `url` của entry | Gần như chắc chắn khi có — hệ số **+11,872** trên nhãn cả nhóm (10,698 trên dải 24120053), cao nhất ở cả hai lần đo. Bị che khi `--mask-ids`. Xem ghi chú về vòng lặp bên dưới. |
| `arxiv_in_doi` | tương tự với `doi` | Bị che khi `--mask-ids`. Thưa (chỉ 151/9.575 cặp dương khớp bằng luật `doi` ở dải 24120053) nhưng khi có thì gần như quyết định — hệ số **+4,220** trên nhãn cả nhóm (8,401 trên một dải). |

Ba cờ `*_missing` tồn tại vì một lý do chung: nếu không có chúng, "hai tiêu đề không
giống nhau" và "entry không có tiêu đề" cùng cho `title_sim = 0`, và model không phân
biệt được hai tình huống rất khác nhau đó.

Đề cho phép dựng đặc trưng từ hệ thống phân cấp của Milestone 2; nhóm **chưa dùng**,
ghi lại ở đây để không ai tưởng là bỏ sót.

#### Số liệu biện minh

`scripts/feature_report.py` đo trên chính nhãn của nhóm và in bảng dán thẳng vào đây:

- `TB(+)` / `TB(−)` — giá trị trung bình trên cặp đúng và cặp sai
- `AUC` — xác suất một cặp đúng ngẫu nhiên có giá trị cao hơn một cặp sai ngẫu nhiên.
  0,5 là vô dụng, 1,0 là tách hoàn toàn. Tính bằng thống kê hạng Mann–Whitney.
- `phủ` — tỉ lệ cặp có giá trị khác 0. Phủ 0% nghĩa là đặc trưng chết trên dữ liệu này.

`AUC < 0,5` **không phải lỗi**: `year_diff` đo khoảng cách nên giá trị **nhỏ** mới là
khớp. Sức phân biệt là `|AUC − 0,5|`, và model tự học hệ số âm cho nó.

140,930 entry có nhãn · 54,146 có reference đúng · 86,784 không khớp gì
4,832,615 cặp (hàng ma trận ứng viên) · 54,146 dương (1.12%) · trung bình 34.3 ứng viên mỗi entry

| Đặc trưng | TB(+) | TB(−) | cách biệt | AUC | phủ |
|---|---|---|---|---|---|
| `title_jaccard` | 0.977 | 0.043 | +0.934 | 0.991 | 35.8% |
| `title_containment` | 0.984 | 0.090 | +0.894 | 0.991 | 35.8% |
| `author_overlap` | 0.977 | 0.028 | +0.949 | 0.990 | 7.2% |
| `title_sim` | 0.985 | 0.287 | +0.698 | 0.988 | 94.5% |
| `first_author_match` | 0.981 | 0.010 | +0.971 | 0.986 | 2.1% |
| `year_match` | 0.664 | 0.110 | +0.554 | 0.777 | 11.6% |
| `arxiv_in_url` | 0.129 | 0.000 | +0.129 | 0.564 | 0.1% |
| `arxiv_in_doi` | 0.020 | 0.000 | +0.020 | 0.510 | 0.0% |
| `author_missing` | 0.002 | 0.004 | -0.002 | 0.499 | 0.3% |
| `year_missing` | 0.008 | 0.012 | -0.003 | 0.498 | 1.2% |
| `title_missing` | 0.011 | 0.056 | -0.045 | 0.478 | 5.5% |
| `year_diff` | 0.067 | 0.617 | -0.549 | 0.110 | 87.3% |

Phân biệt theo chiều NGƯỢC (AUC < 0,5, giá trị nhỏ mới là khớp): `title_missing`, `year_diff`. Đây là hành vi đúng của đặc trưng đo khoảng cách; sức phân biệt là |AUC − 0,5| và model học hệ số âm.
Đặc trưng gần như không phân biệt (AUC ≈ 0,5): `author_missing`, `year_missing`, `arxiv_in_doi`.

Tỉ lệ dương thấp là lý do LogisticRegression phải dùng class_weight="balanced": đoán 'không khớp' cho mọi hàng cũng đã đạt 98.9% accuracy mà MRR bằng 0.

#### Ba điều đã biết về dữ liệu, phải đọc kèm bảng trên

**Đặc trưng định danh thưa, nhưng không chết.** `bib.py::_find_arxiv()` bóc được arXiv
ID của bài *được trích* từ trường `eprint`, nhưng bảng `bibtex` của Milestone 2 chỉ có
9 cột và cột `arxiv_id` ở đó là bài *đang parse*, nên `parse_main.py::_bibtex_row()`
ghi đè mất. ID chỉ còn đọc được khi nó tình cờ nằm trong `url` hoặc `doi`. Đo trên 506
publication đủ điều kiện của dải 24120053: **3.634 / 22.722 entry (16,0%)** còn arXiv
ID đọc được, và đây là cận dưới.

> ⚠️ Sửa 29/11. Bản trước của mục này viết *"`arxiv_in_doi` là đặc trưng chết"*, dựa
> trên hệ số `0,000` khi chỉ có 5 publication gán tay. **Sai.** Chạy lại trên 555
> publication (5 gán tay + 550 gán tự động), `arxiv_in_doi` đạt hệ số **8,401** — cao
> thứ ba — vì luật `doi` khớp được 151 cặp trên pool lớn. Bài học: **đừng kết luận một
> đặc trưng chết từ một mẫu nhỏ và thiên lệch**; 5 bài đó lại là 5 bài `pick_pubs` chọn
> ra vì dễ khớp bằng tiêu đề.

**Tỉ lệ có arXiv ID phụ thuộc mạnh vào ngành.** Đo bằng `scripts/pick_pubs.py rank`:

```
2507.11538  22/30 entry (73%)  How Many Instructions Can LLMs Follow at Once?   cs.CL
2507.07199   0/32 entry ( 0%)  Correlators from Amplitubes                      hep-th
```

Dân LLM trích `arXiv:2301.xxxxx` gần như mọi mục; dân vật lý lý thuyết trích theo kiểu
tạp chí truyền thống. Đây là lý do `scripts/pick_pubs.py check` kiểm độ chồng lấn
reference giữa 5 bài gán tay: chọn toàn bài cùng ngành thì đặc trưng định danh trông
như vàng hoặc như vô dụng, tuỳ ngành nào.

**Model học lại chính luật của matcher tự động.** Trên nhãn gộp cả nhóm, 2.740/2.755
publication trong tập train là nhãn **tự động**, mà nhãn đó do luật `arxiv_url` →
`doi` → `title similarity` sinh ra. Ba luật này trùng đúng với **ba đặc trưng mạnh
nhất** của model:

| hạng | đặc trưng | hệ số | luật sinh nhãn tương ứng |
|---|---|---|---|
| 1 | `arxiv_in_url` | **+11,872** | luật `arxiv_url` |
| 2 | `title_jaccard` | **+8,361** | luật `title similarity` |
| 4 | `arxiv_in_doi` | **+4,220** | luật `doi` |

Nên hệ số cao của chúng **một phần là model ghi nhớ luật gán nhãn**, không phải học về
thế giới thật.

Bằng chứng rõ nhất là `title_missing` mang hệ số **+3,861** — tức "entry thiếu tiêu đề"
*đẩy ứng viên lên hạng cao*. Vô lý nếu đọc theo nghĩa đen. Giải thích: entry không có
tiêu đề thì matcher chỉ có thể khớp bằng `arxiv_url` hoặc `doi`, mà hai luật đó gần như
không bao giờ sai — nên trong dữ liệu huấn luyện, **entry thiếu tiêu đề lại hay là
entry được gán dương**. Model học đúng mối tương quan đó, nhưng mối tương quan ấy là
đặc tính của **quy trình sinh nhãn**, không phải của bài toán. Đo trên dải 24120053 hồi
29/11, hệ số này là +4,443 và khi che định danh còn tăng lên **+5,628**; trên nhãn gộp
cả nhóm nó vẫn dương, +3,861. Mở rộng tập huấn luyện gấp năm lần không làm nó biến mất,
vì nó không phải nhiễu thống kê mà là hệ quả có hệ thống của cách sinh nhãn.

Đây là lý do bảng kết quả tách riêng dòng `manual` và `auto` (xem `_split_by_method`
trong `src/match_main.py`), và là câu trả lời đo được cho câu hỏi circular evaluation ở
FAQ M3 câu 4.

#### Vì sao luôn chạy baseline

`TitleBaseline` trong `src/matching/model.py` xếp hạng bằng đúng `title_sim`, và `fit()`
**cố ý không làm gì** — baseline phải độc lập với dữ liệu huấn luyện, nếu không nó
không còn là mốc so sánh trung thực. Không có baseline thì con số MRR của model không
chứng minh được điều gì.

#### Kết quả đo 29/11 trên dải 24120053

555 publication (5 gán tay + 550 gán tự động), 26.975 entry có nhãn.

| | train | valid | test |
|---|---|---|---|
| publication | 551 | 2 | 2 |
| entry tính điểm (`\|Q\|`) | 9.597 | 35 | 71 |
| baseline | 0,9920 | 1,0000 | 1,0000 |
| logreg | 0,9998 | 1,0000 | 1,0000 |
| logreg `--mask-ids` | 0,9987 | 1,0000 | 1,0000 |

⚠️ **Tập test chỉ có 71 entry tính điểm** nên con số `1,0000` ở đó không kết luận được
gì. Đó là đúng cỡ đề quy định (1 publication gán tay + 1 gán tự động **mỗi thành viên**),
nhưng với MRR đã bão hoà thì nó không phân biệt được model nào với model nào. Số dùng để
phân tích phải là cột **train**, nơi có 9.597 entry.

Và ngay ở cột train: **baseline không học gì đã đạt 0,9920**, tức ~98,4% entry được xếp
đúng ở hạng 1 chỉ bằng độ giống tiêu đề. Che toàn bộ định danh chỉ làm logreg tụt từ
0,9998 xuống 0,9987 — **0,0011**. Bài toán gần như đã được tiêu đề giải quyết xong;
định danh và model đóng góp phần rất nhỏ còn lại.

Lưu ý khi so sánh: logreg được **huấn luyện trên chính tập train**, nên 0,9998 là số
in-sample. Baseline không huấn luyện nên 0,9920 của nó là số trung thực. Muốn so công
bằng thì phải so trên tập giữ riêng — mà tập đó hiện quá nhỏ. Ghi rõ điều này khi báo
cáo thay vì tuyên bố model thắng baseline.

#### Kết quả cuối, chạy 03/12 trên nhãn gộp của cả 5 thành viên

2.775 publication, 140.930 entry có nhãn. Chia tập đúng yêu cầu *per-member* của đề —
mỗi thành viên 1 publication gán tay + 1 publication gán tự động ở **cả** test lẫn valid
(xem `split_publications()`):

| | train | valid | test |
|---|---|---|---|
| publication | 2.755 (2.740 auto + 15 tay) | 10 (5 + 5) | 10 (5 + 5) |
| entry tính điểm (`\|Q\|`) | 53.692 | 197 | 257 |
| baseline | 0,9873 | 1,0000 | 0,9922 |
| **logreg** | **0,9998** | 1,0000 | **0,9969** |
| logreg Recall@5 | 1,0000 | 1,0000 | 1,0000 |

**Baseline không học gì đã đạt 0,9873 trên train.** Toàn bộ 12 đặc trưng cộng hồi quy
logistic chỉ mua thêm **1,25 điểm phần trăm**. Đây là kết luận chính của milestone, và
nó là hiện tượng bão hoà thầy cảnh báo ở M3 câu 7 — phải nêu trước con số 0,9998.

So `MRR@5` với `Recall@5` cho biết logreg cải thiện cái gì. Ở test, baseline có
`MRR = Recall = 0,9922`: hai số bằng nhau nghĩa là mọi đáp án tìm được đều nằm ở hạng 1,
phần thiếu là entry **trượt hẳn khỏi top-5**. Logreg kéo `Recall@5` lên **1,0000 ở cả ba
tập** — đưa đáp án đúng vào top-5 cho *toàn bộ* entry — và phần MRR còn thiếu chỉ là
một hai entry bị xếp hạng 2. Mô tả như vậy trung thực hơn "0,9969 so với 0,9922".

**Valid không dùng để chọn model được**: cả hai model đều 1,0000, và `valid auto` chỉ có
47 entry tính điểm trên 575 entry (8%, trong khi trung bình toàn bộ là 38%) — năm bài
auto rơi vào valid tình cờ gần như không khớp được reference nào.

**Đối chiếu chéo.** `scripts/`-độc-lập tính lại MRR@5 thẳng từ bảng `predictions` đã
xuất, không dùng lại code của `match_main.py`, cho `train 0,999835 · valid 1,000000 ·
test 0,996887` — khớp tới sáu chữ số thập phân với số `match_main` báo, và khớp cả ba
số lượng query (53.692 / 197 / 257). Phép kiểm này soi được cả model lẫn khâu ghi file,
vì nó đọc đúng thứ đem nộp.

### Bước 8 — Xuất và đẩy dataset lên Hugging Face (Milestone 3)

```bash
# 1. Xuất Parquet ra hf_export/<MSSV>/
python src/export_hf.py --mssv <MSSV> --overwrite --shard-rows 500000

# 2. Đăng nhập một lần (token loại write, lấy ở huggingface.co/settings/tokens)
hf auth login

# 3. Kiểm trước khi đẩy
python scripts/upload_hf.py --mssv <MSSV> --dry-run

# 4. Đẩy lên và lấy link
python scripts/upload_hf.py --mssv <MSSV>
```

`--shard-rows 500000` cho ra khoảng 10 file thay vì 200; mặc định 25.000 dòng
mỗi shard chỉ nặng ~1,6 MB, quá vụn nên upload chậm vì phí gọi API.

Mỗi thành viên **tự host dataset của mình và tự nộp link riêng** — thầy chốt ở
Q&A Milestone 3 câu 2 và câu 5.

Chạy lại lệnh không giải nén lại version đã dựng; dùng `--force` nếu cần dựng lại.

### Phần nâng cao A3 — so 3 nguồn metadata

Cần chạy discovery trước, vì nguồn API lấy từ `corpus/<pub_key>/paper_meta.json`.

```bash
# 1. Tải Cornell snapshot một lần (khoảng 1,9 GB, không cần tài khoản Kaggle)
mkdir -p data/kaggle_snapshot
curl -L -o data/kaggle_snapshot/arxiv.zip \
    https://www.kaggle.com/api/v1/datasets/download/Cornell-University/arxiv

# 2. Lọc snapshot theo ID được giao
python src/kaggle_loader.py --ids ids/<mssv>.txt

# 3. OAI-PMH: mẫu ngẫu nhiên để so sánh (500 ID, khoảng 25 phút)
python src/oai_harvester.py get --ids ids/<mssv>.txt --sample 500

# 4. So 3 nguồn, kết quả nằm trong reports/a3_*
python src/cross_validate.py --ids ids/<mssv>.txt --oai-sample 500 --recheck-api
```

Minh họa ListRecords và resumption token, phạm vi hẹp (tối đa 7 ngày, mặc định 5 trang):

```bash
python src/oai_harvester.py list --from 2008-11-26 --until 2008-11-26 \
    --set physics:hep-lat --max-pages 1 --probe-token
python src/oai_harvester.py list --from 2008-11-26 --until 2008-11-26 \
    --set physics:hep-lat --resume
python src/oai_harvester.py recheck-tokens   # chạy sau 00:00 UTC (07:00 giờ VN)
```

Kết quả và hành vi của endpoint: [`docs/a3_cross_validation.md`](docs/a3_cross_validation.md).

### Kiểm tra corpus (A2)

`src/validator.py` chạy 7 nhóm kiểm tra: đủ thư mục version, version có `.tex` hoặc
`_EMPTY.json` hợp lệ, không có file lạ, lệnh figure còn nguyên, đúng cấu trúc
`paper_meta.json` và `references.json`, ID không bị biến dạng.

```bash
python src/validator.py --ids-file ids/<mssv>.txt                 # kiểm tra cả bài còn thiếu
python src/validator.py --ids-file ids/<mssv>.txt --no-reextract  # không so với archive trong raw/, nhanh hơn
python src/validator.py --corpus corpus_a corpus_b --ids-dir ids  # gộp corpus của cả nhóm
```

Kết quả nằm trong `reports/validation.json`. Lệnh trả exit code 1 nếu có lỗi;
thêm `--strict` để tính cả cảnh báo là lỗi.

### Tiền xử lý TeX cho Milestone 2/3 (phần C)

`src/tex_prescan.py` tìm file gốc của từng version, liệt kê `\input` / `\include`,
đếm `\bibitem`, tỉ lệ version có `.bib` riêng và số reference có arXiv ID (matching pool M3).

```bash
python src/tex_prescan.py --ids ids/<mssv>.txt            # thêm --force để quét lại
```

Kết quả nằm trong `prescan.json` của từng bài và từng version, cùng bản tổng hợp
`reports/prescan_summary.json`.

### Chạy test

```bash
pip install pytest
python -m pytest tests -q
```

## 6. Ước lượng thời gian chạy

arXiv yêu cầu chờ **≥ 3 giây** giữa 2 request và chỉ 1 connection tại một thời điểm.
Semantic Scholar giới hạn **1 request/giây**. Đây là ràng buộc cứng, không được phá.

Với N bài, mỗi bài trung bình V version:

| Bước | Số request | Thời gian tối thiểu |
|---|---|---|
| Discovery | N | N × 3 giây |
| Download | N × V | N × V × 3 giây |
| References | N | N × 1 giây |

Ví dụ 200 bài, trung bình 2 version: discovery 10 phút, download 40 phút,
reference 4 phút. **Cộng thêm thời gian retry — hãy bắt đầu sớm.**

## 7. Hợp đồng dữ liệu

Định dạng thư mục, tên file, tên cột và quy ước log được chốt trong
[`docs/schema.md`](docs/schema.md). Mọi module đọc/ghi theo đúng file đó.
Muốn đổi một trường → mở issue, cả nhóm duyệt, rồi mới sửa.

## 8. Cấu trúc repo

```
├── README.md                 # file này
├── .gitignore
├── .mailmap                  # gộp các danh tính git về đúng 5 thành viên
├── docs/
│   ├── schema.md             # HỢP ĐỒNG DỮ LIỆU Milestone 1 — đọc trước khi code
│   ├── schema_m2.md          # hợp đồng dữ liệu Milestone 2 (parser)
│   ├── schema_m3.md          # hợp đồng dữ liệu Milestone 3 (matching) + giới hạn đã biết
│   ├── benchmark_schema.md
│   ├── a3_cross_validation.md
│   └── huong_dan_cao_va_benchmark_colab.md
├── ids/                      # danh sách ID của từng người (được commit)
├── gold/                     # bộ gold chấm parser M2
├── labels/                   # nhãn ground truth M3 — xem labels/README.md
├── tests/                    # test tự động (pytest)
├── scripts/                  # công cụ chạy tay, xem mục 8b
└── src/
    ├── requirements.txt
    ├── config.py             # hằng số + tiện ích dùng chung
    ├── http_utils.py         # tiện ích gọi HTTP dùng chung
    │
    │   # Milestone 1 — thu thập
    ├── discovery.py          # bước 1: tìm bài
    ├── downloader.py         # bước 2: tải source
    ├── extractor.py          # bước 3: giải nén
    ├── corpus_builder.py     # bước 3: dựng corpus
    ├── semantic_scholar.py   # bước 4: gọi API
    ├── reference_builder.py  # bước 4: dựng bảng references
    ├── main.py               # orchestrator
    ├── validator.py          # A2: kiểm tra corpus
    ├── oai_harvester.py      # A3: OAI-PMH
    ├── kaggle_loader.py      # A3: Cornell snapshot
    ├── cross_validate.py     # A3: so 3 nguồn
    ├── benchmark.py          # đo hiệu năng
    │
    │   # Milestone 2 — parser
    ├── tex_prescan.py        # C: tiền xử lý TeX
    ├── parse_main.py         # orchestrator parser
    ├── validator_m2.py       # V1–V7: kiểm 5 bảng M2
    └── parser/
        ├── gather.py         # tìm root .tex, dựng đường biên dịch
        ├── normalize.py      # clean_latex, normalize_math
        ├── elements.py       # tách câu/công thức/hình
        ├── hierarchy.py      # cây node-parent, cắt mục References
        ├── bib.py            # bóc .bib/.bbl/\bibitem, lọc theo \cite
        ├── bib_dedup.py      # gộp entry trùng giữa các version
        └── bib_eval.py       # chấm parser bằng bộ gold
    │
    │   # Milestone 3 — matching
    ├── match_main.py         # chia tập, huấn luyện, MRR@5, ghi predictions
    ├── export_hf.py          # xuất 6 bảng Parquet cho Hugging Face
    └── matching/
        ├── textnorm.py       # chuẩn hoá chuỗi dùng chung
        ├── clean.py          # chuẩn hoá tên tác giả và tiêu đề
        ├── label_io.py       # đọc nhãn, dựng ma trận ứng viên
        ├── auto_label.py     # matcher tự động bằng luật
        ├── features.py       # 12 đặc trưng cho mỗi cặp
        └── model.py          # TitleBaseline + LogisticRanker
```

Thư mục sinh ra lúc chạy (**không commit**): `corpus/`, `parsed/`, `logs/`, `reports/`, `data/`, `hf_export/`

### 8b. Công cụ trong `scripts/`

Không nằm trong pipeline tự động — chạy tay khi cần. Đều là `.py` thuần, không
phụ thuộc gì ngoài `src/requirements.txt`.

| script | dùng khi nào |
|---|---|
| `pick_pubs.py` | **M3.** Chọn 5 publication để gán tay bằng tiêu chí đo được, và kiểm độ chồng lấn lĩnh vực giữa chúng. `rank` để xem danh sách, `check` để kiểm 5 bài đã chọn. |
| `manual_label.py` | **M3.** Gán nhãn tay từng entry, gợi ý sẵn 5 ứng viên. `q` để dừng, chạy lại là làm tiếp đúng chỗ. |
| `check_labels.py` | **M3.** Sau mỗi lần parse lại: nhãn nào còn dùng được, nhãn nào mồ côi vì entry biến mất. Trừ mồ côi ra khỏi ngưỡng 20 nhãn mỗi bài. |
| `feature_report.py` | **M3.** Số liệu biện minh từng đặc trưng: trung bình trên cặp đúng và cặp sai, AUC, độ phủ. In ra bảng Markdown dán thẳng vào mục 7c. |
| `upload_hf.py` | **M3.** Tạo repo Hugging Face, đẩy thư mục `hf_export/<MSSV>/`, xoá shard cũ. Có `--dry-run` và sáu chốt từ chối đẩy khi export chưa hoàn chỉnh. |
| `check_bbl.py` | **M2.** Soi vì sao một publication không bóc được `.bbl`. |
| `diagnose_fail.py` | **M2.** Truy nguyên nhân một version bị `status=fail` khi parse. |
| `smoke_parse.py` | **M2.** Chạy nhanh parser trên vài bài để kiểm sau khi sửa code. |
| `estimate_before.py` | **M1/M2.** Ước lượng thời gian và dung lượng trước khi chạy mẻ lớn. |
| `pack_m1.py` | **M1.** Gộp kết quả M1 thành gói nộp. |
| `pack_for_submit.py` | **M2.** Gộp `parsed/` thành 3 file rồi nén, để gửi cho thành viên khác. |
| `check_optionB.py` | **M2.** Kiểm `parsed/` đúng phương án B trước khi gửi cho người khác. |

Ba script cuối là công cụ chẩn đoán dùng một lần trong lúc phát triển, giữ lại
để kết quả trong Jupyter Book và các số liệu trong `docs/schema_m3.md` mục 9 có
thể dựng lại được.

## 9. Quy ước làm việc chung

- Mỗi người làm trên nhánh riêng `feat/<ten-module>`, mở PR vào `main`.
- Nhóm trưởng review và merge. Không push thẳng vào `main`.
- Commit message tiếng Việt hoặc tiếng Anh đều được, nhưng phải mô tả được việc đã làm.
- **Trước mỗi lần commit, chạy `git status` và xác nhận không có file `.tex`,
  `.tar.gz` hay thư mục `corpus/` nào lọt vào.**

---

## Thành viên

| MSSV | Họ tên | Module lõi | Nhóm việc nâng cao |
|---|---|---|---|
| 24120053 | Đặng Ngọc Hoàng (nhóm trưởng) | Entry Discovery + Tích hợp | A3 — OAI-PMH + Kaggle Cross-Validation |
| 24120144 | Dương Ngọc Minh Thư | Full-text Source Download | A1 — Tối ưu hiệu năng |
| 24120152 | Trần Ngọc Thanh Tú | Extract + Corpus Builder | A2 — Data Validation Suite |
| 24120177 | Cáp Hửu Duy | Semantic Scholar References | C — Tiền xử lý bắc cầu M2/M3 |
| 24120153 | Nguyễn Lê Anh Tuấn | Benchmark + Jupyter Book | B — Phân tích mở rộng |