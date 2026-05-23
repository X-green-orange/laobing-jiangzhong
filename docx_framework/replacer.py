"""XML text replacement: apply cleaned text back to DOCX using embedded markers.

The marker-driven approach replaces proportional redistribution:
  - Extracted .txt has §P{para}R{run}§ markers before each body text run.
  - After cleaning, markers are parsed to map text back to exact DOCX positions.
  - No dependency on paragraph count or run ordering.
"""

from collections import defaultdict
from lxml import etree

from .xml_utils import (
    W, M,
    get_run_text, set_run_text,
    encode_marker, split_by_markers, find_all_markers,
    merge_citations_into_text,
)
from .models import ExtractionIndex, ParagraphRecord, TextSegment, PreservedSegment
from .docx_io import read_docx, write_docx


def _find_body_paragraphs(
    document_root: etree._Element,
    include_tables: bool = False,
) -> list[etree._Element]:
    """Find all w:p elements in document body in document order."""
    body = document_root.find(f'{W}body')
    if body is None:
        return []
    paragraphs = []
    _collect_p_elements(body, paragraphs, include_tables=include_tables)
    return paragraphs


def _collect_p_elements(
    element: etree._Element,
    result: list,
    include_tables: bool = False,
) -> None:
    """Recursively collect w:p elements in document order."""
    W_P = f'{W}p'
    W_TBL = f'{W}tbl'
    W_TC = f'{W}tc'
    for child in element:
        if child.tag == W_P:
            result.append(child)
        elif child.tag == W_TBL and include_tables:
            for tc in child.iter(W_TC):
                for p in tc.findall(W_P):
                    result.append(p)


def _get_paragraph_children(p: etree._Element) -> list[etree._Element]:
    """Get all direct children of a paragraph."""
    return list(p)


def _build_segment_lookup(index: ExtractionIndex) -> dict[tuple[int, int], TextSegment]:
    """
    Build a lookup: (paragraph_index, run_index_in_paragraph) → TextSegment.
    This maps markers to their TextSegment objects for citation merging.
    """
    lookup = {}
    for p in index.paragraphs:
        for ts in p.text_segments:
            key = (ts.paragraph_index, ts.index_in_paragraph)
            lookup[key] = ts
    return lookup


def apply_replacements(
    document_root: etree._Element,
    index: ExtractionIndex,
    cleaned_text: str,
    *,
    include_tables: bool = False,
) -> dict:
    """
    Apply cleaned text back to the DOCX using embedded markers.

    Scans the cleaned text for §P{para}R{run}§ markers, extracts the text
    between them, and maps each segment directly to its corresponding run.

    Args:
        document_root: Parsed lxml root of word/document.xml.
        index: ExtractionIndex from the extract phase.
        cleaned_text: Full cleaned text with embedded markers preserved.
        include_tables: Whether to process table-internal paragraphs.

    Returns:
        Dict with 'modified': int, 'missing_markers': list[str], 'extra_markers': list[str].
    """
    # Parse markers from cleaned text
    segments = split_by_markers(cleaned_text)

    if not segments:
        return {
            'modified': 0,
            'missing_markers': ['No markers found in cleaned text'],
            'extra_markers': [],
        }

    # Build segment lookup for citation merging
    segment_lookup = _build_segment_lookup(index)

    # Build marker sets for validation
    original_text = index.export_flat_text()
    original_markers = {(p, r) for _, p, r in find_all_markers(original_text)}
    cleaned_markers = {(p, r) for p, r, _ in segments}
    missing = original_markers - cleaned_markers
    extra = cleaned_markers - original_markers

    # Collect cleaned text by (paragraph_index, run_index)
    cleaned_map = {}
    for para_idx, run_idx, text in segments:
        cleaned_map[(para_idx, run_idx)] = text

    # Find all paragraphs in document
    all_paragraphs = _find_body_paragraphs(document_root, include_tables=include_tables)
    modified_count = 0

    # Apply text to XML by marker position
    for (para_idx, run_idx), new_text in cleaned_map.items():
        # Find the paragraph
        if para_idx >= len(all_paragraphs):
            continue

        p_element = all_paragraphs[para_idx]
        children = _get_paragraph_children(p_element)

        # Find the run
        if run_idx >= len(children):
            continue

        child = children[run_idx]
        if child.tag != f'{W}r':
            continue

        # Get TextSegment for citation merging
        ts = segment_lookup.get((para_idx, run_idx))

        if ts and ts.has_inline_citations:
            final_text = merge_citations_into_text(
                new_text, ts.text, ts.inline_citations
            )
        else:
            final_text = new_text

        set_run_text(child, final_text)
        modified_count += 1

    return {
        'modified': modified_count,
        'missing_markers': [f'§P{p}R{r}§' for p, r in sorted(missing)],
        'extra_markers': [f'§P{p}R{r}§' for p, r in sorted(extra)],
    }


def run_replacement(
    docx_path: str,
    index: ExtractionIndex,
    cleaned_txt_path: str,
    output_path: str,
    *,
    include_tables: bool = False,
    verbose: bool = False,
) -> dict:
    """
    Full replacement pipeline: read DOCX, apply cleaned text with markers, write output.

    Args:
        docx_path: Path to original DOCX file.
        index: ExtractionIndex from the extract phase.
        cleaned_txt_path: Path to cleaned text file (with markers preserved).
        output_path: Path for output DOCX file.
        include_tables: Whether to process table-internal paragraphs.
        verbose: Print diagnostics.

    Returns:
        Dict with 'modified', 'missing_markers', 'extra_markers'.
    """
    if verbose:
        print(f"Reading cleaned text from: {cleaned_txt_path}")

    with open(cleaned_txt_path, 'r', encoding='utf-8') as f:
        cleaned_text = f.read()

    if verbose:
        print(f"Loading DOCX: {docx_path}")

    document_root = read_docx(docx_path)

    if verbose:
        print("Applying replacements by markers...")

    result = apply_replacements(
        document_root, index, cleaned_text,
        include_tables=include_tables,
    )

    if verbose:
        print(f"Modified {result['modified']} text runs")
        if result['missing_markers']:
            print(f"WARNING: {len(result['missing_markers'])} markers missing from cleaned text")
            for m in result['missing_markers'][:5]:
                print(f"  Missing: {m}")
        if result['extra_markers']:
            print(f"WARNING: {len(result['extra_markers'])} extra markers in cleaned text")
        print(f"Writing output: {output_path}")

    write_docx(docx_path, output_path, document_root)

    if verbose:
        print("Done.")

    return result


def validate_roundtrip(docx_path: str, index: ExtractionIndex) -> list[str]:
    """
    Validate that extraction → re-insertion of original text produces clean output.

    Uses marker-based roundtrip: extract text with markers → re-apply via markers.
    """
    document_root = read_docx(docx_path)
    original_marked = index.export_flat_text()

    errors = []
    result = apply_replacements(document_root, index, original_marked)

    if result['missing_markers']:
        errors.append(f"Missing markers in roundtrip: {result['missing_markers']}")
    if result['extra_markers']:
        errors.append(f"Extra markers in roundtrip: {result['extra_markers']}")

    # Re-extract and compare stripped text
    from .extractor import build_extraction_index
    new_index = build_extraction_index(document_root)
    new_texts = new_index.export_paragraph_texts()
    original_texts = index.export_paragraph_texts()

    if len(original_texts) != len(new_texts):
        errors.append(
            f"Paragraph count changed: {len(original_texts)} → {len(new_texts)}"
        )
        return errors

    for i, (orig, new) in enumerate(zip(original_texts, new_texts)):
        if orig != new:
            for j, (a, b) in enumerate(zip(orig, new)):
                if a != b:
                    ctx_start = max(0, j - 20)
                    ctx_end = min(len(orig), j + 20)
                    errors.append(
                        f"Paragraph {i}: diff at char {j}: "
                        f"orig[{ctx_start}:{ctx_end}]={orig[ctx_start:ctx_end]!r} "
                        f"new[{ctx_start}:{ctx_end}]={new[ctx_start:ctx_end]!r}"
                    )
                    break
            if len(orig) != len(new):
                errors.append(
                    f"Paragraph {i}: length mismatch {len(orig)} vs {len(new)}"
                )

    return errors
