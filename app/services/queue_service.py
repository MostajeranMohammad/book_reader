"""
PDF Queue Service.

Watches the `pdf_queue/` folder and automatically processes any PDF file
dropped there through the same extraction -> chunking -> translation pipeline
used for manual uploads, one file at a time, skipping files that have already
been processed (tracked in a small on-disk registry keyed by filename + file
fingerprint so re-adding an already-processed file is a no-op, but replacing
it with new content is picked up again).
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from app.config import PDF_QUEUE_DIR, PDF_QUEUE_REGISTRY_PATH, PDF_QUEUE_SCAN_INTERVAL

logger = logging.getLogger(__name__)

# Ensures only one PDF is ever being processed at a time, whether it came from
# a manual upload or the automatic queue - keeps CPU/translation load bounded.
PROCESSING_LOCK = asyncio.Lock()

# Pipeline callback signature: (task_id, pdf_path, book_id, delete_source) -> None
PipelineRunner = Callable[[str, str, str, bool], Awaitable[None]]

# In-memory snapshot exposed via /api/queue/status for UI visibility.
queue_status: Dict[str, Any] = {
    "enabled": False,
    "current": None,       # {"filename": str, "book_id": str, "task_id": str} | None
    "pending_count": 0,
    "pending_files": [],
    "last_scan": None,
}

_worker_task: Optional[asyncio.Task] = None


def _fingerprint(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_size}-{int(stat.st_mtime)}"


def _load_registry() -> Dict[str, Any]:
    if not PDF_QUEUE_REGISTRY_PATH.exists():
        return {}
    try:
        with open(PDF_QUEUE_REGISTRY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning(f"PDF queue registry unreadable, starting fresh: {e}")
        return {}


def _save_registry(registry: Dict[str, Any]) -> None:
    PDF_QUEUE_REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(PDF_QUEUE_REGISTRY_PATH, "w", encoding="utf-8") as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)


def _list_queue_pdfs() -> List[Path]:
    if not PDF_QUEUE_DIR.exists():
        return []
    return sorted(
        p for p in PDF_QUEUE_DIR.iterdir()
        if p.is_file() and p.suffix.lower() == ".pdf"
    )


def scan_pending_files() -> List[Path]:
    """Returns queue PDFs that have not already been successfully processed."""
    registry = _load_registry()
    pending = []
    for pdf_path in _list_queue_pdfs():
        entry = registry.get(pdf_path.name)
        if entry and entry.get("status") == "completed" and entry.get("fingerprint") == _fingerprint(pdf_path):
            continue
        pending.append(pdf_path)
    return pending


def mark_result(pdf_path: Path, book_id: Optional[str], status: str, error: Optional[str] = None) -> None:
    registry = _load_registry()
    registry[pdf_path.name] = {
        "fingerprint": _fingerprint(pdf_path),
        "book_id": book_id,
        "status": status,
        "error": error,
        "processed_at": datetime.now().isoformat(),
    }
    _save_registry(registry)


async def _process_one(pdf_path: Path, pipeline_runner: PipelineRunner) -> None:
    book_id = f"book_{uuid.uuid4().hex[:8]}"
    task_id = f"task_{uuid.uuid4().hex[:8]}"

    queue_status["current"] = {"filename": pdf_path.name, "book_id": book_id, "task_id": task_id}
    logger.info(f"[PDF Queue] Processing '{pdf_path.name}' (book_id={book_id})")

    try:
        # The pipeline runner itself serializes on PROCESSING_LOCK, so manual
        # uploads and queue-sourced files never run concurrently.
        await pipeline_runner(task_id, str(pdf_path), book_id, False)
        mark_result(pdf_path, book_id, "completed")
        logger.info(f"[PDF Queue] Completed '{pdf_path.name}' -> {book_id}")
    except Exception as e:
        logger.error(f"[PDF Queue] Failed processing '{pdf_path.name}': {e}", exc_info=True)
        mark_result(pdf_path, book_id, "failed", error=str(e))
    finally:
        queue_status["current"] = None


async def _worker_loop(pipeline_runner: PipelineRunner) -> None:
    logger.info(
        f"[PDF Queue] Watching '{PDF_QUEUE_DIR}' every {PDF_QUEUE_SCAN_INTERVAL}s for new PDF files."
    )
    while True:
        try:
            pending = scan_pending_files()
            queue_status["pending_count"] = len(pending)
            queue_status["pending_files"] = [p.name for p in pending]
            queue_status["last_scan"] = datetime.now().isoformat()

            for pdf_path in pending:
                await _process_one(pdf_path, pipeline_runner)
                # Re-scan after each file in case new ones arrived meanwhile.
                pending = scan_pending_files()
                queue_status["pending_count"] = len(pending)
                queue_status["pending_files"] = [p.name for p in pending]
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[PDF Queue] Unexpected error in queue worker loop")

        await asyncio.sleep(PDF_QUEUE_SCAN_INTERVAL)


def start_worker(pipeline_runner: PipelineRunner) -> Optional[asyncio.Task]:
    """Starts the background queue-watching task. Call once on app startup."""
    global _worker_task
    queue_status["enabled"] = True
    _worker_task = asyncio.create_task(_worker_loop(pipeline_runner))
    return _worker_task


async def stop_worker() -> None:
    """Cancels the background queue-watching task. Call on app shutdown."""
    global _worker_task
    queue_status["enabled"] = False
    if _worker_task:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
