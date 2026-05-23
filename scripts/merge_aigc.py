"""Merge lower-AIGC text from later into early, preserving line structure.

Uses UID markers to align corresponding lines between versions.
For each line, if later's AIGC level is lower than early's, use later's text.

Usage:
    python scripts/merge_aigc.py \\
        --early data/output/early_annotated.txt \\
        --later data/output/later_annotated.txt \\
        --output data/output/merged.txt
"""
import re, sys, os, argparse
from collections import defaultdict, Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import LEVEL_ORDER


def parse_annotated_lines(filepath):
    """Parse annotated .txt into list of (level, content) per line."""
    lines = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\n')
            if not line.strip():
                lines.append(('EMPTY', ''))
                continue
            m = re.match(r'^\[(\w+)\]\s*(.*)', line)
            if m:
                lines.append((m.group(1), m.group(2)))
            else:
                lines.append(('LOW', line))
    return lines


def extract_uids(line_text):
    """Extract sorted list of (para, run) UID tuples from text."""
    return [(int(p), int(r)) for p, r in re.findall(r'§P(\d+)R(\d+)§', line_text)]


def merge_by_lines(early_lines, later_lines):
    """Merge: for each early line, find best matching later line by UID overlap."""

    later_by_uid = {}
    for idx, (level, content) in enumerate(later_lines):
        if level == 'EMPTY':
            continue
        for uid in extract_uids(content):
            if uid not in later_by_uid:
                later_by_uid[uid] = []
            later_by_uid[uid].append(idx)

    merged = []
    stats = {
        'kept_early': 0,
        'replaced_later': 0,
        'empty_lines': 0,
        'level_improvements': Counter(),
    }

    for early_idx, (early_level, early_content) in enumerate(early_lines):
        if early_level == 'EMPTY':
            merged.append('')
            stats['empty_lines'] += 1
            continue

        early_uids = extract_uids(early_content)
        if not early_uids:
            merged.append(f'[{early_level}] {early_content}')
            stats['kept_early'] += 1
            continue

        later_votes = Counter()
        for uid in early_uids:
            if uid in later_by_uid:
                for later_idx in later_by_uid[uid]:
                    later_votes[later_idx] += 1

        if not later_votes:
            merged.append(f'[{early_level}] {early_content}')
            stats['kept_early'] += 1
            continue

        best_later_idx = later_votes.most_common(1)[0][0]
        later_level, later_content = later_lines[best_later_idx]

        early_rank = LEVEL_ORDER.get(early_level, 0)
        later_rank = LEVEL_ORDER.get(later_level, 0)

        if later_rank < early_rank:
            merged.append(f'[{later_level}] {later_content}')
            stats['replaced_later'] += 1
            stats['level_improvements'][f'{early_level}->{later_level}'] += 1
        else:
            merged.append(f'[{early_level}] {early_content}')
            stats['kept_early'] += 1

    return merged, stats


def main():
    parser = argparse.ArgumentParser(
        description='Merge two AIGC-annotated texts, keeping lower-AIGC version')
    parser.add_argument('--early', required=True,
                        help='Early version annotated text [LEVEL] ...')
    parser.add_argument('--later', required=True,
                        help='Later version annotated text [LEVEL] ...')
    parser.add_argument('--output', '-o', required=True,
                        help='Output merged text file')
    parser.add_argument('--quiet', '-q', action='store_true',
                        help='Suppress progress output')
    args = parser.parse_args()

    if not args.quiet:
        print('=== AIGC Line-Level Merge ===')

    early_lines = parse_annotated_lines(args.early)
    later_lines = parse_annotated_lines(args.later)

    if not args.quiet:
        n_early = sum(1 for l, _ in early_lines if l != 'EMPTY')
        n_later = sum(1 for l, _ in later_lines if l != 'EMPTY')
        print(f'Early: {len(early_lines)} lines, {n_early} non-empty')
        print(f'Later: {len(later_lines)} lines, {n_later} non-empty')

        early_levels = Counter(l for l, _ in early_lines if l != 'EMPTY')
        later_levels = Counter(l for l, _ in later_lines if l != 'EMPTY')
        print(f'Early levels: {dict(early_levels)}')
        print(f'Later levels: {dict(later_levels)}')

    merged, stats = merge_by_lines(early_lines, later_lines)

    with open(args.output, 'w', encoding='utf-8') as f:
        f.write('\n'.join(merged) + '\n')

    if not args.quiet:
        non_empty = stats['kept_early'] + stats['replaced_later']
        if non_empty > 0:
            print(f'\n=== Results ===')
            print(f'Non-empty lines: {non_empty}')
            print(f'Kept from early: {stats["kept_early"]} '
                  f'({stats["kept_early"]/non_empty*100:.1f}%)')
            print(f'Replaced from later: {stats["replaced_later"]} '
                  f'({stats["replaced_later"]/non_empty*100:.1f}%)')
            if stats['level_improvements']:
                print(f'Level improvements:')
                for imp, count in stats['level_improvements'].most_common():
                    print(f'  {imp}: {count} lines')
            # Output level distribution
            merged_levels = Counter()
            for line in merged:
                m = re.match(r'^\[(\w+)\]', line)
                if m:
                    merged_levels[m.group(1)] += 1
            print(f'Merged levels: {dict(merged_levels)}')

        print(f'\nOutput: {args.output}')

    return 0


if __name__ == '__main__':
    sys.exit(main())
