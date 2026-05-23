"""CJK character classification utilities shared across docx_framework."""

import unicodedata

_CJK_RANGES = [
    (0x4E00, 0x9FFF),   # CJK Unified Ideographs
    (0x3400, 0x4DBF),   # CJK Unified Ideographs Extension A
    (0xF900, 0xFAFF),   # CJK Compatibility Ideographs
    (0x2E80, 0x2EFF),   # CJK Radicals Supplement
    (0x3000, 0x303F),   # CJK Symbols and Punctuation
]

def is_cjk(char: str) -> bool:
    """Check if a character is a CJK ideograph or punctuation."""
    cp = ord(char)
    for lo, hi in _CJK_RANGES:
        if lo <= cp <= hi:
            return True
    if 0xFF00 <= cp <= 0xFFEF:  # fullwidth forms
        return True
    return False

def is_cjk_or_boundary(char: str) -> bool:
    """Check if a character is a natural word boundary (CJK, whitespace, punctuation)."""
    if is_cjk(char) or char.isspace():
        return True
    if char in '.!?;:,。，；！？．：':
        return True
    return unicodedata.category(char).startswith('P')

def is_ascii_alnum(char: str) -> bool:
    """Check if character is ASCII letter or digit."""
    return char.isascii() and (char.isalpha() or char.isdigit())

def snap_boundary(text: str, pos: int, max_lookback: int = 50) -> int:
    """Adjust a split position to a safe character boundary.

    If pos is inside an ASCII word, scan backward to find a CJK/punctuation
    boundary. If pos is already at a boundary, return it unchanged.
    """
    if pos <= 0 or pos >= len(text):
        return pos

    prev_char = text[pos - 1]
    curr_char = text[pos] if pos < len(text) else ''

    if is_cjk_or_boundary(prev_char) or is_cjk_or_boundary(curr_char):
        return pos
    if is_ascii_alnum(prev_char) and not is_ascii_alnum(curr_char):
        return pos

    lookback = min(max_lookback, pos)
    for i in range(pos - 1, max(pos - lookback - 1, 0), -1):
        if is_cjk_or_boundary(text[i]):
            return i + 1

    return pos
