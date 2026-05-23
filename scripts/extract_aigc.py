"""Extract AIGC-annotated text from PaperPass DOCX reports.

Extracts per-run AIGC suspicion levels from a PaperPass AIGC detection
report DOCX and maps them onto a UID-marked text file via character-level
alignment (difflib.SequenceMatcher).

Usage:
    python scripts/extract_aigc.py \\
        --docx data/input/report.docx \\
        --uid data/input/text_with_uids.txt \\
        --output data/output/annotated.txt \\
        --body-start-markers "第一章" "引言"
"""
import zipfile, re, sys, os, argparse
from lxml import etree
from collections import defaultdict, Counter
import difflib

# Add project root to path for config imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.paperpass import (
    SHD_TO_LEVEL, NOT_DETECTED_COLOR, GHOST_TEXT_COLOR,
    ARTIFACT_CHARS, HEADER_MARKERS, AI_MARKER_RE,
)
from config.settings import LEVEL_ORDER

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def is_ai_marker_para(runs):
    full = ''.join(t for _, _, t in runs)
    return bool(re.match(AI_MARKER_RE, full))


def is_header_text(full_text):
    signals = sum(1 for m in HEADER_MARKERS if m in full_text)
    return signals >= 2


def extract_body_runs(docx_path, body_start_markers=None):
    """Extract body text runs with per-run AIGC levels."""
    if body_start_markers is None:
        body_start_markers = []

    with zipfile.ZipFile(docx_path) as z:
        xml_str = z.read('word/document.xml')
    tree = etree.fromstring(xml_str)

    header_ended = False
    body_started = False
    all_runs = []

    for wp in tree.iter(f'{{{W}}}p'):
        runs = []
        for wr in wp.iter(f'{{{W}}}r'):
            rPr = wr.find(f'{{{W}}}rPr')
            shd_fill = None
            color_val = None
            if rPr is not None:
                shd = rPr.find(f'{{{W}}}shd')
                if shd is not None:
                    fill = shd.get(f'{{{W}}}fill', '')
                    if fill and fill != 'auto':
                        shd_fill = fill
                color = rPr.find(f'{{{W}}}color')
                if color is not None:
                    color_val = color.get(f'{{{W}}}val', '')

            text_parts = []
            for wt in wr.iter(f'{{{W}}}t'):
                t = wt.text or ''
                text_parts.append(t)
            text = ''.join(text_parts)

            if text:
                runs.append((shd_fill, color_val, text))

        if not runs:
            continue

        full_text = ''.join(t for _, _, t in runs)
        if not full_text.strip():
            if body_started:
                all_runs.append(('LOW', '\n'))
            continue

        # Header detection
        if not header_ended:
            if is_header_text(full_text):
                continue
            if body_start_markers and any(m in full_text for m in body_start_markers):
                header_ended = True
                body_started = True
            elif not body_start_markers:
                # No markers provided — treat everything after header as body
                header_ended = True
                body_started = True
            else:
                continue

        body_started = True

        if is_ai_marker_para(runs):
            continue

        # Skip ghost paragraphs (white text)
        if any(color_val == GHOST_TEXT_COLOR for _, color_val, _ in runs):
            continue

        for shd_fill, color_val, text in runs:
            if shd_fill and shd_fill in SHD_TO_LEVEL:
                level = SHD_TO_LEVEL[shd_fill]
            elif color_val == NOT_DETECTED_COLOR:
                level = 'NOT_DETECTED'
            else:
                level = 'LOW'

            clean = text
            clean = re.sub(r'AI\s*\d+%', '', clean)
            clean = re.sub(r'▣R\d+▣', '', clean)
            for ch in ARTIFACT_CHARS:
                clean = clean.replace(ch, '')

            if clean.strip():
                all_runs.append((level, clean))

        if all_runs and not all_runs[-1][1].endswith('\n'):
            all_runs.append(('LOW', '\n'))

    return all_runs


def annotate_uid_text(uid_path, docx_runs, output_path):
    """Align UID-marked text with DOCX runs using character-level difflib."""
    with open(uid_path, 'r', encoding='utf-8') as f:
        uid_text = f.read()

    docx_chars = []
    docx_levels = []
    for level, text in docx_runs:
        for ch in text:
            docx_chars.append(ch)
            docx_levels.append(level)
    docx_full = ''.join(docx_chars)

    uid_clean = re.sub(r'§P\d+R\d+§', '', uid_text)

    matcher = difflib.SequenceMatcher(None, docx_full, uid_clean)
    blocks = list(matcher.get_matching_blocks())

    uid_to_docx = {}
    for block in blocks:
        if block.size > 0:
            for k in range(block.size):
                uid_to_docx[block.b + k] = block.a + k

    uid_lines = uid_text.split('\n')
    char_pos = 0
    result = []
    stats = defaultdict(int)

    for line in uid_lines:
        clean_line = re.sub(r'§P\d+R\d+§', '', line)
        clean_line = clean_line.strip()

        if not clean_line:
            result.append('')
            char_pos += 1
            continue

        idx = uid_clean.find(clean_line, char_pos)
        if idx == -1:
            idx = uid_clean.find(clean_line, max(0, char_pos - 100))
        if idx >= 0:
            start = idx
            end = idx + len(clean_line)
            char_pos = end + 1
        else:
            result.append(f'[LOW] {line}')
            stats['LOW'] += 1
            continue

        level_counts = Counter()
        matched = 0
        for pos in range(start, min(end, len(uid_clean))):
            if pos in uid_to_docx:
                dpos = uid_to_docx[pos]
                if dpos < len(docx_levels):
                    level_counts[docx_levels[dpos]] += 1
                    matched += 1

        if matched > 0:
            detected = {k: v for k, v in level_counts.items() if k != 'NOT_DETECTED'}
            if detected:
                level = max(detected, key=detected.get)
            else:
                level = 'NOT_DETECTED'
        else:
            level = 'LOW'

        result.append(f'[{level}] {line}')
        stats[level] += 1

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(result))

    return stats


def main():
    parser = argparse.ArgumentParser(
        description='Extract AIGC levels from PaperPass DOCX and annotate UID text')
    parser.add_argument('--docx', required=True,
                        help='PaperPass AIGC detection report DOCX')
    parser.add_argument('--uid', required=True,
                        help='UID-marked text file from AI rewrite')
    parser.add_argument('--output', '-o', required=True,
                        help='Output path for annotated text')
    parser.add_argument('--body-start-markers', nargs='*', default=None,
                        help='Text markers that signal the start of body content '
                             '(e.g., first sentence of your paper)')
    parser.add_argument('--quiet', '-q', action='store_true',
                        help='Suppress progress output')
    args = parser.parse_args()

    if not args.quiet:
        print(f'=== AIGC Extraction ===')
        print(f'DOCX: {args.docx}')
        print(f'UID:  {args.uid}')

    docx_runs = extract_body_runs(args.docx, args.body_start_markers)
    docx_text = ''.join(t for _, t in docx_runs)

    if not args.quiet:
        print(f'Body runs: {len(docx_runs)}, chars: {len(docx_text)}')

        level_dist = Counter()
        for level, text in docx_runs:
            level_dist[level] += len(text)
        total = sum(level_dist.values())
        if total > 0:
            print('Level distribution (chars): ' +
                  ' '.join(f'{l}: {level_dist.get(l,0)/total*100:.1f}%'
                           for l in ['LOW', 'LIGHT', 'MEDIUM', 'HIGH', 'NOT_DETECTED']))

        with open(args.uid, 'r', encoding='utf-8') as f:
            uid_text = f.read()
        uid_clean = re.sub(r'§P\d+R\d+§', '', uid_text)
        ratio = difflib.SequenceMatcher(None, docx_text, uid_clean).ratio()
        print(f'Alignment ratio: {ratio:.4f}')

    stats = annotate_uid_text(args.uid, docx_runs, args.output)

    if not args.quiet:
        total_annotated = sum(stats.values())
        print(f'Output: {total_annotated} annotated lines → {args.output}')
        print(f'  Levels: {dict(stats)}')

    return 0


if __name__ == '__main__':
    sys.exit(main())
