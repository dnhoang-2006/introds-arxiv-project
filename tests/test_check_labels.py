"""Test cho scripts/check_labels.py — nhãn nào còn dùng được sau khi parse lại."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_spec = importlib.util.spec_from_file_location("check_labels", ROOT / "scripts" / "check_labels.py")
check_labels = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_labels)

import config  # noqa: E402


def _parsed(root: Path, aid: str, keys: list[str]) -> None:
    d = root / config.pub_key(aid)
    d.mkdir(parents=True, exist_ok=True)
    (d / "bibtex.jsonl").write_text(
        "\n".join(json.dumps({"arxiv_id": aid, "citation_key": k, "title": f"T {k}"})
                  for k in keys), encoding="utf-8")


def _labels(aid: str, keys: list[str], *, matched: int | None = None) -> list[dict]:
    n = len(keys) if matched is None else matched
    return [{"arxiv_id": aid, "citation_key": k,
             "groundtruth_arxiv_id": f"2301.{i:05d}" if i < n else None,
             "labeler": "24120053", "method": "manual"}
            for i, k in enumerate(keys)]


def test_khong_co_mo_coi_khi_tap_key_khong_doi(tmp_path):
    keys = [f"k{i}" for i in range(25)]
    _parsed(tmp_path, "2507.00001", keys)
    res = check_labels.check(_labels("2507.00001", keys), parsed_root=tmp_path)
    p = res["pubs"][0]
    assert p["orphan"] == []
    assert p["con_lai"] == 0
    assert p["n_matched_live"] == 25


def test_parse_lai_doi_truong_nhung_giu_key_thi_nhan_van_song(tmp_path):
    """Đây là ca thường gặp: PR làm sạch title/year/doi, tập citation_key y nguyên."""
    keys = [f"k{i}" for i in range(22)]
    _parsed(tmp_path, "2507.00002", keys)
    labs = _labels("2507.00002", keys)
    # parse lại: cùng key, title khác hẳn
    d = tmp_path / config.pub_key("2507.00002")
    (d / "bibtex.jsonl").write_text(
        "\n".join(json.dumps({"arxiv_id": "2507.00002", "citation_key": k,
                              "title": f"Tiêu đề đã làm sạch {k}", "year": 2023})
                  for k in keys), encoding="utf-8")
    res = check_labels.check(labs, parsed_root=tmp_path)
    assert res["pubs"][0]["orphan"] == []
    assert res["pubs"][0]["n_matched_live"] == 22


def test_entry_bien_mat_thi_nhan_thanh_mo_coi(tmp_path):
    labs = _labels("2507.00003", [f"k{i}" for i in range(25)])
    _parsed(tmp_path, "2507.00003", [f"k{i}" for i in range(22)])   # mất k22,k23,k24
    p = check_labels.check(labs, parsed_root=tmp_path)["pubs"][0]
    assert [l["citation_key"] for l in p["orphan"]] == ["k22", "k23", "k24"]
    assert p["n_label"] == 25
    assert p["n_matched_live"] == 22        # mồ côi bị trừ khỏi số đếm


def test_entry_moi_xuat_hien_thi_tinh_la_con_lai(tmp_path):
    """PR #60 cứu được file .bib bị bỏ -> entry nhiều lên, phải gán thêm."""
    labs = _labels("2507.00004", [f"k{i}" for i in range(10)])
    _parsed(tmp_path, "2507.00004", [f"k{i}" for i in range(30)])
    p = check_labels.check(labs, parsed_root=tmp_path)["pubs"][0]
    assert p["orphan"] == []
    assert p["con_lai"] == 20


def test_mo_coi_bi_tru_khoi_so_dem_nguong_20(tmp_path):
    """21 nhãn khác null nhưng 3 mồ côi -> thật ra chỉ còn 18, dưới ngưỡng."""
    keys = [f"k{i}" for i in range(21)]
    labs = _labels("2507.00005", keys)
    _parsed(tmp_path, "2507.00005", keys[:18])
    p = check_labels.check(labs, parsed_root=tmp_path)["pubs"][0]
    assert p["n_matched"] == 21
    assert p["n_matched_live"] == 18


def test_thieu_parsed_bao_loi_chu_khong_im_lang(tmp_path, capsys):
    labs = _labels("2507.00006", [f"k{i}" for i in range(25)])
    rc = check_labels.report(check_labels.check(labs, parsed_root=tmp_path))
    out = capsys.readouterr().out
    assert rc == 1
    assert "KHÔNG THẤY parsed/" in out


def test_report_bao_dat_chi_khi_du_nam_bai_va_du_nguong(tmp_path, capsys):
    rows = []
    for i in range(5):
        aid = f"2507.0001{i}"
        keys = [f"k{j}" for j in range(25)]
        _parsed(tmp_path, aid, keys)
        rows += _labels(aid, keys)
    rc = check_labels.report(check_labels.check(rows, parsed_root=tmp_path))
    out = capsys.readouterr().out
    assert rc == 0
    assert "Tất cả đạt" in out
    assert "CẢNH BÁO" not in out


def test_report_canh_bao_khi_khong_du_nam_bai(tmp_path, capsys):
    rows = []
    for i in range(3):
        aid = f"2507.0002{i}"
        keys = [f"k{j}" for j in range(25)]
        _parsed(tmp_path, aid, keys)
        rows += _labels(aid, keys)
    rc = check_labels.report(check_labels.check(rows, parsed_root=tmp_path))
    assert rc == 1
    assert "đang có 3" in capsys.readouterr().out


def test_report_bao_thieu_khi_duoi_nguong_20(tmp_path, capsys):
    rows = []
    for i in range(5):
        aid = f"2507.0003{i}"
        keys = [f"k{j}" for j in range(25)]
        _parsed(tmp_path, aid, keys)
        rows += _labels(aid, keys, matched=19 if i == 2 else 25)
    rc = check_labels.report(check_labels.check(rows, parsed_root=tmp_path))
    out = capsys.readouterr().out
    assert rc == 1
    assert "THIẾU" in out
    assert "2507.00032" in out


def test_load_manual_bao_dung_so_dong_khi_json_hong(tmp_path):
    import pytest
    p = tmp_path / "x.jsonl"
    p.write_text('{"arxiv_id":"a","citation_key":"k"}\nkhong-phai-json\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="x.jsonl:2"):
        check_labels.load_manual(p)


def test_load_manual_bo_qua_dong_trong(tmp_path):
    p = tmp_path / "x.jsonl"
    p.write_text('{"arxiv_id":"a","citation_key":"k"}\n\n\n', encoding="utf-8")
    assert len(check_labels.load_manual(p)) == 1
