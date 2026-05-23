"""XML namespace constants, citation detection, and paragraph style classification."""

import re
from lxml import etree
from .cjk_utils import is_cjk, snap_boundary

# ── OOXML Namespaces ──────────────────────────────────────────────────────────
NSMAP = {
    'w':   'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'm':   'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'r':   'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'w14': 'http://schemas.microsoft.com/office/word/2010/wordml',
    'w15': 'http://schemas.microsoft.com/office/word/2012/wordml',
    'wp':  'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'wpg': 'http://schemas.microsoft.com/office/word/2010/wordprocessingGroup',
    'mc':  'http://schemas.openxmlformats.org/markup-compatibility/2006',
}

# Namespace URL → prefix lookup (built from NSMAP)
NS_URL_TO_PREFIX = {uri: prefix for prefix, uri in NSMAP.items()}

# Clark notation helpers
W = '{%s}' % NSMAP['w']
M = '{%s}' % NSMAP['m']

# ── Citation Detection ────────────────────────────────────────────────────────
# Matches: [1], [2,3], [12,13], [51] [52] [53], etc.
_CITATION_TEXT_RE = re.compile(
    r'^\s*\[\d+(?:,\s*\d+)*\](?:\s*\[\d+(?:,\s*\d+)*\])*\s*$'
)


# Inline citation pattern for stripping from within body text runs
_INLINE_CITATION_RE = re.compile(
    r'\[\d+(?:,\s*\d+)*\](?:\s*\[\d+(?:,\s*\d+)*\])*'
)


def is_citation_text(text: str) -> bool:
    """Check if run text is purely a reference citation like [1], [2,3], [51][52]."""
    return bool(_CITATION_TEXT_RE.match(text))


def strip_inline_citations(text: str) -> tuple[str, list[dict]]:
    """
    Remove inline citation markers from body text.

    Returns:
        stripped_text: Text with citation markers removed.
        citations: List of {'text': str, 'pos': int} recording each citation.
    """
    citations = []
    for match in _INLINE_CITATION_RE.finditer(text):
        citations.append({
            'text': match.group(),
            'pos': match.start(),
        })
    stripped = _INLINE_CITATION_RE.sub('', text)
    # Clean up double spaces
    stripped = re.sub(r'  +', ' ', stripped)
    return stripped, citations


def has_inline_citations(text: str) -> bool:
    """Check if text contains inline citation patterns."""
    return bool(_INLINE_CITATION_RE.search(text))


def is_superscript_run(run: etree._Element) -> bool:
    """Check if a w:r element has w:vertAlign with value 'superscript'."""
    rpr = run.find(f'{W}rPr')
    if rpr is None:
        return False
    vert_align = rpr.find(f'{W}vertAlign')
    if vert_align is None:
        return False
    return vert_align.get(f'{W}val') == 'superscript'


def is_subscript_run(run: etree._Element) -> bool:
    """Check if a w:r element has w:vertAlign with value 'subscript'."""
    rpr = run.find(f'{W}rPr')
    if rpr is None:
        return False
    vert_align = rpr.find(f'{W}vertAlign')
    if vert_align is None:
        return False
    return vert_align.get(f'{W}val') == 'subscript'


# ── Inline Math Detection ─────────────────────────────────────────────────────

def has_inline_math(run: etree._Element) -> bool:
    """Check if a run element has inline math content (w:object with OMML)."""
    for obj in run.findall(f'{W}object'):
        # OMML objects have an OLEObject with math-related relationships
        ole = obj.find(f'{W}drawing')
    return False  # OMML is in m:oMath, not inside w:r


# ── Paragraph Style Classification ────────────────────────────────────────────
# Style defaults are defined in config/styles.py and imported at runtime
# in should_extract_paragraph(). This keeps the framework reusable across
# different thesis templates.


def get_paragraph_style(p: etree._Element) -> str:
    """Extract w:pStyle value from a paragraph element. Returns '(none)' if unset."""
    ppr = p.find(f'{W}pPr')
    if ppr is None:
        return '(none)'
    pstyle = ppr.find(f'{W}pStyle')
    if pstyle is None:
        return '(none)'
    return pstyle.get(f'{W}val', '(none)')


def should_extract_paragraph(p: etree._Element, *, include_tables: bool = False,
                             skip_styles: frozenset | None = None,
                             body_styles: frozenset | None = None) -> bool:
    """
    Determine if a paragraph should have its body text extracted.
    Excludes headings, TOC, bibliography, front matter, and empty paragraphs.

    Style sets can be overridden; defaults come from config/styles.py.
    """
    if skip_styles is None or body_styles is None:
        from config.styles import DEFAULT_SKIP_STYLES, DEFAULT_BODY_STYLES
        if skip_styles is None:
            skip_styles = DEFAULT_SKIP_STYLES
        if body_styles is None:
            body_styles = DEFAULT_BODY_STYLES

    style = get_paragraph_style(p)
    if style in skip_styles:
        return False
    if style in body_styles:
        return True
    return True


def should_skip_paragraph(p: etree._Element, *, include_tables: bool = False,
                          skip_styles: frozenset | None = None,
                          body_styles: frozenset | None = None) -> bool:
    """Inverse of should_extract_paragraph."""
    return not should_extract_paragraph(p, include_tables=include_tables,
                                        skip_styles=skip_styles, body_styles=body_styles)


# ── Table Detection ───────────────────────────────────────────────────────────

def is_in_table(p: etree._Element) -> bool:
    """Check if a paragraph is inside a table (w:tc ancestor)."""
    parent = p.getparent()
    while parent is not None:
        if parent.tag == f'{W}tc':
            return True
        if parent.tag == f'{W}body':
            return False
        parent = parent.getparent()
    return False


# ── Text Extraction Helpers ───────────────────────────────────────────────────

def get_run_text(run: etree._Element) -> str:
    """Extract concatenated text from all w:t elements in a run."""
    parts = []
    for t in run.findall(f'{W}t'):
        text = t.text or ''
        parts.append(text)
    return ''.join(parts)


def set_run_text(run: etree._Element, new_text: str) -> None:
    """
    Set text in a run. Handles single w:t and multi-w:t runs.
    If multiple w:t exist, puts all text in the first one and clears others.
    """
    t_elements = run.findall(f'{W}t')
    if not t_elements:
        return
    # Set first w:t
    first_t = t_elements[0]
    first_t.text = new_text
    # Preserve xml:space if text has leading/trailing whitespace
    if new_text and (new_text[0].isspace() or new_text[-1].isspace()):
        first_t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
    # Clear remaining w:t
    for t in t_elements[1:]:
        t.text = ''


def merge_citations_into_text(
    cleaned_text: str,
    original_stripped: str,
    inline_citations: list[dict],
) -> str:
    """
    Merge inline citation markers back into cleaned text.

    Citations are placed at positions proportional to their original relative
    positions within the stripped text, snapped to CJK character boundaries.

    Args:
        cleaned_text: New text from cleaning pipeline (without citations).
        original_stripped: Original text without citations.
        inline_citations: List of {'text': str, 'pos': int} from extraction.

    Returns:
        Text with citations merged back in.
    """
    if not inline_citations:
        return cleaned_text

    result = cleaned_text
    old_len = len(original_stripped) if original_stripped else 1

    # Process citations in reverse order to preserve positions
    for cite in reversed(inline_citations):
        cite_text = cite['text']
        original_pos = cite['pos']

        # Calculate proportional position in cleaned text
        relative_pos = original_pos / old_len
        new_pos = round(relative_pos * len(result))

        # Snap to nearest CJK boundary
        new_pos = snap_boundary(result, new_pos)

        # Insert citation
        result = result[:new_pos] + cite_text + result[new_pos:]

    return result


# ── Math Detection ────────────────────────────────────────────────────────────

def is_omath_element(el: etree._Element) -> bool:
    """Check if an element is an OMML math element (m:oMath or m:oMathPara)."""
    return el.tag in (f'{M}oMath', f'{M}oMathPara')


# ── Segment Markers ───────────────────────────────────────────────────────────
# Embedded in extracted .txt to identify each body text run's position in the DOCX.
# Format: §P{paragraph_index}R{run_index_in_paragraph}§
#
# Using U+00A7 (§) as delimiter because it is extremely rare in Chinese academic text.
# The cleaning pipeline MUST preserve these markers unchanged.

import re as _re

_MARKER_RE = _re.compile(r'§P(\d+)R(\d+)§')


def encode_marker(para_idx: int, run_idx: int) -> str:
    """Generate a position marker for a body text run."""
    return f'§P{para_idx}R{run_idx}§'


def decode_marker(marker_text: str) -> tuple[int, int] | None:
    """Parse a marker string '§P5R2§' → (5, 2). Returns None if not a valid marker."""
    m = _MARKER_RE.fullmatch(marker_text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def find_all_markers(text: str) -> list[tuple[int, int, int]]:
    """
    Find all segment markers in text.
    Returns list of (start_pos, para_idx, run_idx) tuples sorted by position.
    """
    results = []
    for m in _MARKER_RE.finditer(text):
        results.append((m.start(), int(m.group(1)), int(m.group(2))))
    return results


def split_by_markers(text: str) -> list[tuple[int, int, str]]:
    """
    Split text by segment markers, returning (para_idx, run_idx, segment_text) tuples.

    Text before the first marker is discarded.
    Each segment's text has leading/trailing whitespace stripped
    (paragraph separators between markers are removed).
    """
    markers = find_all_markers(text)
    if not markers:
        return []

    segments = []
    for i, (start, para_idx, run_idx) in enumerate(markers):
        # Text from end of this marker to start of next marker (or end of text)
        m_text = encode_marker(para_idx, run_idx)
        text_start = start + len(m_text)
        if i + 1 < len(markers):
            text_end = markers[i + 1][0]
        else:
            text_end = len(text)
        segment_text = text[text_start:text_end].strip('\n\r')
        segments.append((para_idx, run_idx, segment_text))

    return segments


def validate_markers(original_text: str, cleaned_text: str) -> list[str]:
    """
    Check that all markers from the original text are present in the cleaned text.
    Returns list of missing marker descriptions.
    """
    original_markers = {(p, r) for _, p, r in find_all_markers(original_text)}
    cleaned_markers = {(p, r) for _, p, r in find_all_markers(cleaned_text)}
    missing = original_markers - cleaned_markers
    return [f'§P{p}R{r}§' for p, r in sorted(missing)]
