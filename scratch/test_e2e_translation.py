import asyncio
import sys

# Ensure UTF-8 stdout encoding on Windows console
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from app.services.pdf_service import extract_pdf_data
from app.services.chunker_service import chunk_markdown, merge_translated_chunks
from app.services.translator_service import translate_chunks_async
from app.services.storage_service import save_book_json, convert_markdown_to_html

async def main():
    book_id = "book_test_sample"
    print("Step 1: Extracting PDF...")
    extracted = extract_pdf_data("sample_architecture.pdf", book_id)
    print(f"Extracted title: {extracted['title']}, pages: {extracted['total_pages']}")

    print("Step 2: Chunking...")
    chunks = chunk_markdown(extracted["raw_markdown"], target_size=1500, overlap_size=200)
    print(f"Generated {len(chunks)} chunks.")

    print("Step 3: Translating chunks via OpenAI...")
    def cb(completed, total, msg):
        print(f"  [Progress] {completed}/{total} - {msg}")

    translated = await translate_chunks_async(chunks, book_id, progress_callback=cb)
    merged_md = merge_translated_chunks(translated)

    print("\n--- Merged Persian Markdown Sample ---")
    print(merged_md[:400])

    print("\nStep 4: Saving JSON record...")
    html_content = convert_markdown_to_html(merged_md)
    record = {
        "id": book_id,
        "title": "Software Architecture in Practice (نمونه)",
        "total_pages": extracted["total_pages"],
        "created_at": "2026-07-28T13:00:00",
        "content_html": html_content,
        "content_markdown": merged_md,
        "images_folder": extracted["images_folder"],
        "bookmarks": [
            {
                "id": "bm_1",
                "title": "نشانک فصل ۱",
                "scroll_percentage": 15,
                "scroll_y": 200,
                "created_at": "۱۴۰۵/۰۵/۰۶"
            }
        ]
    }
    save_book_json(book_id, record)
    print("Saved book JSON successfully!")

if __name__ == "__main__":
    asyncio.run(main())
