"""tests/test_match_main.py — chia tập, MRR@5 và bảng predictions.

Ba thứ đáng kiểm nhất, vì sai là hỏng âm thầm chứ không văng lỗi:

1. Tập Q loại entry `groundtruth_arxiv_id = null` khỏi **mẫu số** MRR nhưng
   **vẫn giữ hàng** trong `predictions` (M3 câu 4 ý 2).
2. Chia tập theo **publication**, không theo entry — hai entry cùng bài rơi vào
   train với test khác nhau là rò rỉ dữ liệu.
3. `--mask-ids` phải ép đúng các đặc trưng định danh về 0, không đụng cái khác.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.match_main import (
    DEFAULT_N_TEST, DEFAULT_N_VALID, K, PARTITIONS, Query, _print, _split_by_method,
    _split_warnings, collect_queries, mrr_at_k, prediction_rows, rank_query,
    reciprocal_rank, run, split_publications,
)
from src.matching.features import FEATURE_NAMES, ID_FEATURES, pair_features
from src.matching.label_io import Label, Pair, load_labels

MSSV = "24120053"


def _pub(aid: str) -> str:
    return aid.replace(".", "-")


@pytest.fixture
def tree(tmp_path: Path):
    """Dựng labels/ + parsed/ + corpus/ giả cho `n_pub` publication.

    Mỗi bài: 3 entry, 4 reference. Entry 1 và 2 khớp reference 1 và 2; entry 3
    cố ý không khớp gì (nhãn null) để kiểm tập Q.
    """
    def build(n_pub: int = 4, method: str = "manual"):
        labels_dir = tmp_path / "labels" / method
        labels_dir.mkdir(parents=True)
        rows = []
        for i in range(n_pub):
            aid = f"2507.0{6659 + i}"
            pdir = tmp_path / "parsed" / _pub(aid)
            cdir = tmp_path / "corpus" / _pub(aid)
            pdir.mkdir(parents=True)
            cdir.mkdir(parents=True)

            entries = [
                {"citation_key": "vaswani2017", "title": "Attention Is All You Need",
                 "authors": ["Vaswani, Ashish"], "year": 2017, "doi": None, "url": None},
                {"citation_key": "he2016", "title": "Deep Residual Learning",
                 "authors": ["He, Kaiming"], "year": 2016, "doi": None,
                 "url": "https://arxiv.org/abs/1512.03385"},
                {"citation_key": "nomatch", "title": "A Book Nobody Indexed",
                 "authors": ["Nobody, A."], "year": 1990, "doi": None, "url": None},
            ]
            (pdir / "bibtex.jsonl").write_text(
                "\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")

            refs = [
                {"ref_arxiv_id": "1706.03762", "has_arxiv_id": True,
                 "ref_title": "Attention Is All You Need",
                 "ref_authors": ["Ashish Vaswani"], "ref_year": 2017},
                {"ref_arxiv_id": "1512.03385", "has_arxiv_id": True,
                 "ref_title": "Deep Residual Learning for Image Recognition",
                 "ref_authors": ["Kaiming He"], "ref_year": 2016},
                {"ref_arxiv_id": "1409.1556", "has_arxiv_id": True,
                 "ref_title": "Very Deep Convolutional Networks",
                 "ref_authors": ["Karen Simonyan"], "ref_year": 2014},
                {"ref_arxiv_id": "1810.04805", "has_arxiv_id": True,
                 "ref_title": "BERT Pre-training of Deep Bidirectional Transformers",
                 "ref_authors": ["Jacob Devlin"], "ref_year": 2018},
            ]
            (cdir / "references.json").write_text(
                json.dumps({"arxiv_id": aid, "status": "ok", "references": refs}),
                encoding="utf-8")

            for key, gt in (("vaswani2017", "1706.03762"),
                            ("he2016", "1512.03385"),
                            ("nomatch", None)):
                rows.append({"arxiv_id": aid, "citation_key": key,
                             "groundtruth_arxiv_id": gt, "labeler": MSSV,
                             "method": method})
        (labels_dir / f"{MSSV}.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return tmp_path
    return build


def _run(root: Path, **kw):
    return run(labels_root=root / "labels", parsed_root=root / "parsed",
               corpus_root=root / "corpus", out_dir=root / "pred",
               n_test=1, n_valid=1, **kw)


# ----------------------------------------------------------------- tập Q

def test_null_label_keeps_row_but_leaves_q_set(tree):
    root = tree(4)
    res = _run(root, model_name="baseline")
    m = res["metrics"]
    # 4 bài × 3 entry = 12 entry, trong đó 4 entry nhãn null
    assert m["n_queries"] == 12
    assert sum(m[p]["n_queries"] for p in ("train", "valid", "test")) == 12
    assert sum(m[p]["n_scorable"] for p in ("train", "valid", "test")) == 8

    rows = [json.loads(l) for l in (root / "pred" / f"{MSSV}.jsonl").open(encoding="utf-8")]
    assert len(rows) == 12, "entry nhãn null vẫn phải có hàng trong predictions"
    assert sum(1 for r in rows if r["groundtruth_arxiv_id"] is None) == 4


def test_mrr_ignores_unscorable_queries():
    q_ok = Query("a", "k1", MSSV, "manual", "X", [])
    q_null = Query("a", "k2", MSSV, "manual", None, [])
    mrr, n = mrr_at_k([(q_ok, ["X"]), (q_null, ["Y"])])
    assert (mrr, n) == (1.0, 1), "entry null không được kéo MRR xuống"


@pytest.mark.parametrize(("gt", "top", "want"), [
    ("X", ["X", "a", "b"], 1.0),
    ("X", ["a", "X", "b"], 0.5),
    ("X", ["a", "b", "X"], 1 / 3),
    ("X", ["a", "b", "c"], 0.0),
    (None, ["X"], 0.0),
])
def test_reciprocal_rank(gt, top, want):
    assert reciprocal_rank(gt, top) == pytest.approx(want)


# ----------------------------------------------------------------- chia tập

def test_split_is_by_publication_not_by_entry(tree):
    root = tree(4)
    labels = load_labels(root / "labels")
    qs = collect_queries(labels, parsed_root=root / "parsed", corpus_root=root / "corpus")
    part = split_publications(qs, n_test=1, n_valid=1)
    for q in qs:
        assert q.arxiv_id in part
    # mọi entry của cùng một bài phải cùng một tập
    seen: dict[str, set[str]] = {}
    for q in qs:
        seen.setdefault(q.arxiv_id, set()).add(part[q.arxiv_id])
    assert all(len(v) == 1 for v in seen.values())
    assert sorted(part.values()).count("test") == 1


def test_split_is_deterministic_for_a_seed(tree):
    root = tree(6)
    labels = load_labels(root / "labels")
    qs = collect_queries(labels, parsed_root=root / "parsed", corpus_root=root / "corpus")
    a = split_publications(qs, seed=7, n_test=1, n_valid=1)
    b = split_publications(qs, seed=7, n_test=1, n_valid=1)
    assert a == b


def test_manual_and_auto_both_reach_test_set():
    """Test phải có cả nhãn tay lẫn nhãn tự động, không chỉ một loại.

    Nhãn tay đáng tin hơn nhiều; Test thiếu nhãn tay thì MRR chỉ đang đo lại
    chính matcher luật đã sinh ra nhãn tự động, không đo thêm được gì.
    """
    qs_manual = [Query(f"m{i}", "k", MSSV, "manual", "X", []) for i in range(3)]
    qs_auto = [Query(f"a{i}", "k", MSSV, "auto", "X", []) for i in range(3)]
    part = split_publications(qs_manual + qs_auto, n_test=1, n_valid=1)
    test_pubs = [a for a, v in part.items() if v == "test"]
    assert len(test_pubs) == 2
    assert any(a.startswith("m") for a in test_pubs)
    assert any(a.startswith("a") for a in test_pubs)


# ----------------------------------------------------------------- model

def test_baseline_ranks_by_title_alone(tree):
    root = tree(4)
    res = _run(root, model_name="baseline")
    assert res["metrics"]["test"]["mrr@5"] == pytest.approx(1.0), \
        "tiêu đề trong fixture khớp gần như hoàn hảo nên baseline phải đạt 1.0"


def test_logreg_runs_and_reports_coefficients(tree):
    root = tree(6)
    res = _run(root, model_name="logreg")
    assert res["metrics"]["model"] == "logreg"
    coef = res["metrics"].get("coefficients")
    assert coef and set(coef) == set(FEATURE_NAMES)


def test_logreg_survives_single_class_training_set(tree):
    """Chạy thử với --limit nhỏ có thể cho tập train toàn nhãn âm."""
    root = tree(4)
    res = _run(root, model_name="logreg", limit=2)
    assert "test" in res["metrics"]


# ----------------------------------------------------------------- che định danh

def test_mask_ids_zeroes_only_identifier_features():
    p = Pair(arxiv_id="a", citation_key="k", cand_arxiv_id="1512.03385", label=1,
             method="manual", entry_title="Deep Residual Learning",
             entry_authors=["He, Kaiming"], entry_year=2016, entry_doi=None,
             entry_url="https://arxiv.org/abs/1512.03385",
             cand_title="Deep Residual Learning for Image Recognition",
             cand_authors=["Kaiming He"], cand_year=2016, cand_venue=None)
    plain = dict(zip(FEATURE_NAMES, pair_features(p)))
    masked = dict(zip(FEATURE_NAMES, pair_features(p, mask_ids=True)))

    assert plain["arxiv_in_url"] == 1.0
    assert all(masked[n] == 0.0 for n in ID_FEATURES)
    for n in FEATURE_NAMES:
        if n not in ID_FEATURES:
            assert masked[n] == plain[n], f"{n} không được đụng tới"


def test_mask_ids_changes_nothing_else_in_the_run(tree):
    root = tree(4)
    plain = _run(root, model_name="baseline")
    masked = _run(root, model_name="baseline", mask_ids=True)
    assert masked["metrics"]["mask_ids"] is True
    # baseline chỉ dùng tiêu đề nên che định danh không đổi thứ hạng
    assert masked["metrics"]["test"]["mrr@5"] == plain["metrics"]["test"]["mrr@5"]


# ----------------------------------------------------------------- predictions

def test_predictions_has_exactly_eight_columns(tree):
    root = tree(4)
    _run(root, model_name="baseline")
    rows = [json.loads(l) for l in (root / "pred" / f"{MSSV}.jsonl").open(encoding="utf-8")]
    want = ["arxiv_id", "partition", "citation_key", "groundtruth_arxiv_id",
            *[f"cand_{i}" for i in range(1, K + 1)]]
    assert list(rows[0].keys()) == want
    assert all(r["partition"] in ("train", "valid", "test") for r in rows)


def test_predictions_pads_with_null_when_fewer_than_five_candidates():
    """M3 câu 4 ý 5: dưới 5 candidate thì điền null vào ô thiếu."""
    q = Query("a", "k", MSSV, "manual", "X", [])
    rows = prediction_rows({"train": [(q, ["X", "Y"])], "valid": [], "test": []},
                           {"a": "train"})
    r = rows[MSSV][0]
    assert (r["cand_1"], r["cand_2"]) == ("X", "Y")
    assert r["cand_3"] is r["cand_4"] is r["cand_5"] is None


def test_predictions_grouped_by_labeler():
    qs = [Query("a", "k", "24120053", "manual", "X", []),
          Query("b", "k", "24120177", "manual", "Y", [])]
    rows = prediction_rows(
        {"train": [(qs[0], ["X"]), (qs[1], ["Y"])], "valid": [], "test": []},
        {"a": "train", "b": "train"})
    assert set(rows) == {"24120053", "24120177"}


# ----------------------------------------------------------------- lỗi đầu vào

def test_empty_labels_dir_is_a_clear_error(tmp_path):
    (tmp_path / "labels").mkdir()
    with pytest.raises(ValueError, match="Không có nhãn nào"):
        run(labels_root=tmp_path / "labels", write=False)


def test_labels_without_parsed_data_is_a_clear_error(tmp_path, tree):
    root = tree(2)
    with pytest.raises(ValueError, match="không dựng được ứng viên"):
        run(labels_root=root / "labels", parsed_root=tmp_path / "khong-co",
            corpus_root=tmp_path / "khong-co", write=False)


def test_default_split_sizes_match_the_group_decision():
    """Đề: 1 pub tay + 1 pub tự động MỖI THÀNH VIÊN cho Test và cho Valid.

    "the one-publication counts ... are per-member quantities" — nhóm 5 người
    nên tổng thành 5 + 5 như bảng schema_m3 mục 6, nhưng số cấu hình ở đây là
    số mỗi người.
    """
    assert DEFAULT_N_TEST == 1
    assert DEFAULT_N_VALID == 1


def test_split_chia_deu_moi_thanh_vien_mot_publication():
    """Mỗi thành viên phải có đúng 1 pub tay + 1 pub auto trong test, và 1+1 trong valid.

    Hồi quy: bản cũ gộp chung cả nhóm rồi bốc 5 bài, đo thật trên nhãn 5 người
    cho ra test có 0 bài gán tay của 24120053 và 3 bài của 24120153.
    """
    mssv = ["24120053", "24120144", "24120152", "24120153", "24120177"]
    qs = []
    for k, ms in enumerate(mssv):
        for i in range(5):
            qs.append(Query(arxiv_id=f"25{k}1.{i:05d}", citation_key="k", labeler=ms,
                            method="manual", groundtruth=None, pairs=[]))
        for i in range(40):
            qs.append(Query(arxiv_id=f"25{k}2.{i:05d}", citation_key="k", labeler=ms,
                            method="auto", groundtruth=None, pairs=[]))
    part = split_publications(qs)
    owner = {q.arxiv_id: (q.labeler, q.method) for q in qs}

    for tap in ("test", "valid"):
        for ms in mssv:
            for nguon in ("manual", "auto"):
                n = sum(1 for aid, p in part.items()
                        if p == tap and owner[aid] == (ms, nguon))
                assert n == 1, f"{tap}/{nguon}/{ms}: {n} publication, phải đúng 1"
    # Tổng vẫn khớp bảng schema_m3 mục 6
    assert sum(1 for p in part.values() if p == "test") == 10
    assert sum(1 for p in part.values() if p == "valid") == 10


# ---------------------------------------------------------------------------
#  Tách MRR theo nguồn nhãn (manual / auto)
# ---------------------------------------------------------------------------

def _res(method: str, n: int, hit_rank: int | None):
    """n query cùng nguồn nhãn, đáp án đúng nằm ở hạng `hit_rank` (None = trượt)."""
    out = []
    for i in range(n):
        q = Query(arxiv_id=f"2507.{i:05d}", citation_key=f"k{i}", labeler="24120053",
                  method=method, groundtruth="2301.00001", pairs=[])
        top = [f"2399.{j:05d}" for j in range(5)]
        if hit_rank is not None:
            top[hit_rank - 1] = "2301.00001"
        out.append((q, top))
    return out


def test_split_by_method_gom_dung_hai_nhom():
    got = _split_by_method(_res("manual", 3, 1) + _res("auto", 2, 1))
    assert sorted(got) == ["auto", "manual"]
    assert len(got["manual"]) == 3 and len(got["auto"]) == 2


def test_split_by_method_nhan_thieu_method_vao_unknown():
    q = Query(arxiv_id="2507.1", citation_key="k", labeler="x", method="",
              groundtruth="2301.1", pairs=[])
    assert list(_split_by_method([(q, [])])) == ["unknown"]


def test_run_gan_by_method_vao_moi_tap_va_cong_lai_dung(tree):
    root = tree(n_pub=6, method="manual")
    res = _run(root, model_name="baseline")
    for part in PARTITIONS:
        s = res["metrics"][part]
        bm = s["by_method"]
        assert set(bm) <= {"manual", "auto"}
        assert sum(b["n_queries"] for b in bm.values()) == s["n_queries"]
        assert sum(b["n_scorable"] for b in bm.values()) == s["n_scorable"]


def test_by_method_tong_so_query_bang_tong_cua_tap():
    results = _res("manual", 4, 1) + _res("auto", 6, 2)
    sub = _split_by_method(results)
    assert sum(len(v) for v in sub.values()) == len(results)


def test_by_method_mrr_tach_rieng_khac_mrr_gop():
    manual = _res("manual", 4, 2)      # RR = 0.5
    auto = _res("auto", 4, 1)          # RR = 1.0
    sub = _split_by_method(manual + auto)
    assert mrr_at_k(sub["manual"])[0] == pytest.approx(0.5)
    assert mrr_at_k(sub["auto"])[0] == pytest.approx(1.0)
    assert mrr_at_k(manual + auto)[0] == pytest.approx(0.75)


def test_print_khong_in_dong_tach_khi_chi_co_mot_nguon(tree, capsys):
    """5 bài toàn nhãn tay -> không có gì để so, đừng làm rối bảng."""
    root = tree(n_pub=6, method="manual")
    _print(_run(root, model_name="baseline"))
    out = capsys.readouterr().out
    assert "└" not in out
    assert "vòng lặp" not in out


# ---------------------------------------------------------------------------
#  Cảnh báo khi tập chia ra không dùng được
# ---------------------------------------------------------------------------

def _metrics(*, n_train, n_valid, n_test, n_test_q=100, model="logreg"):
    return {
        "model": model,
        "n_publications": n_train + n_valid + n_test,
        "train": {"n_publications": n_train},
        "valid": {"n_publications": n_valid},
        "test": {"n_publications": n_test, "n_scorable": n_test_q},
    }


def test_khong_canh_bao_khi_chia_tap_binh_thuong():
    m = _metrics(n_train=15, n_valid=5, n_test=5)
    assert _split_warnings(m, trained=True) == []


def test_train_rong_phai_canh_bao_va_noi_ro_nguyen_nhan():
    """Ca thật: 5 publication, mặc định n_test=5 -> cả 5 vào test, train rỗng."""
    m = _metrics(n_train=0, n_valid=0, n_test=5)
    w = _split_warnings(m, trained=False)
    assert any("TRAIN RỖNG" in x for x in w)
    assert any("cả nhóm" in x.lower() for x in w)
    assert any("vô nghĩa" in x for x in w)


def test_train_rong_voi_baseline_noi_dung_ban_chat_khac_logreg():
    """Baseline không cần huấn luyện nên số vẫn đúng — nhưng không phải tổng quát hoá."""
    m = _metrics(n_train=0, n_valid=0, n_test=5, model="baseline-title")
    w = _split_warnings(m, trained=False)
    assert any("TRAIN RỖNG" in x for x in w)
    assert any("tổng quát hoá" in x for x in w)
    assert not any("vô nghĩa" in x for x in w)   # baseline thì số vẫn tính đúng


def test_thieu_valid_hoac_test_cung_canh_bao():
    assert any("Thiếu tập" in x
               for x in _split_warnings(
                   _metrics(n_train=10, n_valid=0, n_test=5), trained=True))
    assert any("Thiếu tập" in x
               for x in _split_warnings(
                   _metrics(n_train=10, n_valid=5, n_test=0, n_test_q=0), trained=True))


def test_test_qua_nho_thi_canh_bao_dao_dong():
    w = _split_warnings(
        _metrics(n_train=10, n_valid=5, n_test=2, n_test_q=12), trained=True)
    assert any("dao động mạnh" in x for x in w)


def test_test_du_lon_thi_khong_canh_bao():
    assert _split_warnings(
        _metrics(n_train=10, n_valid=5, n_test=8, n_test_q=200), trained=True) == []


def test_run_gan_canh_bao_vao_metrics_khi_chi_co_it_publication(tree):
    """Chạy thật: 3 publication mà đòi n_test=5 -> cả 3 vào test, train rỗng."""
    root = tree(n_pub=3)
    res = run(model_name="baseline", labels_root=root / "labels",
              parsed_root=root / "parsed", corpus_root=root / "corpus", write=False,
              n_test=5, n_valid=5)
    assert res["metrics"]["train"]["n_publications"] == 0
    assert any("TRAIN RỖNG" in w for w in res["metrics"]["split_warnings"])


def test_print_in_canh_bao_ngay_duoi_bang(tree, capsys):
    root = tree(n_pub=3)
    res = run(model_name="baseline", labels_root=root / "labels",
              parsed_root=root / "parsed", corpus_root=root / "corpus", write=False,
              n_test=5, n_valid=5)
    _print(res)
    out = capsys.readouterr().out
    assert "!! TRAIN RỖNG" in out
    # phải đứng ngay sau bảng, trước mọi thứ khác
    assert out.index("MRR chỉ tính") < out.index("!! TRAIN RỖNG")


def test_chia_tap_du_lon_thi_khong_in_canh_bao(tree, capsys):
    """40 bài, test 16 bài = 32 entry tính điểm: đủ cả ba tập, đủ lớn."""
    root = tree(n_pub=40)
    res = run(model_name="baseline", labels_root=root / "labels",
              parsed_root=root / "parsed", corpus_root=root / "corpus",
              n_test=16, n_valid=5, write=False)
    _print(res)
    assert "!!" not in capsys.readouterr().out


def test_tap_test_nho_van_canh_bao_du_da_chia_du_ba_tap(tree, capsys):
    root = tree(n_pub=12)
    _print(_run(root, model_name="baseline"))
    out = capsys.readouterr().out
    assert "dao động mạnh" in out
    assert "TRAIN RỖNG" not in out