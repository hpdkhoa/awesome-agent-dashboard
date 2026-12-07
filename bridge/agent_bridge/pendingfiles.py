"""One file per item that waits for the owner, in the project's own folder.

The owner's words (2026-12-07): "mỗi đề xuất hay điều cần được duyệt thì phải có 1 thư mục với file riêng biệt để tôi
có thể tự duyệt manual khi inbox thiếu thông tin chi tiết, sau khi duyệt xong thì tự động xóa những điều đã duyệt".
The owner's picks the same day: "Bridge tự ghi"; "Trong từng dự án", with the note
"thư mục dự án"\\"chờ duyệt"\\"ngày--tên"; "File chỉ để đọc"; "Chỉ xóa file".

- write: the session's inbox server writes <project folder>/chờ duyệt/<date>--<title>.md for each question,
  suggestion, approval and result it posts (results: the owner, 2026-12-07, on review d61c6822: "Thêm thẻ kết quả
  (inbox_result) không có file"; an edited result gets its file again, under its title of now), with the whole text: nothing is cut (the inbox card cuts the text at 4,000
  characters and an option's detail at 400). Secrets are masked as everywhere else.
- The file is only for reading: the owner answers on the page. The bridge never reads an answer from it.
- sweep: the bridge removes the file once its item no longer waits (answered, withdrawn, closed or deleted). Only
  the file goes; the inbox card and its answer stay.
- A marker per file (<data folder>/pending/<item id>.json) holds the file's place and the whole source, so the bridge
  finds the files of every project without searching, and a redraw writes the file again without a cut.
"""

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from .redact import mask

FOLDER = "chờ duyệt"
KINDS = {"question": "Câu hỏi", "suggestion": "Đề xuất", "approval": "Duyệt lệnh", "result": "Kết quả"}
REPORT = (("created", "Đã tạo"), ("updated", "Đã sửa"), ("sent", "Đã gửi"), ("decisions", "Tự quyết"))
SETTLE_SECONDS = 60  # an item younger than this may not be in the bridge's rows yet: its file stays
BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def file_name(day: str, title: str) -> str:
    """<date>--<title>, without the characters a Windows file name cannot hold."""
    name = re.sub(r"\s+", " ", BAD.sub(" ", title)).strip(" .")[:80].strip(" .")
    return f"{day}--{name or 'không tên'}"


def local(created: str) -> str:
    """The item's time on this box's clock (the store keeps UTC): the owner's day, not UTC's."""
    try:
        return datetime.fromisoformat(created).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return time.strftime("%Y-%m-%d %H:%M")


def render(src: dict) -> str:
    """The whole item as markdown: every option with its detail, its differs line and its draft, every file."""
    kind = KINDS.get(src.get("kind", ""), src.get("kind", ""))
    out = [f"# {kind}: {src.get('title', '')}", "",
           f"- Thẻ inbox: {src.get('id', '')}",
           f"- Ngày gửi: {local(str(src.get('editedAt') or src.get('createdAt', '')))}",
           *([f"- Bản: v{src['version']}"] if src.get("version") else []),
           f"- Phiên: {src.get('sessionId', '')}",
           "- File này chỉ để đọc. Trả lời trên trang inbox; khi đã duyệt, file tự xóa.",
           "", "## Nội dung", "", str(src.get("text", "")).strip(), ""]
    for ls in src.get("lists") or []:  # the lists the question asks the owner to approve, whole
        rows = ls.get("rows") or []
        out += [f"## Danh sách cần duyệt: {ls.get('title', '')} ({len(rows)})", ""]
        if ls.get("file"):
            out += [f"- File: {ls['file']}", ""]
        cell = lambda c: str(c).replace("|", "\\|").replace("\n", " ")  # noqa: E731
        if ls.get("columns"):
            out += ["| " + " | ".join(cell(c) for c in ls["columns"]) + " |", "|" + " --- |" * len(ls["columns"]),
                    *["| " + " | ".join(cell(c) for c in r.get("c") or []) + " |" for r in rows]]
        else:
            out += [f"{k + 1}. " + "; ".join(str(c) for c in r.get("c") or []) for k, r in enumerate(rows)]
        out.append("")
    options = src.get("options") or []
    if options:
        out += ["## Lựa chọn", ""]
    for k, o in enumerate(options):
        mark = " (đề nghị)" if src.get("recommended") == k else ""
        out += [f"### {k + 1}. {o.get('label', '')}{mark}", ""]
        if o.get("differs"):
            out.append(f"- Khác biệt: {o['differs']}")
        if o.get("detail"):
            out.append(f"- Chi tiết: {o['detail']}")
        ex = o.get("example") or {}
        if ex.get("note"):
            out.append(f"- Ghi chú: {ex['note']}")
        for key, label in (("before", "Hình trước"), ("after", "Hình sau")):
            if ex.get(key):
                out.append(f"- {label}: {ex[key]}")
        if ex.get("type") == "visual":
            out.append("- Hình vẽ: xem trên trang inbox")
        for key, label, fence in (("draft", "Bản nháp", ""), ("diff", "Thay đổi code", "diff")):
            if ex.get(key):
                out += ["", f"{label}:", "", f"```{fence}", str(ex[key]).rstrip(), "```"]
        for b in ex.get("bench") or []:
            out.append(f"- Đo {b.get('name', '')}: trước {b.get('before', '')}, sau {b.get('after', '')}, "
                       f"{'đo thật' if b.get('measured') else 'ước tính'}"
                       + (f", nguồn {b['source']}" if b.get("source") else ""))
        out.append("")
    rr = src.get("report") or {}
    if rr:
        out += ["## Báo cáo", "", f"- Trạng thái: {rr.get('status', '')}", f"- Tóm lại: {rr.get('bottom_line', '')}"]
        for key, label in REPORT:
            out += [f"- {label}: " + ("không" if not rr.get(key) else ""), *[f"  - {x}" for x in rr.get(key) or []]]
        out += ["- Bỏ qua: " + ("không" if not rr.get("skipped") else "")]
        for x in rr.get("skipped") or []:
            x = x if isinstance(x, dict) else {"item": x}
            out += [f"  - {x.get('item', '')}", *([f"    - Cách xử lý: {x['fix']}"] if x.get("fix") else [])]
        out += [f"- Tiếp theo: {rr.get('next', '')}", ""]
    if src.get("changes"):
        out += ["## Thay đổi theo file", ""]
    for c in src.get("changes") or []:
        out += [f"### {c.get('file', '')}", "", f"- Đã đổi: {c.get('changed', '')}", f"- Cần xem: {c.get('check', '')}"]
        if c.get("quote"):
            out += ["", "```", str(c["quote"]).rstrip(), "```"]
        out.append("")
    if src.get("written"):
        out += ["## Đã viết", ""]
    for w in src.get("written") or []:
        out += [f"### {w.get('title', '')}", "", f"- File: {w.get('file', '')}, dòng {w.get('from', '')} đến {w.get('to', '')}", ""]
        if w.get("text"):
            out += [str(w["text"]).rstrip(), ""]
    if src.get("files"):
        out += ["## File liên quan", "", *[f"- {f}" for f in src["files"]], ""]
    return mask("\n".join(out))


def write(pending: Path, cwd: str, src: dict) -> str:
    """Writes the item's file under cwd and its marker under pending. Returns the file's path, or "" when the kind has
    no file or cwd is not a folder. src: id, kind, title, text, options, recommended, files, createdAt, sessionId."""
    if src.get("kind") not in KINDS or not cwd or not os.path.isdir(cwd):
        return ""
    if (pending / f"{src['id']}.json").exists():  # an edited result: its earlier file goes, the new one takes its place
        remove(pending / f"{src['id']}.json")
    folder = Path(cwd) / FOLDER
    folder.mkdir(exist_ok=True)
    base = file_name(local(str(src.get("editedAt") or src.get("createdAt", "")))[:10], src.get("title", ""))
    path = folder / f"{base}.md"
    if path.exists():  # another item with the same day and title: each item keeps its own file
        path = folder / f"{base} ({str(src.get('id', ''))[:4]}).md"
    path.write_text(render(src), encoding="utf-8")
    pending.mkdir(parents=True, exist_ok=True)
    (pending / f"{src['id']}.json").write_text(
        json.dumps({"path": str(path), "at": time.time(), "src": src}, ensure_ascii=False), encoding="utf-8")
    return str(path)


def rewrite(pending: Path, item_id: str, changes: dict) -> str:
    """A redrawn question: the same file written again with the changed parts (text, options, recommended)."""
    marker = pending / f"{item_id}.json"
    try:
        m = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    m["src"].update(changes)
    Path(m["path"]).write_text(render(m["src"]), encoding="utf-8")
    marker.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    return m["path"]


def remove(marker: Path) -> str:
    """Deletes the marker's file, then the folder when it is empty, then the marker. Returns the file's path."""
    try:
        path = Path(json.loads(marker.read_text(encoding="utf-8"))["path"])
    except (OSError, ValueError, KeyError):
        marker.unlink(missing_ok=True)
        return ""
    path.unlink(missing_ok=True)
    try:
        path.parent.rmdir()  # only an empty folder goes
    except OSError:
        pass
    marker.unlink(missing_ok=True)
    return str(path)


def sweep(pending: Path, rows: list[dict], get, now: float | None = None) -> list[str]:
    """Removes the file of each item that no longer waits. rows: the inbox items the bridge holds (open, answered,
    delivering). An item in rows as open keeps its file; one in rows in another status loses it; one not in rows is
    read once with get(item id) after SETTLE_SECONDS, and loses its file unless it is still open."""
    if not pending.is_dir():
        return []
    status = {r.get("id"): r.get("status") for r in rows}
    now = time.time() if now is None else now
    log = []
    for marker in sorted(pending.glob("*.json")):
        item_id = marker.stem
        if status.get(item_id) == "open":
            continue
        if item_id not in status:
            if now - marker.stat().st_mtime < SETTLE_SECONDS:
                continue
            if (get(item_id) or {}).get("status") == "open":
                continue
        path = remove(marker)
        log.append(f"{item_id}: no longer waits, file removed ({path})")
    return log
