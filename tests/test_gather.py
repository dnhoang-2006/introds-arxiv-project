"""tests/test_gather.py - Kiểm src/parser/gather.py trên corpus giả dựng trong tmp_path.

Chạy từ thư mục gốc dự án:
    pytest tests/test_gather.py -v
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest  # noqa: E402

from parser.gather import (  # noqa: E402  # pyrefly: ignore[missing-import]
    LOG_COLUMNS,
    find_root,
    gather,
    gather_detail,
    ordered_includes,
    resolve_path,
    run,
)

DOC = "\\documentclass{article}\n\\begin{document}\n"
END = "\n\\end{document}\n"


def make(vdir: Path, files: dict[str, str]) -> Path:
    """Tạo một thư mục version giả: {đường dẫn tương đối: nội dung}."""
    for rel, text in files.items():
        p = vdir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return vdir


def names(paths: list[Path], vdir: Path) -> list[str]:
    return [p.relative_to(vdir.resolve()).as_posix() for p in paths]


# Các ca bắt buộc
def test_basic_path_and_unused(tmp_path):
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "\\input{sec/intro}\n\\include{sec/method}" + END,
        "sec/intro.tex": "Intro.",
        "sec/method.tex": "Method.",
        "old_draft.tex": "Not compiled.",
    })
    path, unused = gather(v)
    assert names(path, v) == ["main.tex", "sec/intro.tex", "sec/method.tex"]
    assert names(unused, v) == ["old_draft.tex"]


def test_include_cycle_does_not_hang(tmp_path):
    """a gọi b, b gọi lại a — phải dừng, mỗi file xuất hiện đúng một lần."""
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "\\input{a}" + END,
        "a.tex": "\\input{b}",
        "b.tex": "\\input{a}\n\\input{main}",
    })
    path, unused = gather(v)
    assert names(path, v) == ["main.tex", "a.tex", "b.tex"]
    assert unused == []


def test_self_include(tmp_path):
    v = make(tmp_path / "v1", {"main.tex": DOC + "\\input{main}" + END})
    path, _ = gather(v)
    assert names(path, v) == ["main.tex"]


def test_no_root(tmp_path):
    """Là nguồn TeX thật mà không chọn được root -> fail, để lần sau parse lại."""
    v = make(tmp_path / "v1", {"a.tex": "\\section{A}\nNo documentclass.",
                               "b.tex": "\\section{B}\nNeither."})
    r = gather_detail(v)
    assert r.compile_path == []
    assert names(r.unused, v) == ["a.tex", "b.tex"]
    assert (r.status, r.error_type) == ("fail", "no_root")


def test_tex_file_that_is_not_tex_source_is_empty(tmp_path):
    """File .tex không hề là nguồn TeX -> version RỖNG, không phải fail.

    Đề (schema_m2 mục 6): "record the version as empty rather than skipping it".
    Thật tế gặp ở 2507.08666/08667/09585 — nguyên một trang HTML đặt tên main.tex.
    """
    v = make(tmp_path / "v1", {"main.tex": "<html><body><p>Not TeX</p></body></html>"})
    r = gather_detail(v)
    assert r.compile_path == []
    assert (r.status, r.error_type) == ("empty", "not_tex_source")


def test_plain_text_tex_is_empty(tmp_path):
    v = make(tmp_path / "v1", {"a.tex": "No documentclass.", "b.tex": "Neither."})
    assert gather_detail(v).status == "empty"


def test_documentclass_in_comment_is_not_root(tmp_path):
    v = make(tmp_path / "v1",
             {"a.tex": "% \\documentclass{article}\n\\section{T}\nText."})
    assert gather_detail(v).error_type == "no_root"


def test_empty_version(tmp_path):
    v = make(tmp_path / "v1", {"_EMPTY.json": '{"reason": "pdf_only"}'})
    r = gather_detail(v)
    assert (r.compile_path, r.unused) == ([], [])
    assert (r.status, r.error_type) == ("empty", "empty_version")


def test_missing_include_counted_not_crash(tmp_path):
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "\\input{missing}\n\\input{fig.pgf}\n\\input{ok}" + END,
        "ok.tex": "OK.",
    })
    r = gather_detail(v)
    assert names(r.compile_path, v) == ["main.tex", "ok.tex"]
    assert r.n_missing_includes == 2
    assert r.status == "ok"


def test_commented_include_is_plain_text(tmp_path):
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "%\\input{old}\nText % \\include{old2}\n\\input{new}" + END,
        "old.tex": "x", "old2.tex": "y", "new.tex": "z",
    })
    path, unused = gather(v)
    assert names(path, v) == ["main.tex", "new.tex"]
    assert names(unused, v) == ["old.tex", "old2.tex"]


def test_escaped_percent_is_not_comment(tmp_path):
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "50\\% done \\input{a}" + END, "a.tex": "A",
    })
    assert names(gather(v)[0], v) == ["main.tex", "a.tex"]


# Thứ tự, đường dẫn
def test_depth_first_order(tmp_path):
    """Thứ tự phải là thứ tự LaTeX đọc: con1, CHÁU của con1, rồi mới con2."""
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "\\input{c1}\n\\input{c2}" + END,
        "c1.tex": "\\input{g1}", "c2.tex": "C2", "g1.tex": "G1",
    })
    assert names(gather(v)[0], v) == ["main.tex", "c1.tex", "g1.tex", "c2.tex"]


def test_bare_input_keeps_order():
    assert ordered_includes("\\input a\n\\input{b}\n\\input c.tex") == ["a", "b", "c.tex"]


def test_includegraphics_is_not_include():
    assert ordered_includes("\\includegraphics{fig1}\\includeonly{x}") == []


def test_resolve_does_not_replace_suffix(tmp_path):
    """\\input{sec/intro.v2} phải ra sec/intro.v2.tex, không phải sec/intro.tex."""
    make(tmp_path, {"sec/intro.v2.tex": "x", "sec/intro.tex": "y"})
    got = resolve_path(tmp_path, "sec/intro.v2", tmp_path)
    assert got == (tmp_path / "sec/intro.v2.tex").resolve()


def test_resolve_relative_to_parent_file(tmp_path):
    make(tmp_path, {"chap/a.tex": "x", "chap/b.tex": "y"})
    assert resolve_path(tmp_path / "chap", "b", tmp_path) == (tmp_path / "chap/b.tex").resolve()


def test_resolve_refuses_outside_version(tmp_path):
    (tmp_path / "secret.tex").write_text("x")
    v = tmp_path / "v1"
    v.mkdir()
    assert resolve_path(v, "../secret", v) is None


def test_root_in_subfolder_resolves_from_root_dir(tmp_path):
    v = make(tmp_path / "v1", {
        "paper/main.tex": DOC + "\\input{sections/a}" + END,
        "paper/sections/a.tex": "A",
    })
    assert names(gather(v)[0], v) == ["paper/main.tex", "paper/sections/a.tex"]


def test_multiple_roots_picks_main(tmp_path):
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "\\input{body}" + END,
        "template.tex": DOC + END,
        "body.tex": "B",
    })
    r = gather_detail(v)
    assert names([r.root], v) == ["main.tex"]
    assert names(r.unused, v) == ["template.tex"]


def test_plain_tex_include_graph_root(tmp_path):
    """Plain TeX nhiều file (mô phỏng 2507.10483) chọn file không bị input ngược."""
    v = make(tmp_path / "v1", {
        "vme2.tex": "\\input{itenn}\n\\input{option_keys}\n",
        "itenn.tex": "\\section{Intro}\n\\input{nonexistent}\nText.",
        "option_keys.tex": "\\def\\opt{1}\n",
    })
    assert find_root(v) == (v / "vme2.tex").resolve()
    r = gather_detail(v)
    assert (r.status, r.n_missing_includes) == ("ok", 1)
    assert names(r.compile_path, v) == ["vme2.tex", "itenn.tex", "option_keys.tex"]


def test_latex_with_documentclass_keeps_main_path(tmp_path):
    """LaTeX thường có documentclass giữ nguyên đường chính."""
    v = make(tmp_path / "v1", {
        "main.tex": DOC + "\\input{sec1}" + END,
        "sec1.tex": "\\section{Sec}\nBody.",
    })
    assert find_root(v) == (v / "main.tex").resolve()
    r = gather_detail(v)
    assert r.status == "ok"
    assert names(r.compile_path, v) == ["main.tex", "sec1.tex"]


def test_plain_tex_cycle_returns_no_root(tmp_path):
    """Vòng tròn include không có documentclass trả None để không đoán bừa."""
    v = make(tmp_path / "v1", {
        "a.tex": "\\section{A}\n\\input{b}\n",
        "b.tex": "\\section{B}\n\\input{a}\n",
    })
    assert find_root(v) is None
    r = gather_detail(v)
    assert (r.status, r.error_type) == ("fail", "no_root")


@pytest.mark.parametrize(
    "files",
    [
        {"a.tex": "\\section{A}", "b.tex": "\\section{B}", "c.tex": "\\section{C}"},
        {
            "r1.tex": "\\input{a}",
            "r2.tex": "\\input{b}",
            "a.tex": "\\section{A}",
            "b.tex": "\\section{B}",
        },
    ],
    ids=["disjoint", "two_roots"],
)
def test_plain_tex_ambiguous_or_disjoint_returns_no_root(tmp_path, files):
    """Nhiều file rời rạc hoặc nhiều gốc cạnh tranh đều trả no_root."""
    v = make(tmp_path / "v1", files)
    assert find_root(v) is None
    r = gather_detail(v)
    assert (r.status, r.error_type) == ("fail", "no_root")


@pytest.mark.parametrize(
    "content",
    [
        "\\section{Intro}\nBody text.\n\\bye\n",
        "% \\bye\n\\def\\close{\\par\\vfill\\supereject\\end}\n\\section{Intro}\nText.\n\\close\n",
        "\\magnification 1200\n\\section{Intro}\nBody.\n",
    ],
    ids=["bye", "supereject_end", "magnification"],
)
def test_plain_tex_single_file_root_succeeds(tmp_path, content):
    """Plain TeX một file (mô phỏng 2504.11639 v1-v3) chọn đúng file duy nhất làm root."""
    v = make(tmp_path / "v1", {"main.tex": content})
    assert find_root(v) == (v / "main.tex").resolve()
    r = gather_detail(v)
    assert r.status == "ok"
    assert names(r.compile_path, v) == ["main.tex"]


def test_commented_bye_or_env_end_is_not_plain_tex_root(tmp_path):
    """\\bye trong comment hay \\end{env} của mảnh LaTeX không bị nhận nhầm là root."""
    v = make(tmp_path / "v1", {"frag.tex": "% \\bye\n\\begin{itemize}\n\\item A\n\\end{itemize}\n"})
    assert find_root(v) is None
    r = gather_detail(v)
    assert (r.status, r.error_type) == ("fail", "no_root")


def test_incomplete_source_is_empty(tmp_path):
    """Upload thiếu (mô phỏng 2505.00833 v4): chỉ còn file con, không root,
    \\input tới file không có -> version RỖNG `incomplete_source`, không fail."""
    v = make(tmp_path / "v1", {
        "sec/intro.tex": "\\section{Intro}\n\\input{sec/defs}\nText \\cite{a}.",
        "sec/method.tex": "\\section{Method}\n\\begin{equation}x\\end{equation}",
    })
    assert find_root(v) is None
    r = gather_detail(v)
    assert r.compile_path == []
    assert names(r.unused, v) == ["sec/intro.tex", "sec/method.tex"]
    assert (r.status, r.error_type) == ("empty", "incomplete_source")


def test_fragments_without_dangling_include_stay_no_root(tmp_path):
    """Mảnh TeX đủ file (không include treo) -> vẫn fail/no_root như cũ."""
    v = make(tmp_path / "v1", {
        "a.tex": "\\section{A}\n\\input{c}",
        "b.tex": "\\section{B}\n\\input{c}",
        "c.tex": "\\section{C}",
    })
    assert gather_detail(v).error_type == "no_root"


def test_plain_tex_root_marker_with_dangling_include_stays_no_root(tmp_path):
    """Có \\bye (dấu hiệu gốc plain TeX) thì không coi là upload thiếu."""
    v = make(tmp_path / "v1", {
        "r1.tex": "\\input{gone}\n\\bye\n",
        "r2.tex": "\\input{gone2}\n\\bye\n",
    })
    r = gather_detail(v)
    assert r.status != "empty"


# run() và logs/gather.csv
def test_run_writes_log_with_schema_columns(tmp_path, monkeypatch):
    import config  # pyrefly: ignore[missing-import]
    corpus = tmp_path / "corpus"
    monkeypatch.setattr(config, "CORPUS_ROOT", corpus)
    make(corpus / "2507-06659" / "v1", {"main.tex": DOC + "\\input{a}" + END, "a.tex": "A"})
    make(corpus / "2507-06659" / "v2", {"_EMPTY.json": "{}"})
    make(corpus / "2507-06660" / "v1", {"x.tex": "\\section{x}\nno root"})
    log = tmp_path / "logs" / "gather.csv"

    run(["2507.06659", "2507.06660"], log_path=log, quiet=True)

    with open(log, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0].keys()) == LOG_COLUMNS
    got = [(r["arxiv_id"], r["version"], r["root_file"], r["n_files_path"],
            r["n_files_unused"], r["status"], r["error_type"]) for r in rows]
    assert got == [
        ("2507.06659", "1", "main.tex", "2", "0", "ok", ""),
        ("2507.06659", "2", "", "0", "0", "empty", "empty_version"),
        ("2507.06660", "1", "", "0", "1", "fail", "no_root"),
    ]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))