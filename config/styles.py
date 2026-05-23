"""DOCX paragraph style classification rules.

These w:pStyle values are used to decide which paragraphs to extract
body text from and which to skip. The default values match a common
Chinese university thesis template. Override per-document via CLI flags
or by passing skip_styles/body_styles parameters.
"""

# w:pStyle values to skip (never extract body text from these)
DEFAULT_SKIP_STYLES = frozenset({
    '2',    # heading 1
    '3',    # heading 2
    '4',    # heading 3
    '6',    # heading 5 / figure caption
    '8',    # heading 7 / front matter
    '9',    # heading 8 / bibliography entries
    '14',   # toc 1
    '15',   # toc 2
    '16',   # toc 3
    '18',   # body text front matter (declarations)
})

# Known body text styles that should be extracted
DEFAULT_BODY_STYLES = frozenset({
    '25',   # body text main
    '27',   # compact / table text
    '28',   # table content
})

# Human-readable labels for CLI info display
STYLE_LABELS = {
    '2':  'heading_1',
    '3':  'heading_2',
    '4':  'heading_3',
    '6':  'heading_5_or_caption',
    '8':  'heading_7_or_front',
    '9':  'heading_8_or_bibliography',
    '14': 'toc_2',
    '15': 'toc_1',
    '16': 'toc_3',
    '18': 'body_text_front_matter',
    '25': 'body_text_main',
    '27': 'compact_or_table',
    '28': 'table_content',
}
