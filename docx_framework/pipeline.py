"""Pipeline orchestration: extraction, cleaning, and marker-driven replacement."""

import subprocess
from typing import Callable

from .docx_io import read_docx, write_docx
from .extractor import build_extraction_index, export_index, export_index_json, summary
from .models import ExtractionIndex
from .replacer import apply_replacements


def run_extraction(
    docx_path: str,
    txt_output_path: str,
    json_output_path: str | None = None,
    *,
    include_tables: bool = False,
    skip_styles: frozenset | None = None,
    body_styles: frozenset | None = None,
    verbose: bool = False,
) -> ExtractionIndex:
    """
    Extract body text with embedded position markers from a DOCX file.

    The output .txt contains §P{para}R{run}§ markers before each body text segment.
    These markers MUST be preserved by the cleaning pipeline.

    Args:
        docx_path: Path to input DOCX.
        txt_output_path: Path for extracted body text (.txt) with markers.
        json_output_path: Path for index JSON (auto-generated if None).
        include_tables: Whether to include table content.
        skip_styles: w:pStyle values to skip (defaults from config).
        body_styles: w:pStyle values to include (defaults from config).
        verbose: Print progress information.

    Returns:
        ExtractionIndex with full paragraph mapping.
    """
    if verbose:
        print(f"Reading DOCX: {docx_path}")

    document_root = read_docx(docx_path)

    if verbose:
        print("Building extraction index...")

    index = build_extraction_index(document_root, include_tables=include_tables,
                                   skip_styles=skip_styles, body_styles=body_styles)

    if verbose:
        print(summary(index))

    # Save text with embedded markers
    marked_text = index.export_flat_text()
    with open(txt_output_path, 'w', encoding='utf-8') as f:
        f.write(marked_text)

    if verbose:
        marker_count = marked_text.count('§P')
        print(f"Body text written to: {txt_output_path}")
        print(f"  {marked_text.count(chr(10)+chr(10)) + 1} paragraphs")
        print(f"  {marker_count} segment markers embedded")

    # Save index JSON
    if json_output_path is None:
        json_output_path = txt_output_path.replace('.txt', '_index.json')
    export_index_json(index, json_output_path)
    if verbose:
        print(f"Index written to: {json_output_path}")

    return index


def run_replacement(
    docx_path: str,
    cleaned_txt_path: str,
    index_path: str,
    output_path: str,
    *,
    include_tables: bool = False,
    verbose: bool = False,
) -> dict:
    """
    Apply cleaned text back to DOCX using embedded markers.

    Scans cleaned text for §P{para}R{run}§ markers and maps each segment
    back to its exact position in the original DOCX.

    Args:
        docx_path: Path to original DOCX (for formatting reference).
        cleaned_txt_path: Path to cleaned body text (.txt) with markers preserved.
        index_path: Path to index JSON from extraction.
        output_path: Path for output DOCX.
        include_tables: Whether to include table content.
        verbose: Print progress information.

    Returns:
        Dict with 'modified', 'missing_markers', 'extra_markers'.
    """
    if verbose:
        print(f"Loading index from: {index_path}")

    index = ExtractionIndex.from_json(index_path)

    if verbose:
        print(f"Loading cleaned text from: {cleaned_txt_path}")

    with open(cleaned_txt_path, 'r', encoding='utf-8') as f:
        cleaned_text = f.read()

    if verbose:
        marker_count = cleaned_text.count('§P')
        print(f"Markers found in cleaned text: {marker_count}")
        print(f"Reading DOCX: {docx_path}")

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
            print(f"WARNING: {len(result['missing_markers'])} markers MISSING from cleaned text")
            for m in result['missing_markers'][:5]:
                print(f"  {m}")
            if len(result['missing_markers']) > 5:
                print(f"  ... and {len(result['missing_markers']) - 5} more")
        if result['extra_markers']:
            print(f"WARNING: {len(result['extra_markers'])} EXTRA markers in cleaned text")
        print(f"Writing output: {output_path}")

    write_docx(docx_path, output_path, document_root)

    if verbose:
        print("Done.")

    return result


def run_full_pipeline(
    docx_path: str,
    output_path: str,
    cleaning_fn: Callable[[str], str],
    *,
    include_tables: bool = False,
    skip_styles: frozenset | None = None,
    body_styles: frozenset | None = None,
    verbose: bool = False,
) -> ExtractionIndex:
    """
    Run the complete extraction → cleaning → marker-driven replacement pipeline.

    Args:
        docx_path: Path to input DOCX.
        output_path: Path for output DOCX.
        cleaning_fn: Function that takes marked body text (str) and returns
                     cleaned marked text (str). MUST preserve §P{d}R{d}§ markers.
        include_tables: Whether to include table content.
        skip_styles: w:pStyle values to skip (defaults from config).
        body_styles: w:pStyle values to include (defaults from config).
        verbose: Print progress.

    Returns:
        ExtractionIndex used for the operation.
    """
    if verbose:
        print(f"=== Phase 1: Extraction ===")

    document_root = read_docx(docx_path)
    index = build_extraction_index(document_root, include_tables=include_tables,
                                   skip_styles=skip_styles, body_styles=body_styles)

    if verbose:
        print(summary(index))

    # Export body text with markers
    marked_text = index.export_flat_text()
    marker_count = marked_text.count('§P')

    if verbose:
        print(f"\n=== Phase 2: Cleaning ===")
        print(f"Input: {len(marked_text)} chars, {marker_count} markers")

    # Run cleaning
    cleaned_text = cleaning_fn(marked_text)

    cleaned_marker_count = cleaned_text.count('§P')
    if verbose:
        print(f"Output: {len(cleaned_text)} chars, {cleaned_marker_count} markers")
        if cleaned_marker_count != marker_count:
            print(f"WARNING: Marker count changed: {marker_count} → {cleaned_marker_count}")

    if verbose:
        print(f"\n=== Phase 3: Marker-driven Replacement ===")

    result = apply_replacements(
        document_root, index, cleaned_text,
        include_tables=include_tables,
    )

    if verbose:
        print(f"Modified {result['modified']} text runs")
        if result['missing_markers']:
            print(f"WARNING: {len(result['missing_markers'])} markers MISSING")
        if result['extra_markers']:
            print(f"WARNING: {len(result['extra_markers'])} EXTRA markers")

    write_docx(docx_path, output_path, document_root)

    if verbose:
        print(f"Output written to: {output_path}")

    return index


def run_external_pipeline(
    docx_path: str,
    output_path: str,
    cleaning_command: str,
    *,
    include_tables: bool = False,
    skip_styles: frozenset | None = None,
    body_styles: frozenset | None = None,
    verbose: bool = False,
) -> ExtractionIndex:
    """
    Run pipeline with an external cleaning command that reads stdin and writes stdout.

    The cleaning command MUST preserve §P{d}R{d}§ markers in the text.

    Args:
        docx_path: Path to input DOCX.
        output_path: Path for output DOCX.
        cleaning_command: Shell command that reads marked .txt from stdin,
                         writes cleaned marked .txt to stdout.
        include_tables: Whether to include table content.
        skip_styles: w:pStyle values to skip (defaults from config).
        body_styles: w:pStyle values to include (defaults from config).
        verbose: Print progress.

    Returns:
        ExtractionIndex used for the operation.
    """

    def external_clean(text: str) -> str:
        proc = subprocess.run(
            cleaning_command,
            shell=True,
            input=text,
            capture_output=True,
            text=True,
            encoding='utf-8',
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Cleaning command failed (exit {proc.returncode}):\n{proc.stderr}"
            )
        return proc.stdout

    return run_full_pipeline(
        docx_path, output_path, external_clean,
        include_tables=include_tables, verbose=verbose,
        skip_styles=skip_styles, body_styles=body_styles,
    )
