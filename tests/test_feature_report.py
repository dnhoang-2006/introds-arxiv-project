"""Test cho scripts/feature_report.py — số liệu biện minh đặc trưng."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_spec = importlib.util.spec_from_file_location(
    "feature_report", ROOT / "scripts" / "feature_report.py")
feature_report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(feature_report)

from src.matching.features import FEATURE_NAMES  # noqa: E402
from src.matching.label_io import Pair  # noqa: E402


# --- AUC ------------------------------------------------------------------

def test_auc_tach_hoan_toan_la_1():
    assert feature_report.auc([3.0, 4.0, 5.0], [0.0, 1.0, 2.0]) == 1.0


def test_auc_tach_nguoc_hoan_toan_la_0():
    assert feature_report.auc([0.0, 1.0], [2.0, 3.0]) == 0.0


def test_auc_hai_phan_phoi_giong_het_la_0_5():
    """Mọi giá trị hoà nhau -> hạng trung bình -> đúng 0,5, không phải 0 hay 1."""
    assert feature_report.auc([1.0, 1.0, 1.0], [1.0, 1.0, 1.0]) == 0.5


def test_auc_xu_ly_hoa_mot_phan():
    # pos = [1, 2], neg = [1, 0]: cặp (1,1) hoà tính 0.5, (1,0) thắng,
    # (2,1) thắng, (2,0) thắng -> (0.5 + 1 + 1 + 1) / 4
    assert feature_report.auc([1.0, 2.0], [1.0, 0.0]) == pytest.approx(0.875)


def test_auc_tra_none_khi_thieu_mot_lop():
    assert feature_report.auc([], [1.0]) is None
    assert feature_report.auc([1.0], []) is None


# --- report ---------------------------------------------------------------

def _pair(label: int, **kw) -> Pair:
    base = dict(
        arxiv_id="2507.00001", citation_key="k0", cand_arxiv_id="2301.00001",
        label=label, method="manual",
        entry_title="deep learning for graphs", entry_authors=["Smith, John"],
        entry_year=2023, entry_doi=None, entry_url=None,
        cand_title="deep learning for graphs", cand_authors=["Smith, John"],
        cand_year=2023, cand_venue=None,
    )
    base.update(kw)
    return Pair(**base)


def test_report_co_du_mot_dong_moi_dac_trung():
    rows = feature_report.report([_pair(1), _pair(0, cand_title="xyz unrelated")])
    assert [r["feature"] for r in rows] == list(FEATURE_NAMES)


def test_report_dac_trung_tach_duoc_thi_auc_cao():
    pairs = ([_pair(1) for _ in range(5)]
             + [_pair(0, cand_title="hoan toan khac", cand_authors=["Zed, Q"])
                for _ in range(5)])
    rows = {r["feature"]: r for r in feature_report.report(pairs)}
    assert rows["title_sim"]["auc"] > 0.9
    assert rows["title_sim"]["pos"] > rows["title_sim"]["neg"]


def test_report_danh_dau_dac_trung_chet_bang_phu_0():
    """Không cặp nào có url/doi -> arxiv_in_url và arxiv_in_doi phủ 0%."""
    rows = {r["feature"]: r for r in feature_report.report([_pair(1), _pair(0)])}
    assert rows["arxiv_in_url"]["cover"] == 0.0
    assert rows["arxiv_in_doi"]["cover"] == 0.0


def test_report_phu_dem_dung_ti_le_khac_khong():
    pairs = [_pair(1, entry_url="https://arxiv.org/abs/2301.00001"),
             _pair(0, cand_title="khac"),
             _pair(0, cand_title="khac"),
             _pair(0, cand_title="khac")]
    rows = {r["feature"]: r for r in feature_report.report(pairs)}
    assert rows["arxiv_in_url"]["cover"] == pytest.approx(0.25)


def test_report_dac_trung_khoang_cach_cho_auc_duoi_0_5():
    """year_diff: cặp đúng có giá trị NHỎ, nên AUC < 0,5 là đúng chứ không phải lỗi."""
    pairs = ([_pair(1, entry_year=2023, cand_year=2023) for _ in range(5)]
             + [_pair(0, entry_year=2023, cand_year=2016, cand_title="khac")
                for _ in range(5)])
    rows = {r["feature"]: r for r in feature_report.report(pairs)}
    assert rows["year_diff"]["auc"] < 0.5
    assert rows["year_diff"]["pos"] < rows["year_diff"]["neg"]


def test_report_tren_tap_chi_co_cap_am_van_chay():
    rows = {r["feature"]: r for r in feature_report.report([_pair(0), _pair(0)])}
    assert rows["title_sim"]["auc"] is None       # thiếu lớp dương
    assert rows["title_sim"]["cover"] == 1.0
