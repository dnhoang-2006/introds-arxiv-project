"""Số liệu biện minh cho từng đặc trưng, in ra bảng Markdown dán thẳng vào README.

Đề, mục Feature Engineering: *"Students must justify the creation of each feature
in the poster and the repository documentation, explaining the underlying idea.
This insight and idea should be illustrated with appropriate data analysis."*

Script này sinh phần "data analysis" đó. Với mỗi đặc trưng nó đo trên chính nhãn
của nhóm:

- `TB(+)` / `TB(-)`  giá trị trung bình trên cặp đúng và cặp sai
- `cách biệt`        TB(+) − TB(-). Gần 0 nghĩa là đặc trưng không phân biệt được gì.
- `AUC`              xác suất một cặp đúng lấy ngẫu nhiên có giá trị cao hơn một cặp
                     sai lấy ngẫu nhiên. 0,5 là vô dụng, 1,0 là tách hoàn toàn.
                     Tính bằng thống kê hạng Mann–Whitney, không cần thư viện ngoài.
- `phủ`              tỉ lệ cặp có giá trị khác 0. Đặc trưng phủ 0% là đặc trưng chết.

AUC quan trọng hơn cách biệt: một đặc trưng có thể lệch trung bình rất ít mà vẫn
xếp hạng tốt, và ngược lại.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from match_main import collect_queries  # noqa: E402
from matching.features import FEATURE_NAMES, feature_matrix  # noqa: E402
from matching.label_io import load_labels  # noqa: E402


def auc(pos: list[float], neg: list[float]) -> float | None:
    """AUC qua thống kê hạng Mann–Whitney, xử lý giá trị hoà bằng hạng trung bình.

    Không dùng sklearn để script này chạy được cả khi chưa cài.
    """
    if not pos or not neg:
        return None
    merged = sorted((v, i) for i, v in enumerate(pos + neg))
    ranks = [0.0] * len(merged)
    i = 0
    while i < len(merged):
        j = i
        while j + 1 < len(merged) and merged[j + 1][0] == merged[i][0]:
            j += 1
        avg = (i + j) / 2 + 1                      # hạng trung bình cho nhóm hoà
        for k in range(i, j + 1):
            ranks[merged[k][1]] = avg
        i = j + 1
    r_pos = sum(ranks[:len(pos)])
    return (r_pos - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def collect(labels_root=None, parsed_root=None, corpus_root=None, limit=None):
    labels = load_labels(labels_root)
    if not labels:
        raise SystemExit("Không có nhãn nào trong labels/. Gán nhãn trước đã.")
    queries = collect_queries(labels, parsed_root=parsed_root,
                              corpus_root=corpus_root, limit=limit, warn_out=None)
    pairs = [p for q in queries for p in q.pairs]
    if not pairs:
        raise SystemExit("Có nhãn nhưng không dựng được cặp nào — thiếu parsed/ hay corpus/.")
    return queries, pairs


def report(pairs) -> list[dict]:
    X = feature_matrix(pairs)
    y = [p.label for p in pairs]
    rows = []
    for col, name in enumerate(FEATURE_NAMES):
        vals = [row[col] for row in X]
        pos = [v for v, t in zip(vals, y) if t == 1]
        neg = [v for v, t in zip(vals, y) if t == 0]
        nz = sum(1 for v in vals if v != 0.0)
        rows.append({
            "feature": name,
            "pos": sum(pos) / len(pos) if pos else 0.0,
            "neg": sum(neg) / len(neg) if neg else 0.0,
            "auc": auc(pos, neg),
            "cover": nz / len(vals),
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Số liệu biện minh đặc trưng (M3)")
    ap.add_argument("--labels-root", type=Path, default=None)
    ap.add_argument("--parsed-root", type=Path, default=None)
    ap.add_argument("--corpus-root", type=Path, default=None)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args(argv)

    queries, pairs = collect(a.labels_root, a.parsed_root, a.corpus_root, a.limit)
    n_pos = sum(p.label for p in pairs)
    scorable = sum(1 for q in queries if q.scorable)

    print(f"\n{len(queries):,} entry có nhãn · {scorable:,} có reference đúng · "
          f"{len(queries) - scorable:,} không khớp gì")
    print(f"{len(pairs):,} cặp (hàng ma trận ứng viên) · {n_pos:,} dương "
          f"({n_pos / len(pairs):.2%}) · trung bình {len(pairs) / len(queries):.1f} "
          f"ứng viên mỗi entry\n")

    rows = report(pairs)
    print("| Đặc trưng | TB(+) | TB(−) | cách biệt | AUC | phủ |")
    print("|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: -(r["auc"] or 0)):
        a_ = f"{r['auc']:.3f}" if r["auc"] is not None else "—"
        print(f"| `{r['feature']}` | {r['pos']:.3f} | {r['neg']:.3f} | "
              f"{r['pos'] - r['neg']:+.3f} | {a_} | {r['cover']:.1%} |")

    dead = [r["feature"] for r in rows if r["cover"] == 0.0]
    weak = [r["feature"] for r in rows
            if r["cover"] > 0 and r["auc"] is not None and abs(r["auc"] - 0.5) < 0.02]
    # AUC < 0,5 KHÔNG phải lỗi: với đặc trưng đo khoảng cách (year_diff) thì giá trị
    # nhỏ mới nghĩa là khớp, nên nó phân biệt theo chiều ngược. Sức phân biệt là
    # |AUC − 0,5|, và model tự học dấu âm cho hệ số.
    rev = [r["feature"] for r in rows if r["auc"] is not None and r["auc"] < 0.48]
    if rev:
        print(f"\nPhân biệt theo chiều NGƯỢC (AUC < 0,5, giá trị nhỏ mới là khớp): "
              f"{', '.join(f'`{x}`' for x in rev)}. Đây là hành vi đúng của đặc trưng "
              f"đo khoảng cách; sức phân biệt là |AUC − 0,5| và model học hệ số âm.")
    if dead:
        print(f"\nĐặc trưng chết (phủ 0%): {', '.join(f'`{d}`' for d in dead)} — "
              f"không cặp nào có giá trị khác 0 trên dữ liệu này.")
    if weak:
        print(f"Đặc trưng gần như không phân biệt (AUC ≈ 0,5): "
              f"{', '.join(f'`{w}`' for w in weak)}.")
    print("\nTỉ lệ dương thấp là lý do LogisticRegression phải dùng "
          "class_weight=\"balanced\": đoán 'không khớp' cho mọi hàng cũng đã đạt "
          f"{1 - n_pos / len(pairs):.1%} accuracy mà MRR bằng 0.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
