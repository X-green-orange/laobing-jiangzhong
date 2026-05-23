"""Detect and fix broken UID markers in AI-rewritten text.

Scans for orphan markers and compares against a gold-standard
reference to identify missing or extra markers.

Usage:
    python scripts/fix_uids.py --gold data/body_gold.txt \\
        --target data/output_earlyer.txt --output data/fixed.txt
"""
import re, sys, os, argparse
from collections import Counter


MARKER_RE = re.compile(r'§P(\d+)R(\d+)§')
ORPHAN_RE = re.compile(r'▣R(\d+)▣')


def extract_markers(text):
    """Extract (para, run, type, pos) from text. type is 'ok' or 'orphan'."""
    markers = []
    for m in MARKER_RE.finditer(text):
        markers.append((int(m.group(1)), int(m.group(2)), 'ok', m.start()))
    for m in ORPHAN_RE.finditer(text):
        markers.append((None, int(m.group(1)), 'orphan', m.start()))
    return sorted(markers, key=lambda x: x[3])


def marker_set(text):
    """Return set of valid (para, run) tuples."""
    return {(int(m.group(1)), int(m.group(2))) for m in MARKER_RE.finditer(text)}


def find_orphans(text):
    """Find all orphan markers with context."""
    orphans = []
    for m in ORPHAN_RE.finditer(text):
        ctx_start = max(0, m.start() - 60)
        ctx_end = min(len(text), m.end() + 60)
        orphans.append({
            'run': int(m.group(1)),
            'pos': m.start(),
            'context': text[ctx_start:ctx_end],
        })
    return orphans


def infer_para_from_context(text, orphan_pos):
    """Try to infer paragraph number from nearest preceding marker."""
    prev_markers = list(MARKER_RE.finditer(text[:orphan_pos]))
    if prev_markers:
        last = prev_markers[-1]
        return int(last.group(1))
    return None


def main():
    parser = argparse.ArgumentParser(
        description='Detect and fix broken UID markers')
    parser.add_argument('--gold', required=True,
                        help='Gold-standard reference text with correct markers')
    parser.add_argument('--target', required=True,
                        help='Target text to fix')
    parser.add_argument('--output', '-o', required=True,
                        help='Output fixed text file')
    parser.add_argument('--report-only', action='store_true',
                        help='Only report issues, do not attempt fixes')
    parser.add_argument('--quiet', '-q', action='store_true',
                        help='Suppress progress output')
    args = parser.parse_args()

    with open(args.gold, 'r', encoding='utf-8') as f:
        gold_text = f.read()
    with open(args.target, 'r', encoding='utf-8') as f:
        target_text = f.read()

    gold_set = marker_set(gold_text)
    target_set = marker_set(target_text)
    orphans = find_orphans(target_text)

    if not args.quiet:
        print(f'Gold:   {len(gold_set)} markers')
        print(f'Target: {len(target_set)} valid markers, {len(orphans)} orphans')

    # Report
    missing = gold_set - target_set
    extra = target_set - gold_set

    if not args.quiet:
        if missing:
            print(f'\nMissing from target ({len(missing)}):')
            for p, r in sorted(missing)[:10]:
                print(f'  §P{p}R{r}§')
            if len(missing) > 10:
                print(f'  ... and {len(missing) - 10} more')

        if extra:
            print(f'\nExtra in target ({len(extra)}):')
            for p, r in sorted(extra)[:10]:
                print(f'  §P{p}R{r}§')
            if len(extra) > 10:
                print(f'  ... and {len(extra) - 10} more')

        if orphans:
            print(f'\nOrphan markers ({len(orphans)}):')
            for o in orphans[:5]:
                inferred_para = infer_para_from_context(target_text, o['pos'])
                print(f'  [orphan] R{o["run"]} at pos {o["pos"]} '
                      f'(inferred para: P{inferred_para})')
                ctx = o['context'][:80].encode('utf-8', errors='replace')
                print(f'    context: ...{ctx}...')

    # Attempt fixes
    if not args.report_only and orphans:
        fixed_text = target_text
        fix_count = 0
        for o in reversed(orphans):  # reverse to preserve positions
            para = infer_para_from_context(fixed_text, o['pos'])
            if para is not None:
                replacement = f'§P{para}R{o["run"]}§'
                fixed_text = (fixed_text[:o['pos']] + replacement +
                              fixed_text[o['pos'] + len(f'▣R{o["run"]}▣'):])
                fix_count += 1
                if not args.quiet:
                    print(f'  Fixed: [orphan]R{o["run"]} -> {replacement}')

        if fix_count > 0:
            if not args.quiet:
                print(f'\nFixed {fix_count}/{len(orphans)} orphans')

    with open(args.output, 'w', encoding='utf-8') as f:
        f.write(fixed_text if not args.report_only and orphans else target_text)

    if not args.quiet:
        print(f'Output: {args.output}')

    # Return non-zero if issues remain
    if missing or (orphans and args.report_only):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
