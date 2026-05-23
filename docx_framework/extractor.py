"""Paragraph decomposition and body text extraction with position indexing."""

from lxml import etree

from .xml_utils import (
    W, M, NSMAP,
    is_superscript_run, is_subscript_run, is_citation_text,
    is_omath_element,
    get_paragraph_style, should_extract_paragraph,
    get_run_text, is_in_table,
    strip_inline_citations, has_inline_citations,
)
from .models import (
    TextSegment, PreservedSegment, ParagraphRecord, ExtractionIndex,
)


def _classify_run(run: etree._Element, para_idx: int, child_idx: int) -> 'Segment':
    """Classify a single w:r element into a TextSegment or PreservedSegment."""
    text = get_run_text(run)

    # Superscript run
    if is_superscript_run(run):
        if is_citation_text(text):
            return PreservedSegment(
                category='superscript_citation',
                text_hint=text,
                paragraph_index=para_idx,
                index_in_paragraph=child_idx,
            )
        else:
            return PreservedSegment(
                category='superscript_other',
                text_hint=text,
                paragraph_index=para_idx,
                index_in_paragraph=child_idx,
            )

    # Subscript run
    if is_subscript_run(run):
        return PreservedSegment(
            category='subscript',
            text_hint=text,
            paragraph_index=para_idx,
            index_in_paragraph=child_idx,
        )

    # Empty run (no text content) - could be a drawing placeholder, etc.
    if not text or not text.strip():
        return PreservedSegment(
            category='empty_run',
            text_hint=text,
            paragraph_index=para_idx,
            index_in_paragraph=child_idx,
        )

    # Normal body text run — check for inline citations
    if has_inline_citations(text):
        stripped, citations = strip_inline_citations(text)
        return TextSegment(
            text=stripped,
            paragraph_index=para_idx,
            index_in_paragraph=child_idx,
            original_text=text,
            inline_citations=citations,
        )
    else:
        return TextSegment(
            text=text,
            paragraph_index=para_idx,
            index_in_paragraph=child_idx,
        )


def _classify_omath(el: etree._Element, para_idx: int, child_idx: int) -> 'Segment':
    """Classify an m:oMath or m:oMathPara element."""
    tag_local = etree.QName(el.tag).localname
    # Extract math text for debugging
    math_texts = []
    for mt in el.iter(f'{{{M}}}t'):
        if mt.text:
            math_texts.append(mt.text)
    hint = ''.join(math_texts)[:80]

    return PreservedSegment(
        category=f'math_{tag_local}',
        text_hint=hint,
        paragraph_index=para_idx,
        index_in_paragraph=child_idx,
    )


def _classify_bookmark(el: etree._Element, para_idx: int, child_idx: int) -> 'Segment':
    """Classify a bookmarkStart or bookmarkEnd element."""
    tag_local = etree.QName(el.tag).localname
    name = el.get(f'{W}name', '')
    return PreservedSegment(
        category=f'bookmark_{tag_local}',
        text_hint=f'name={name}',
        paragraph_index=para_idx,
        index_in_paragraph=child_idx,
    )


def decompose_paragraph(
    p: etree._Element,
    para_idx: int,
    *,
    include_tables: bool = False,
) -> ParagraphRecord:
    """
    Decompose a single w:p element into an ordered list of Segments.

    Args:
        p: The w:p lxml element.
        para_idx: Global paragraph index (0-based in body).
        include_tables: Whether to process table-internal paragraphs.

    Returns:
        ParagraphRecord with all segments.
    """
    style = get_paragraph_style(p)
    segments = []

    # Non-content elements to skip (paragraph formatting, proofing, tracked changes)
    _SKIP_TAGS = frozenset({
        'pPr',               # Paragraph properties (formatting only)
        'proofErr',          # Grammar/spelling proofing errors
        'commentRangeStart', # Comment boundaries
        'commentRangeEnd',
        'del',               # Tracked deletion
        'ins',               # Tracked insertion
        'moveFrom',          # Tracked move source
        'moveTo',            # Tracked move destination
        'moveFromRangeStart', 'moveFromRangeEnd',
        'moveToRangeStart', 'moveToRangeEnd',
        'permStart', 'permEnd',  # Permission boundaries
        'customXmlInsRangeStart', 'customXmlInsRangeEnd',
        'customXmlDelRangeStart', 'customXmlDelRangeEnd',
        'bookmarkStart', 'bookmarkEnd',  # We ignore these; they're not visible
        'sdt',               # Structured document tag (content control)
    })

    for child_idx, child in enumerate(p):
        tag_local = etree.QName(child.tag).localname

        # Skip non-content elements
        if tag_local in _SKIP_TAGS:
            continue

        if tag_local == 'r':
            seg = _classify_run(child, para_idx, child_idx)
        elif tag_local in ('oMath', 'oMathPara') and child.tag.startswith(f'{{{M}}}'):
            seg = _classify_omath(child, para_idx, child_idx)
        else:
            # Unknown element — preserve it
            seg = PreservedSegment(
                category=f'xml_{tag_local}',
                text_hint='',
                paragraph_index=para_idx,
                index_in_paragraph=child_idx,
            )

        segments.append(seg)

    return ParagraphRecord(
        paragraph_index=para_idx,
        style=style,
        segments=segments,
    )


def build_extraction_index(
    document_root: etree._Element,
    *,
    include_tables: bool = False,
    skip_styles: frozenset | None = None,
    body_styles: frozenset | None = None,
) -> ExtractionIndex:
    """
    Walk the document body and build a complete ExtractionIndex.

    Args:
        document_root: Root <w:document> element.
        include_tables: If True, also process paragraphs inside tables.
        skip_styles: w:pStyle values to skip (defaults from config/styles.py).
        body_styles: w:pStyle values to include (defaults from config/styles.py).

    Returns:
        ExtractionIndex with all body paragraphs decomposed.
    """
    body = document_root.find(f'{W}body')
    if body is None:
        raise ValueError("Document has no w:body element.")

    all_paragraphs = []

    # Collect all w:p elements in order, including those inside tables
    para_idx = 0
    _collect_paragraphs(body, para_idx, all_paragraphs, include_tables=include_tables)

    # Re-index after collection
    records = []
    for new_idx, (p, orig_idx) in enumerate(all_paragraphs):
        if should_extract_paragraph(p, include_tables=include_tables,
                                    skip_styles=skip_styles, body_styles=body_styles):
            record = decompose_paragraph(p, new_idx, include_tables=include_tables)
            if record.has_body_text:
                records.append(record)

    return ExtractionIndex(
        paragraphs=records,
        skip_styles=list(skip_styles) if skip_styles else None,
        body_styles=list(body_styles) if body_styles else None,
    )


def _collect_paragraphs(
    element: etree._Element,
    start_idx: int,
    result: list,
    *,
    include_tables: bool = False,
) -> int:
    """
    Recursively collect all w:p elements, tracking their order.
    Returns the next available index.
    """
    idx = start_idx
    W_BODY = f'{W}body'
    W_TBL = f'{W}tbl'
    W_TC = f'{W}tc'
    W_P = f'{W}p'

    for child in element:
        tag = child.tag
        if tag == W_P:
            result.append((child, idx))
            idx += 1
        elif tag == W_TBL and include_tables:
            # Recurse into table cells
            for tc in child.iter(W_TC):
                for p in tc.findall(W_P):
                    result.append((p, idx))
                    idx += 1
        # Skip other element types (sectPr, tbl without include_tables, etc.)

    return idx


def export_index(index: ExtractionIndex, txt_path: str) -> None:
    """Export body text from index to a UTF-8 text file."""
    text = index.export_flat_text()
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write(text)


def export_index_json(index: ExtractionIndex, json_path: str) -> None:
    """Save the full index as JSON for later reconstruction."""
    index.to_json(json_path)


def summary(index: ExtractionIndex) -> str:
    """Return a human-readable summary of the extraction."""
    total_paras = index.paragraph_count
    total_chars = sum(p.body_text.__len__() for p in index.paragraphs)
    total_segs = sum(p.text_segment_count for p in index.paragraphs)
    preserved_counts = {}
    for p in index.paragraphs:
        for s in p.preserved_segments:
            preserved_counts[s.category] = preserved_counts.get(s.category, 0) + 1

    lines = [
        f"Extraction Summary",
        f"  Body paragraphs: {total_paras}",
        f"  Total characters: {total_chars}",
        f"  Text segments: {total_segs}",
        f"  Preserved segments:",
    ]
    for cat, cnt in sorted(preserved_counts.items()):
        lines.append(f"    {cat}: {cnt}")

    return '\n'.join(lines)
