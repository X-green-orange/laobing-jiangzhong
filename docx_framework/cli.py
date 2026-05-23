"""Command-line interface for the DOCX text replacement framework.

Usage:
    python -m docx_framework extract <docx> --txt <output.txt> [--json <index.json>] [--include-tables]
    python -m docx_framework replace <docx> <cleaned.txt> <index.json> --output <output.docx>
    python -m docx_framework pipeline <docx> --cleaner <command> --output <output.docx>
    python -m docx_framework roundtrip <docx>  # Validate roundtrip integrity
"""

import argparse
import sys
from pathlib import Path

from .pipeline import (
    run_extraction, run_replacement, run_external_pipeline, run_full_pipeline,
)
from .replacer import validate_roundtrip
from .extractor import build_extraction_index
from .docx_io import read_docx


def _parse_style_arg(style_str: str | None) -> frozenset | None:
    """Parse comma-separated style IDs into a frozenset."""
    if not style_str:
        return None
    return frozenset(s.strip() for s in style_str.split(',') if s.strip())


def cmd_extract(args: argparse.Namespace) -> int:
    """Extract body text from DOCX."""
    json_path = args.json or args.txt.replace('.txt', '_index.json')
    index = run_extraction(
        args.docx,
        args.txt,
        json_path,
        include_tables=args.include_tables,
        skip_styles=_parse_style_arg(args.skip_styles),
        body_styles=_parse_style_arg(args.body_styles),
        verbose=not args.quiet,
    )
    return 0


def cmd_replace(args: argparse.Namespace) -> int:
    """Apply cleaned text back to DOCX."""
    modified = run_replacement(
        args.docx,
        args.cleaned_txt,
        args.index,
        args.output,
        include_tables=args.include_tables,
        verbose=not args.quiet,
    )
    if not args.quiet:
        print(f"Modified {modified} text runs.")
    return 0


def cmd_pipeline(args: argparse.Namespace) -> int:
    """Run full pipeline with external cleaner."""
    index = run_external_pipeline(
        args.docx,
        args.output,
        args.cleaner,
        include_tables=args.include_tables,
        skip_styles=_parse_style_arg(args.skip_styles),
        body_styles=_parse_style_arg(args.body_styles),
        verbose=not args.quiet,
    )
    return 0


def cmd_roundtrip(args: argparse.Namespace) -> int:
    """Validate extraction → reinsertion integrity."""
    print(f"Reading: {args.docx}")
    document_root = read_docx(args.docx)
    index = build_extraction_index(document_root, include_tables=args.include_tables,
                                   skip_styles=_parse_style_arg(args.skip_styles),
                                   body_styles=_parse_style_arg(args.body_styles))

    from .extractor import summary
    print(summary(index))

    print("\nRunning roundtrip validation (extract → reinsert unchanged)...")
    errors = validate_roundtrip(args.docx, index)

    if errors:
        print(f"\nFAILED: {len(errors)} differences found:")
        for err in errors[:20]:
            print(f"  {err}")
        if len(errors) > 20:
            print(f"  ... and {len(errors) - 20} more")
        return 1
    else:
        print("\nPASSED: Roundtrip is clean. All text can be extracted and reinserted without loss.")
        return 0


def cmd_info(args: argparse.Namespace) -> int:
    """Print document structure info."""
    from .docx_io import read_styles
    from .extractor import summary
    from .xml_utils import get_paragraph_style, W, M

    print(f"Document: {args.docx}")
    document_root = read_docx(args.docx)

    # Count elements
    body = document_root.find(f'{W}body')
    if body is None:
        print("ERROR: No body element found.")
        return 1

    p_count = 0
    table_count = 0
    superscript_count = 0
    math_count = 0
    style_counts = {}

    for child in body:
        tag_local = child.tag.split('}')[-1] if '}' in child.tag else child.tag
        if tag_local == 'p':
            p_count += 1
            style = get_paragraph_style(child)
            style_counts[style] = style_counts.get(style, 0) + 1

            for sub in child:
                sub_tag = sub.tag.split('}')[-1] if '}' in sub.tag else sub.tag
                if sub_tag == 'r':
                    rpr = sub.find(f'{W}rPr')
                    if rpr is not None:
                        va = rpr.find(f'{W}vertAlign')
                        if va is not None and va.get(f'{W}val') == 'superscript':
                            superscript_count += 1
                elif sub_tag in ('oMath', 'oMathPara'):
                    math_count += 1

        elif tag_local == 'tbl':
            table_count += 1

    print(f"\nParagraphs: {p_count}")
    print(f"Tables: {table_count}")
    print(f"Superscript runs: {superscript_count}")
    print(f"Math (OMML) elements: {math_count}")
    print(f"\nStyle distribution (top 15):")
    for style, cnt in sorted(style_counts.items(), key=lambda x: -x[1])[:15]:
        print(f"  pStyle={style!r}: {cnt} paragraphs")

    # Build index for more detail
    index = build_extraction_index(document_root)
    print(f"\n{summary(index)}")

    # Styles
    styles = read_styles(args.docx)
    if styles:
        print(f"\nStyle definitions: {len(styles)}")
        for sid, name in sorted(styles.items()):
            if sid in style_counts:
                print(f"  [{sid}] {name} ({style_counts.get(sid, 0)} paragraphs)")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='DOCX Text Extraction and Replacement Framework',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest='command', help='Commands')

    # ── shared style flags ─────────────────────────────────────────────────
    def _add_style_flags(p):
        p.add_argument('--skip-styles', default=None,
                       help='Comma-separated pStyle values to skip (overrides defaults)')
        p.add_argument('--body-styles', default=None,
                       help='Comma-separated pStyle values to extract (overrides defaults)')

    # ── extract ────────────────────────────────────────────────────────────
    p_ext = sub.add_parser('extract', help='Extract body text from DOCX')
    p_ext.add_argument('docx', help='Input DOCX file')
    p_ext.add_argument('--txt', required=True, help='Output text file')
    p_ext.add_argument('--json', default=None, help='Output index JSON (auto if omitted)')
    p_ext.add_argument('--include-tables', action='store_true', help='Include table content')
    p_ext.add_argument('--quiet', '-q', action='store_true', help='Suppress progress output')
    _add_style_flags(p_ext)

    # ── replace ────────────────────────────────────────────────────────────
    p_rep = sub.add_parser('replace', help='Apply cleaned text back to DOCX')
    p_rep.add_argument('docx', help='Original DOCX file')
    p_rep.add_argument('cleaned_txt', help='Cleaned text file')
    p_rep.add_argument('index', help='Index JSON from extraction')
    p_rep.add_argument('--output', '-o', required=True, help='Output DOCX file')
    p_rep.add_argument('--include-tables', action='store_true', help='Include table content')
    p_rep.add_argument('--quiet', '-q', action='store_true', help='Suppress progress output')

    # ── pipeline ───────────────────────────────────────────────────────────
    p_pipe = sub.add_parser('pipeline', help='Run full extraction → cleaning → replacement')
    p_pipe.add_argument('docx', help='Input DOCX file')
    p_pipe.add_argument('--cleaner', '-c', required=True,
                        help='Shell command for cleaning (reads stdin, writes stdout)')
    p_pipe.add_argument('--output', '-o', required=True, help='Output DOCX file')
    p_pipe.add_argument('--include-tables', action='store_true', help='Include table content')
    p_pipe.add_argument('--quiet', '-q', action='store_true', help='Suppress progress output')
    _add_style_flags(p_pipe)

    # ── roundtrip ──────────────────────────────────────────────────────────
    p_rt = sub.add_parser('roundtrip', help='Validate roundtrip integrity')
    p_rt.add_argument('docx', help='Input DOCX file')
    p_rt.add_argument('--include-tables', action='store_true', help='Include table content')
    _add_style_flags(p_rt)

    # ── info ───────────────────────────────────────────────────────────────
    p_info = sub.add_parser('info', help='Show document structure information')
    p_info.add_argument('docx', help='Input DOCX file')

    args = parser.parse_args(argv)

    if args.command == 'extract':
        return cmd_extract(args)
    elif args.command == 'replace':
        return cmd_replace(args)
    elif args.command == 'pipeline':
        return cmd_pipeline(args)
    elif args.command == 'roundtrip':
        return cmd_roundtrip(args)
    elif args.command == 'info':
        return cmd_info(args)
    else:
        parser.print_help()
        return 1


if __name__ == '__main__':
    sys.exit(main())
