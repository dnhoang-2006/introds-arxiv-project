# Schema Milestone 3 — Reference Matching

Chốt ngày 25/11. Mọi quy ước ở đây là **quyết định của nhóm**, không phải đề xuất.
Nguồn: đề `matching.md` và bảng hỏi đáp Milestone 3 của thầy.

---

## 1. Định dạng nhãn

Một dòng JSON mỗi nhãn, file `.jsonl`, mã hoá UTF-8 không BOM.

```json
{"arxiv_id": "2507.06659", "citation_key": "vaswani2017", "groundtruth_arxiv_id": "1706.03762", "labeler": "24120053", "method": "manual"}
```

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `arxiv_id` | string | Publication chứa entry, **không kèm version** |
| `citation_key` | string | Khoá BibTeX, lấy đúng từ bảng `bibtex` của M2 |
| `groundtruth_arxiv_id` | string hoặc `null` | arXiv ID của reference đúng; `null` khi không khớp được |
| `labeler` | string | MSSV người gán |
| `method` | string | `manual` hoặc `auto` |

**Đường dẫn:**

- `labels/manual/<MSSV>.jsonl` — gán tay
- `labels/auto/<MSSV>.jsonl` — matcher tự động

---

## 2. `[QUYẾT ĐỊNH]` Entry không khớp vẫn có nhãn, giá trị `null`

Đề ghi ở phần Requirement: *"The table contains **one row per BibTeX entry** of each publication"*,
và `groundtruth_arxiv_id` là **nullable**.

Vậy publication nào đã chọn thì **mọi entry** của nó đều có một dòng. Entry không tìm
được reference tương ứng ghi `groundtruth_arxiv_id: null`, không bỏ dòng.

⚠️ Khác với cách đếm nhãn: khi kiểm chỉ tiêu *"ít nhất 20 nhãn mỗi publication gán tay"*
thì **chỉ đếm dòng có `groundtruth_arxiv_id` khác null**. Thầy chốt ở M3 câu 4 ý 1:
*"không tồn tại trường hợp entry đã gán nhãn nhưng không có references. Số nhãn bằng với
số cặp entry - references mà nhóm match được."*

---

## 3. `[QUYẾT ĐỊNH]` Tập Q khi tính MRR@5 loại entry `null`

Thầy chốt ở M3 câu 4 ý 2: *"entry không có reference không phải là một sample hợp lệ,
do đó không có trường hợp tính điểm cho các entry này. **Tập Q chỉ tính các nhãn matching**."*

```python
Q = [r for r in test_rows if r["groundtruth_arxiv_id"] is not None]
mrr = sum(1 / rank(r) if rank(r) else 0 for r in Q) / len(Q)
```

Entry `null` **vẫn có hàng** trong bảng `predictions` và **vẫn điền** `cand_1`…`cand_5`,
chỉ là không vào mẫu số.

Đây là chỗ dễ lệch số nhất giữa `match_main.py` và `validator_m3.py` — hai bên phải
dùng đúng định nghĩa này.

---

## 4. `[QUYẾT ĐỊNH]` Hai tập nhãn không giao nhau

Publication đã gán tay thì **không** đưa qua matcher tự động.
Thầy, M3 câu 4 ý 1: *"Paper nào đã dùng để gán nhãn thủ công thì không được đưa qua
pipeline gán nhãn tự động."*

**Số lượng, tính theo đầu người** (M3 câu 1 và câu 4 ý 5):

| | Mỗi người | Cả nhóm 5 người |
|---|---|---|
| Publication gán tay | 5 | 25 |
| Nhãn gán tay tối thiểu | 100 | 500 |
| Nhãn tối thiểu mỗi publication gán tay | 20 | — |
| Publication gán tự động | 500 | 2.500 |

Con số 500 là 10% của 5.000 bài mỗi người. Thầy: *"10% của mỗi thành viên 5000 thì 500,
10% của toàn nhóm 5000x5 là 2500 = 500x5."*

---

## 5. `[QUYẾT ĐỊNH]` Matcher tự động là luật, không phải model

Thầy, M3 câu 4 ý 4: *"Thuật toán matching dùng để gắn nhãn tự động là thuật toán mà nhóm
định ra trước, không phải mô hình matching mà nhóm huấn luyện."*

Lý do: nhãn tự động phủ cả train, val lẫn test. Nếu dùng model đã huấn luyện để sinh nhãn
thì nhãn train lấy đâu ra.

Thứ tự ưu tiên trong matcher (`src/matching/auto_label.py`), dừng ở luật đầu tiên khớp:

1. `arxiv_url` — arXiv ID xuất hiện trong trường `url` (host `arxiv.org` hoặc tiền tố `arXiv:`) hoặc trường `journal` (`arXiv preprint arXiv:<id>`)
2. `doi` — arXiv ID dạng `10.48550/arXiv.<id>` trong trường `doi` (references từ Semantic Scholar không lưu DOI tổng quát nên chỉ đối sánh DOI arXiv)
3. `arxiv_url` (fallback) — link `doi.org/10.48550/arXiv.<id>` nằm trong trường `url`
4. `title` — lọc ứng viên theo họ tác giả đầu + năm, rồi so độ tương đồng tiêu đề vượt ngưỡng (kèm margin)

Không luật nào khớp → `groundtruth_arxiv_id: null`.

**Họ tác giả đầu + năm chỉ dùng để LỌC ỨNG VIÊN trước khi so tiêu đề, không tự
gán nhãn.** Sửa ngày 27/11 sau khi Hửu Duy đo trên 500 publication dải 24120177
(27.342 entry): bật luật này sinh thêm 1.160 nhãn, mà trong 730 nhãn so được tiêu
đề thì 638 nhãn (87%) có độ giống tiêu đề < 0,5. Chi tiết ở mục 9.

So khớp tác giả **đừng tự viết** `set(a["author_keys"]) & set(b["author_keys"])`:
cách đó bỏ mất khoá phụ nên `Blümlein` (`bluemlein j`) không gặp `Blumlein`
(`blumlein j`). Dùng `clean.author_key_set()`, hoặc `clean.authors_match()` /
`clean.first_author_matches()` nếu phù hợp.

`first_author_matches()` **có thể dùng** cho bước lọc ứng viên, nhưng nó chặt hơn
một bộ lọc chỉ-so-họ: khi cả hai bên đều có chữ đầu tên mà khác nhau thì nó loại.
Hửu Duy đo lại trên 550 publication gán tự động dải 24120177: còn 58/12.193 cặp
(0,48%) bị loại thêm so với chỉ-so-họ. Matcher được phép dùng bộ lọc lỏng hơn (so
`Author.surnames` trực tiếp); tài liệu không bắt buộc hàm nào, chỉ bắt buộc
**không** so `author_keys` trần.

---

## 6. Chia tập

Thầy, M3 câu 4 ý 3: *"Việc chia tập được thực hiện trên toàn nhóm."*

| Tập | Gán tay | Tự động |
|---|---|---|
| Test | 5 publication | 5 publication |
| Validation | 5 publication | 5 publication |
| Train | 15 còn lại | 2.740 còn lại |

Nhóm chốt `partition` trước, mỗi người ghi đúng nhãn đó vào phần dữ liệu của mình.

---

## 7. Bảng `predictions`

**Đúng 9 cột**, chép từ bảng *Columns of the predictions table* trong đề.

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `arxiv_id` | string, không null | Publication chứa entry |
| `partition` | string, **dictionary** | `train`, `valid`, `test` |
| `citation_key` | string, không null | Tên entry BibTeX, là định danh của nó |
| `groundtruth_arxiv_id` | string, nullable | arXiv ID của reference đúng, khi biết |
| `cand_1` | string, nullable | Ứng viên hạng 1 |
| `cand_2` | string, nullable | |
| `cand_3` | string, nullable | |
| `cand_4` | string, nullable | |
| `cand_5` | string, nullable | Ứng viên hạng 5 |

> ⚠️ Sửa 29/11. Chỗ này trước đây ghi *"Đúng 8 cột theo đề"* — **đếm sai**. Đề
> liệt kê 5 **dòng bảng**, trong đó dòng cuối là `cand_1 to cand_5` gộp 5 cột, nên
> tổng là 4 + 5 = **9 cột**. Liệt kê rời từng `cand_i` ở đây để không ai đếm nhầm
> lần nữa. `src/export_hf.py` vốn đã làm đúng 9 cột, không phải sửa code.

`partition` là **dictionary type** chứ không phải string thường — đề ghi
*"string, dictionary"*. `export_hf.py` dùng `pa.dictionary`.

Chỉ publication thuộc train/valid/test mới có hàng. Đề: *"Only the publications
that are used for the reference matching task, namely those in the Training,
Validation, and Test sets, have rows in this table."*

Mỗi entry BibTeX của những publication đó có **đúng một hàng** — đề: *"The table
contains one row per BibTeX entry of each publication."* Kể cả entry không khớp
reference nào: hàng vẫn có, `groundtruth_arxiv_id` ghi `null` (xem mục 2).

Candidate **phải nằm trong danh sách references của chính publication đó**
(M3 câu 4 ý 5). Dưới 5 candidate thì điền `null` vào ô thiếu.

---

## 8. External knowledge

Thầy, M3 câu 4 ý 6: gọi API ngoài, hoặc tải pretrained model về chạy, đều tính là
external knowledge — và **sinh viên dùng external bị chấm tách riêng**.

Nhóm chốt **không dùng external**:

- ✅ TF-IDF, Word2Vec, n-gram **tự huấn luyện trên corpus của nhóm**
- ✅ LightGBM, LogisticRegression, Random Forest — thư viện thuật toán
- ❌ Pretrained language model tải về
- ❌ Gọi API bên ngoài khi chạy

---

## 9. Giới hạn đã biết

Ghi vào đây để đưa lên poster, đừng giấu.

- **Không còn publication nào `fail` ở M2** (cập nhật sau PR #76 và #79). Trước đó
  bốn bài không parse được: `2507.10483` là plain TeX nhiều file, không có
  `\documentclass` lẫn `\begin{document}`, nên `find_root()` không nhận ra file gốc
  — PR #76 thêm luật chọn file `\input` các file `.tex` còn lại mà không bị file nào
  `\input` ngược lại, PR #79 phủ nốt trường hợp plain TeX chỉ có một file. Ba bài
  `2507.08666`, `2507.08667`, `2507.09585` có `main.tex` thực chất là trang HTML;
  chúng được ghi thành **bản ghi rỗng** theo mục 6 của `schema_m2` chứ không phải
  `fail`, vì nội dung không phải TeX thì không có gì để bóc. Parse lại toàn dải
  24120053 ngày 02/12: `ok=7.335, empty=516, fail=0` trên 7.851 version.
- **453/5.000 publication không có entry BibTeX** sau khi khôi phục `.bbl` (9,1%,
  giảm từ 23,8%). Phân rã nguyên nhân đo ở lần trước, trên mẫu 449 bài: 76% vốn
  không có source TeX, 11% không có mục tham khảo, 12% dùng `.bbl` sinh bởi biber
  với cú pháp `\entry` thay vì `\bibitem`.
- **Entry bóc từ `.bbl` kém chính xác hơn từ `.bib`**, vì `.bbl` là bản đã dàn trang,
  không còn cấu trúc trường. Trường `title` và `authors` dễ thiếu hoặc lẫn.
- **Bộ tách câu cắt nhầm** chữ ký tên tác giả (`J. A. Aguilar` thành ba câu) và hàng
  ma trận.
- **arXiv ID từ trường `eprint` không đi vào bảng `bibtex`**: `bib.py::_find_arxiv()`
  tách được arXiv ID của tài liệu được trích từ `eprint`, nhưng
  `parse_main.py::_bibtex_row()` ghi đè cột `arxiv_id` bằng mã bài đang parse để giữ
  đúng 9 cột của `schema_m2` mục 1.3. Trên 506 publication đủ điều kiện của dải
  24120053, chỉ còn 3.634/22.722 entry (16,0%) đọc được arXiv ID từ `url`, `doi`
  hoặc `journal` (cận dưới). Kiểm tra thêm 550 publication gán tự động ở dải
  24120177: 2.548 entry chỉ mang arXiv ID ở `eprint`; trong 1.768 entry có ID nằm
  trong danh sách candidate, matcher tự động khớp lại được 1.564 bằng tiêu đề và bỏ
  sót 204 entry (11,5%) thành `null`. Nhóm giữ nguyên `bibtex.jsonl` và
  `label_io.load_entries()` để bảo toàn schema M2 và dữ liệu nhãn đã gán.
- **Năm lấy nhầm từ `YYMM` của ID arXiv** (đã vá ở PR #75; phần còn lại là giới hạn
  thật). Nhánh `\bibitem` của `_pick_year()` quét toàn bộ văn bản thô của mục rồi lấy
  số bốn chữ số đầu tiên trong khoảng 1900–2026, nên phần `YYMM` của ID arXiv kiểu
  mới bị đọc thành năm: bài năm 2019 cho `1901`–`1912`, bài năm 2020 cho `2001`–`2012`;
  từ 2021 trở đi `YYMM ≥ 2101` vượt ngưỡng nên không dính. Nhánh `.bib` chỉ đọc trường
  `year` nên không ảnh hưởng. Đo bằng cách parse lại 300 publication dải 24120053 bằng
  code mới rồi đối chiếu với bản cũ trên cùng tập entry: **14/13.213 entry (0,106%)**
  đổi giá trị `year`, suy rộng ra toàn dải 5.000 publication là khoảng 250 entry.
  Trong 14 entry đó, 10 entry được sửa về đúng năm (`1903 → 2019`, `2004 → 2020`…),
  còn **4 entry thành `null`** vì mục `\bibitem` chỉ chứa ID arXiv mà không viết năm
  ở dạng thường — cùng gốc với giới hạn `eprint` nêu trên, và đây là phần không khắc
  phục được nếu không đọc trường `eprint`. `null` vẫn tốt hơn giá trị sai: đặc trưng
  `year_missing` xử lý đúng, còn `year` lệch 15 năm thì đẩy `year_diff` sai hướng.
- **Lệnh định dạng bị mất ngoặc nhọn trong `title` BibTeX**: một số entry còn
  `\emph`, `\textit`, `\textbf`, `\textsc` dính liền chữ hoa đứng sau (ví dụ
  `\emphGradient` thay vì `\emph{Gradient}`), khiến `clean.strip_latex()` xóa
  nhầm cả từ đi liền hoặc để sót chữ dính lệnh khi tính `title_sim`. Đo trên
  bảng `bibtex` dải `24120177`: 95/243.680 tiêu đề (0,039%).
- **`validator_m3.py` luôn cảnh báo P6 "2.220 publication không có mặt trong
  predictions".** `labels/` được commit nên máy ai cũng có nhãn của cả năm thành viên
  (2.775 publication), trong khi `export_hf.py --mssv <MSSV>` chỉ xuất 555 publication
  thuộc dải của người đó. P6 đối chiếu hai phạm vi ấy nên luôn báo thiếu
  `2.775 − 555 = 2.220` bài, giống hệt nhau ở cả năm người. Đây là hệ quả của việc chia
  dải theo thành viên, không phải thiếu dữ liệu; hợp nhất năm export lại thì về 0.
- **Cờ `--expected-mrr` của `validator_m3.py` không dùng được khi kiểm từng người.** Nó
  so Test MRR@5 tính từ một `--hf-dir` (555 publication, 2 bài test) với con số
  `match_main.py` báo (2.775 publication, 10 bài test). Hai phạm vi khác nhau nên luôn
  lệch quá `--mrr-tol` và luôn FAIL — đo thật: 1,000000 so với 0,996887. Phép đối chiếu
  chéo mà cờ này nhắm tới vẫn được thực hiện, nhưng ở phạm vi toàn nhóm, bằng cách tính
  lại MRR@5 trực tiếp từ năm file `predictions` (kết quả khớp sáu chữ số thập phân, xem
  README bước 7c). Muốn cờ này dùng được cho từng người thì `match_main.py` phải in
  thêm MRR tách theo thành viên.
- **`_visible_tex()` phụ thuộc hệ điều hành vì phần mở rộng viết hoa.** `gather.py:81`
  dùng `vdir.glob("**/*.tex")`, mà `Path.glob` phân biệt hoa thường theo hệ thống tệp
  bên dưới: trên Windows nó bắt được cả `*.TEX`, trên Linux thì không. Đo thật trên
  cùng commit `b75b977` và cùng corpus dải 24120053 — parse trên Windows cho
  `ok=7335, empty=516, fail=0`, parse trên Google Colab (Linux) cho
  `ok=7332, empty=518, fail=1`. Bài lỗi là `2507.08672` v1: file gốc tên
  `Ackemann_review_VCSEL_PS.TEX` (đuôi viết hoa) là file duy nhất chứa
  `\documentclass`, chín file `.tex` còn lại chỉ là chương rời, nên trên Linux
  `find_root()` không thấy ứng viên nào và trả `no_root`. Trên Windows bài này parse
  bình thường, ra 90 entry BibTeX, và đó là bản đã nộp lên Hugging Face. Bản vá là một
  dòng — lọc theo `p.suffix.lower() == ".tex"` thay vì dựa vào `glob` — nhưng nó làm
  đổi đầu ra parse nên nhóm hoãn lại sau hạn nộp.
- **Hiệu năng `match_main.py`**: khoảng **5,63 triệu cặp** (entry, ứng viên) trên nhãn
  cả nhóm, trung bình 33,5 ứng viên mỗi entry. `features._ratio()` gọi
  `difflib.SequenceMatcher` một lần cho mỗi cặp, và cả 12 đặc trưng tốn ~227 µs mỗi
  cặp, nên một lần chạy mất 1,5–2 giờ trên một lõi. Chương trình không có cờ
  `--workers`. Không phải lỗi, nhưng là lý do nên chạy `baseline` và `logreg` song song
  bằng hai tiến trình với `--out-dir` khác nhau.

### Vì sao bỏ luật "họ tác giả đầu + năm" khỏi matcher (27/11)

Hửu Duy đo trên 500 publication dải 24120177, 27.342 entry:

| | |
|---|---|
| Nhãn luật này sinh thêm | 1.160 |
| Trong 730 nhãn so được tiêu đề, số nhãn có độ giống < 0,5 | **638 (87%)** |
| Entry có ≥ 2 ứng viên cùng họ cùng năm | 216 |

Phản ví dụ: hai bài ATLAS khác nhau, cùng "ATLAS Collaboration", cùng năm.

Ba lý do, không chỉ một:

1. **87% là cận dưới.** 430 nhãn không so được tiêu đề vì một bên thiếu `title` —
   đúng loại entry dễ khớp bừa nhất, nên tỉ lệ thật có thể cao hơn.
2. **216 entry ≥ 2 ứng viên khiến luật không xác định**, không chỉ thiếu chính xác:
   nhãn phụ thuộc thứ tự duyệt, chạy máy khác ra khác. Trái với M3 câu 4 ý 4
   ("thuật toán mà nhóm định ra trước").
3. **Hỏng cả hai đầu.** Nhãn tự động phủ cả train lẫn test, nên 1.160 nhãn sai mỗi
   người (≈ 5.800 cả nhóm) vừa là đầu vào sai vừa là đáp án sai.

Bỏ luật này **không ảnh hưởng chỉ tiêu**: mục 4 đếm 500 *publication* gán tự động
mỗi người chứ không đếm 500 nhãn, và mục 2 đã chốt entry không khớp vẫn có dòng
với `null`. Kết quả chỉ là nhiều dòng `null` hơn.

### Chuẩn hoá tên tác giả: bốn lỗi đã vá ngày 27/11

Đo trên dải 24120053 — 1.390.019 chuỗi tác giả BibTeX, 1.352.172 chuỗi Semantic
Scholar, 217.892 khoá tác giả S2 khác nhau.

| lỗi | mức trước khi vá | cách vá |
|---|---|---|
| `\bibnamefont` bị đọc thành lệnh dấu `\b` | **76.387 (5,5%)** trên 277 publication | thêm chốt `(?![a-zA-Z])` cho lệnh dấu viết bằng chữ cái, `bib_dedup.py` |
| `et al.` nuốt họ tác giả | 8.081 (0,581%), gần như chỉ ở phía BibTeX | cắt đuôi `et al.` trước khi tách họ/tên |
| S2 ghi dấu sắc bằng nháy đơn trần (`Cr'epel`) | 3.891 | xoá nháy khi đứng trước chữ **thường** |
| Umlaut lệch hai phía (`Blümlein`/`Blumlein`) | 338 tên | thêm **khoá phụ**, giữ nguyên khoá chính |

Ba điểm cần nhớ khi đụng lại `src/matching/clean.py`:

- **Đừng xoá hết nháy đơn.** 2.935 chuỗi có nháy đơn là tên thật (`O'Brien`,
  `D'Agostino`); hai phía vốn đã ghi giống nhau nên xoá là phá chúng.
- **Đừng bỏ fold ae/oe/ue.** Đo trên 217.892 khoá S2: fold khớp 2.329 tên, chỉ bỏ
  dấu khớp 338. Fold vẫn là khoá chính, bỏ dấu chỉ là khoá phụ.
- **Nháy trong tiêu đề là sở hữu cách**, không phải dấu. Việc sửa nháy chỉ áp dụng
  cho tên tác giả, không áp dụng cho `clean_title`.

Hai điểm Hửu Duy soát lại ngày 27/11:

- **Thứ tự quan trọng.** `_QUOTE_ACCENT_RE` phải chạy khi chuỗi còn nguyên hoa
  thường. Dời xuống sau `.lower()` thì `O'Brien` đã thành `o'brien`, nháy đứng
  trước chữ thường nên bị xoá — đúng lỗi bản vá muốn tránh. Nhìn regex tưởng an
  toàn vì nó "chỉ xoá trước chữ thường", nên chỗ này rất dễ sai.
  `test_quote_regex_runs_before_lowercasing` chặn.
- **Thêm `Author.matches()` thôi chưa đủ**, chỗ gọi phải dùng nó. Vì vậy
  `clean.py` cung cấp sẵn `author_key_set()`, `authors_match()` và
  `first_author_matches()` — matcher gọi thẳng, không tự ghép khoá.

Ưu tiên theo số của Hửu Duy (đếm *cặp entry–reference thật sự trượt*, sát với MRR
hơn là đếm tên): umlaut chỉ chiếm ~10/70 cặp mất, nên là mục thấp nhất. Thứ tự
thi công: `\bibnamefont` → `et al.` → nháy đơn → umlaut.

Hai ca biên còn lại, Hửu Duy soát 27/11 (0 cặp bị ảnh hưởng trên dải 24120177):

- **`"Tên tổ chức, Generic"` vẫn trượt**: `Gemini, Team` không gặp `Gemini Team`,
  `GLM, Team` không gặp `GLM Team`. Khoảng 20 tên kiểu này trên `parsed/`.
  **Cố ý không sửa.** Ca này cùng dạng hệt `Zhang, Research` — đều là
  `"<từ thường>, <từ chung>"` — nên bất kỳ luật nào cứu được `Gemini, Team` cũng
  sẽ lại biến `Zhang, Research` thành tổ chức `zhang research`. Phân biệt hai cái
  đó đòi phải biết `Gemini` là tên tổ chức còn `Zhang` là họ người, tức cần từ
  điển, không phải việc của một luật chuỗi. Đổi lấy 20 tên thì không đáng.
- `{The ATLAS Collaboration}` với `A. Collaboration`: **đã sửa**, `_org_words` bỏ
  `the` ở đầu trước khi so, vì giữ lại thì hai dãy từ lệch độ dài.

Còn lại chưa xử lý:

- Nháy đơn đứng trước chữ **hoa** mà thật ra là dấu (`'Swierczewska` = `Świerczewska`)
  vẫn bị bỏ sót.
- 1.237 tên có umlaut không khớp được bằng cả hai dạng khoá.
- Tên viết họ trước không có dấu phẩy (`Nguyen Van An`, `Zhang Wei`) bị hiểu theo
  thứ tự phương Tây.

⚠️ Lỗi `\bibnamefont` nằm ở `src/parser/bib_dedup.py` nên **phải parse lại** mới
thấy kết quả. Ba lỗi còn lại ở `src/matching/clean.py`, chỉ ảnh hưởng lúc so khớp.