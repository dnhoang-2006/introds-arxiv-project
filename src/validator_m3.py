"""validator_m3.py - Data Validation Suite cho Milestone 3 (Reference Matching & Hugging Face Export).

Kiểm tra toàn bộ đầu ra M3 theo docs/schema_m3.md và đề bài:
    P1 pred_schema       Bảng `predictions` đọc được; đủ 9 cột đúng kiểu; partition hợp lệ;
                         (arxiv_id, citation_key) duy nhất; cand_1..cand_5 không lặp/lỗ trống
    P2 candidate_scope   Mọi cand_i và groundtruth khác null thuộc references có arXiv ID
                         của chính publication; citation_key tồn tại trong bibtex.jsonl
    P3 no_leakage        Mỗi publication thuộc đúng một partition; tập manual và auto tách rời
    P4 label_quota       File nhãn đúng 5 trường; đạt chỉ tiêu manual (5 bài, >= 20 nhãn khác
                         null/bài, >= 100 tổng) và auto (>= 500 bài); phủ đủ entry BibTeX
    P5 hf_export         Thư mục HF có README YAML 6 config, không loading script .py, đủ 6
                         bảng Parquet, mỗi shard < 500 MB, cột phẳng, partition kiểu dictionary
    P6 coverage_and_log  Đối chiếu predictions với labels/, logs/parse.csv và export-manifest
    P7 mrr_independent   Tự tính độc lập MRR@5 và Recall@5 (chỉ tính tập Q có groundtruth != null),
                         tách manual/auto và đối chiếu --expected-mrr của match_main.py

Nguyên tắc thiết kế:
    KHÔNG import bất kỳ hàm nào từ src/match_main.py để bảo đảm phép tính MRR@5 ở P7
    độc lập hoàn toàn khi đối chiếu chéo.

Chạy ví dụ:
    python src/validator_m3.py --predictions labels/predictions/24120152.jsonl --mssv 24120152
    python src/validator_m3.py --hf-dir hf_export/24120152 --expected-mrr 0.8512
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from validator import Issue, write_report  # noqa: E402

VALIDATOR_M3_VERSION = "1.0"

CAND_FIELDS = ("cand_1", "cand_2", "cand_3", "cand_4", "cand_5")
PREDICTION_FIELDS = (
    "arxiv_id",
    "partition",
    "citation_key",
    "groundtruth_arxiv_id",
    *CAND_FIELDS,
)
VALID_PARTITIONS = frozenset({"train", "valid", "test"})
LABEL_METHODS = frozenset({"manual", "auto"})

EXPECTED_HF_TABLES = ("papers", "references", "elements", "hierarchy", "bibtex", "predictions")
BASE_FIVE_TABLES = ("papers", "references", "elements", "hierarchy", "bibtex")
MAX_SHARD_BYTES = 500 * 1024 * 1024  # 500 MB
MIN_SCORABLE_TEST_QUERIES = 30

_ARXIV_VERSION_SUFFIX = re.compile(r"v\d+$", re.IGNORECASE)
_README_CONFIG_RE = re.compile(r"^\s*-\s*config_name:\s*([A-Za-z0-9_.-]+)\s*$", re.MULTILINE)
_README_PATH_RE = re.compile(r'^\s*path:\s*["\']?([^"\'\r\n]+)["\']?\s*$', re.MULTILINE)

CHECKS: dict[str, tuple[str, str, str]] = {
    "P1": (
        "pred_schema",
        "Bảng predictions đọc được, đủ 9 cột đúng kiểu, partition hợp lệ, (arxiv_id, citation_key) duy nhất",
        "schema_m3 mục 7 & đề M3: 9 cột (arxiv_id, partition, citation_key, groundtruth_arxiv_id, cand_1..cand_5)",
    ),
    "P2": (
        "candidate_scope",
        "Mọi cand_1..cand_5 và groundtruth khác null thuộc references của chính bài đó; citation_key có trong bibtex",
        "M3 FAQ câu 4 ý 5: ứng viên chỉ lấy trong references của chính publication",
    ),
    "P3": (
        "no_leakage",
        "Mỗi publication thuộc đúng một partition; tập gán tay và tự động không giao nhau",
        "schema_m3 mục 4 & mục 6: chia tập theo publication, manual không đưa qua auto",
    ),
    "P4": (
        "label_quota",
        "File nhãn hợp lệ, đạt chỉ tiêu manual/auto và mọi entry BibTeX của bài đã chọn đều có dòng predictions",
        "schema_m3 mục 1, 2, 4: >= 5 pub gán tay (>= 20 nhãn khác null/bài), >= 500 pub auto",
    ),
    "P5": (
        "hf_export",
        "Export Hugging Face có README YAML đủ config, không có .py loading script, shard < 500 MB, schema phẳng",
        "đề M3 mục Submission Format: Parquet phân mảnh phẳng, partition dictionary, không loading script",
    ),
    "P6": (
        "coverage_and_log",
        "Đối chiếu độ phủ giữa predictions, labels/, logs/parse.csv và export-manifest",
        "bài học V6 ở M2: đối chiếu chéo với log nguồn và manifest thay vì chỉ kiểm sự tồn tại file",
    ),
    "P7": (
        "mrr_independent",
        "Tự tính độc lập MRR@5 trên tập Q (chỉ tính nhãn khác null) và đối chiếu với expected-mrr",
        "schema_m3 mục 3 & M3 FAQ câu 4 ý 2: không đưa entry null vào mẫu số MRR@5",
    ),
}


def _sample(items: Iterable[Any], n: int = 3) -> str:
    items = [str(i) for i in items]
    head = ", ".join(items[:n])
    return head + (f" ... (+{len(items) - n} nữa)" if len(items) > n else "")


def _is_nonempty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _truthy(val: Any) -> bool:
    return val is True or (isinstance(val, str) and val.strip().lower() == "true")


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Đọc JSON Lines, ghi nhận dòng hỏng thay vì làm sập validator."""
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return [], [f"không đọc được file: {exc}"]
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"dòng {n}: JSON hỏng ({exc.msg})")
            continue
        if isinstance(obj, dict):
            rows.append(obj)
        else:
            errors.append(f"dòng {n}: không phải object JSON")
    return rows, errors


def compute_mrr_at_k(rows: Iterable[dict[str, Any]], k: int = 5) -> dict[str, Any]:
    """Tính MRR@k và Recall@k hoàn toàn độc lập với match_main.py.

    Theo schema_m3.md mục 3:
      - Tập Q chỉ gồm các hàng có groundtruth_arxiv_id khác null (và khác rỗng).
      - Entry null vẫn nằm trong `n_queries` nhưng KHÔNG vào mẫu số `n_scorable` (|Q|).
      - Hạng tính theo cand_1..cand_k; không nằm trong top k -> 0.0.
    """
    n_queries = 0
    rr_sum = 0.0
    hits = 0
    n_scorable = 0

    for row in rows:
        n_queries += 1
        gt = row.get("groundtruth_arxiv_id")
        if gt is None or (isinstance(gt, str) and not gt.strip()):
            continue
        n_scorable += 1
        rr = 0.0
        for rank in range(1, k + 1):
            cand = row.get(f"cand_{rank}")
            if cand is not None and cand == gt:
                rr = 1.0 / rank
                hits += 1
                break
        rr_sum += rr

    raw_mrr = (rr_sum / n_scorable) if n_scorable > 0 else 0.0
    raw_rec = (hits / n_scorable) if n_scorable > 0 else 0.0
    return {
        "n_queries": n_queries,
        "n_scorable": n_scorable,
        "n_hits": hits,
        "mrr@5_raw": raw_mrr,
        "mrr@5": round(raw_mrr, 4),
        "recall@5": round(raw_rec, 4),
    }


def _load_bibtex_keys_for_pub(parsed_root: Path, arxiv_id: str) -> tuple[set[str] | None, str | None]:
    f = parsed_root / config.pub_key(arxiv_id) / "bibtex.jsonl"
    if not f.is_file():
        return None, f"không thấy {f}"
    rows, errs = read_jsonl(f)
    if errs:
        return None, f"{f}: {errs[0]}"
    keys = {r["citation_key"] for r in rows if _is_nonempty_str(r.get("citation_key"))}
    return keys, None


def _load_ref_ids_for_pub(corpus_root: Path, arxiv_id: str) -> tuple[set[str] | None, str | None]:
    f = corpus_root / config.pub_key(arxiv_id) / "references.json"
    if not f.is_file():
        return None, f"không thấy {f}"
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"không đọc được {f}: {exc}"
    refs = data.get("references") or []
    out: set[str] = set()
    for r in refs:
        if not isinstance(r, dict):
            continue
        rid = r.get("ref_arxiv_id")
        if _truthy(r.get("has_arxiv_id")) and isinstance(rid, str) and rid.strip() and rid != "None":
            out.add(rid.strip())
    return out, None


def _read_parse_log_status(parse_log_path: Path) -> tuple[dict[str, set[str]], list[str]]:
    """Đọc logs/parse.csv -> {arxiv_id: {các status}}."""
    statuses: dict[str, set[str]] = defaultdict(set)
    try:
        with parse_log_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            cols = reader.fieldnames or []
            if "arxiv_id" not in cols or "status" not in cols:
                return {}, [f"{parse_log_path}: thiếu cột 'arxiv_id' hoặc 'status' (đang có {cols})"]
            for row in reader:
                aid = config.strip_version((row.get("arxiv_id") or "").strip())
                st = (row.get("status") or "").strip()
                if aid and st:
                    statuses[aid].add(st)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return {}, [f"không đọc được {parse_log_path}: {exc}"]
    return dict(statuses), []


def load_predictions_input(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Đọc bảng predictions từ file .jsonl, thư mục .jsonl hoặc thư mục .parquet."""
    if path.is_file():
        if path.suffix.lower() == ".parquet":
            return _read_parquet_rows([path])
        return read_jsonl(path)
    if path.is_dir():
        parquets = sorted(path.glob("*.parquet"))
        if parquets:
            return _read_parquet_rows(parquets)
        jsonls = sorted(path.glob("*.jsonl"))
        if jsonls:
            all_rows: list[dict[str, Any]] = []
            all_errs: list[str] = []
            for p in jsonls:
                rows, errs = read_jsonl(p)
                all_rows.extend(rows)
                all_errs.extend(f"{p.name}: {e}" for e in errs)
            return all_rows, all_errs
        return [], [f"không thấy file .jsonl hoặc .parquet trong {path}"]
    return [], [f"không tồn tại đường dẫn predictions: {path}"]


def _read_parquet_rows(paths: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        return [], [f"cần cài pyarrow để đọc Parquet ({exc})"]
    rows: list[dict[str, Any]] = []
    for p in paths:
        try:
            table = pq.read_table(p)
        except Exception as exc:  # noqa: BLE001
            return rows, [f"không đọc được Parquet {p}: {exc}"]
        rows.extend(table.to_pylist())
    return rows, []


def _is_flat_arrow_type(pa: Any, arrow_type: Any) -> tuple[bool, str | None]:
    """Chỉ cho phép kiểu nguyên thủy, dictionary(int, string) hoặc list<string> 1 cấp."""
    if pa.types.is_dictionary(arrow_type):
        if pa.types.is_string(arrow_type.value_type) or pa.types.is_large_string(arrow_type.value_type):
            return True, None
        return False, f"dictionary value_type phải là string, đang là {arrow_type.value_type}"
    if pa.types.is_list(arrow_type) or pa.types.is_large_list(arrow_type):
        elem = arrow_type.value_type
        if pa.types.is_string(elem) or pa.types.is_large_string(elem):
            return True, None
        return False, f"cột list phải chứa string một cấp (không lồng object/list), đang là {arrow_type}"
    if pa.types.is_struct(arrow_type) or pa.types.is_map(arrow_type):
        return False, f"cấm object/map lồng nhau trong bảng Parquet ({arrow_type})"
    if (
        pa.types.is_string(arrow_type)
        or pa.types.is_large_string(arrow_type)
        or pa.types.is_integer(arrow_type)
        or pa.types.is_floating(arrow_type)
        or pa.types.is_boolean(arrow_type)
    ):
        return True, None
    return False, f"kiểu dữ liệu không được hỗ trợ cho cột phẳng: {arrow_type}"


class ValidatorM3:
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.checked: dict[str, set[str]] = {c: set() for c in CHECKS}
        self.stats: Counter = Counter()
        self.mrr_report: dict[str, Any] = {}

    def _add(
        self,
        severity: str,
        check: str,
        arxiv_id: str,
        message: str,
        owner: str = "",
        path: str = "",
    ) -> None:
        self.issues.append(
            Issue(
                check=check,
                severity=severity,
                arxiv_id=arxiv_id,
                version=None,
                message=message,
                owner=owner,
                path=path,
            )
        )

    # ------------------------------------------------------------------ #
    # P1, P2, P3 (partition), P4 (coverage bibtex), P7 (MRR độc lập)
    # ------------------------------------------------------------------ #
    def validate_predictions(
        self,
        rows: list[dict[str, Any]],
        *,
        bibtex_by_pub: dict[str, set[str]] | None = None,
        refs_by_pub: dict[str, set[str]] | None = None,
        label_method_by_pub: dict[str, str] | None = None,
        expected_test_mrr: float | None = None,
        mrr_tol: float = 1e-4,
        owner: str = "",
        path: str = "",
    ) -> list[Issue]:
        start = len(self.issues)
        seen_keys: set[tuple[str, str]] = set()
        dup_keys: list[tuple[str, str]] = []
        partitions_by_pub: dict[str, set[str]] = defaultdict(set)
        pred_keys_by_pub: dict[str, set[str]] = defaultdict(set)
        rows_by_partition: dict[str, list[dict[str, Any]]] = defaultdict(list)

        if not rows:
            self.checked["P1"].add("(predictions)")
            self._add("error", "P1", "(all)", "bảng predictions rỗng (0 dòng)", owner, path)
            return self.issues[start:]

        for idx, row in enumerate(rows, 1):
            aid_raw = row.get("arxiv_id")
            aid = aid_raw if isinstance(aid_raw, str) and aid_raw.strip() else f"(row:{idx})"
            self.checked["P1"].add(aid)

            # P1: đủ 9 cột
            missing = [f for f in PREDICTION_FIELDS if f not in row]
            if missing:
                self._add("error", "P1", aid, f"dòng {idx} thiếu cột: {', '.join(missing)}", owner, path)
                continue

            if not _is_nonempty_str(aid_raw):
                self._add("error", "P1", aid, f"dòng {idx}: arxiv_id phải là chuỗi không rỗng", owner, path)
                continue
            if _ARXIV_VERSION_SUFFIX.search(aid_raw.strip()):
                self._add("error", "P1", aid, f"dòng {idx}: arxiv_id {aid_raw!r} không được kèm version", owner, path)

            part = row.get("partition")
            if not isinstance(part, str) or part not in VALID_PARTITIONS:
                self._add("error", "P1", aid, f"dòng {idx}: partition không hợp lệ {part!r}", owner, path)
            else:
                partitions_by_pub[aid].add(part)
                rows_by_partition[part].append(row)

            key = row.get("citation_key")
            if not _is_nonempty_str(key):
                self._add("error", "P1", aid, f"dòng {idx}: citation_key phải là chuỗi không rỗng", owner, path)
                continue

            pair = (aid, key)
            if pair in seen_keys:
                dup_keys.append(pair)
            else:
                seen_keys.add(pair)
            pred_keys_by_pub[aid].add(key)

            gt = row.get("groundtruth_arxiv_id")
            if gt is not None and not _is_nonempty_str(gt):
                self._add("error", "P1", aid, f"dòng {idx} ({key}): groundtruth_arxiv_id phải là chuỗi không rỗng hoặc null", owner, path)

            # P1: kiểm tra cand_1..cand_5 không lặp, không sai kiểu, không lỗ trống
            cands: list[str] = []
            saw_none = False
            has_cand_err = False
            for f in CAND_FIELDS:
                c = row.get(f)
                if c is None:
                    saw_none = True
                    continue
                if not _is_nonempty_str(c):
                    self._add("error", "P1", aid, f"dòng {idx} ({key}): {f} phải là chuỗi không rỗng hoặc null", owner, path)
                    has_cand_err = True
                    continue
                if saw_none:
                    self._add("error", "P1", aid, f"dòng {idx} ({key}): {f}={c!r} xuất hiện sau ô null (bị lỗ trống xếp hạng)", owner, path)
                    has_cand_err = True
                cands.append(c)
            if not has_cand_err and len(cands) != len(set(cands)):
                self._add("error", "P1", aid, f"dòng {idx} ({key}): danh sách cand_1..cand_5 bị lặp ứng viên", owner, path)

            # P2: phạm vi ứng viên và citation_key
            if bibtex_by_pub is not None:
                self.checked["P2"].add(aid)
                pub_bib = bibtex_by_pub.get(aid)
                if pub_bib is None:
                    self._add("error", "P2", aid, f"không có dữ liệu bibtex.jsonl để đối chiếu citation_key {key!r}", owner, path)
                elif key not in pub_bib:
                    self._add("error", "P2", aid, f"citation_key {key!r} không tồn tại trong bibtex.jsonl của bài", owner, path)

            if refs_by_pub is not None:
                self.checked["P2"].add(aid)
                pub_refs = refs_by_pub.get(aid)
                if pub_refs is None:
                    self._add("error", "P2", aid, f"không có dữ liệu references.json để đối chiếu ứng viên cho {key!r}", owner, path)
                else:
                    bad_cands = [c for c in cands if c not in pub_refs]
                    if bad_cands:
                        self._add("error", "P2", aid, f"{key}: ứng viên không nằm trong references của bài: {_sample(bad_cands)}", owner, path)
                    if isinstance(gt, str) and gt.strip() and gt not in pub_refs:
                        self._add("error", "P2", aid, f"{key}: groundtruth_arxiv_id={gt!r} không nằm trong references của bài", owner, path)

        if dup_keys:
            self._add("error", "P1", dup_keys[0][0], f"{len(dup_keys)} cặp (arxiv_id, citation_key) trùng lặp trong predictions: {_sample(dup_keys)}", owner, path)

        # P3: mỗi publication thuộc ĐÚNG MỘT partition
        for aid, parts in sorted(partitions_by_pub.items()):
            self.checked["P3"].add(aid)
            if len(parts) > 1:
                self._add("error", "P3", aid, f"rò rỉ dữ liệu: cùng bài nhưng xuất hiện ở nhiều partition {sorted(parts)}", owner, path)

        # P4: mọi entry BibTeX của publication đã chọn đều phải có dòng trong predictions
        if bibtex_by_pub is not None:
            for aid, p_keys in sorted(pred_keys_by_pub.items()):
                self.checked["P4"].add(aid)
                expected_keys = bibtex_by_pub.get(aid)
                if expected_keys is not None:
                    missing_keys = sorted(expected_keys - p_keys)
                    if missing_keys:
                        self._add(
                            "error",
                            "P4",
                            aid,
                            f"thiếu {len(missing_keys)} entry BibTeX trong predictions: {_sample(missing_keys)}",
                            owner,
                            path,
                        )

        # P7: tính độc lập MRR@5 trên từng partition (chỉ tính mẫu số Q khác null)
        self.checked["P7"].add("(predictions)")
        mrr_by_part: dict[str, Any] = {}
        for part_name in ("train", "valid", "test"):
            part_rows = rows_by_partition.get(part_name, [])
            stat = compute_mrr_at_k(part_rows, k=5)
            stat["n_publications"] = len({r.get("arxiv_id") for r in part_rows if r.get("arxiv_id")})
            if label_method_by_pub:
                by_method_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
                for r in part_rows:
                    m = label_method_by_pub.get(str(r.get("arxiv_id")), "unknown")
                    by_method_rows[m].append(r)
                stat["by_method"] = {
                    m: {
                        **compute_mrr_at_k(sub, k=5),
                        "n_publications": len({r.get("arxiv_id") for r in sub if r.get("arxiv_id")}),
                    }
                    for m, sub in sorted(by_method_rows.items())
                }
            mrr_by_part[part_name] = stat

        self.mrr_report = {
            "n_publications": len(partitions_by_pub),
            "n_rows": len(rows),
            "overall": compute_mrr_at_k(rows, k=5),
            "partitions": mrr_by_part,
        }

        self.stats["pred_rows"] += len(rows)
        self.stats["pred_publications"] += len(partitions_by_pub)
        self.stats["pred_scorable"] += self.mrr_report["overall"]["n_scorable"]

        test_stat = mrr_by_part["test"]
        train_stat = mrr_by_part["train"]
        if train_stat["n_publications"] == 0:
            self._add("warning", "P7", "(all)", "tập train đang rỗng (0 publication); chưa đủ dữ liệu huấn luyện mô hình", owner, path)
        if test_stat["n_scorable"] == 0:
            self._add("warning", "P7", "(all)", "tập test không có entry nào có groundtruth_arxiv_id khác null để tính MRR@5", owner, path)
        elif test_stat["n_scorable"] < MIN_SCORABLE_TEST_QUERIES:
            self._add(
                "warning",
                "P7",
                "(all)",
                f"tập test chỉ có {test_stat['n_scorable']} entry tính điểm (< {MIN_SCORABLE_TEST_QUERIES}); MRR@5 có thể dao động mạnh",
                owner,
                path,
            )

        if expected_test_mrr is not None:
            actual = test_stat["mrr@5_raw"]
            diff = abs(actual - expected_test_mrr)
            if diff > mrr_tol:
                self._add(
                    "error",
                    "P7",
                    "(test)",
                    f"MRR@5 độc lập ({actual:.6f}) lệch so với --expected-mrr ({expected_test_mrr:.6f}), chênh {diff:.6f} > {mrr_tol}",
                    owner,
                    path,
                )

        return self.issues[start:]

    # ------------------------------------------------------------------ #
    # P3 (manual vs auto overlap), P4 (định dạng & chỉ tiêu nhãn)
    # ------------------------------------------------------------------ #
    def validate_labels(
        self,
        manual_rows: list[dict[str, Any]],
        auto_rows: list[dict[str, Any]],
        *,
        min_manual_pubs: int = 5,
        min_manual_labels_per_pub: int = 20,
        min_manual_total: int = 100,
        min_auto_pubs: int = 500,
        check_auto_quota: bool = True,
        owner: str = "",
        path: str = "",
    ) -> list[Issue]:
        start = len(self.issues)

        def check_rows(rows: list[dict[str, Any]], expected_method: str) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
            by_pub: dict[str, list[dict[str, Any]]] = defaultdict(list)
            seen: set[tuple[str, str]] = set()
            for idx, row in enumerate(rows, 1):
                aid = row.get("arxiv_id")
                key = row.get("citation_key")
                label_aid = aid if _is_nonempty_str(aid) else f"({expected_method}:{idx})"
                self.checked["P4"].add(label_aid)

                missing = [f for f in ("arxiv_id", "citation_key", "groundtruth_arxiv_id", "labeler", "method") if f not in row]
                if missing:
                    self._add("error", "P4", label_aid, f"nhãn {expected_method} dòng {idx} thiếu trường: {', '.join(missing)}", owner, path)
                    continue
                if not _is_nonempty_str(aid) or not _is_nonempty_str(key):
                    self._add("error", "P4", label_aid, f"nhãn {expected_method} dòng {idx}: arxiv_id hoặc citation_key rỗng", owner, path)
                    continue
                if _ARXIV_VERSION_SUFFIX.search(aid.strip()):
                    self._add("error", "P4", aid, f"nhãn {expected_method} dòng {idx}: arxiv_id {aid!r} không được kèm version", owner, path)
                gt = row.get("groundtruth_arxiv_id")
                if gt is not None and not _is_nonempty_str(gt):
                    self._add("error", "P4", aid, f"nhãn {expected_method} ({key}): groundtruth_arxiv_id phải là chuỗi hoặc null", owner, path)
                method = row.get("method")
                if method != expected_method:
                    self._add("error", "P4", aid, f"nhãn {key}: method={method!r}, phải là {expected_method!r}", owner, path)
                if not _is_nonempty_str(row.get("labeler")):
                    self._add("error", "P4", aid, f"nhãn {expected_method} ({key}): labeler không được rỗng", owner, path)
                pair = (aid, key)
                if pair in seen:
                    self._add("error", "P4", aid, f"nhãn {expected_method} lặp cặp ({aid}, {key})", owner, path)
                    continue
                seen.add(pair)
                by_pub[aid].append(row)
            return by_pub, set(by_pub)

        manual_by_pub, manual_pubs = check_rows(manual_rows, "manual")
        auto_by_pub, auto_pubs = check_rows(auto_rows, "auto")

        # P3: hai tập manual và auto không được giao nhau
        overlap = sorted(manual_pubs & auto_pubs)
        for aid in overlap:
            self.checked["P3"].add(aid)
            self._add("error", "P3", aid, "publication xuất hiện ở cả nhãn manual lẫn nhãn auto (M3 câu 4 ý 1)", owner, path)

        # P4: chỉ tiêu gán tay (schema_m3 mục 4: đếm entry khác null)
        self.checked["P4"].add("(manual_quota)")
        if len(manual_pubs) < min_manual_pubs:
            self._add("error", "P4", "(manual)", f"chỉ có {len(manual_pubs)} publication gán tay, yêu cầu >= {min_manual_pubs}", owner, path)

        total_manual_matched = 0
        for aid, mrows in sorted(manual_by_pub.items()):
            matched = sum(1 for r in mrows if _is_nonempty_str(r.get("groundtruth_arxiv_id")))
            total_manual_matched += matched
            if matched < min_manual_labels_per_pub:
                self._add(
                    "error",
                    "P4",
                    aid,
                    f"publication gán tay chỉ có {matched} entry khớp khác null (yêu cầu >= {min_manual_labels_per_pub})",
                    owner,
                    path,
                )
        if manual_pubs and total_manual_matched < min_manual_total:
            self._add(
                "error",
                "P4",
                "(manual)",
                f"tổng nhãn gán tay khác null là {total_manual_matched}, yêu cầu >= {min_manual_total}",
                owner,
                path,
            )

        if check_auto_quota:
            self.checked["P4"].add("(auto_quota)")
            if len(auto_pubs) < min_auto_pubs:
                self._add(
                    "error",
                    "P4",
                    "(auto)",
                    f"chỉ có {len(auto_pubs)} publication gán tự động, yêu cầu >= {min_auto_pubs} (10%)",
                    owner,
                    path,
                )

        self.stats["manual_publications"] += len(manual_pubs)
        self.stats["manual_entries"] += len(manual_rows)
        self.stats["manual_matched"] += total_manual_matched
        self.stats["auto_publications"] += len(auto_pubs)
        self.stats["auto_entries"] += len(auto_rows)
        self.stats["auto_matched"] += sum(
            1 for rs in auto_by_pub.values() for r in rs if _is_nonempty_str(r.get("groundtruth_arxiv_id"))
        )
        return self.issues[start:]

    # ------------------------------------------------------------------ #
    # P5 (Hugging Face export & Parquet schema) + P6 (manifest)
    # ------------------------------------------------------------------ #
    def validate_hf_export(
        self,
        hf_dir: Path,
        *,
        require_predictions: bool = True,
        owner: str = "",
    ) -> list[Issue]:
        start = len(self.issues)
        path_str = str(hf_dir)
        self.checked["P5"].add(path_str)

        if not hf_dir.is_dir():
            self._add("error", "P5", "(hf_export)", f"không thấy thư mục export: {hf_dir}", owner, path_str)
            return self.issues[start:]

        # Không viết loading script .py ở thư mục gốc dataset
        py_scripts = sorted(p.name for p in hf_dir.glob("*.py") if p.is_file())
        if py_scripts:
            self._add("error", "P5", "(hf_export)", f"không được có loading script Python ở gốc dataset: {_sample(py_scripts)}", owner, path_str)

        expected_tables = EXPECTED_HF_TABLES if require_predictions else BASE_FIVE_TABLES

        # Kiểm tra README.md YAML dataset card
        readme_path = hf_dir / "README.md"
        if not readme_path.is_file():
            self._add("error", "P5", "(README.md)", "thiếu README.md (dataset card) ở gốc export", owner, str(readme_path))
        else:
            readme_text = readme_path.read_text(encoding="utf-8-sig")
            if not readme_text.startswith("---"):
                self._add("error", "P5", "(README.md)", "README.md thiếu YAML frontmatter '---'", owner, str(readme_path))
            found_configs = set(_README_CONFIG_RE.findall(readme_text))
            missing_cfg = [t for t in expected_tables if t not in found_configs]
            if missing_cfg:
                self._add("error", "P5", "(README.md)", f"README.md thiếu config_name cho bảng: {', '.join(missing_cfg)}", owner, str(readme_path))
            found_paths = set(_README_PATH_RE.findall(readme_text))
            for t in expected_tables:
                expected_pat = f"data/{t}/*.parquet"
                if expected_pat not in found_paths:
                    self._add("error", "P5", "(README.md)", f"README.md thiếu đường dẫn {expected_pat!r}", owner, str(readme_path))

        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError as exc:
            self._add("error", "P5", "(hf_export)", f"chưa cài pyarrow để kiểm tra schema Parquet ({exc})", owner, path_str)
            return self.issues[start:]

        actual_counts: dict[str, tuple[int, int]] = {}
        data_dir = hf_dir / "data"
        for t in expected_tables:
            tdir = data_dir / t
            self.checked["P5"].add(f"table:{t}")
            if not tdir.is_dir():
                self._add("error", "P5", f"({t})", f"thiếu thư mục data/{t}", owner, str(tdir))
                continue
            shards = sorted(tdir.glob("*.parquet"))
            if not shards:
                self._add("error", "P5", f"({t})", f"không có file .parquet nào trong data/{t}", owner, str(tdir))
                continue

            total_rows = 0
            for shard in shards:
                size = shard.stat().st_size
                if size >= MAX_SHARD_BYTES:
                    self._add(
                        "error",
                        "P5",
                        f"({t})",
                        f"shard {shard.name} nặng {size / (1024 * 1024):.1f} MB (>= 500 MB)",
                        owner,
                        str(shard),
                    )
                try:
                    pf = pq.ParquetFile(shard)
                    schema = pf.schema_arrow
                    total_rows += pf.metadata.num_rows
                except Exception as exc:  # noqa: BLE001
                    self._add("error", "P5", f"({t})", f"lỗi đọc Parquet {shard.name}: {exc}", owner, str(shard))
                    continue

                # Kiểm schema phẳng
                for field in schema:
                    ok, reason = _is_flat_arrow_type(pa, field.type)
                    if not ok:
                        self._add("error", "P5", f"({t})", f"{shard.name} cột {field.name!r}: {reason}", owner, str(shard))

                # Kiểm đặc thù cột của bảng predictions
                if t == "predictions":
                    cols = tuple(schema.names)
                    if cols != PREDICTION_FIELDS:
                        self._add(
                            "error",
                            "P5",
                            "(predictions)",
                            f"{shard.name}: cột phải là {list(PREDICTION_FIELDS)}, đang là {list(cols)}",
                            owner,
                            str(shard),
                        )
                    if "partition" in schema.names:
                        pf_type = schema.field("partition").type
                        if not pa.types.is_dictionary(pf_type):
                            self._add(
                                "error",
                                "P5",
                                "(predictions)",
                                f"{shard.name}: cột 'partition' phải có kiểu dictionary (đề: string, dictionary), đang là {pf_type}",
                                owner,
                                str(shard),
                            )
            actual_counts[t] = (total_rows, len(shards))

        # P6: đối chiếu với metadata/export-manifest-*.json
        meta_dir = hf_dir / "metadata"
        manifests = sorted(meta_dir.glob("export-manifest-*.json")) if meta_dir.is_dir() else []
        if not manifests:
            self.checked["P6"].add("(manifest)")
            self._add("error", "P6", "(manifest)", f"thiếu file metadata/export-manifest-*.json trong {hf_dir}", owner, str(meta_dir))
        else:
            for mf in manifests:
                self.checked["P6"].add(mf.name)
                try:
                    mdata = json.loads(mf.read_text(encoding="utf-8-sig"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self._add("error", "P6", "(manifest)", f"không đọc được {mf.name}: {exc}", owner, str(mf))
                    continue
                if require_predictions and not mdata.get("predictions_included"):
                    self._add("error", "P6", "(manifest)", f"{mf.name}: predictions_included phải là true", owner, str(mf))
                for t, (rows_n, shards_n) in actual_counts.items():
                    exp_r = mdata.get(f"n_rows_{t}")
                    exp_s = mdata.get(f"n_shards_{t}")
                    if exp_r is not None and exp_r != rows_n:
                        self._add("error", "P6", f"({t})", f"{mf.name} ghi {exp_r} dòng nhưng Parquet có {rows_n} dòng", owner, str(mf))
                    if exp_s is not None and exp_s != shards_n:
                        self._add("error", "P6", f"({t})", f"{mf.name} ghi {exp_s} shard nhưng trên đĩa có {shards_n} shard", owner, str(mf))

        return self.issues[start:]

    # ------------------------------------------------------------------ #
    # P6: Đối chiếu predictions với labels/, parse.csv, manifest skipped_ids
    # ------------------------------------------------------------------ #
    def validate_coverage(
        self,
        pred_rows: list[dict[str, Any]],
        *,
        labeled_pubs: set[str] | None = None,
        parse_log_path: Path | None = None,
        skipped_ids: set[str] | None = None,
        owner: str = "",
        path: str = "",
    ) -> list[Issue]:
        start = len(self.issues)
        pred_pubs = {
            r["arxiv_id"]
            for r in pred_rows
            if isinstance(r.get("arxiv_id"), str) and r["arxiv_id"].strip()
        }

        if labeled_pubs is not None:
            self.checked["P6"].add("(labels_coverage)")
            missing_in_pred = sorted(labeled_pubs - pred_pubs)
            extra_in_pred = sorted(pred_pubs - labeled_pubs)
            if missing_in_pred:
                self._add(
                    "warning",
                    "P6",
                    missing_in_pred[0],
                    f"{len(missing_in_pred)} publication đã gán nhãn nhưng không có mặt trong predictions (có thể thiếu corpus/parsed): {_sample(missing_in_pred)}",
                    owner,
                    path,
                )
            if extra_in_pred:
                self._add(
                    "error",
                    "P6",
                    extra_in_pred[0],
                    f"{len(extra_in_pred)} publication trong predictions không có nhãn trong labels/: {_sample(extra_in_pred)}",
                    owner,
                    path,
                )

        if skipped_ids:
            self.checked["P6"].add("(manifest_skipped)")
            overlap_skipped = sorted(pred_pubs & skipped_ids)
            if overlap_skipped:
                self._add(
                    "error",
                    "P6",
                    overlap_skipped[0],
                    f"{len(overlap_skipped)} publication bị export-manifest đánh dấu skipped nhưng lại xuất hiện trong predictions: {_sample(overlap_skipped)}",
                    owner,
                    str(path),
                )

        if parse_log_path is not None:
            self.checked["P6"].add(str(parse_log_path))
            if not parse_log_path.is_file():
                self._add("error", "P6", "(parse.csv)", f"không thấy file log parse: {parse_log_path}", owner, str(parse_log_path))
            else:
                statuses, errs = _read_parse_log_status(parse_log_path)
                for e in errs:
                    self._add("error", "P6", "(parse.csv)", e, owner, str(parse_log_path))
                if statuses:
                    usable = {"ok", "skipped"}
                    bad_in_pred = sorted(
                        aid for aid in pred_pubs
                        if aid in statuses and not (statuses[aid] & usable)
                    )
                    if bad_in_pred:
                        self._add(
                            "error",
                            "P6",
                            bad_in_pred[0],
                            f"{len(bad_in_pred)} publication trong predictions chỉ có status fail/empty trong {parse_log_path.name}: {_sample(bad_in_pred)}",
                            owner,
                            str(parse_log_path),
                        )
                    unseen_in_log = sorted(aid for aid in pred_pubs if aid not in statuses)
                    if unseen_in_log:
                        self._add(
                            "warning",
                            "P6",
                            unseen_in_log[0],
                            f"{len(unseen_in_log)} publication trong predictions không thấy dòng tương ứng trong {parse_log_path.name}: {_sample(unseen_in_log)}",
                            owner,
                            str(parse_log_path),
                        )

        return self.issues[start:]

    # ------------------------------------------------------------------ #
    # Báo cáo tổng hợp
    # ------------------------------------------------------------------ #
    def build_report(self, elapsed: float, n_publications: int) -> dict[str, Any]:
        issues = sorted(
            self.issues,
            key=lambda i: (i.owner, i.arxiv_id, i.check, i.severity),
        )
        checks: dict[str, dict[str, Any]] = {}
        for cid, (name, desc, basis) in CHECKS.items():
            errs = [i for i in issues if i.check == cid and i.severity == "error"]
            warns = [i for i in issues if i.check == cid and i.severity == "warning"]
            checks[cid] = {
                "name": name,
                "description": desc,
                "basis": basis,
                "status": "fail" if errs else ("warn" if warns else "pass"),
                "n_checked": len(self.checked[cid]),
                "n_failed": len({i.arxiv_id for i in errs}),
                "n_errors": len(errs),
                "n_warnings": len(warns),
            }

        named_checks = {
            info["name"]: checks[cid]["status"]
            for cid, info in checks.items()
        }
        n_err = sum(1 for i in issues if i.severity == "error")
        return {
            "validator_version": VALIDATOR_M3_VERSION,
            "generated_at": config.now_iso(),
            "n_publications": n_publications,
            "checks": named_checks,
            "detailed_checks": checks,
            "mrr": self.mrr_report,
            "summary": {
                "passed": n_err == 0,
                "n_publications": n_publications,
                "n_errors": n_err,
                "n_warnings": len(issues) - n_err,
                "elapsed_seconds": round(elapsed, 2),
            },
            "stats": dict(self.stats),
            "failures": [asdict(i) for i in issues if i.severity == "error"],
            "errors": [asdict(i) for i in issues],
        }


# --------------------------------------------------------------------------- #
# Tiện ích đọc dữ liệu từ đĩa cho CLI
# --------------------------------------------------------------------------- #

def _load_labels_dir(
    labels_root: Path, mssv: str | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[tuple[Path, str]]]:
    manual_rows: list[dict[str, Any]] = []
    auto_rows: list[dict[str, Any]] = []
    parse_errors: list[tuple[Path, str]] = []
    for method, sink in (("manual", manual_rows), ("auto", auto_rows)):
        mdir = labels_root / method
        if not mdir.is_dir():
            continue
        files = [mdir / f"{mssv}.jsonl"] if mssv else sorted(mdir.glob("*.jsonl"))
        for f in files:
            if not f.is_file():
                continue
            rows, errs = read_jsonl(f)
            sink.extend(rows)
            for e in errs:
                parse_errors.append((f, e))
    return manual_rows, auto_rows, parse_errors


def print_summary(report: dict[str, Any], out: Path, max_lines: int) -> None:
    s = report["summary"]
    bar = "=" * 68
    print(f"\n{bar}\nM3 VALIDATION  -  {'PASS' if s['passed'] else 'FAIL'}\n{bar}")
    print(f"Publications: {s['n_publications']}   Lỗi: {s['n_errors']}   "
          f"Cảnh báo: {s['n_warnings']}   ({s['elapsed_seconds']}s)")

    mrr = report.get("mrr") or {}
    parts = mrr.get("partitions") or {}
    if parts:
        print("\nMRR@5 độc lập (chỉ tính tập Q có groundtruth_arxiv_id != null):")
        for p in ("train", "valid", "test"):
            ps = parts.get(p) or {}
            print(f"  {p:<6} pub={ps.get('n_publications', 0):>5}  entry={ps.get('n_queries', 0):>7}  "
                  f"Q={ps.get('n_scorable', 0):>7}  MRR@5={ps.get('mrr@5', 0.0):.4f}  "
                  f"Recall@5={ps.get('recall@5', 0.0):.4f}")
            for meth, ms in (ps.get("by_method") or {}).items():
                print(f"    └ {meth:<6} pub={ms.get('n_publications', 0):>4}  Q={ms.get('n_scorable', 0):>7}  "
                      f"MRR@5={ms.get('mrr@5', 0.0):.4f}  Recall@5={ms.get('recall@5', 0.0):.4f}")

    print("\nPhép kiểm:")
    for cid, c in (report.get("detailed_checks") or {}).items():
        mark = c["status"].upper()
        print(f"  {cid} {mark:<4}  {c['name']:<17} kiểm {c['n_checked']:>5}  "
              f"lỗi {c['n_errors']:>4}  cảnh báo {c['n_warnings']:>4}")

    errors = report.get("failures") or []
    for e in errors[:max_lines]:
        print(f"  {e['check']} {e['arxiv_id']}: {e['message']}")
    if len(errors) > max_lines:
        print(f"  ... còn {len(errors) - max_lines} lỗi, xem đầy đủ trong file báo cáo")
    print(f"Báo cáo: {out}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Data Validation Suite cho đầu ra Milestone 3 (P1-P7)")
    ap.add_argument("--predictions", type=Path, default=None,
                    help="File .jsonl hoặc thư mục chứa predictions (mặc định tự tìm theo --hf-dir hoặc labels/predictions)")
    ap.add_argument("--labels-root", type=Path, default=config.PROJECT_ROOT / "labels",
                    help="Thư mục gốc labels/ chứa manual/ và auto/")
    ap.add_argument("--mssv", type=str, default=None,
                    help="MSSV để kiểm nhãn riêng của thành viên (mặc định kiểm toàn bộ trong labels/)")
    ap.add_argument("--parsed", type=Path, default=config.PROJECT_ROOT / "parsed",
                    help="Thư mục parsed/ (đối chiếu citation_key với bibtex.jsonl)")
    ap.add_argument("--corpus", type=Path, default=config.CORPUS_ROOT,
                    help="Thư mục corpus/ (đối chiếu candidate với references.json)")
    ap.add_argument("--hf-dir", type=Path, default=None,
                    help="Thư mục output của export_hf.py (ví dụ hf_export/24120152) để chạy P5/P6")
    ap.add_argument("--parse-log", type=Path, default=None,
                    help="Đường dẫn logs/parse.csv để đối chiếu ở P6")
    ap.add_argument("--expected-mrr", type=float, default=None,
                    help="Giá trị Test MRR@5 của match_main.py để đối chiếu chéo ở P7")
    ap.add_argument("--mrr-tol", type=float, default=1e-4, help="Sai số cho phép khi so sánh MRR@5")
    ap.add_argument("--min-manual-pubs", type=int, default=5)
    ap.add_argument("--min-manual-labels", type=int, default=20)
    ap.add_argument("--min-auto-pubs", type=int, default=500)
    ap.add_argument("--skip-auto-quota", action="store_true", help="Bỏ qua kiểm tra ngưỡng >= 500 bài auto (khi chạy thử sớm)")
    ap.add_argument("--allow-5-tables", action="store_true", help="Cho phép kiểm bản export 5 bảng chưa có predictions")
    ap.add_argument("--out", type=Path, default=config.REPORTS_ROOT / "validation_m3.json")
    ap.add_argument("--strict", action="store_true", help="Coi cảnh báo như lỗi khi tính exit code")
    ap.add_argument("--max-print", type=int, default=40)
    args = ap.parse_args(argv)

    started = time.perf_counter()
    v = ValidatorM3()
    owner = args.mssv or ""

    # 1. Đọc & kiểm nhãn (P3, P4)
    manual_rows: list[dict[str, Any]] = []
    auto_rows: list[dict[str, Any]] = []
    if args.labels_root.is_dir():
        manual_rows, auto_rows, label_errs = _load_labels_dir(args.labels_root, args.mssv)
        for f, err_msg in label_errs:
            v._add("error", "P4", "(labels)", f"{f.name}: {err_msg}", owner, str(f))
        if manual_rows or auto_rows:
            min_total = args.min_manual_pubs * args.min_manual_labels
            v.validate_labels(
                manual_rows,
                auto_rows,
                min_manual_pubs=args.min_manual_pubs,
                min_manual_labels_per_pub=args.min_manual_labels,
                min_manual_total=min_total,
                min_auto_pubs=args.min_auto_pubs,
                check_auto_quota=not args.skip_auto_quota,
                owner=owner,
                path=str(args.labels_root),
            )

    label_method_by_pub: dict[str, str] = {}
    for r in auto_rows:
        if isinstance(r.get("arxiv_id"), str):
            label_method_by_pub[r["arxiv_id"]] = "auto"
    for r in manual_rows:
        if isinstance(r.get("arxiv_id"), str):
            label_method_by_pub[r["arxiv_id"]] = "manual"
    labeled_pubs = set(label_method_by_pub) if label_method_by_pub else None

    # 2. Xác định nguồn bảng predictions
    pred_source = args.predictions
    if pred_source is None and args.hf_dir is not None:
        cand_dir = args.hf_dir / "data" / "predictions"
        if cand_dir.is_dir():
            pred_source = cand_dir
    if pred_source is None:
        default_pred = (
            args.labels_root / "predictions" / f"{args.mssv}.jsonl"
            if args.mssv
            else args.labels_root / "predictions"
        )
        if default_pred.exists():
            pred_source = default_pred

    pred_rows: list[dict[str, Any]] = []
    if pred_source is not None:
        pred_rows, pred_errs = load_predictions_input(pred_source)
        for e in pred_errs:
            v._add("error", "P1", "(predictions)", e, owner, str(pred_source))

        pred_pubs = sorted({
            r["arxiv_id"] for r in pred_rows
            if isinstance(r.get("arxiv_id"), str) and r["arxiv_id"].strip()
        })
        bibtex_by_pub: dict[str, set[str]] | None = None
        if args.parsed.is_dir():
            bibtex_by_pub = {}
            for aid in pred_pubs:
                keys, err_msg = _load_bibtex_keys_for_pub(args.parsed, aid)
                if keys is not None:
                    bibtex_by_pub[aid] = keys
                elif err_msg:
                    v._add("error", "P2", aid, err_msg, owner, str(args.parsed))

        refs_by_pub: dict[str, set[str]] | None = None
        if args.corpus.is_dir():
            refs_by_pub = {}
            for aid in pred_pubs:
                rids, err_msg = _load_ref_ids_for_pub(args.corpus, aid)
                if rids is not None:
                    refs_by_pub[aid] = rids
                elif err_msg:
                    v._add("error", "P2", aid, err_msg, owner, str(args.corpus))

        v.validate_predictions(
            pred_rows,
            bibtex_by_pub=bibtex_by_pub,
            refs_by_pub=refs_by_pub,
            label_method_by_pub=label_method_by_pub or None,
            expected_test_mrr=args.expected_mrr,
            mrr_tol=args.mrr_tol,
            owner=owner,
            path=str(pred_source),
        )

    # 3. Kiểm export Hugging Face (P5, P6)
    skipped_ids: set[str] = set()
    if args.hf_dir is not None:
        v.validate_hf_export(args.hf_dir, require_predictions=not args.allow_5_tables, owner=owner)
        meta_dir = args.hf_dir / "metadata"
        if meta_dir.is_dir():
            for mf in sorted(meta_dir.glob("export-manifest-*.json")):
                try:
                    mdata = json.loads(mf.read_text(encoding="utf-8-sig"))
                    skipped_ids.update(mdata.get("skipped_ids") or [])
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    pass

    # 4. Đối chiếu độ phủ & logs/parse.csv (P6)
    if pred_rows or args.parse_log is not None:
        v.validate_coverage(
            pred_rows,
            labeled_pubs=labeled_pubs,
            parse_log_path=args.parse_log,
            skipped_ids=skipped_ids or None,
            owner=owner,
            path=str(pred_source or ""),
        )

    if pred_source is None and args.hf_dir is None and not manual_rows and not auto_rows:
        v._add("error", "P6", "(input)", "không có dữ liệu predictions, labels/ hay --hf-dir nào để kiểm tra", owner, "")

    n_pubs = len({
        r["arxiv_id"] for r in (pred_rows or (manual_rows + auto_rows))
        if isinstance(r.get("arxiv_id"), str) and r["arxiv_id"].strip()
    })
    report = v.build_report(time.perf_counter() - started, n_pubs)
    out = write_report(report, args.out)
    print_summary(report, out, args.max_print)
    s = report["summary"]
    return 1 if (s["n_errors"] or (args.strict and s["n_warnings"])) else 0


if __name__ == "__main__":
    raise SystemExit(main())
