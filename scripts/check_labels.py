"""Kiểm nhãn tay sau khi parse lại: nhãn nào còn dùng được, nhãn nào mồ côi.

Chạy sau MỌI lần merge PR đụng tầng parse, trước khi gán tiếp.

Nhãn mồ côi là gì
-----------------
Một nhãn là ánh xạ `(arxiv_id, citation_key) -> groundtruth_arxiv_id`. Parse lại
chỉ phá nhãn khi **tập citation_key đổi** — entry biến mất hoặc đổi khoá. Khi đó
nhãn trỏ vào một entry không còn tồn tại: `load_labels` vẫn đọc nó, nhưng
`build_candidates` không bao giờ dùng tới, nên nó âm thầm biến mất khỏi tập
huấn luyện mà không ai biết.

Cái gì KHÔNG phá nhãn
---------------------
Parse lại làm sạch `title`, điền thêm `year`/`doi`/`url` thì nhãn **vẫn đúng**.
Nhãn nói "mục trích dẫn này trỏ tới bài arXiv kia" — bóc tiêu đề đẹp hơn không
làm nó trỏ sang bài khác. Danh sách ứng viên cũng không đổi: ứng viên đến từ
`corpus/<pub>/references.json` (Semantic Scholar), parse không đụng tới.

Nên chỉ PR nào đổi **tập entry** mới bắt gán lại, và chỉ gán lại đúng những
entry mồ côi, không phải cả bài.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402
from matching.label_io import load_entries  # noqa: E402

MIN_LABELS = 20          # schema_m3 mục 4
N_PUBS = 5               # schema_m3 mục 4


def load_manual(path: Path) -> list[dict]:
    if not path.is_file():
        raise SystemExit(f"Không thấy {path}. Chưa gán nhãn nào?")
    out = []
    for n, line in enumerate(path.open(encoding="utf-8"), 1):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path}:{n} không phải JSON hợp lệ: {exc}") from exc
    return out


def check(rows: list[dict], *, parsed_root: Path | None = None) -> dict:
    by_pub: dict[str, list[dict]] = {}
    for r in rows:
        by_pub.setdefault(r["arxiv_id"], []).append(r)

    pubs = []
    for aid, labs in sorted(by_pub.items()):
        keys = {e.get("citation_key") for e in load_entries(aid, parsed_root)}
        orphan = [l for l in labs if l["citation_key"] not in keys] if keys else []
        matched = sum(1 for l in labs if l.get("groundtruth_arxiv_id"))
        # Nhãn mồ côi không vào tập huấn luyện, nên trừ khỏi số đếm để biết
        # con số THẬT so với ngưỡng 20.
        matched_live = sum(1 for l in labs
                           if l.get("groundtruth_arxiv_id") and l["citation_key"] in keys)
        pubs.append({
            "arxiv_id": aid,
            "n_entry_parsed": len(keys),
            "n_label": len(labs),
            "n_matched": matched,
            "n_matched_live": matched_live,
            "orphan": orphan,
            "con_lai": len(keys - {l["citation_key"] for l in labs}),
        })
    return {"pubs": pubs, "n_rows": len(rows)}


def report(res: dict) -> int:
    pubs = res["pubs"]
    print(f"\n{'arxiv_id':<14}{'entry':>7}{'đã gán':>8}{'còn lại':>9}"
          f"{'khác null':>11}{'mồ côi':>8}  tình trạng")
    print("-" * 82)
    rc = 0
    for p in pubs:
        n_orphan = len(p["orphan"])
        if p["n_entry_parsed"] == 0:
            trang_thai, rc = "KHÔNG THẤY parsed/ — parse lại bài này", 1
        elif n_orphan:
            trang_thai, rc = f"GÁN LẠI {n_orphan} entry", 1
        elif p["con_lai"]:
            trang_thai = f"chưa xong, còn {p['con_lai']}"
        elif p["n_matched_live"] < MIN_LABELS:
            trang_thai, rc = f"THIẾU (cần >= {MIN_LABELS}) — đổi bài khác", 1
        else:
            trang_thai = "OK"
        print(f"{p['arxiv_id']:<14}{p['n_entry_parsed']:>7}{p['n_label']:>8}"
              f"{p['con_lai']:>9}{p['n_matched_live']:>11}{n_orphan:>8}  {trang_thai}")

    tong_orphan = sum(len(p["orphan"]) for p in pubs)
    print(f"\n{res['n_rows']} nhãn, {sum(p['n_matched_live'] for p in pubs)} khác null "
          f"và còn dùng được, {tong_orphan} mồ côi.")

    if tong_orphan:
        print("\nNhãn mồ côi — citation_key không còn trong parsed/:")
        for p in pubs:
            for l in p["orphan"][:5]:
                print(f"  {p['arxiv_id']}  {l['citation_key']}")
            if len(p["orphan"]) > 5:
                print(f"  {p['arxiv_id']}  ... và {len(p['orphan']) - 5} entry nữa")
        print("\nNhững dòng này nằm lại trong file nhưng KHÔNG được hỏi lại — entry "
              "tương ứng không còn tồn tại nên manual_label.py không có gì để hỏi. "
              "Chúng vô hại (build_candidates bỏ qua) nhưng cũng không tính vào "
              f"ngưỡng {MIN_LABELS}; cột 'khác null' ở trên đã trừ chúng ra.")
        print("Việc phải làm: chạy lại đúng lệnh manual_label.py cũ để gán những "
              "entry MỚI xuất hiện (cột 'còn lại'). Chỉ khi 'khác null' vẫn dưới "
              f"{MIN_LABELS} sau đó thì mới phải đổi sang bài khác.")

    if len(pubs) != N_PUBS:
        print(f"\nCẢNH BÁO: schema_m3 mục 4 quy định {N_PUBS} bài, đang có {len(pubs)}.")
        rc = 1
    if rc == 0:
        print("\nTất cả đạt. Chạy được model:")
        print("  python src/match_main.py --model logreg")
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Kiểm nhãn tay sau khi parse lại (M3)")
    ap.add_argument("--mssv", required=True)
    ap.add_argument("--labels", type=Path, default=None,
                    help="Mặc định labels/manual/<MSSV>.jsonl")
    ap.add_argument("--parsed-root", type=Path, default=None)
    a = ap.parse_args(argv)

    path = a.labels or (ROOT / "labels" / "manual" / f"{a.mssv}.jsonl")
    return report(check(load_manual(path), parsed_root=a.parsed_root))


if __name__ == "__main__":
    sys.exit(main())
