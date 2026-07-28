import asyncio
import logging
from typing import List, Dict, Any, Callable, Optional
from openai import AsyncOpenAI, APIStatusError, RateLimitError
from app.config import (
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
    SYSTEM_PROMPT,
    LANGFUSE_PUBLIC_KEY,
    LANGFUSE_SECRET_KEY,
    LANGFUSE_BASE_URL,
    LANGFUSE_TRACING_ENABLED,
    MAX_CONCURRENT_TRANSLATIONS,
    MAX_TRANSLATION_RETRIES,
    RETRY_BACKOFF_FACTOR,
    RATE_LIMIT_RETRY_DELAY,
)

logger = logging.getLogger(__name__)

# Initialize OpenAI Async Client
openai_client = AsyncOpenAI(
    api_key=OPENAI_API_KEY,
    base_url=OPENAI_BASE_URL
)

# Optional Langfuse Client Setup
langfuse_client = None
if LANGFUSE_TRACING_ENABLED:
    try:
        from langfuse import Langfuse
        langfuse_client = Langfuse(
            public_key=LANGFUSE_PUBLIC_KEY,
            secret_key=LANGFUSE_SECRET_KEY,
            host=LANGFUSE_BASE_URL
        )
        logger.info("Langfuse tracing initialized successfully.")
    except Exception as e:
        logger.warning(f"Could not initialize Langfuse tracing: {e}")

# Safety cap on how many times we will wait-and-retry on rate limiting for a single
# chunk, so a persistently rate-limited API cannot hang the pipeline forever.
MAX_RATE_LIMIT_RETRIES = 10


def _is_rate_limit_error(error: Exception) -> bool:
    """
    Detects whether an exception raised by the OpenAI client represents a
    rate-limit response (HTTP 429 or a "rate limit" style message).
    """
    if isinstance(error, RateLimitError):
        return True
    status_code = getattr(error, "status_code", None)
    if status_code == 429:
        return True
    if isinstance(error, APIStatusError) and getattr(error, "status_code", None) == 429:
        return True
    message = str(error).lower()
    return "rate limit" in message or "429" in message


async def translate_chunk(
    chunk_text: str,
    chunk_index: int,
    total_chunks: int,
    book_id: str = ""
) -> str:
    """
    Translates a single markdown chunk from English to Persian using Async OpenAI API.
    Retries automatically on failures up to MAX_TRANSLATION_RETRIES with exponential backoff.
    If all retries fail, returns original chunk_text as fallback.
    """
    if not chunk_text or not chunk_text.strip():
        return ""

    trace = None
    generation = None
    if langfuse_client:
        try:
            trace = langfuse_client.trace(
                name="pdf_translation_chunk",
                metadata={"book_id": book_id, "chunk_index": chunk_index, "total_chunks": total_chunks}
            )
            generation = trace.generation(
                name="openai_chat_completion",
                model=OPENAI_MODEL,
                input=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": chunk_text}
                ]
            )
        except Exception as e:
            logger.debug(f"Langfuse trace creation error: {e}")

    last_error = None
    attempt = 1
    rate_limit_attempts = 0
    while attempt <= MAX_TRANSLATION_RETRIES:
        try:
            logger.info(f"Translating chunk {chunk_index}/{total_chunks} (Attempt {attempt}/{MAX_TRANSLATION_RETRIES})")
            response = await openai_client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": chunk_text}
                ],
                temperature=0.3,
                max_tokens=4000
            )
            translated = response.choices[0].message.content or ""

            if generation:
                try:
                    generation.end(output=translated)
                except Exception:
                    pass

            return translated

        except Exception as e:
            last_error = e
            is_rate_limited = _is_rate_limit_error(e)

            if is_rate_limited and rate_limit_attempts < MAX_RATE_LIMIT_RETRIES:
                rate_limit_attempts += 1
                logger.warning(
                    f"Rate limit hit for chunk {chunk_index} (rate-limit retry "
                    f"{rate_limit_attempts}/{MAX_RATE_LIMIT_RETRIES}). "
                    f"Waiting {RATE_LIMIT_RETRY_DELAY:.0f}s before retrying: {e}"
                )
                # Rate limit responses do not count against the normal retry budget -
                # keep waiting and retrying the same attempt until the limit clears.
                await asyncio.sleep(RATE_LIMIT_RETRY_DELAY)
                continue

            logger.warning(f"Error on attempt {attempt}/{MAX_TRANSLATION_RETRIES} for chunk {chunk_index}: {e}")
            attempt += 1
            if attempt <= MAX_TRANSLATION_RETRIES:
                backoff_delay = RETRY_BACKOFF_FACTOR ** attempt
                await asyncio.sleep(backoff_delay)

    # All retries failed - log error & fallback to original chunk text
    logger.error(f"All {MAX_TRANSLATION_RETRIES} attempts failed for chunk {chunk_index}. Fallback to original text. Error: {last_error}")
    if generation:
        try:
            generation.end(error=str(last_error))
        except Exception:
            pass

    return chunk_text


async def translate_chunks_async(
    chunks: List[Dict[str, Any]],
    book_id: str,
    progress_callback: Optional[Callable[[int, int, str], None]] = None
) -> List[Dict[str, Any]]:
    """
    Translates multiple chunks concurrently with worker pool (Semaphore).
    Calls progress_callback(completed_count, total_chunks, current_stage) on progress.
    """
    total_chunks = len(chunks)
    if total_chunks == 0:
        return []

    translated_results = [None] * total_chunks
    completed_counter = 0
    lock = asyncio.Lock()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_TRANSLATIONS)  # Parallel worker limit

    async def worker(chunk_data: Dict[str, Any]):
        nonlocal completed_counter
        idx = chunk_data["index"]
        text = chunk_data["text"]

        async with semaphore:
            translated_text = await translate_chunk(
                chunk_text=text,
                chunk_index=idx,
                total_chunks=total_chunks,
                book_id=book_id
            )
            
            translated_results[idx] = {
                "index": idx,
                "original_text": text,
                "translated_text": translated_text
            }

            async with lock:
                completed_counter += 1
                current_completed = completed_counter

            if progress_callback:
                progress_callback(current_completed, total_chunks, f"Translated chunk {current_completed}/{total_chunks}")

    tasks = [worker(chunk) for chunk in chunks]
    await asyncio.gather(*tasks)

    # Flush langfuse events if active
    if langfuse_client:
        try:
            langfuse_client.flush()
        except Exception:
            pass

    return translated_results

