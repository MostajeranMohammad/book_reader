import json
import logging
import re
import shutil
import threading
from pathlib import Path
from typing import Dict, List, Any, Optional
import markdown
from app.config import BOOKS_DATA_DIR, BOOKS_STATIC_DIR

logger = logging.getLogger(__name__)

# In-memory dictionary to track async translation task statuses
# task_id -> { "status": "processing"|"completed"|"failed", "stage": str, "progress": int, "book_id": str, "error": str }
TASK_STATES: Dict[str, Dict[str, Any]] = {}

INDEX_FILE = BOOKS_DATA_DIR / "_index.json"

# In-memory cache of parsed book JSON files, keyed by book_id, invalidated whenever
# the underlying file's mtime changes. This avoids re-parsing potentially large
# book records (many sections) on every request within the same reading session.
_book_cache: Dict[str, Dict[str, Any]] = {}
_book_cache_mtime: Dict[str, float] = {}
_cache_lock = threading.Lock()


def convert_markdown_to_html(md_content: str) -> str:
    """
    Converts Persian Markdown content to rich HTML styled for RTL reading.
    Adds code block syntax highlighting and RTL container markup.
    """
    if not md_content:
        return "<article class='rtl-reader' dir='rtl'></article>"

    html_body = markdown.markdown(
        md_content,
        extensions=[
            'fenced_code',
            'tables',
            'codehilite',
            'toc',
            'attr_list',
            'def_list'
        ]
    )

    return f"<article class='rtl-reader' dir='rtl'>\n{html_body}\n</article>"


# ---------------------------------------------------------------------------
# Section splitting - powers lazy-loading in the reader and real, anchorable
# internal links for the book index / table of contents.
# ---------------------------------------------------------------------------

_ARTICLE_WRAPPER_RE = re.compile(r'^\s*<article[^>]*>(.*)</article>\s*$', re.DOTALL)
_HEADING_RE = re.compile(r'<h([12])([^>]*)>(.*?)</h\1>', re.DOTALL)
_SUB_HEADING_RE = re.compile(r'<h3([^>]*)>(.*?)</h3>', re.DOTALL)
_TAG_STRIP_RE = re.compile(r'<[^>]+>')
_ID_ATTR_RE = re.compile(r'\s+id="[^"]*"')
_SPLIT_RE = re.compile(r'(?=<h[12][ >])')


def split_html_into_sections(content_html: Optional[str]) -> "tuple[List[dict], List[dict]]":
    """
    Splits a full book's rendered HTML into an ordered list of "sections"
    (chaptered by top-level h1/h2 headings), each with a stable anchor id.

    Returns (sections, toc):
      sections: [{"id": "sec-0", "level": "h1"|"h2"|None, "text": str|None, "html": str}, ...]
      toc:      [{"id": "sec-0", "level": "h1", "text": "..."},
                 {"id": "sec-0-0", "level": "h3", "text": "...", "section_id": "sec-0"}, ...]

    Sections are the unit of lazy-loading on the reader page; the toc provides
    real, clickable internal anchor links (including nested h3 sub-headings).
    """
    if not content_html or not content_html.strip():
        return [], []

    wrapper_match = _ARTICLE_WRAPPER_RE.match(content_html)
    inner_html = wrapper_match.group(1) if wrapper_match else content_html

    raw_parts = [p for p in _SPLIT_RE.split(inner_html) if p and p.strip()]
    if not raw_parts:
        raw_parts = [inner_html]

    sections: List[dict] = []
    toc: List[dict] = []

    for idx, part in enumerate(raw_parts):
        section_id = f"sec-{idx}"
        level = None
        text = None

        heading_match = _HEADING_RE.search(part)
        if heading_match:
            level = f"h{heading_match.group(1)}"
            text = _TAG_STRIP_RE.sub('', heading_match.group(3)).strip()

            def _inject_heading_id(m, sid=section_id):
                attrs = _ID_ATTR_RE.sub('', m.group(2))
                return f'<h{m.group(1)}{attrs} id="{sid}">{m.group(3)}</h{m.group(1)}>'

            part = _HEADING_RE.sub(_inject_heading_id, part, count=1)
            toc.append({"id": section_id, "level": level, "text": text})
        else:
            # No top-level heading (e.g. preamble before chapter 1) - still give
            # the section a stable anchor, just don't list it in the TOC.
            part = f'<div id="{section_id}"></div>' + part

        sub_counter = 0

        def _inject_sub_heading(m, parent_id=section_id):
            nonlocal sub_counter
            sub_id = f"{parent_id}-{sub_counter}"
            sub_counter += 1
            sub_text = _TAG_STRIP_RE.sub('', m.group(2)).strip()
            toc.append({"id": sub_id, "level": "h3", "text": sub_text, "section_id": parent_id})
            attrs = _ID_ATTR_RE.sub('', m.group(1))
            return f'<h3{attrs} id="{sub_id}">{m.group(2)}</h3>'

        part = _SUB_HEADING_RE.sub(_inject_sub_heading, part)

        sections.append({"id": section_id, "level": level, "text": text, "html": part})

    return sections, toc


def build_book_record(
    book_id: str,
    title: str,
    total_pages: int,
    created_at: str,
    images_folder: str,
    content_html: str
) -> dict:
    """
    Builds a lazy-loadable book record: metadata + toc + a list of sections,
    instead of one giant content_html blob.
    """
    sections, toc = split_html_into_sections(content_html)
    return {
        "id": book_id,
        "title": title,
        "total_pages": total_pages,
        "created_at": created_at,
        "images_folder": images_folder,
        "toc": toc,
        "sections": sections,
        "bookmarks": []
    }


# ---------------------------------------------------------------------------
# Low-level file access (cached, with transparent legacy-format migration)
# ---------------------------------------------------------------------------

def _book_file_path(book_id: str) -> Path:
    return BOOKS_DATA_DIR / f"{book_id}.json"


def _bookmarks_file_path(book_id: str) -> Path:
    return BOOKS_DATA_DIR / f"{book_id}.bookmarks.json"


def _ensure_sections(book_id: str, data: dict, path: Path) -> dict:
    """
    Backward-compat migration: older book records stored a single content_html
    blob. Convert them into the lazy-loadable sections + toc format and persist
    the migration to disk so future loads skip re-splitting.
    """
    if "sections" in data and "toc" in data:
        return data

    content_html = data.get("content_html", "")
    sections, toc = split_html_into_sections(content_html)
    data["sections"] = sections
    data["toc"] = toc
    # Drop the large legacy blobs now that content lives in `sections`;
    # content_markdown was never read by the app, so it is safe to discard.
    data.pop("content_html", None)
    data.pop("content_markdown", None)

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"Migrated legacy book record '{book_id}' to lazy-loadable sections format.")
    except Exception as e:
        logger.warning(f"Could not persist migrated sections for book {book_id}: {e}")

    return data


def _read_book_file(book_id: str) -> Optional[dict]:
    """
    Loads a book's content (title, sections, toc, etc. - excluding bookmarks,
    which are tracked separately) with an mtime-based in-memory cache.
    """
    path = _book_file_path(book_id)
    if not path.exists():
        return None

    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None

    with _cache_lock:
        if _book_cache_mtime.get(book_id) == mtime and book_id in _book_cache:
            return _book_cache[book_id]

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        logger.error(f"Error loading book {book_id}: {e}")
        return None

    data = _ensure_sections(book_id, data, path)

    try:
        fresh_mtime = path.stat().st_mtime
    except OSError:
        fresh_mtime = mtime

    with _cache_lock:
        _book_cache[book_id] = data
        _book_cache_mtime[book_id] = fresh_mtime

    return data


def _invalidate_cache(book_id: str) -> None:
    with _cache_lock:
        _book_cache.pop(book_id, None)
        _book_cache_mtime.pop(book_id, None)


def save_book_json(book_id: str, book_data: dict) -> Path:
    """
    Saves a processed book dictionary to /data/books/{book_id}.json and
    refreshes the lightweight dashboard index.
    """
    path = _book_file_path(book_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(book_data, f, ensure_ascii=False, indent=2)

    _invalidate_cache(book_id)
    _upsert_index_entry(book_data)
    return path


def get_book_json(book_id: str) -> Optional[dict]:
    """
    Loads the full book record (metadata + all sections + bookmarks).
    Kept for backward compatibility (e.g. scratch scripts); reader pages
    should prefer `get_book_meta` + on-demand `get_book_section`.
    """
    data = _read_book_file(book_id)
    if not data:
        return None
    result = dict(data)
    result["bookmarks"] = _get_bookmarks(book_id)
    return result


def get_book_meta(book_id: str) -> Optional[dict]:
    """
    Lightweight metadata for the reader shell page: everything except section
    HTML. This is what keeps the initial page load small (lazy loading).
    """
    data = _read_book_file(book_id)
    if not data:
        return None
    meta = {k: v for k, v in data.items() if k != "sections"}
    sections = data.get("sections", [])
    meta["total_sections"] = len(sections)
    # Ordered list of section ids, so the browser knows exactly what to fetch
    # next without guessing an id naming scheme.
    meta["section_order"] = [s["id"] for s in sections]
    meta["bookmarks"] = _get_bookmarks(book_id)
    return meta


def get_book_section(book_id: str, section_id: str) -> Optional[dict]:
    """Returns a single section {id, level, text, html} for lazy fetching."""
    data = _read_book_file(book_id)
    if not data:
        return None
    for section in data.get("sections", []):
        if section["id"] == section_id:
            return section
    return None


def get_book_section_by_index(book_id: str, index: int) -> Optional[dict]:
    data = _read_book_file(book_id)
    if not data:
        return None
    sections = data.get("sections", [])
    if 0 <= index < len(sections):
        return sections[index]
    return None


# ---------------------------------------------------------------------------
# Dashboard index (avoids reading every book file just to list titles)
# ---------------------------------------------------------------------------

def _book_summary(data: dict) -> dict:
    return {
        "id": data.get("id"),
        "title": data.get("title", "Untitled Book"),
        "total_pages": data.get("total_pages", 0),
        "created_at": data.get("created_at", ""),
        "images_folder": data.get("images_folder", ""),
        "bookmarks_count": len(data.get("bookmarks", []))
    }


def _load_index() -> List[dict]:
    if not INDEX_FILE.exists():
        return _rebuild_index()
    try:
        with open(INDEX_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"Book index cache corrupt, rebuilding: {e}")
        return _rebuild_index()


def _save_index(index: List[dict]) -> None:
    try:
        with open(INDEX_FILE, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Could not save book index cache: {e}")


def _rebuild_index() -> List[dict]:
    """
    Full scan fallback, only used when the cached index is missing/corrupt
    (e.g. first run, or manual edits to /data/books).
    """
    summaries = []
    if not BOOKS_DATA_DIR.exists():
        _save_index(summaries)
        return summaries

    for json_file in BOOKS_DATA_DIR.glob("*.json"):
        if json_file.name == INDEX_FILE.name or json_file.name.endswith(".bookmarks.json"):
            continue
        book_id = json_file.stem
        data = _read_book_file(book_id)
        if data:
            summary = _book_summary(data)
            summary["bookmarks_count"] = len(_get_bookmarks(book_id))
            summaries.append(summary)

    summaries.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    _save_index(summaries)
    return summaries


def _upsert_index_entry(book_data: dict) -> None:
    index = _load_index()
    book_id = book_data.get("id")
    index = [b for b in index if b.get("id") != book_id]
    index.append(_book_summary(book_data))
    index.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    _save_index(index)


def _remove_index_entry(book_id: str) -> None:
    index = _load_index()
    index = [b for b in index if b.get("id") != book_id]
    _save_index(index)


def _update_index_bookmarks_count(book_id: str, count: int) -> None:
    index = _load_index()
    for entry in index:
        if entry.get("id") == book_id:
            entry["bookmarks_count"] = count
            _save_index(index)
            return


def list_all_books() -> List[dict]:
    """
    Returns summary metadata for all processed books, sorted by creation date
    (newest first). Reads a small cached index instead of every book's full
    JSON record, which keeps the dashboard fast regardless of library size.
    """
    return _load_index()


def delete_book(book_id: str) -> bool:
    """
    Deletes a book's JSON file, bookmarks file, and static images folder.
    """
    json_path = _book_file_path(book_id)
    if json_path.exists():
        json_path.unlink()

    bookmarks_path = _bookmarks_file_path(book_id)
    if bookmarks_path.exists():
        bookmarks_path.unlink()

    images_dir = BOOKS_STATIC_DIR / book_id
    if images_dir.exists():
        shutil.rmtree(images_dir)

    _invalidate_cache(book_id)
    _remove_index_entry(book_id)
    return True


# ---------------------------------------------------------------------------
# Bookmarks - stored in a small separate file per book so that adding or
# removing a bookmark never requires rewriting the (potentially large) book
# content file.
# ---------------------------------------------------------------------------

def _get_bookmarks(book_id: str) -> List[dict]:
    path = _bookmarks_file_path(book_id)
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading bookmarks for {book_id}: {e}")
            return []

    # Legacy fallback: bookmarks previously lived inline inside the book JSON.
    data = _read_book_file(book_id)
    return list(data.get("bookmarks", [])) if data else []


def _save_bookmarks(book_id: str, bookmarks: List[dict]) -> None:
    path = _bookmarks_file_path(book_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(bookmarks, f, ensure_ascii=False, indent=2)


def add_bookmark_to_book(book_id: str, bookmark: dict) -> Optional[dict]:
    """
    Adds a bookmark to a book's bookmarks file.
    bookmark: { "id": str, "title": str, "scroll_percentage": float, "element_id": str, "created_at": str }
    """
    meta = get_book_meta(book_id)
    if not meta:
        return None

    bookmarks = _get_bookmarks(book_id)
    bookmarks = [b for b in bookmarks if b.get("id") != bookmark.get("id")]
    bookmarks.append(bookmark)
    _save_bookmarks(book_id, bookmarks)
    _update_index_bookmarks_count(book_id, len(bookmarks))

    meta["bookmarks"] = bookmarks
    return meta


def remove_bookmark_from_book(book_id: str, bookmark_id: str) -> Optional[dict]:
    """
    Removes a bookmark from a book's bookmarks file.
    """
    meta = get_book_meta(book_id)
    if not meta:
        return None

    bookmarks = [b for b in _get_bookmarks(book_id) if b.get("id") != bookmark_id]
    _save_bookmarks(book_id, bookmarks)
    _update_index_bookmarks_count(book_id, len(bookmarks))

    meta["bookmarks"] = bookmarks
    return meta
