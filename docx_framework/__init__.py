"""
DOCX Text Extraction and Replacement Framework.

Extract body text from DOCX files (excluding superscript citations, math formulas,
and structural elements), export to plain .txt for cleaning, then apply cleaned
text back to the DOCX while preserving ALL original formatting.
"""

from .models import (
    TextSegment, PreservedSegment, Segment,
    ParagraphRecord, ExtractionIndex,
)
from .xml_utils import (
    NSMAP, W, M,
    is_citation_text, is_superscript_run, is_subscript_run,
    get_paragraph_style, should_extract_paragraph,
    get_run_text, set_run_text,
    strip_inline_citations, has_inline_citations,
    merge_citations_into_text,
    encode_marker, decode_marker, find_all_markers, split_by_markers,
    validate_markers,
)
from .docx_io import read_docx, write_docx
from .extractor import (
    decompose_paragraph, build_extraction_index,
    export_index, export_index_json, summary,
)
from .redistributor import redistribute_paragraph_text
from .replacer import apply_replacements, run_replacement, validate_roundtrip
from .pipeline import (
    run_extraction, run_replacement as pipeline_replacement,
    run_full_pipeline, run_external_pipeline,
)
