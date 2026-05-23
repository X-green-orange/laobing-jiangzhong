"""Data models for the DOCX text extraction and replacement framework."""

from __future__ import annotations
import json
from dataclasses import dataclass, field
from typing import Union, Optional
from lxml import etree

from .xml_utils import get_paragraph_style


# ── Segment Types ─────────────────────────────────────────────────────────────

@dataclass
class TextSegment:
    """A body text run whose w:t text will be extracted and replaced.

    If the original run contains inline citations (e.g. "模型[4]用于"),
    `text` stores the stripped version ("模型用于") for .txt export,
    `original_text` stores the full text ("模型[4]用于"),
    and `inline_citations` records each citation's position and text.
    """
    text: str                          # Body text for export (inline citations stripped)
    paragraph_index: int
    index_in_paragraph: int            # Position among w:p direct children
    original_text: str = ''            # Full text including inline citations (if any)
    inline_citations: list[dict] = field(default_factory=list)
    # Each inline_citation entry: {'text': str, 'pos': int} where pos is in original_text

    @property
    def has_inline_citations(self) -> bool:
        return len(self.inline_citations) > 0

    @property
    def effective_text(self) -> str:
        """Full text for XML replacement (with citations included)."""
        return self.original_text if self.original_text else self.text

    def to_dict(self) -> dict:
        d = {
            'type': 'text',
            'text': self.text,
            'paragraph_index': self.paragraph_index,
            'index_in_paragraph': self.index_in_paragraph,
        }
        if self.original_text:
            d['original_text'] = self.original_text
        if self.inline_citations:
            d['inline_citations'] = self.inline_citations
        return d

    @classmethod
    def from_dict(cls, d: dict) -> 'TextSegment':
        return cls(
            text=d['text'],
            paragraph_index=d['paragraph_index'],
            index_in_paragraph=d['index_in_paragraph'],
            original_text=d.get('original_text', ''),
            inline_citations=d.get('inline_citations', []),
        )


@dataclass
class PreservedSegment:
    """An element preserved as-is during replacement (citation, formula, bookmark)."""
    category: str                    # 'superscript_citation', 'superscript_other',
                                     # 'subscript', 'math', 'bookmark', 'other'
    text_hint: str                   # Text for debugging/inspection
    paragraph_index: int
    index_in_paragraph: int

    def to_dict(self) -> dict:
        return {
            'type': 'preserved',
            'category': self.category,
            'text_hint': self.text_hint,
            'paragraph_index': self.paragraph_index,
            'index_in_paragraph': self.index_in_paragraph,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'PreservedSegment':
        return cls(
            category=d['category'],
            text_hint=d.get('text_hint', ''),
            paragraph_index=d['paragraph_index'],
            index_in_paragraph=d['index_in_paragraph'],
        )


Segment = Union[TextSegment, PreservedSegment]


# ── Paragraph Record ──────────────────────────────────────────────────────────

@dataclass
class ParagraphRecord:
    """Complete record of a paragraph's decomposition for round-trip."""
    paragraph_index: int
    style: str                       # w:pStyle value or '(none)'
    segments: list[Segment] = field(default_factory=list)

    @property
    def text_segments(self) -> list[TextSegment]:
        return [s for s in self.segments if isinstance(s, TextSegment)]

    @property
    def preserved_segments(self) -> list[PreservedSegment]:
        return [s for s in self.segments if isinstance(s, PreservedSegment)]

    @property
    def body_text(self) -> str:
        """Concatenated body text from all TextSegments, preserving order."""
        return ''.join(s.text for s in self.text_segments)

    @property
    def has_body_text(self) -> bool:
        """True if this paragraph has any non-empty body text segments."""
        return any(
            isinstance(s, TextSegment) and len(s.text.strip()) > 0
            for s in self.segments
        )

    @property
    def text_segment_count(self) -> int:
        return len(self.text_segments)

    def to_dict(self) -> dict:
        return {
            'paragraph_index': self.paragraph_index,
            'style': self.style,
            'segments': [s.to_dict() for s in self.segments],
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'ParagraphRecord':
        segments = []
        for seg_d in d['segments']:
            if seg_d['type'] == 'text':
                segments.append(TextSegment.from_dict(seg_d))
            elif seg_d['type'] == 'preserved':
                segments.append(PreservedSegment.from_dict(seg_d))
        return cls(
            paragraph_index=d['paragraph_index'],
            style=d.get('style', '(none)'),
            segments=segments,
        )


# ── Extraction Index ──────────────────────────────────────────────────────────

@dataclass
class ExtractionIndex:
    """
    Complete mapping from extracted body text back to DOCX paragraph positions.

    Only paragraphs with at least one non-empty TextSegment are included.
    """
    source_docx: str = ''
    paragraphs: list[ParagraphRecord] = field(default_factory=list)
    skip_styles: list[str] | None = None
    body_styles: list[str] | None = None

    def export_paragraph_texts(self) -> list[str]:
        """Return list of body text strings (without markers), one per paragraph."""
        return [p.body_text for p in self.paragraphs]

    def export_with_markers(self, separator: str = '\n\n') -> str:
        """
        Export all body text with embedded position markers.

        Each body text run is prefixed with §P{para_idx}R{run_idx}§.
        Paragraphs are separated by `separator`.
        """
        from .xml_utils import encode_marker
        parts = []
        for p in self.paragraphs:
            para_parts = []
            for ts in p.text_segments:
                marker = encode_marker(ts.paragraph_index, ts.index_in_paragraph)
                para_parts.append(marker + ts.text)
            parts.append(''.join(para_parts))
        return separator.join(parts)

    def export_flat_text(self, separator: str = '\n\n') -> str:
        """Export all body text with paragraph separators (with markers by default)."""
        return self.export_with_markers(separator)

    @property
    def paragraph_count(self) -> int:
        return len(self.paragraphs)

    def to_dict(self) -> dict:
        d = {
            'version': '1.1',
            'source_docx': self.source_docx,
            'paragraphs': [p.to_dict() for p in self.paragraphs],
        }
        if self.skip_styles is not None:
            d['skip_styles'] = self.skip_styles
        if self.body_styles is not None:
            d['body_styles'] = self.body_styles
        return d

    def to_json(self, path: str) -> None:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> 'ExtractionIndex':
        return cls(
            source_docx=d.get('source_docx', ''),
            paragraphs=[ParagraphRecord.from_dict(p) for p in d.get('paragraphs', [])],
            skip_styles=d.get('skip_styles'),
            body_styles=d.get('body_styles'),
        )

    @classmethod
    def from_json(cls, path: str) -> 'ExtractionIndex':
        with open(path, 'r', encoding='utf-8') as f:
            d = json.load(f)
        return cls.from_dict(d)

    def validate_against_cleaned(self, cleaned_paragraphs: list[str]) -> Optional[str]:
        """Validate that cleaned text has the expected number of paragraphs.
        Returns error message or None if valid."""
        expected = self.paragraph_count
        actual = len(cleaned_paragraphs)
        if expected != actual:
            return (
                f"Paragraph count mismatch: index has {expected} body paragraphs, "
                f"but cleaned text has {actual} paragraphs. "
                f"The cleaning pipeline must preserve paragraph structure "
                f"(same number of non-empty body paragraphs)."
            )
        return None
