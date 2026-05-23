"""Generate synthetic test data for the AIGC reduction project.

Creates:
  tests/test_source.docx        — minimal thesis-style DOCX
  tests/test_aigc_early.docx    — PaperPass-style AIGC report (version 1)
  tests/test_aigc_later.docx    — PaperPass-style AIGC report (version 2)
  tests/test_uid_body.txt       — gold-standard UID-marked text
  tests/test_uid_early.txt      — UID-marked text version 1 (AI rewrite)
  tests/test_uid_later.txt      — UID-marked text version 2 (AI rewrite, with orphan)
  tests/test_early_annotated.txt — AIGC-annotated version 1
  tests/test_later_annotated.txt — AIGC-annotated version 2

All text is synthetic Chinese content about a neutral topic:
"城市公共交通流量预测模型研究" (Urban Public Transport Flow Prediction)
"""
import zipfile, os, sys
from lxml import etree
from pathlib import Path

# Add parent to path for importing project modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'

TEST_DIR = Path(__file__).resolve().parent.parent / 'tests'

# ── OOXML helpers ─────────────────────────────────────────────────────────────

def _make_document_xml(body_children):
    """Wrap body children in a minimal w:document."""
    doc_ns = f'{{{W}}}document'
    body_ns = f'{{{W}}}body'
    doc = etree.Element(doc_ns, nsmap={'w': W, 'r': R, 'm':
        'http://schemas.openxmlformats.org/officeDocument/2006/math'})
    body = etree.SubElement(doc, body_ns)
    for child in body_children:
        body.append(child)
    return etree.tostring(doc, xml_declaration=True, encoding='UTF-8',
                          standalone=True)


def _make_p(style=None):
    """Create a w:p element, optionally with w:pStyle."""
    p = etree.Element(f'{{{W}}}p')
    if style:
        pPr = etree.SubElement(p, f'{{{W}}}pPr')
        pStyle = etree.SubElement(pPr, f'{{{W}}}pStyle')
        pStyle.set(f'{{{W}}}val', style)
    return p


def _make_r(text, shd_fill=None, color_val=None, vert_align=None):
    """Create a w:r element with optional formatting."""
    r = etree.Element(f'{{{W}}}r')
    rPr = etree.SubElement(r, f'{{{W}}}rPr')
    if shd_fill:
        shd = etree.SubElement(rPr, f'{{{W}}}shd')
        shd.set(f'{{{W}}}fill', shd_fill)
        shd.set(f'{{{W}}}val', 'clear')
    if color_val:
        color = etree.SubElement(rPr, f'{{{W}}}color')
        color.set(f'{{{W}}}val', color_val)
    if vert_align:
        va = etree.SubElement(rPr, f'{{{W}}}vertAlign')
        va.set(f'{{{W}}}val', vert_align)
    t = etree.SubElement(r, f'{{{W}}}t')
    t.text = text
    return r


def _write_docx(output_path, document_xml_bytes):
    """Write a minimal valid DOCX containing the given document.xml."""
    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>'''
    rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''
    word_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'''

    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', rels)
        zf.writestr('word/document.xml', document_xml_bytes)
        zf.writestr('word/_rels/document.xml.rels', word_rels)


# ── Test DOCX: source (thesis-style) ──────────────────────────────────────────

def generate_test_source():
    """Minimal thesis-style DOCX for docx_framework testing."""
    children = []

    # Heading 1 — should be skipped (w:pStyle="2")
    p_title = _make_p(style='2')
    p_title.append(_make_r('城市公共交通流量预测模型研究'))
    children.append(p_title)

    # Body paragraph 1 (w:pStyle="25")
    p1 = _make_p(style='25')
    p1.append(_make_r('随着城市化进程的不断推进，公共交通系统面临着日益严峻的挑战。'))
    p1.append(_make_r('准确预测交通流量对于优化线路调度和缓解拥堵具有重要意义。'))
    children.append(p1)

    # Body paragraph 2 — with superscript citation [1]
    p2 = _make_p(style='25')
    p2.append(_make_r('近年来，深度学习技术在交通预测领域得到了广泛应用'))
    p2.append(_make_r('[1]', vert_align='superscript'))
    p2.append(_make_r('。循环神经网络和Transformer架构被用于捕捉时空依赖关系。'))
    children.append(p2)

    # Body paragraph 3
    p3 = _make_p(style='25')
    p3.append(_make_r('本文提出一种融合多源数据的混合模型，在三个真实数据集上'))
    p3.append(_make_r('取得了优于基线方法5%-8%的性能提升。'))
    children.append(p3)

    doc_bytes = _make_document_xml(children)
    _write_docx(str(TEST_DIR / 'test_source.docx'), doc_bytes)
    print('Created: test_source.docx')


# ── Test DOCX: PaperPass-style AIGC reports ───────────────────────────────────

def generate_test_aigc():
    """Generate two PaperPass-style AIGC detection report DOCXs."""

    for version, label in [('early', '早期'), ('later', '后期')]:
        children = []

        # Header paragraph
        p_header = _make_p()
        p_header.append(_make_r(f'PaperPass AIGC检测报告（{label}版本）'))
        p_header.append(_make_r(' 报告编号: TEST-2024-0001'))
        children.append(p_header)

        # Header paragraph 2
        p_header2 = _make_p()
        p_header2.append(_make_r('AIGC总体疑似度: 28.5%  提交时间: 2024-01-15'))
        children.append(p_header2)

        # Body start marker paragraph
        p_start = _make_p()
        p_start.append(_make_r('本研究旨在探讨城市公共交通流量的智能预测方法，'))
        p_start.append(_make_r('通过融合多源异构数据提升模型性能。'))
        children.append(p_start)

        # HIGH paragraph (FE9898)
        p_high = _make_p()
        p_high.append(_make_r('深度学习模型通过多层神经网络自动提取交通数据中的', shd_fill='FE9898'))
        p_high.append(_make_r('时空特征，能够捕捉复杂的非线性依赖关系。', shd_fill='FE9898'))
        children.append(p_high)

        # MEDIUM paragraph (FEC790) - mixed with LIGHT
        p_med = _make_p()
        p_med.append(_make_r('图卷积网络', shd_fill='FEC790'))
        p_med.append(_make_r('可以有效建模路网拓扑结构，'))
        p_med.append(_make_r('将空间相关性', shd_fill='CDC7F3'))
        p_med.append(_make_r('融入预测框架中。'))
        children.append(p_med)

        # LIGHT paragraph (CDC7F3)
        p_light = _make_p()
        p_light.append(_make_r('注意力机制使模型能够', shd_fill='CDC7F3'))
        p_light.append(_make_r('动态关注不同时间步长的重要性，'))
        p_light.append(_make_r('从而提升长期预测的准确性。'))
        children.append(p_light)

        # LOW paragraph (no fill — black text)
        if version == 'early':
            p_low = _make_p()
            p_low.append(_make_r('实验结果表明，所提出的模型在高峰时段的预测误差'))
            p_low.append(_make_r('降低了12.3%，计算效率提升了3倍。'))
        else:
            p_low = _make_p()
            p_low.append(_make_r('实验数据显示，该模型在高峰时段的预测准确率'))
            p_low.append(_make_r('提高了约15%，同时保持了较低的计算开销。'))
        children.append(p_low)

        # Ghost paragraph (white text — should be skipped)
        p_ghost = _make_p()
        p_ghost.append(_make_r('模型在高峰时段的预测误差降低了12.3%', color_val='FFFFFF'))
        p_ghost.append(_make_r('AI 35%', color_val='FFFFFF'))
        children.append(p_ghost)

        # AI% marker paragraph (should be skipped)
        p_ai = _make_p()
        p_ai.append(_make_r('AI 35%'))
        children.append(p_ai)

        # NOT_DETECTED paragraph (gray text)
        p_nd = _make_p()
        p_nd.append(_make_r('The experimental results demonstrate', color_val='AFAFAF'))
        p_nd.append(_make_r(' significant improvements over baselines.', color_val='AFAFAF'))
        children.append(p_nd)

        # Another LOW paragraph — varied between versions
        if version == 'early':
            p_extra = _make_p()
            p_extra.append(_make_r('综上所述，多源数据融合策略对于'))
            p_extra.append(_make_r('提高城市交通流量预测精度具有重要价值。'))
        else:
            p_extra = _make_p()
            p_extra.append(_make_r('综合来看，融合多源异构数据的深度学习框架'))
            p_extra.append(_make_r('为城市交通管理提供了新的技术路径。'))
        children.append(p_extra)

        doc_bytes = _make_document_xml(children)
        output_name = f'test_aigc_{version}.docx'
        _write_docx(str(TEST_DIR / output_name), doc_bytes)
        print(f'Created: {output_name}')


# ── UID-marked text files ─────────────────────────────────────────────────────

def generate_test_uid_files():
    """Generate gold standard and AI-rewritten UID text files."""

    # Gold standard body text
    body_lines = [
        '§P0R0§随着城市化进程的不断推进，公共交通系统面临着日益严峻的挑战。'
        '§P0R1§准确预测交通流量对于优化线路调度和缓解拥堵具有重要意义。',

        '§P1R0§近年来，深度学习技术在交通预测领域得到了广泛应用。'
        '§P1R1§循环神经网络和Transformer架构被用于捕捉时空依赖关系。',

        '§P2R0§本文提出一种融合多源数据的混合模型，在三个真实数据集上'
        '§P2R1§取得了优于基线方法5%-8%的性能提升。',
    ]
    body_text = '\n\n'.join(body_lines) + '\n'

    # Early version — slightly different wording
    early_lines = [
        '§P0R0§伴随着城市化步伐的加快，公共交通网络正承受着与日俱增的压力。'
        '§P0R1§精准预测交通流量对优化发车间隔和缓解道路拥堵至关重要。',

        '§P1R0§近些年来，深度学习技术在交通流预测方面获得了广泛运用。'
        '§P1R1§循环神经网络及Transformer架构被用来捕获时空关联特性。',

        '§P2R0§本研究给出了一种整合多源数据的综合模型，通过在三个真实场景'
        '§P2R1§的数据集上验证，性能超出基线方法5至8个百分点。',
    ]
    early_text = '\n\n'.join(early_lines) + '\n'

    # Later version — different wording, with one orphan marker
    later_lines = [
        '§P0R0§随着城市化水平不断提升，公交体系面临着越来越复杂的管理难题。'
        '▣R1▣对交通流量进行准确预估对于改善运营调度和减缓交通堵塞意义重大。',

        '§P1R0§最近几年，深度学习方法在交通预测任务中得到了大规模应用。'
        '§P1R1§RNN和Transformer等模型被用于挖掘交通数据中的时空模式。',

        '§P2R0§文章提出了一个融合多种数据来源的混合架构，经三个实际数据集'
        '§P2R1§测试，比对照方法提高了约5%-8%的预测精度。',
    ]
    later_text = '\n\n'.join(later_lines) + '\n'

    with open(TEST_DIR / 'test_uid_body.txt', 'w', encoding='utf-8') as f:
        f.write(body_text)
    with open(TEST_DIR / 'test_uid_early.txt', 'w', encoding='utf-8') as f:
        f.write(early_text)
    with open(TEST_DIR / 'test_uid_later.txt', 'w', encoding='utf-8') as f:
        f.write(later_text)

    print('Created: test_uid_body.txt, test_uid_early.txt, test_uid_later.txt')
    return body_text, early_text, later_text


# ── AIGC-annotated text files ─────────────────────────────────────────────────

def generate_test_annotated():
    """Generate annotated text for testing merge_aigc.py."""

    early_annotated = [
        '[HIGH] §P0R0§伴随着城市化步伐的加快，公共交通网络正承受着与日俱增的压力。'
        '§P0R1§精准预测交通流量对优化发车间隔和缓解道路拥堵至关重要。',

        '[MEDIUM] §P1R0§近些年来，深度学习技术在交通流预测方面获得了广泛运用。'
        '§P1R1§循环神经网络及Transformer架构被用来捕获时空关联特性。',

        '[LOW] §P2R0§本研究给出了一种整合多源数据的综合模型，通过在三个真实场景'
        '§P2R1§的数据集上验证，性能超出基线方法5至8个百分点。',
    ]

    later_annotated = [
        '[LOW] §P0R0§随着城市化水平不断提升，公交体系面临着越来越复杂的管理难题。'
        '§P0R1§对交通流量进行准确预估对于改善运营调度和减缓交通堵塞意义重大。',

        '[MEDIUM] §P1R0§最近几年，深度学习方法在交通预测任务中得到了大规模应用。'
        '§P1R1§RNN和Transformer等模型被用于挖掘交通数据中的时空模式。',

        '[LOW] §P2R0§文章提出了一个融合多种数据来源的混合架构，经三个实际数据集'
        '§P2R1§测试，比对照方法提高了约5%-8%的预测精度。',
    ]

    with open(TEST_DIR / 'test_early_annotated.txt', 'w', encoding='utf-8') as f:
        f.write('\n\n'.join(early_annotated) + '\n')
    with open(TEST_DIR / 'test_later_annotated.txt', 'w', encoding='utf-8') as f:
        f.write('\n\n'.join(later_annotated) + '\n')

    print('Created: test_early_annotated.txt, test_later_annotated.txt')
    print('  Early: P0 line = HIGH, P1 = MEDIUM, P2 = LOW')
    print('  Later: P0 line = LOW (replaces early HIGH), P1 = MEDIUM (kept), P2 = LOW')


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    os.makedirs(TEST_DIR, exist_ok=True)
    print('=== Generating test data ===\n')

    generate_test_source()
    generate_test_aigc()
    generate_test_uid_files()
    generate_test_annotated()

    print(f'\nAll test files generated in: {TEST_DIR}')


if __name__ == '__main__':
    main()
