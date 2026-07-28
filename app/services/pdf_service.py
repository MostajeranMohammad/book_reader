import os
import re
from pathlib import Path
import fitz  # PyMuPDF
import pymupdf4llm
from app.config import BOOKS_STATIC_DIR

def extract_pdf_data(pdf_path: str, book_id: str) -> dict:
    """
    Extracts text, layout, tables, and images from a PDF file.
    Images are stored in /static/books/{book_id}/images/.
    Returns a dictionary with book metadata and extracted markdown content.
    """
    pdf_file = Path(pdf_path)
    if not pdf_file.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    # Create directory for book images inside static folder
    book_images_dir = BOOKS_STATIC_DIR / book_id / "images"
    book_images_dir.mkdir(parents=True, exist_ok=True)

    # 1. Extract metadata & page count using fitz
    doc = fitz.open(str(pdf_file))
    total_pages = len(doc)
    metadata = doc.metadata or {}
    pdf_title = metadata.get("title", "").strip()
    if not pdf_title:
        pdf_title = pdf_file.stem.replace("_", " ").replace("-", " ").title()
    doc.close()

    # 2. Extract Markdown using pymupdf4llm
    # write_images=True extracts images to image_path
    try:
        raw_markdown = pymupdf4llm.to_markdown(
            str(pdf_file),
            write_images=True,
            image_path=str(book_images_dir)
        )
    except Exception as e:
        # Fallback if pymupdf4llm fails on specific pdf parameters
        doc = fitz.open(str(pdf_file))
        raw_markdown = ""
        for page_num in range(len(doc)):
            page = doc[page_num]
            raw_markdown += f"\n\n## Page {page_num + 1}\n\n" + page.get_text("text")
        doc.close()

    # 3. Update image relative URLs in Markdown to match web static path
    # pymupdf4llm writes images with local paths or filename references
    static_images_web_path = f"/static/books/{book_id}/images/"

    def replace_img_path(match):
        alt_text = match.group(1)
        img_file = match.group(2)
        # Extract filename from whatever path pymupdf4llm generated
        img_name = Path(img_file).name
        return f"![{alt_text}]({static_images_web_path}{img_name})"

    # Match ![alt](path)
    processed_markdown = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', replace_img_path, raw_markdown)

    return {
        "title": pdf_title,
        "total_pages": total_pages,
        "raw_markdown": processed_markdown,
        "images_folder": static_images_web_path
    }
