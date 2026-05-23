"""Compare UID markers between multiple text files.

Reports marker overlap, orphans, missing markers, and extra markers.

Usage:
    python scripts/compare_markers.py \\
        --gold data/body_gold.txt \\
        --file-a data/output_earlyer.txt \\
        --file-b data/output_later.txt \\
        --output compare_report.txt
"""
import re, sys, argparse


MARKER_RE = re.compile(r'§P(\d+)R(\d+)§|▣R(\d+)▣')


def extract_markers(filepath):
    """Extract all markers from a file, returning (list, text)."""
    with open(filepath, 'r', encoding='utf-8') as f:
        text = f.read()
    markers = []
    for m in MARKER_RE.finditer(text):
        if m.group(1):
            markers.append((int(m.group(1)), int(m.group(2)), 'ok', m.start()))
        else:
            markers.append((None, int(m.group(3)), 'orphan', m.start()))
    return markers, text


def marker_set_from_markers(markers):
    """Return set of valid (para, run) tuples."""
    return {(p, r) for p, r, t, _ in markers if t == 'ok'}


def main():
    parser = argparse.ArgumentParser(
        description='Compare UID markers between text files')
    parser.add_argument('--gold', required=True,
                        help='Gold-standard reference file')
    parser.add_argument('--file-a', required=True,
                        help='First file to compare')
    parser.add_argument('--file-b', required=True,
                        help='Second file to compare')
    parser.add_argument('--output', '-o', default=None,
                        help='Output report file (stdout if omitted)')
    args = parser.parse_args()

    gold_m, gold_text = extract_markers(args.gold)
    a_m, a_text = extract_markers(args.file_a)
    b_m, b_text = extract_markers(args.file_b)

    gold_set = marker_set_from_markers(gold_m)
    a_set = marker_set_from_markers(a_m)
    b_set = marker_set_from_markers(b_m)

    a_orphans = [(r, pos) for p, r, t, pos in a_m if t == 'orphan']
    b_orphans = [(r, pos) for p, r, t, pos in b_m if t == 'orphan']

    lines = []
    lines.append(f'Gold ({args.gold}): {len(gold_m)} markers, {len(gold_set)} unique')
    lines.append(f'File A ({args.file_a}): {len(a_m)} markers, {len(a_set)} unique, '
                 f'{len(a_orphans)} orphans')
    lines.append(f'File B ({args.file_b}): {len(b_m)} markers, {len(b_set)} unique, '
                 f'{len(b_orphans)} orphans')

    # Orphan details
    for label, orphans, text in [('A', a_orphans, a_text), ('B', b_orphans, b_text)]:
        if orphans:
            lines.append(f'\n=== File {label} orphan markers ===')
            for r, pos in orphans:
                ctx = text[max(0, pos-40):pos+60]
                lines.append(f'  ▣R{r}▣ at pos {pos}: ...{repr(ctx)}...')

    # Missing from gold
    for label, fset in [('A', a_set), ('B', b_set)]:
        missing = gold_set - fset
        lines.append(f'\n=== Missing from File {label} ({len(missing)}) ===')
        for p, r in sorted(missing):
            lines.append(f'  §P{p}R{r}§')

    # Extra not in gold
    for label, fset in [('A', a_set), ('B', b_set)]:
        extra = fset - gold_set
        lines.append(f'\n=== Extra in File {label} ({len(extra)}) ===')
        for p, r in sorted(extra):
            lines.append(f'  §P{p}R{r}§')

    # Cross comparison
    common = a_set & b_set
    only_a = a_set - b_set
    only_b = b_set - a_set
    lines.append(f'\n=== File A vs B ===')
    lines.append(f'Common: {len(common)}')
    lines.append(f'Only in A: {len(only_a)}')
    lines.append(f'Only in B: {len(only_b)}')

    report = '\n'.join(lines)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(report + '\n')
        print(f'Report written to: {args.output}')
    else:
        print(report)

    return 0


if __name__ == '__main__':
    sys.exit(main())
