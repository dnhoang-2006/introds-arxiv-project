"""Multi-file Gathering — tìm đường biên dịch thật của một version.

Chỉ parse những file thực sự được biên dịch vào PDF cuối, bỏ qua file thừa
nằm lẫn trong thư mục source. Theo \\input và \\include ĐỆ QUY, coi lệnh bị comment là
văn bản thường.

Chạy thử:
    python src/parser/gather.py --ids ids/24120144.txt --limit 20
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import config  # noqa: E402
from tex_prescan import (  # noqa: E402
    DOC_CLASS_PATTERN,
    INCLUDE_PATTERN,
    INPUT_BARE_PATTERN,
    clean_tex_comments,
    read_text_safe,
    score_root_candidate,
)

LOG_COLUMNS = [
    "arxiv_id", "version", "root_file", "n_files_path", "n_files_unused",
    "n_missing_includes", "seconds", "status", "error_type",
]

_VERSION_DIR = re.compile(r"^v(\d+)$")


@dataclass
class GatherResult:
    """Kết quả đầy đủ của một version (gather() chỉ trả 2 trường đầu)."""
    compile_path: list[Path] = field(default_factory=list)
    unused: list[Path] = field(default_factory=list)
    root: Path | None = None
    n_missing_includes: int = 0
    status: str = "ok"            # ok | fail | empty
    error_type: str = ""          # "" | no_root | empty_version | not_tex_source
                                  # | incomplete_source | read_error


# Tiện ích
def _all_tex(vdir: Path) -> list[Path]:
    """Mọi file .tex trong version, đã resolve, sắp xếp ổn định."""
    return sorted(p.resolve() for p in vdir.rglob("*.tex") if p.is_file())


def ordered_includes(clean_text: str) -> list[str]:
    """Danh sách include theo ĐÚNG thứ tự xuất hiện trong file.

    Khác extract_includes() của prescan ở chỗ: prescan gom hết dạng {…} rồi mới tới
    dạng bare, nên \\input a / \\input{b} bị đảo thứ tự. Ở đây trộn theo vị trí.
    Không bỏ trùng: cùng một file include hai lần thì seen ở gather() lo.
    """
    hits = [(m.start(), m.group(1)) for m in INCLUDE_PATTERN.finditer(clean_text)]
    hits += [(m.start(), m.group(1)) for m in INPUT_BARE_PATTERN.finditer(clean_text)]
    hits.sort()
    out = []
    for _, raw in hits:
        raw = raw.strip().strip("\"'")
        if raw:
            out.append(raw)
    return out


def _visible_tex(vdir: Path) -> list[Path]:
    """File .tex trong version, bỏ file ẩn."""
    return [p for p in sorted(vdir.glob("**/*.tex")) if not p.name.startswith(".")]


def is_latex_file(path: Path) -> bool:
    """File này có chứa một tài liệu LaTeX thật không.

    Dùng ``clean_tex_comments()`` y như đường chính, để ``\\begin{document}``
    nằm trong comment không được tính.
    """
    return "\\begin{document}" in clean_tex_comments(read_text_safe(path))


#: Dấu hiệu file là tài liệu Plain TeX / AMS-TeX độc lập hoàn chỉnh (như
#: ``2504.11639`` v1–v3), chứ không phải mảnh ``\\input`` bị cắt rời hay HTML.
_PLAIN_TEX_ROOT_PATTERN = re.compile(
    r"\\(?:bye|enddocument|magnification)(?![A-Za-z])"
    r"|\\end(?![A-Za-z]|\s*\{)"
)


def is_plain_tex_root(path: Path) -> bool:
    """File có dấu hiệu gốc tài liệu Plain TeX / AMS-TeX ngoài comment không."""
    return bool(_PLAIN_TEX_ROOT_PATTERN.search(clean_tex_comments(read_text_safe(path))))


#: Lệnh cho thấy file là nguồn TeX thật, kể cả khi thiếu \documentclass và
#: \begin{document} (plain TeX, file chương của một dự án nhiều file).
LATEX_MARKUP_PATTERN = re.compile(
    r"\\(?:begin|end|section|subsection|subsubsection|chapter|part|paragraph"
    r"|usepackage|documentstyle|input|include|bibliography|bibitem|cite|citep|citet"
    r"|label|ref|eqref|item|caption|footnote|emph|textbf|textit|newcommand|def)\b"
)


def looks_like_tex_source(vdir: Path) -> bool:
    """Version này có bất kỳ nội dung TeX thật nào không.

    Dùng để tách hai thứ rất khác nhau mà cùng làm ``find_root()`` trả ``None``:

    - **Không phải nguồn TeX** (hàm trả ``False``) — file ``.tex`` thật ra là
      trang HTML, hoặc chỉ là văn bản thuần. Tình trạng vĩnh viễn, chạy lại bao
      nhiêu lần cũng vậy, nên ghi là version rỗng theo ``docs/schema_m2.md``
      mục 6: *"record the version as empty rather than skipping it"*.
    - **Là nguồn TeX nhưng find_root không chọn được** (hàm trả ``True``) —
      heuristic của nhóm còn thiếu, nội dung vẫn còn đó và vẫn bóc được nếu sửa.
      Phải giữ ``fail`` để lần parse sau còn thử lại.

    Không gộp hai ca này. Đo trên dải 24120053: ``2507.08666/08667/09585`` là
    HTML bị nhầm là ``.tex``, 0 lệnh TeX, nên là ca rỗng. Còn ``2507.10483``
    (từng trượt ``find_root()`` trước khi thêm nhánh 3) chứa ``\\usepackage``,
    ``\\section``, ``\\input``, ``\\ref`` trong ``itenn.tex``: đó là plain TeX,
    nếu ghi "rỗng" sẽ mất nội dung.
    """
    for p in _visible_tex(vdir):
        text = clean_tex_comments(read_text_safe(p))
        if "\\begin{document}" in text or LATEX_MARKUP_PATTERN.search(text):
            return True
    return False


def is_incomplete_source(vdir: Path) -> bool:
    """Nguồn TeX bị upload THIẾU: chỉ còn mảnh con, gốc tài liệu đã mất.

    Đúng khi đồng thời:
      - không file nào có \\documentclass/\\documentstyle, \\begin{document}
        hay dấu hiệu gốc Plain TeX (\\bye, \\magnification, \\end đơn độc), và
      - có ít nhất một \\input/\\include trỏ tới file không tồn tại.

    Điều kiện thứ hai là để KHÔNG nuốt plain TeX nhiều file mà find_root chọn
    không ra (test_no_root, test_plain_tex_cycle_returns_no_root…): những bài
    đó đủ file, chỉ là heuristic thiếu, nên vẫn phải giữ ``fail``/``no_root``.

    Đo thật: 2505.00833 v4 (dải 24120144) — 8 file .tex con, không gốc, \\input
    tới file không có trong source; v1–v3 có main.tex và parse ok.
    """
    dangling = False
    for p in _visible_tex(vdir):
        text = clean_tex_comments(read_text_safe(p))
        if (DOC_CLASS_PATTERN.search(text) or "\\begin{document}" in text
                or _PLAIN_TEX_ROOT_PATTERN.search(text)):
            return False
        if not dangling:
            dangling = any(resolve_path(p.parent, raw, vdir, vdir) is None
                           for raw in ordered_includes(text))
    return dangling


def find_root(vdir: Path, arxiv_id: str = "") -> Path | None:
    """Chọn root file cho một version.

    Nhánh chính dùng chung DOC_CLASS_PATTERN và score_root_candidate() với
    tex_prescan qua import, nên luật chấm điểm không bao giờ lệch. Các nhánh
    dự phòng bên dưới chỉ có ở đây: prescan_version() không có chúng, và
    không bước M2 nào gọi prescan_version() hay đọc prescan.json để chọn root,
    nên không cần đồng bộ hai bên.

    1. Ứng viên = file .tex có \\documentclass/\\documentstyle ngoài comment.
       Một ứng viên -> lấy luôn. Nhiều ứng viên -> điểm cao nhất theo
       score_root_candidate(); hoà điểm thì lấy file đứng trước theo tên.
    2. Không ứng viên nào -> đúng một file .tex nhìn thấy được và là LaTeX thật
       hoặc gốc Plain TeX (``\\bye``, ``\\magnification``, ``\\enddocument``,
       ``\\end`` đơn độc ngoài comment), hoặc tên nằm trong
       main.tex / <vdir>.tex / paper.tex.
    3. Vẫn không ra -> plain TeX nhiều file (2507.10483): chọn file \\input các
       file .tex còn lại mà không bị file nào \\input ngược lại. Nhiều hơn một
       ứng viên thì trả None, vì đoán sai root còn tệ hơn fail: nó cho ra bài
       parse được nhưng thiếu nội dung mà validator không bắt được.
    """
    candidates: list[str] = []
    has_inc: dict[str, bool] = {}
    for p in sorted(vdir.glob("**/*.tex")):
        rel = p.relative_to(vdir).as_posix()
        text = clean_tex_comments(read_text_safe(p))
        if DOC_CLASS_PATTERN.search(text):
            candidates.append(rel)
            has_inc[rel] = bool(ordered_includes(text))
    if not candidates:
        # Dự phòng: vài bài không khai báo \documentclass nhưng vẫn là LaTeX hợp lệ.
        # Phải kiểm nội dung, vì có bài (2507.08666/08667/09585) đặt nguyên một
        # trang HTML dưới tên main.tex — nhận bừa thì thẻ HTML lọt vào elements.
        tex_files = _visible_tex(vdir)
        if len(tex_files) == 1 and (is_latex_file(tex_files[0]) or is_plain_tex_root(tex_files[0])):
            return tex_files[0].resolve()
        for cand in ["main.tex", f"{vdir.name}.tex", "paper.tex"]:
            p = vdir / cand
            if p.is_file() and is_latex_file(p):
                return p.resolve()
        # Plain TeX nhiều file (vd 2507.10483): không có \documentclass lẫn \begin{document}.
        if len(tex_files) >= 2:
            known = {f.resolve() for f in tex_files}
            inc: dict[Path, set[Path]] = {}
            for p in tex_files:
                rp = p.resolve()
                got: set[Path] = set()
                for raw in ordered_includes(clean_tex_comments(read_text_safe(p))):
                    q = resolve_path(p.parent, raw, vdir, vdir)
                    if q is not None:
                        rq = q.resolve()
                        if rq in known and rq != rp:
                            got.add(rq)
                inc[rp] = got
            included = set().union(*inc.values())
            roots = [rp for rp, targets in inc.items() if targets and rp not in included]
            if len(roots) == 1:
                return roots[0]
        return None
    
    if len(candidates) == 1:
        best = candidates[0]
    else:
        best = max(candidates,
                   key=lambda c: score_root_candidate(c, has_inc[c], arxiv_id))
    return (vdir / best).resolve()


def resolve_path(base: Path, raw: str, vdir: Path,
                 root_dir: Path | None = None) -> Path | None:
    """Đổi tham số của \\input/\\include thành đường dẫn file thật.

    Thử theo thứ tự:
        1. tương đối với thư mục chứa root (đây là cách LaTeX thật làm:
           đường dẫn tính từ thư mục chạy pdflatex, tức chỗ đặt root)
        2. tương đối với thư mục của file cha (\\import, \\subfile làm kiểu này)
        3. tương đối với thư mục gốc version
    Với mỗi chỗ: thử nguyên tên trước, rồi thêm ".tex".

    Không dùng Path.with_suffix(): \\input{sec/intro.v2} sẽ bị đổi thành
    sec/intro.tex — sai file. LaTeX chỉ NỐI thêm .tex chứ không thay đuôi.

    Trả None nếu không thấy, hoặc nếu đường dẫn trỏ ra ngoài vdir
    (\\input{../../x} hay đường dẫn tuyệt đối) — không đọc file ngoài corpus.
    """
    raw = raw.strip().strip("\"'")
    if not raw:
        return None
    vroot = vdir.resolve()
    starts = []
    for d in (root_dir or vdir, base, vdir):
        if d not in starts:
            starts.append(d)
    for start in starts:
        p = Path(start) / raw
        for cand in (p, Path(str(p) + ".tex")):
            if cand.is_file():
                cand = cand.resolve()
                if cand == vroot or vroot in cand.parents:
                    return cand
    return None


# Hàm chính
def gather_detail(vdir: Path, arxiv_id: str = "") -> GatherResult:
    """Như gather() nhưng trả thêm root, số include hỏng, status, error_type."""
    vdir = Path(vdir)
    all_tex = _all_tex(vdir)

    # Ca 4: version rỗng (M1 ghi _EMPTY.json, hoặc thư mục không còn .tex nào)
    if (vdir / "_EMPTY.json").is_file() or not all_tex:
        return GatherResult(status="empty", error_type="empty_version")

    # Ca 3: không có root
    root = find_root(vdir, arxiv_id)
    if root is None:
        # Có .tex nhưng không file nào là nguồn TeX thật (HTML đội lốt .tex, văn
        # bản thuần) -> đề yêu cầu "record the version as empty rather than
        # skipping it" (schema_m2 mục 6). Ghi một dòng `document`, V6
        # version_cover pass đúng bản chất thay vì FAIL.
        #
        # Còn là TeX thật mà find_root trượt thì là heuristic của nhóm thiếu —
        # giữ `fail` để lần sau còn parse lại. KHÔNG gộp hai ca này.
        if not looks_like_tex_source(vdir):
            return GatherResult(unused=all_tex, status="empty",
                                error_type="not_tex_source")
        # Upload thiếu (mất root + mất file được \input): cũng vĩnh viễn, chạy lại
        # không ra gì -> rỗng. Chỉ khi có include treo, xem is_incomplete_source().
        if is_incomplete_source(vdir):
            return GatherResult(unused=all_tex, status="empty",
                                error_type="incomplete_source")
        return GatherResult(unused=all_tex, status="fail", error_type="no_root")

    # Duyệt sâu trước (DFS preorder) = đúng thứ tự LaTeX đọc file:
    # root -> con thứ nhất -> cháu của con thứ nhất -> con thứ hai ...
    # (BFS với pop(0) sẽ cho root, con1, con2, cháu1 — sai thứ tự.)
    order: list[Path] = []
    seen: set[Path] = set()
    stack: list[Path] = [root]
    n_missing = 0
    while stack:
        f = stack.pop()
        if f in seen:
            continue                     # Ca 1: chống vòng lặp a -> b -> a
        seen.add(f)
        order.append(f)
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return GatherResult(root=root, unused=all_tex,
                                status="fail", error_type="read_error")
        children = []
        for raw in ordered_includes(clean_tex_comments(text)):
            t = resolve_path(f.parent, raw, vdir, root.parent)
            if t is None:
                n_missing += 1           # Ca 2: file không tồn tại -> đếm, bỏ qua
            elif t not in seen:
                children.append(t)
        stack.extend(reversed(children))  # đảo để con đầu tiên được pop trước

    unused = [p for p in all_tex if p not in seen]
    return GatherResult(compile_path=order, unused=unused, root=root,
                        n_missing_includes=n_missing)


def gather(vdir: Path) -> tuple[list[Path], list[Path]]:
    """Trả về (đường biên dịch theo thứ tự, danh sách file thừa).

    compile_path rỗng nghĩa là không parse được (rỗng / không có root).
    Cần thêm thông tin (root, số include hỏng, lý do lỗi) thì gọi gather_detail().
    """
    r = gather_detail(vdir)
    return r.compile_path, r.unused


# Chạy hàng loạt + ghi log
def version_dirs(pub: Path) -> list[Path]:
    """Các thư mục v1, v2, ... sắp theo số (v10 đứng sau v9)."""
    if not pub.is_dir():
        return []
    vs = [d for d in pub.iterdir() if d.is_dir() and _VERSION_DIR.match(d.name)]
    return sorted(vs, key=lambda d: int(d.name[1:]))


def gather_row(arxiv_id: str, vdir: Path) -> dict:
    """Một dòng của logs/gather.csv theo docs/schema_m2.md mục 8."""
    t0 = time.perf_counter()
    r = gather_detail(vdir, arxiv_id)
    secs = time.perf_counter() - t0
    root_rel = r.root.relative_to(vdir.resolve()).as_posix() if r.root else ""
    return {
        "arxiv_id": arxiv_id,
        "version": int(vdir.name[1:]),
        "root_file": root_rel,
        "n_files_path": len(r.compile_path),
        "n_files_unused": len(r.unused),
        "n_missing_includes": r.n_missing_includes,
        "seconds": f"{secs:.2f}",
        "status": r.status,
        "error_type": r.error_type,
    }


def read_ids(spec: str) -> list[str]:
    """--ids nhận đường dẫn file (1 ID/dòng, # là comment) hoặc 'id1,id2'."""
    p = Path(spec)
    if p.is_file():
        lines = p.read_text(encoding="utf-8-sig").splitlines()
    else:
        lines = spec.split(",")
    ids = [config.strip_version(s.strip()) for s in lines]
    return [i for i in ids if i and not i.startswith("#")]


def run(ids: list[str], limit: int | None = None,
        log_path: Path | None = None, quiet: bool = False) -> list[dict]:
    """Chạy gather cho nhiều publication và ghi logs/gather.csv (ghi đè)."""
    if limit is not None:
        ids = ids[:limit]
    log_path = log_path or config.LOGS_ROOT / "gather.csv"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    missing_pubs: list[str] = []
    with open(log_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_COLUMNS)
        w.writeheader()
        for i, aid in enumerate(ids, 1):
            vds = version_dirs(config.pub_dir(aid))
            if not vds:
                missing_pubs.append(aid)
                continue
            for vdir in vds:
                row = gather_row(aid, vdir)
                w.writerow(row)
                rows.append(row)
            fh.flush()
            if not quiet and i % 200 == 0:
                print(f"  {i}/{len(ids)} publication")

    if not quiet:
        _print_summary(rows, missing_pubs, log_path)
    return rows


def _print_summary(rows: list[dict], missing_pubs: list[str], log_path: Path) -> None:
    from collections import Counter
    st = Counter(r["status"] for r in rows)
    et = Counter(r["error_type"] for r in rows if r["error_type"])
    used = sum(r["n_files_path"] for r in rows)
    unused = sum(r["n_files_unused"] for r in rows)
    miss = sum(r["n_missing_includes"] for r in rows)
    print(f"Versions: {len(rows)}  status={dict(st)}  error_type={dict(et)}")
    total = used + unused
    if total:
        print(f"File .tex: {used} trong đường biên dịch, {unused} thừa "
              f"({unused / total:.1%} là file thừa)")
    print(f"Include trỏ vào file không tồn tại: {miss}")
    if missing_pubs:
        print(f"⚠ {len(missing_pubs)} publication không có thư mục trong corpus, "
              f"vd: {missing_pubs[:3]}")
    print(f"Log: {log_path}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Multi-file gathering cho Milestone 2")
    ap.add_argument("--ids", required=True, help="File ID (1 ID/dòng) hoặc 'id1,id2'")
    ap.add_argument("--limit", type=int, default=None, help="Chỉ chạy N publication đầu")
    ap.add_argument("--log", type=Path, default=None, help="Mặc định logs/gather.csv")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    run(read_ids(a.ids), limit=a.limit, log_path=a.log, quiet=a.quiet)


if __name__ == "__main__":
    main()