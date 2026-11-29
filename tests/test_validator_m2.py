"""Test validator_m2: cây đúng không báo lỗi; mỗi cây sai bị đúng phép kiểm dự kiến bắt."""

## Từ thư mục gốc repo, chạy test:
# bash
# python -m pytest tests/test_validator_m2.py -q
# Nếu muốn xem từng test: thêm -v. 
# Nếu chỉ chạy một ca: -k cycle (tên ca sai nằm trong BAD_CASES của fixtures_m2.py). Kết quả đúng là 34 passed.

## Khi có dữ liệu parse thật, chạy validator trên parsed/:
# python src/validator_m2.py --parsed parsed/ --corpus corpus/ --ids ids/mssv.txt

"""Test validator_m2: cây đúng không báo lỗi; mỗi cây sai bị đúng phép kiểm dự kiến bắt."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import fixtures_m2 as fx  # noqa: E402
from validator_m2 import ValidatorM2, main, read_discovery, validate_publication  # noqa: E402


def run(d):
    return validate_publication(d["elements"], d["hierarchy"], d["arxiv_id"], n_versions=d["n_versions"])


def error_checks(issues):
    return {i.check for i in issues if i.severity == "error"}


@pytest.mark.parametrize("name", ["GOOD", "GOOD_REAL", "GOOD_EMPTY_VERSION"])
def test_good_trees_have_no_errors(name):
    issues = run(getattr(fx, name))
    assert error_checks(issues) == set(), [i.message for i in issues]


@pytest.mark.parametrize("name", list(fx.BAD_CASES))
def test_bad_tree_caught_by_expected_check(name):
    tree, expected = fx.BAD_CASES[name]
    issues = run(tree)
    assert error_checks(issues) == expected, [(i.check, i.message) for i in issues]


def test_shared_leaf_is_only_a_warning():
    issues = run(fx.GOOD)
    assert not error_checks(issues)


def test_empty_version_needs_marker():
    d = copy.deepcopy(fx.GOOD_EMPTY_VERSION)
    d["elements"] = [e for e in d["elements"] if e["element_id"] != f"{fx.PK}#root3"]
    assert error_checks(run(d)) == {"V6"}


def test_cli_on_disk(tmp_path):
    parsed = tmp_path / "parsed"
    pub = parsed / fx.PK
    pub.mkdir(parents=True)
    d = fx.GOOD_REAL
    (pub / "elements.jsonl").write_text("\n".join(json.dumps(r) for r in d["elements"]), encoding="utf-8")
    (pub / "hierarchy.jsonl").write_text("\n".join(json.dumps(r) for r in d["hierarchy"]), encoding="utf-8")
    (pub / "bibtex.jsonl").write_text("", encoding="utf-8")
    out = tmp_path / "r.json"
    assert main(["--parsed", str(parsed), "--corpus", str(tmp_path / "nocorpus"), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["passed"] is True
    assert data["checks"]["single_root"] == "pass"
    assert data["checks"]["bibtex_valid"] == "pass"
    assert "dedup_ratio" in data
    assert "failures" in data
    # hỏng một dòng JSON -> lỗi, exit 1
    with open(pub / "hierarchy.jsonl", "a", encoding="utf-8") as fh:
        fh.write("\n{broken")
    assert main(["--parsed", str(parsed), "--corpus", str(tmp_path / "nocorpus"), "--out", str(out)]) == 1


def test_cli_ids_alias_and_limit(tmp_path):
    parsed = tmp_path / "parsed"
    pub = parsed / fx.PK
    pub.mkdir(parents=True)
    d = fx.GOOD_REAL
    (pub / "elements.jsonl").write_text("\n".join(json.dumps(r) for r in d["elements"]), encoding="utf-8")
    (pub / "hierarchy.jsonl").write_text("\n".join(json.dumps(r) for r in d["hierarchy"]), encoding="utf-8")
    (pub / "bibtex.jsonl").write_text("", encoding="utf-8")
    ids_file = tmp_path / "ids.txt"
    ids_file.write_text(f"{fx.AID}\n9999.99999\n", encoding="utf-8")
    out = tmp_path / "r.json"
    # Dùng --ids và --limit 1 (chỉ xử lý fx.AID, bỏ qua 9999.99999)
    ret = main(["--parsed", str(parsed), "--corpus", str(tmp_path / "nocorpus"),
                "--ids", str(ids_file), "--limit", "1", "--out", str(out)])
    assert ret == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["n_publications"] == 1
    assert data["checks"]["single_root"] == "pass"
    assert data["checks"]["no_orphan"] == "pass"
    assert data["checks"]["no_cycle"] == "pass"
    assert data["checks"]["unique_element_id"] == "pass"
    assert data["checks"]["dedup_effective"] == "pass"
    assert data["checks"]["version_coverage"] == "pass"
    assert data["checks"]["bibtex_valid"] == "pass"
    assert len(data["failures"]) == 0


# ---- V6 đối chiếu discovery.csv của M1 ------------------------------------------------------- #
def test_discovery_versions_match_is_ok():
    d = fx.GOOD
    issues = validate_publication(d["elements"], d["hierarchy"], d["arxiv_id"], discovery_versions={1, 2})
    assert error_checks(issues) == set(), [i.message for i in issues]


def test_discovery_version_missing_in_parsed_is_v6():
    # discovery.csv có v3 nhưng parsed chỉ có v1, v2 và không có bản ghi rỗng cho v3
    d = fx.GOOD
    issues = validate_publication(d["elements"], d["hierarchy"], d["arxiv_id"], discovery_versions={1, 2, 3})
    assert error_checks(issues) == {"V6"}


def test_cli_discovery_csv(tmp_path):
    parsed = tmp_path / "parsed"
    pub = parsed / fx.PK
    pub.mkdir(parents=True)
    d = fx.GOOD_REAL
    (pub / "elements.jsonl").write_text("\n".join(json.dumps(r) for r in d["elements"]), encoding="utf-8")
    (pub / "hierarchy.jsonl").write_text("\n".join(json.dumps(r) for r in d["hierarchy"]), encoding="utf-8")
    (pub / "bibtex.jsonl").write_text("", encoding="utf-8")
    disc = tmp_path / "discovery.csv"
    disc.write_text(f"arxiv_id,version\n{fx.AID},1\n{fx.AID},2\n", encoding="utf-8")
    assert read_discovery(disc) == {fx.AID: {1, 2}}
    out = tmp_path / "r.json"
    args = ["--parsed", str(parsed), "--corpus", str(tmp_path / "nocorpus"), "--out", str(out)]
    assert main(args + ["--discovery", str(disc)]) == 0
    # discovery.csv thêm v3 mà parsed không có -> V6 fail, exit 1
    disc.write_text(f"arxiv_id,version\n{fx.AID},1\n{fx.AID},2\n{fx.AID},3\n", encoding="utf-8")
    assert main(args + ["--discovery", str(disc)]) == 1
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["checks"]["version_coverage"] == "fail"


# ---- V7 bảng bibtex (9 cột theo schema_m2 mục 1.3) ------------------------------------------- #
_UNSET = object()


def _bib_row(key="ref1", title="A Paper", authors=_UNSET, year=2024, arxiv_id=fx.AID):
    return {
        "arxiv_id": arxiv_id,
        "citation_key": key,
        "entry_type": "article",
        "title": title,
        "authors": ["Alice", "Bob"] if authors is _UNSET else authors,
        "year": year,
        "doi": None,
        "journal": "NeurIPS",
        "url": None,
    }


def test_bibtex_valid_and_ratios():
    d = fx.GOOD_REAL
    v = ValidatorM2()
    bib = [
        _bib_row("k1", title="Title 1", authors=["A"], year=2024),
        _bib_row("k2", title=None, authors=None, year=None),
    ]
    issues = v.validate(d["elements"], d["hierarchy"], d["arxiv_id"], n_versions=d["n_versions"], bibtex=bib)
    assert error_checks(issues) == set()
    rep = v.build_report(0.1, 1)
    assert rep["checks"]["bibtex_valid"] == "pass"
    assert rep["bibtex"]["n_entries"] == 2
    assert rep["bibtex"]["n_with_title"] == 1
    assert rep["bibtex"]["title_ratio"] == 0.5
    assert rep["bibtex"]["authors_ratio"] == 0.5
    assert rep["bibtex"]["year_ratio"] == 0.5


def test_bibtex_schema_errors():
    d = fx.GOOD_REAL
    bad_bib = [
        {"arxiv_id": fx.AID, "citation_key": "k1", "entry_type": "misc"},  # thiếu 6 cột
        _bib_row("k1", year=True, authors="not a list", arxiv_id="9999.99999"),
    ]
    issues = validate_publication(d["elements"], d["hierarchy"], d["arxiv_id"],
                                  n_versions=d["n_versions"], bibtex=bad_bib)
    assert error_checks(issues) == {"V7"}
    msgs = " ".join(i.message for i in issues)
    assert "thiếu cột" in msgs
    assert "citation_key lặp" in msgs
    assert "year không phải int" in msgs
    assert "authors không phải list[str]" in msgs
    assert "arxiv_id khác" in msgs


def test_bibtex_all_null_titles_warns():
    d = fx.GOOD_REAL
    bib = [_bib_row(f"k{i}", title=None) for i in range(5)]
    issues = validate_publication(d["elements"], d["hierarchy"], d["arxiv_id"],
                                  n_versions=d["n_versions"], bibtex=bib)
    assert error_checks(issues) == set()
    assert any(i.check == "V7" and i.severity == "warning" and "0 entry có title" in i.message for i in issues)


def test_dedup_effective_warns_when_zero():
    aid = fx.AID
    pk = fx.PK
    elems = [
        {"element_id": f"{pk}#doc_00000001", "arxiv_id": aid, "kind": "document", "content": f"{aid}v1"},
        {"element_id": f"{pk}#doc_00000002", "arxiv_id": aid, "kind": "document", "content": f"{aid}v2"},
        {"element_id": f"{pk}#snt_11111111", "arxiv_id": aid, "kind": "sentence", "content": "Only v1."},
        {"element_id": f"{pk}#snt_22222222", "arxiv_id": aid, "kind": "sentence", "content": "Only v2."},
    ]
    hier = [
        {"arxiv_id": aid, "version": 1, "element_id": f"{pk}#snt_11111111", "parent_id": f"{pk}#doc_00000001"},
        {"arxiv_id": aid, "version": 2, "element_id": f"{pk}#snt_22222222", "parent_id": f"{pk}#doc_00000002"},
    ]
    v = ValidatorM2()
    issues = v.validate(elems, hier, aid, n_versions=2)
    assert error_checks(issues) == set()
    rep = v.build_report(0.01, 1)
    assert rep["checks"]["dedup_effective"] == "warn"
