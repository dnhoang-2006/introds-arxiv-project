"""Tests cho src/validator_m3.py: đủ 7 phép kiểm P1-P7 và đối chiếu chéo MRR@5 với match_main."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import config  # noqa: E402
import export_hf  # noqa: E402
import match_main  # noqa: E402  (chỉ import trong test để đối chiếu chéo với validator_m3)
from validator_m3 import ValidatorM3, compute_mrr_at_k, main  # noqa: E402


def _pred_row(
    arxiv_id: str = "2504.12523",
    partition: str = "test",
    citation_key: str = "k1",
    gt: str | None = "2101.00001",
    cands: list[str | None] | None = None,
) -> dict:
    if cands is None:
        cands = ["2101.00001", "2101.00002", None, None, None]
    padded = list(cands) + [None] * (5 - len(cands))
    return {
        "arxiv_id": arxiv_id,
        "partition": partition,
        "citation_key": citation_key,
        "groundtruth_arxiv_id": gt,
        "cand_1": padded[0],
        "cand_2": padded[1],
        "cand_3": padded[2],
        "cand_4": padded[3],
        "cand_5": padded[4],
    }


def _err_checks(issues) -> set[str]:
    return {i.check for i in issues if i.severity == "error"}


def test_p1_valid_and_schema_errors():
    rows = [
        _pred_row("2504.12523", "train", "k1", "2101.00001"),
        _pred_row("2504.12524", "test", "k2", None, ["2101.00002"]),
    ]
    v = ValidatorM3()
    issues = v.validate_predictions(rows)
    assert _err_checks(issues) == set()

    # Các lỗi P1: thiếu cột, version trong arxiv_id, partition sai, trùng key, lỗ trống cand, lặp cand
    bad = [
        {"arxiv_id": "2504.12523", "partition": "train"},
        _pred_row("2504.12523v1", "bad_part", "k1", "2101.00001", [None, "2101.00001"]),
        _pred_row("2504.12523", "train", "k3", "2101.00001", ["2101.00001", "2101.00001"]),
        _pred_row("2504.12523", "train", "k3", "2101.00001", ["2101.00001"]),
    ]
    bad_issues = ValidatorM3().validate_predictions(bad)
    assert "P1" in _err_checks(bad_issues)
    joined = " ".join(i.message for i in bad_issues)
    assert "thiếu cột" in joined
    assert "không được kèm version" in joined
    assert "partition không hợp lệ" in joined
    assert "lỗ trống xếp hạng" in joined
    assert "lặp ứng viên" in joined
    assert "trùng lặp" in joined


def test_p2_candidate_and_gt_scope():
    rows = [
        _pred_row("2504.12523", "test", "unknown_key", "9999.99999", ["8888.88888"]),
    ]
    issues = ValidatorM3().validate_predictions(
        rows,
        bibtex_by_pub={"2504.12523": {"k1"}},
        refs_by_pub={"2504.12523": {"2101.00001"}},
    )
    assert "P2" in _err_checks(issues)
    msgs = " ".join(i.message for i in issues)
    assert "citation_key" in msgs
    assert "ứng viên không nằm trong references" in msgs
    assert "groundtruth_arxiv_id" in msgs


def test_p3_no_leakage_partition_and_manual_auto_overlap():
    rows = [
        _pred_row("2504.12523", "train", "k1", "2101.00001"),
        _pred_row("2504.12523", "test", "k2", "2101.00002", ["2101.00002"]),
    ]
    v = ValidatorM3()
    issues = v.validate_predictions(rows)
    assert "P3" in _err_checks(issues)

    # Trùng publication giữa manual và auto
    manual = [{"arxiv_id": "2504.12523", "citation_key": "k1", "groundtruth_arxiv_id": "2101.00001",
               "labeler": "24120152", "method": "manual"}]
    auto = [{"arxiv_id": "2504.12523", "citation_key": "k2", "groundtruth_arxiv_id": None,
             "labeler": "24120152", "method": "auto"}]
    issues2 = ValidatorM3().validate_labels(
        manual, auto, min_manual_pubs=1, min_manual_labels_per_pub=1, min_manual_total=1,
        check_auto_quota=False,
    )
    assert "P3" in _err_checks(issues2)


def test_p4_label_quota_counts_only_non_null_and_checks_entry_coverage():
    # Bài có 20 dòng nhưng 2 dòng null -> chỉ còn 18 nhãn khớp -> không đạt ngưỡng 20
    manual = [
        {
            "arxiv_id": f"2504.1252{p}",
            "citation_key": f"k{i}",
            "groundtruth_arxiv_id": None if (p == 0 and i >= 18) else f"2101.{i:05d}",
            "labeler": "24120152",
            "method": "manual",
        }
        for p in range(5)
        for i in range(20)
    ]
    issues = ValidatorM3().validate_labels(
        manual, [], min_manual_pubs=5, min_manual_labels_per_pub=20, min_manual_total=100,
        check_auto_quota=False,
    )
    assert "P4" in _err_checks(issues)
    assert any("18 entry khớp khác null" in i.message for i in issues)

    # Đủ 5 bài x 20 entry khác null -> P4 pass
    manual_ok = [
        {
            "arxiv_id": f"2504.1252{p}",
            "citation_key": f"k{i}",
            "groundtruth_arxiv_id": f"2101.{i:05d}",
            "labeler": "24120152",
            "method": "manual",
        }
        for p in range(5)
        for i in range(20)
    ]
    assert _err_checks(ValidatorM3().validate_labels(
        manual_ok, [], min_manual_pubs=5, min_manual_labels_per_pub=20, min_manual_total=100,
        check_auto_quota=False,
    )) == set()

    # Thiếu entry BibTeX trong predictions -> P4 fail
    pred_issues = ValidatorM3().validate_predictions(
        [_pred_row("2504.12523", "test", "k1", "2101.00001")],
        bibtex_by_pub={"2504.12523": {"k1", "k2"}},
    )
    assert "P4" in _err_checks(pred_issues)


def test_p6_coverage_against_labels_and_parse_log(tmp_path):
    parse_log = tmp_path / "parse.csv"
    parse_log.write_text(
        "arxiv_id,version,n_elements,n_sentences,n_formulas,n_figures,max_depth,seconds,status,error_type\n"
        "2504.12523,1,5,2,0,0,2,0.1,ok,\n"
        "2504.12524,1,0,0,0,0,0,0.1,fail,no_root\n",
        encoding="utf-8",
    )
    preds = [
        _pred_row("2504.12523", "train", "k1", "2101.00001"),
        _pred_row("2504.12524", "test", "k1", "2101.00002", ["2101.00002"]),
    ]
    issues = ValidatorM3().validate_coverage(
        preds,
        labeled_pubs={"2504.12523", "2504.12525"},
        parse_log_path=parse_log,
    )
    assert "P6" in _err_checks(issues)
    # 2504.12524 không có nhãn + bị fail trong parse.csv; 2504.12525 có nhãn nhưng thiếu trong predictions
    msgs = " ".join(i.message for i in issues)
    assert "không có nhãn trong labels/" in msgs
    assert "chỉ có status fail/empty" in msgs
    assert "không có mặt trong predictions" in msgs


def test_p7_independent_mrr_matches_match_main():
    # Kiểm tra độc lập trên hỗn hợp: rank 1 (1.0), rank 2 (0.5), rank 5 (0.2), miss (0.0), và 2 entry null (loại khỏi Q)
    rows = [
        _pred_row("2504.12523", "test", "k1", "r1", ["r1", "r2", "r3", "r4", "r5"]),
        _pred_row("2504.12523", "test", "k2", "r2", ["r1", "r2", "r3", "r4", "r5"]),
        _pred_row("2504.12523", "test", "k3", "r5", ["r1", "r2", "r3", "r4", "r5"]),
        _pred_row("2504.12523", "test", "k4", "r9", ["r1", "r2", "r3", "r4", "r5"]),
        _pred_row("2504.12523", "test", "k5", None, ["r1", "r2", "r3", "r4", "r5"]),
        _pred_row("2504.12523", "test", "k6", None, ["r1"]),
    ]
    stat = compute_mrr_at_k(rows, k=5)
    expected_mrr = (1.0 + 0.5 + 0.2 + 0.0) / 4
    assert stat["n_queries"] == 6
    assert stat["n_scorable"] == 4
    assert stat["mrr@5_raw"] == pytest.approx(expected_mrr, abs=1e-12)
    assert stat["recall@5"] == 0.75

    # Đối chiếu chéo với match_main.mrr_at_k trên cùng dữ liệu
    mm_pairs = []
    for r in rows:
        q = match_main.Query(
            arxiv_id=r["arxiv_id"], citation_key=r["citation_key"], labeler="24120152",
            method="manual", groundtruth=r["groundtruth_arxiv_id"], pairs=[],
        )
        top = [r[f"cand_{i}"] for i in range(1, 6) if r[f"cand_{i}"] is not None]
        mm_pairs.append((q, top))
    mm_mrr, mm_q = match_main.mrr_at_k(mm_pairs)
    assert mm_q == stat["n_scorable"]
    assert mm_mrr == pytest.approx(stat["mrr@5_raw"], abs=1e-12)

    # --expected-mrr khớp thì pass, lệch quá tolerance thì fail P7
    assert "P7" not in _err_checks(ValidatorM3().validate_predictions(rows, expected_test_mrr=expected_mrr))
    assert "P7" in _err_checks(ValidatorM3().validate_predictions(rows, expected_test_mrr=0.9))


def test_p5_and_p6_hf_export_six_tables(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")

    corpus = tmp_path / "corpus"
    parsed = tmp_path / "parsed"
    aid = "2504.12523"
    pk = config.pub_key(aid)
    (corpus / pk).mkdir(parents=True)
    (parsed / pk).mkdir(parents=True)

    (corpus / pk / "paper_meta.json").write_text(json.dumps({
        "arxiv_id": aid, "title": "Paper", "authors": ["Alice"],
        "submission_date": "2025-04-01T00:00:00+00:00", "revised_dates": [], "venue": None,
    }), encoding="utf-8")
    (corpus / pk / "references.json").write_text(json.dumps({
        "arxiv_id": aid, "status": "ok", "n_total": 1, "n_with_arxiv": 1,
        "references": [{
            "arxiv_id": aid, "ref_s2_id": "s1", "ref_title": "Ref", "ref_authors": ["Bob"],
            "ref_submission_date": None, "ref_arxiv_id": "2101.00001", "has_arxiv_id": True,
        }],
    }), encoding="utf-8")
    (parsed / pk / "elements.jsonl").write_text(json.dumps({
        "element_id": f"{pk}#doc_00000001", "arxiv_id": aid, "kind": "document", "content": f"{aid}v1",
    }), encoding="utf-8")
    (parsed / pk / "hierarchy.jsonl").write_text("", encoding="utf-8")
    (parsed / pk / "bibtex.jsonl").write_text(json.dumps({
        "arxiv_id": aid, "citation_key": "k1", "entry_type": "article",
        "title": "Ref", "authors": ["Bob"], "year": 2021, "doi": None, "journal": None, "url": None,
    }), encoding="utf-8")

    pred_file = tmp_path / "preds.jsonl"
    pred_file.write_text(json.dumps(_pred_row(aid, "test", "k1", "2101.00001")), encoding="utf-8")

    hf_out = tmp_path / "hf_export" / "24120152"
    export_hf.export_dataset(
        mssv="24120152", arxiv_ids=[aid], corpus_root=corpus, parsed_root=parsed,
        output=hf_out, shard_rows=100, predictions_path=pred_file,
    )

    v = ValidatorM3()
    issues = v.validate_hf_export(hf_out, require_predictions=True)
    assert _err_checks(issues) == set(), [i.message for i in issues]

    # Thêm loading script .py và cột struct lồng nhau -> P5 bắt đủ
    (hf_out / "dataset.py").write_text("# forbidden loading script", encoding="utf-8")
    bad_tbl = pa.table({"nested": [{"a": 1}]})
    pq.write_table(bad_tbl, hf_out / "data" / "papers" / "train-24120152-00001.parquet")
    bad_issues = ValidatorM3().validate_hf_export(hf_out, require_predictions=True)
    assert "P5" in _err_checks(bad_issues)
    assert "P6" in _err_checks(bad_issues)  # manifest lệch số shard và số dòng


def test_cli_end_to_end(tmp_path):
    pytest.importorskip("pyarrow")
    corpus = tmp_path / "corpus"
    parsed = tmp_path / "parsed"
    labels = tmp_path / "labels"
    (labels / "manual").mkdir(parents=True)
    (labels / "auto").mkdir(parents=True)
    (labels / "predictions").mkdir(parents=True)

    aid = "2504.12523"
    pk = config.pub_key(aid)
    (corpus / pk).mkdir(parents=True)
    (parsed / pk).mkdir(parents=True)
    (corpus / pk / "paper_meta.json").write_text(json.dumps({
        "arxiv_id": aid, "title": "Paper", "authors": ["Alice"],
        "submission_date": "2025-04-01T00:00:00+00:00", "revised_dates": [], "venue": None,
    }), encoding="utf-8")
    (corpus / pk / "references.json").write_text(json.dumps({
        "arxiv_id": aid, "status": "ok", "n_total": 1, "n_with_arxiv": 1,
        "references": [{
            "arxiv_id": aid, "ref_s2_id": "s1", "ref_title": "Ref", "ref_authors": ["Bob"],
            "ref_submission_date": None, "ref_arxiv_id": "2101.00001", "has_arxiv_id": True,
        }],
    }), encoding="utf-8")
    (parsed / pk / "elements.jsonl").write_text(json.dumps({
        "element_id": f"{pk}#doc_00000001", "arxiv_id": aid, "kind": "document", "content": f"{aid}v1",
    }), encoding="utf-8")
    (parsed / pk / "hierarchy.jsonl").write_text("", encoding="utf-8")
    (parsed / pk / "bibtex.jsonl").write_text(json.dumps({
        "arxiv_id": aid, "citation_key": "k1", "entry_type": "article",
        "title": "Ref", "authors": ["Bob"], "year": 2021, "doi": None, "journal": None, "url": None,
    }), encoding="utf-8")

    (labels / "manual" / "24120152.jsonl").write_text(json.dumps({
        "arxiv_id": aid, "citation_key": "k1", "groundtruth_arxiv_id": "2101.00001",
        "labeler": "24120152", "method": "manual",
    }), encoding="utf-8")
    pred_file = labels / "predictions" / "24120152.jsonl"
    pred_file.write_text(json.dumps(_pred_row(aid, "test", "k1", "2101.00001", ["2101.00001"])), encoding="utf-8")

    parse_log = tmp_path / "parse.csv"
    parse_log.write_text(
        "arxiv_id,version,n_elements,n_sentences,n_formulas,n_figures,max_depth,seconds,status,error_type\n"
        f"{aid},1,1,0,0,0,0,0.1,ok,\n",
        encoding="utf-8",
    )

    hf_out = tmp_path / "hf_export" / "24120152"
    export_hf.export_dataset(
        mssv="24120152", arxiv_ids=[aid], corpus_root=corpus, parsed_root=parsed,
        output=hf_out, shard_rows=100, predictions_path=pred_file,
    )

    out_report = tmp_path / "validation_m3.json"
    rc = main([
        "--mssv", "24120152",
        "--labels-root", str(labels),
        "--parsed", str(parsed),
        "--corpus", str(corpus),
        "--hf-dir", str(hf_out),
        "--parse-log", str(parse_log),
        "--expected-mrr", "1.0",
        "--min-manual-pubs", "1",
        "--min-manual-labels", "1",
        "--skip-auto-quota",
        "--out", str(out_report),
    ])
    assert rc == 0
    rep = json.loads(out_report.read_text(encoding="utf-8"))
    assert rep["summary"]["passed"] is True
    assert rep["mrr"]["partitions"]["test"]["mrr@5"] == 1.0
    assert rep["checks"]["mrr_independent"] in ("pass", "warn")
