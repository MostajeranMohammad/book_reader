import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional
import markdown
from app.config import BOOKS_DATA_DIR, BOOKS_STATIC_DIR

logger = logging.getLogger(__name__)

# In-memory dictionary to track async translation task statuses
# task_id -> { "status": "processing"|"completed"|"failed", "stage": str, "progress": int, "book_id": str, "error": str }
TASK_STATES: Dict[str, Dict[str, Any]] = {}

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


def save_book_json(book_id: str, book_data: dict) -> Path:
    """
    Saves a processed book dictionary to /data/books/{book_id}.json.
    """
    file_path = BOOKS_DATA_DIR / f"{book_id}.json"
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(book_data, f, ensure_ascii=False, indent=2)
    return file_path


def get_book_json(book_id: str) -> Optional[dict]:
    """
    Loads book data from /data/books/{book_id}.json.
    """
    file_path = BOOKS_DATA_DIR / f"{book_id}.json"
    if not file_path.exists():
        return None
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error loading book {book_id}: {e}")
        return None


def list_all_books() -> List[dict]:
    """
    Returns summary metadata for all processed books stored in JSON.
    Sorted by creation date (newest first).
    """
    books = []
    if not BOOKS_DATA_DIR.exists():
        return books

    for json_file in BOOKS_DATA_DIR.glob("*.json"):
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                books.append({
                    "id": data.get("id", json_file.stem),
                    "title": data.get("title", "Untitled Book"),
                    "total_pages": data.get("total_pages", 0),
                    "created_at": data.get("created_at", ""),
                    "images_folder": data.get("images_folder", ""),
                    "bookmarks_count": len(data.get("bookmarks", []))
                })
        except Exception as e:
            logger.error(f"Error reading {json_file}: {e}")

    books.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return books


def delete_book(book_id: str) -> bool:
    """
    Deletes a book's JSON file and static images folder.
    """
    json_path = BOOKS_DATA_DIR / f"{book_id}.json"
    if json_path.exists():
        json_path.unlink()

    images_dir = BOOKS_STATIC_DIR / book_id
    if images_dir.exists():
        shutil.rmtree(images_dir)

    return True


def add_bookmark_to_book(book_id: str, bookmark: dict) -> Optional[dict]:
    """
    Adds a bookmark to a book's JSON record.
    bookmark: { "id": str, "title": str, "scroll_percentage": float, "element_id": str, "created_at": str }
    """
    book_data = get_book_json(book_id)
    if not book_data:
        return None

    bookmarks = book_data.get("bookmarks", [])
    # Remove duplicates if same bookmark id exists
    bookmarks = [b for b in bookmarks if b.get("id") != bookmark.get("id")]
    bookmarks.append(bookmark)
    book_data["bookmarks"] = bookmarks
    save_book_json(book_id, book_data)
    return book_data


def remove_bookmark_from_book(book_id: str, bookmark_id: str) -> Optional[dict]:
    """
    Removes a bookmark from a book's JSON record.
    """
    book_data = get_book_json(book_id)
    if not book_data:
        return None

    bookmarks = book_data.get("bookmarks", [])
    book_data["bookmarks"] = [b for b in bookmarks if b.get("id") != bookmark_id]
    save_book_json(book_id, book_data)
    return book_data
