"""
Proportional text redistribution algorithm.

Given the original text of N body runs within a paragraph and the cleaned
paragraph text, split the cleaned text back into N segments in proportion
to the original segment lengths, with CJK-aware boundary snapping.
"""

import re
from .cjk_utils import is_cjk, is_cjk_or_boundary, is_ascii_alnum, snap_boundary


# ── Proportional Redistribution ───────────────────────────────────────────────

def redistribute_paragraph_text(
    original_segments: list[str],
    new_paragraph_text: str,
) -> list[str]:
    """
    Split cleaned paragraph text back into N segments proportional to original lengths.

    Args:
        original_segments: List of original text from each body TextSegment.
        new_paragraph_text: The cleaned/replaced full paragraph text.

    Returns:
        List of new text strings, one per original segment, in the same order.
    """
    n = len(original_segments)

    if n == 0:
        return []

    # Calculate original lengths
    original_lengths = [len(s) for s in original_segments]
    total_original = sum(original_lengths)

    new_total = len(new_paragraph_text)

    # Edge case: new text is empty
    if new_total == 0:
        return [''] * n

    # Edge case: all original segments are empty - distribute evenly
    if total_original == 0:
        base = new_total // n
        remainder = new_total % n
        result = []
        for i in range(n):
            count = base + (1 if i < remainder else 0)
            result.append('')
        split_points = _even_split_positions(new_paragraph_text, n)
        for i in range(n):
            start = split_points[i]
            end = split_points[i + 1] if i + 1 < n else new_total
            result[i] = new_paragraph_text[start:end]
        return result

    # Edge case: single segment
    if n == 1:
        return [new_paragraph_text]

    # Calculate proportional split points
    split_positions = _proportional_split_positions(
        new_paragraph_text, original_lengths, total_original
    )

    # Extract segments
    result = []
    prev_pos = 0
    for pos in split_positions:
        result.append(new_paragraph_text[prev_pos:pos])
        prev_pos = pos
    result.append(new_paragraph_text[prev_pos:])

    return result


def _proportional_split_positions(
    text: str,
    original_lengths: list[int],
    total_original: int,
) -> list[int]:
    """
    Calculate proportional split positions in the new text.
    Returns N-1 split positions (text indices).
    Uses the formula: position_i = round(sum(ratios[0..i]) * len(text))
    with CJK boundary snapping.
    """
    n = len(original_lengths)
    new_len = len(text)

    # Calculate cumulative ratios
    ratios = [length / total_original for length in original_lengths]

    split_positions = []
    cumulative = 0.0
    for i in range(n - 1):
        cumulative += ratios[i]
        raw_pos = round(cumulative * new_len)

        # Ensure we don't go out of bounds
        raw_pos = max(i + 1, raw_pos)  # at least i+1 chars for first i segments
        raw_pos = min(raw_pos, new_len - (n - i - 1))  # leave at least 1 char per remaining

        # Snap to CJK boundary
        snapped = snap_boundary(text, raw_pos)

        # Re-validate bounds after snapping
        snapped = max(i + 1, snapped)
        snapped = min(snapped, new_len - (n - i - 1))

        split_positions.append(snapped)

    return split_positions


def _even_split_positions(text: str, n: int) -> list[int]:
    """Split text into n roughly equal parts, returning split positions."""
    if n <= 1:
        return []
    total = len(text)
    positions = []
    for i in range(1, n):
        raw = round(i * total / n)
        snapped = snap_boundary(text, raw)
        positions.append(snapped)
    return positions


# ── Validation ────────────────────────────────────────────────────────────────

def validate_redistribution(
    original_segments: list[str],
    new_segments: list[str],
) -> bool:
    """
    Validate that redistribution preserved the correct number of segments.
    """
    if len(original_segments) != len(new_segments):
        return False
    # Each segment should have at least 1 character unless original was empty
    for i, (orig, new) in enumerate(zip(original_segments, new_segments)):
        if orig.strip() and not new.strip():
            return False  # Non-empty original segment got empty new text
    return True


def check_paragraph_integrity(
    original_paras: list[str],
    cleaned_paras: list[str],
) -> list[str]:
    """
    Check that the cleaning pipeline preserved paragraph structure.

    Returns a list of warning messages (empty list = all good).
    """
    warnings = []
    if len(original_paras) != len(cleaned_paras):
        warnings.append(
            f"Paragraph count mismatch: {len(original_paras)} original "
            f"vs {len(cleaned_paras)} cleaned. Pipeline may have merged/split paragraphs."
        )

    for i, (orig, clean) in enumerate(zip(original_paras, cleaned_paras)):
        if not clean.strip() and orig.strip():
            warnings.append(
                f"Paragraph {i}: original had {len(orig)} chars, cleaned is empty."
            )

    return warnings
