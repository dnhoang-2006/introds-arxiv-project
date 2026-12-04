# Nhãn Milestone 3

Định dạng và quy ước: xem `docs/schema_m3.md`.

    labels/manual/<MSSV>.jsonl    gán tay, 5 publication mỗi người, tối thiểu 20 nhãn mỗi bài
    labels/auto/<MSSV>.jsonl      matcher tự động, 500 publication mỗi người

Một dòng JSON mỗi nhãn:

    {"arxiv_id": "2507.06659", "citation_key": "vaswani2017",
     "groundtruth_arxiv_id": "1706.03762", "labeler": "24120053", "method": "manual"}

`groundtruth_arxiv_id` để `null` khi entry không khớp reference nào. Dòng đó vẫn
sinh hàng trong candidate matrix (dữ liệu âm) nhưng không vào mẫu số khi tính MRR@5.

## Vì sao nhãn được commit vào repo

Đề Milestone 3, mục *Source Code*, nói repo *"contains only source files ... and
excludes data files"*. Thư mục này là **ngoại lệ có chủ ý**, vì ba lý do:

1. **Đề yêu cầu tài liệu hoá nhãn ngay trong repo.** Mục *Data Labelling*:
   *"The internal format for these labels is up to the students but must be
   clearly documented in the group's repository and presented in the poster."*
2. **Việc chia tập làm trên toàn nhóm** (Q&A M3 câu 4 ý 3). Nhóm trưởng phải gom
   nhãn của cả 5 người để chạy `src/match_main.py` một lần; repo là chỗ chia sẻ
   duy nhất ai cũng có.
3. **Nhãn gán tay là dữ liệu do người tạo ra, không phải dữ liệu sinh lại được.**
   Mất là phải gán lại tay. Khác hẳn `parsed/` hay `corpus/` — chạy lại là có.

Nhãn cuối cùng vẫn được công bố trong bảng `predictions` của Hugging Face
dataset; bản trong repo là bản làm việc.

Mỗi người khoảng 4,5 MB (nhãn tự động) cộng 25 KB (nhãn tay), cả thư mục 22 MB. `labels/predictions/<MSSV>.jsonl` do `match_main.py` sinh ra thì **không** commit — nó dựng lại được từ nhãn và code.
