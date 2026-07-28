import re
from typing import List, Dict, Any

def chunk_markdown(
    markdown_text: str,
    target_size: int = 1800,
    overlap_size: int = 250
) -> List[Dict[str, Any]]:
    """
    Splits markdown_text into chunks preserving paragraph (\n\n) and sentence boundaries,
    as well as code blocks.
    Applies overlap between consecutive chunks.

    Returns a list of dicts:
    [
      {
        "index": 0,
        "text": chunk_text,
        "overlap_start_len": 0,
        "main_text": chunk_main_text
      },
      ...
    ]
    """
    if not markdown_text or not markdown_text.strip():
        return []

    # 1. Protect code blocks from being split arbitrarily
    # Split text into structural units (code blocks vs regular text blocks)
    tokens = re.split(r'(```[\s\S]*?```)', markdown_text)
    blocks = []
    for token in tokens:
        if not token:
            continue
        if token.startswith("```") and token.endswith("```"):
            blocks.append(token)
        else:
            # Split regular text by double newline (paragraphs)
            paragraphs = token.split("\n\n")
            for p in paragraphs:
                if p.strip():
                    blocks.append(p.strip())

    chunks = []
    current_block_idx = 0
    total_blocks = len(blocks)
    chunk_index = 0

    while current_block_idx < total_blocks:
        current_chunk_blocks = []
        current_length = 0

        # Build current chunk
        start_idx = current_block_idx
        while current_block_idx < total_blocks:
            block = blocks[current_block_idx]
            block_len = len(block)

            # If adding this block exceeds target size and we already have content
            if current_length > 0 and (current_length + block_len > target_size + 300):
                break

            current_chunk_blocks.append(block)
            current_length += block_len + 2 # accounting for \n\n
            current_block_idx += 1

            if current_length >= target_size:
                break

        # If a single block is huge (e.g. huge table or long text without \n\n)
        if not current_chunk_blocks and current_block_idx < total_blocks:
            current_chunk_blocks.append(blocks[current_block_idx])
            current_block_idx += 1

        chunk_text = "\n\n".join(current_chunk_blocks)

        # Calculate overlap for next chunk if there are remaining blocks
        overlap_blocks = []
        if current_block_idx < total_blocks:
            accumulated_overlap = 0
            # Walk backwards through current_chunk_blocks to get ~overlap_size chars
            for b in reversed(current_chunk_blocks):
                overlap_blocks.insert(0, b)
                accumulated_overlap += len(b)
                if accumulated_overlap >= overlap_size:
                    break
            
            # Step back current_block_idx by number of overlap blocks so next chunk starts with them
            # Ensure we make forward progress
            blocks_to_rewind = len(overlap_blocks)
            if blocks_to_rewind < len(current_chunk_blocks):
                current_block_idx -= blocks_to_rewind

        chunks.append({
            "index": chunk_index,
            "text": chunk_text,
            "blocks_count": len(current_chunk_blocks),
            "start_block_idx": start_idx
        })
        chunk_index += 1

    return chunks


def merge_translated_chunks(translated_chunks: List[Dict[str, Any]]) -> str:
    """
    Merges translated chunks back together gracefully.
    Removes duplicate overlapping paragraphs at chunk boundaries.
    """
    if not translated_chunks:
        return ""

    merged_parts = []

    for i, item in enumerate(translated_chunks):
        text = item.get("translated_text", "").strip()
        if not text:
            continue

        if i == 0:
            merged_parts.append(text)
            continue

        # Compare paragraphs of current chunk with previous merged content tail
        prev_merged_text = merged_parts[-1]
        prev_paragraphs = [p.strip() for p in prev_merged_text.split("\n\n") if p.strip()]
        curr_paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

        # Find matching overlapping paragraphs at start of curr_paragraphs
        overlap_count = 0
        max_check = min(4, len(curr_paragraphs), len(prev_paragraphs))

        for check_len in range(max_check, 0, -1):
            prev_tail = prev_paragraphs[-check_len:]
            curr_head = curr_paragraphs[:check_len]

            # Check for exact or high similarity match
            match = True
            for p1, p2 in zip(prev_tail, curr_head):
                # normalize strings for comparison
                s1 = re.sub(r'\s+', ' ', p1)
                s2 = re.sub(r'\s+', ' ', p2)
                if s1 != s2 and not (len(s1) > 10 and s1 in s2 or s2 in s1):
                    match = False
                    break
            
            if match:
                overlap_count = check_len
                break

        # Append non-overlapping paragraphs
        unique_curr_paragraphs = curr_paragraphs[overlap_count:]
        if unique_curr_paragraphs:
            merged_parts.append("\n\n".join(unique_curr_paragraphs))

    return "\n\n".join(merged_parts)
