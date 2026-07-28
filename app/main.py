import os
import uuid
import logging
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, Request, UploadFile, File, BackgroundTasks, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, STATIC_DIR, BOOKS_DATA_DIR, BOOKS_STATIC_DIR, PDF_QUEUE_ENABLED
from app.services.pdf_service import extract_pdf_data
from app.services.chunker_service import chunk_markdown, merge_translated_chunks
from app.services.translator_service import translate_chunks_async
from app.services.storage_service import (
    save_book_json,
    build_book_record,
    get_book_meta,
    get_book_section,
    list_all_books,
    delete_book,
    add_bookmark_to_book,
    remove_bookmark_from_book,
    convert_markdown_to_html,
    TASK_STATES
)
from app.services import queue_service
from app.services.queue_service import PROCESSING_LOCK

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: launch the background PDF queue worker, if enabled.
    if PDF_QUEUE_ENABLED:
        queue_service.start_worker(run_pdf_pipeline)
    yield
    # Shutdown: stop the queue worker cleanly.
    if PDF_QUEUE_ENABLED:
        await queue_service.stop_worker()


app = FastAPI(title="Persian Technical PDF Reader", version="1.0.0", lifespan=lifespan)

# Mount static files
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Setup Jinja2 templates
templates_dir = BASE_DIR / "app" / "templates"
templates = Jinja2Templates(directory=str(templates_dir))


async def run_pdf_pipeline(task_id: str, pdf_path: str, book_id: str, delete_source: bool = True):
    """
    Shared processing pipeline used by both manual uploads and the automatic
    pdf_queue/ watcher:
    1. Layout-Aware PDF extraction using pymupdf4llm / fitz.
    2. Intelligent chunking with overlap.
    3. Async OpenAI translation to technical Persian (with rate-limit aware retries).
    4. Overlap deduplication & HTML conversion.
    5. Section splitting for lazy-loading + JSON persistence.

    Only one PDF is ever processed at a time (serialized via PROCESSING_LOCK),
    whether it originated from a manual upload or the queue, to keep
    translation/extraction load bounded.

    `delete_source` controls whether the input PDF file is removed once
    processing finishes - true for temporary uploaded copies, false for the
    user's own files sitting in pdf_queue/.
    """
    logger.info(f"=== Starting PDF Processing Pipeline for Task: {task_id} (Book ID: {book_id}) ===")
    async with PROCESSING_LOCK:
        try:
            TASK_STATES[task_id] = {
                "status": "processing",
                "progress": 10,
                "stage": "در حال استخراج متن، جداول و تصاویر...",
                "book_id": book_id,
                "error": None
            }

            # Step 1: Extract PDF Markdown and save images locally (blocking work
            # offloaded to a worker thread so it never stalls the event loop).
            logger.info(f"[{task_id}] Step 1: Extracting text, tables, and images from PDF: {pdf_path}")
            extracted_data = await asyncio.to_thread(extract_pdf_data, pdf_path, book_id)

            title = extracted_data["title"]
            total_pages = extracted_data["total_pages"]
            raw_markdown = extracted_data["raw_markdown"]

            logger.info(f"[{task_id}] Step 1 Completed. Title: '{title}', Total Pages: {total_pages}, Raw Markdown Length: {len(raw_markdown)} chars")

            TASK_STATES[task_id]["progress"] = 30
            TASK_STATES[task_id]["stage"] = "در حال تکه‌بندی هوشمند متن (Chunking)..."

            # Step 2: Intelligent Chunking
            logger.info(f"[{task_id}] Step 2: Chunking markdown text...")
            chunks = chunk_markdown(raw_markdown, target_size=1800, overlap_size=250)
            total_chunks = len(chunks)

            if total_chunks == 0:
                raise ValueError("محتوایی در فایل PDF یافت نشد.")

            logger.info(f"[{task_id}] Step 2 Completed. Created {total_chunks} chunk(s) for parallel translation.")

            TASK_STATES[task_id]["progress"] = 40
            TASK_STATES[task_id]["stage"] = f"شروع ترجمه هوشمند {total_chunks} تکه..."

            # Progress Callback for Translation
            def translation_progress(completed: int, total: int, stage_msg: str):
                pct = 40 + int((completed / total) * 50) # 40% to 90%
                TASK_STATES[task_id]["progress"] = pct
                TASK_STATES[task_id]["stage"] = f"در حال ترجمه تکه {completed} از {total}..."
                logger.info(f"[{task_id}] Progress: {completed}/{total} chunks translated ({pct}%)")

            # Step 3: Async Translation via OpenAI
            logger.info(f"[{task_id}] Step 3: Launching parallel async translation workers...")
            translated_chunks = await translate_chunks_async(
                chunks=chunks,
                book_id=book_id,
                progress_callback=translation_progress
            )

            TASK_STATES[task_id]["progress"] = 92
            TASK_STATES[task_id]["stage"] = "در حال بازسازی و تبدیل به کتاب‌خوان..."

            # Step 4: Merge Translated Chunks & Convert to HTML
            logger.info(f"[{task_id}] Step 4: Merging translated chunks and converting markdown to HTML...")
            merged_persian_markdown = merge_translated_chunks(translated_chunks)
            content_html = convert_markdown_to_html(merged_persian_markdown)

            # Step 5: Split into lazily-loadable sections & persist to JSON storage
            logger.info(f"[{task_id}] Step 5: Splitting content into sections and saving book record...")
            book_record = build_book_record(
                book_id=book_id,
                title=title,
                total_pages=total_pages,
                created_at=datetime.now().isoformat(),
                images_folder=extracted_data["images_folder"],
                content_html=content_html
            )

            await asyncio.to_thread(save_book_json, book_id, book_record)

            # Cleanup temporary upload PDF (never delete the user's own queue files)
            if delete_source and os.path.exists(pdf_path):
                os.remove(pdf_path)

            TASK_STATES[task_id]["status"] = "completed"
            TASK_STATES[task_id]["progress"] = 100
            TASK_STATES[task_id]["stage"] = "تکمیل شد!"
            logger.info(f"=== Successfully Completed Pipeline for Task: {task_id} (Book ID: {book_id}) ===")

        except Exception as e:
            logger.error(f"=== Pipeline Error for Task {task_id}: {e} ===", exc_info=True)
            TASK_STATES[task_id]["status"] = "failed"
            TASK_STATES[task_id]["error"] = str(e)
            if delete_source and os.path.exists(pdf_path):
                os.remove(pdf_path)
            raise


# ============================================================================
# API Routes
# ============================================================================

@app.get("/", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    """
    Renders library dashboard with list of processed books.
    """
    books = await asyncio.to_thread(list_all_books)
    return templates.TemplateResponse(request=request, name="dashboard.html", context={"books": books})


@app.post("/api/upload")
async def upload_pdf(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    """
    Uploads PDF file and triggers background translation task.
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    book_id = f"book_{uuid.uuid4().hex[:8]}"
    task_id = f"task_{uuid.uuid4().hex[:8]}"

    temp_dir = BASE_DIR / "data" / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_pdf_path = str(temp_dir / f"{book_id}.pdf")

    # Save uploaded file
    with open(temp_pdf_path, "wb") as f:
        content = await file.read()
        f.write(content)

    # Launch background processing pipeline (temp upload copy is deleted afterwards)
    background_tasks.add_task(run_pdf_pipeline, task_id, temp_pdf_path, book_id, True)

    return {"task_id": task_id, "book_id": book_id}


@app.get("/api/status/{task_id}")
async def get_task_status(task_id: str):
    """
    Returns progress status of processing task.
    """
    state = TASK_STATES.get(task_id)
    if not state:
        return {"status": "not_found", "progress": 0, "stage": "ناشناخته"}
    return state


@app.get("/api/queue/status")
async def get_queue_status():
    """
    Returns current pdf_queue/ auto-processing status: which file (if any) is
    being processed and which ones are still pending.
    """
    return queue_service.queue_status


@app.get("/reader/{book_id}", response_class=HTMLResponse)
async def reader_page(request: Request, book_id: str):
    """
    Renders the book reader shell. Only metadata + the table of contents +
    the first section are sent up front; the rest of the sections are lazily
    fetched by the browser as the reader scrolls, keeping both the initial
    payload and in-browser memory usage small even for very large books.
    """
    book_meta = await asyncio.to_thread(get_book_meta, book_id)
    if not book_meta:
        raise HTTPException(status_code=404, detail="Book not found.")

    first_section = await asyncio.to_thread(get_book_section, book_id, "sec-0")

    return templates.TemplateResponse(
        request=request,
        name="reader.html",
        context={"book": book_meta, "first_section": first_section}
    )


@app.get("/api/books/{book_id}/sections/{section_id}")
async def get_section(book_id: str, section_id: str):
    """
    Returns a single section's HTML for lazy loading in the reader.
    """
    section = await asyncio.to_thread(get_book_section, book_id, section_id)
    if not section:
        raise HTTPException(status_code=404, detail="Section not found.")
    return section


@app.delete("/api/books/{book_id}")
async def remove_book(book_id: str):
    """
    Deletes book data and images.
    """
    success = await asyncio.to_thread(delete_book, book_id)
    return {"success": success}


@app.post("/api/books/{book_id}/bookmarks")
async def create_bookmark(book_id: str, bookmark: dict):
    """
    Adds a bookmark to a book.
    """
    updated_book = await asyncio.to_thread(add_bookmark_to_book, book_id, bookmark)
    if not updated_book:
        raise HTTPException(status_code=404, detail="Book not found.")
    return {"success": True}


@app.delete("/api/books/{book_id}/bookmarks/{bookmark_id}")
async def delete_bookmark(book_id: str, bookmark_id: str):
    """
    Deletes a bookmark from a book.
    """
    updated_book = await asyncio.to_thread(remove_bookmark_from_book, book_id, bookmark_id)
    if not updated_book:
        raise HTTPException(status_code=404, detail="Book not found.")
    return {"success": True}

