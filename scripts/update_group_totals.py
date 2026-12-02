"""Cập nhật số gộp 5 thành viên (Nhóm 04) vào poster/m3-poster.pptx và notebooks/m3-features.ipynb.

Mặc định tính từ labels/auto/*.pubs.json + labels/manual/*.jsonl. Khi Hoàng gửi số chốt,
truyền thẳng các số đó (cờ nào bỏ trống thì lấy giá trị tính từ labels/):

    python scripts/update_group_totals.py --auto-entries 140037 --auto-matched 53418
    python scripts/update_group_totals.py --dry-run      # chỉ in, không ghi file

Cần python-pptx.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
POSTER = ROOT / "poster" / "m3-poster.pptx"
NOTEBOOK = ROOT / "notebooks" / "m3-features.ipynb"
LINE_PREFIX = "- Toàn Nhóm 04:"


def totals_from_labels() -> dict[str, int]:
    t = dict(manual_pubs=0, manual_entries=0, auto_pubs=0, auto_entries=0, auto_matched=0)
    for p in sorted((ROOT / "labels" / "auto").glob("*.pubs.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        t["auto_pubs"] += d["n_selected"]
        t["auto_entries"] += d["summary"]["total_entries"]
        t["auto_matched"] += d["summary"]["total_matched"]
    for p in sorted((ROOT / "labels" / "manual").glob("*.jsonl")):
        rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        t["manual_pubs"] += len({r["arxiv_id"] for r in rows})
        t["manual_entries"] += len(rows)
    return t


def poster_line(t: dict[str, int]) -> str:
    return (f"{LINE_PREFIX} {t['manual_pubs']} bài tay ({t['manual_entries']:,} entries) + "
            f"{t['auto_pubs']:,} tự động ({t['auto_entries']:,} entries, {t['auto_matched']:,} khớp).")


def update_poster(t: dict[str, int]) -> None:
    prs = Presentation(str(POSTER))
    hits = [para for slide in prs.slides for sh in slide.shapes if sh.has_text_frame
            for para in sh.text_frame.paragraphs if para.text.startswith(LINE_PREFIX)]
    if len(hits) != 1:
        raise SystemExit(f"Poster: cần đúng 1 dòng bắt đầu bằng '{LINE_PREFIX}', tìm thấy {len(hits)}")
    runs = hits[0].runs
    runs[0].text = poster_line(t)  # giữ định dạng run đầu
    for r in runs[1:]:
        r.text = ""
    prs.save(str(POSTER))


def update_notebook(t: dict[str, int]) -> None:
    nb = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    md = "".join(nb["cells"][0]["source"])
    total_pubs = t["manual_pubs"] + t["auto_pubs"]
    total_entries = t["manual_entries"] + t["auto_entries"]
    new_md, n = re.subn(r"\(`[\d,]+` bài, `[\d,]+` entries\)",
                        f"(`{total_pubs:,}` bài, `{total_entries:,}` entries)", md)
    if n != 1:
        raise SystemExit("Notebook: không tìm thấy cụm '(`N` bài, `M` entries)' trong ô mở đầu")
    nb["cells"][0]["source"] = new_md.splitlines(keepends=True)
    override = "GROUP_OVERRIDE = dict(" + ", ".join(f"{k}={v}" for k, v in t.items()) + ")"
    for cell in nb["cells"]:
        src = "".join(cell["source"])
        if "GROUP_OVERRIDE = " in src:
            src = re.sub(r"^GROUP_OVERRIDE = .*$", override + "  # số chốt", src, count=1, flags=re.M)
            cell["source"] = src.splitlines(keepends=True)
            break
    else:
        raise SystemExit("Notebook: không tìm thấy dòng GROUP_OVERRIDE")
    NOTEBOOK.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("manual_pubs", "manual_entries", "auto_pubs", "auto_entries", "auto_matched"):
        ap.add_argument("--" + k.replace("_", "-"), type=int, dest=k)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    t = totals_from_labels()
    t.update({k: v for k, v in vars(a).items() if k in t and v is not None})
    print(poster_line(t))
    if a.dry_run:
        return
    update_poster(t)
    update_notebook(t)
    print(f"Đã cập nhật {POSTER.relative_to(ROOT)} và {NOTEBOOK.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
