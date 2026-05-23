"""DOCX file I/O: read and write via ZIP manipulation + lxml parsing."""

import io
import zipfile
import shutil
from pathlib import Path
from lxml import etree

from .xml_utils import NSMAP

# DOCX internal paths
_DOCUMENT_XML = 'word/document.xml'
_STYLES_XML = 'word/styles.xml'


def read_docx(docx_path: str) -> etree._Element:
    """
    Extract word/document.xml from a DOCX (ZIP) file and parse as lxml ElementTree.

    Returns the root <w:document> element.
    """
    with zipfile.ZipFile(docx_path, 'r') as zf:
        xml_bytes = zf.read(_DOCUMENT_XML)

    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False)
    tree = etree.fromstring(xml_bytes, parser=parser)
    return tree


def read_styles(docx_path: str) -> dict[str, str]:
    """
    Parse word/styles.xml and return a mapping of styleId → style name.
    Returns empty dict if styles.xml is not found.
    """
    try:
        with zipfile.ZipFile(docx_path, 'r') as zf:
            xml_bytes = zf.read(_STYLES_XML)
    except KeyError:
        return {}

    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False)
    root = etree.fromstring(xml_bytes, parser=parser)

    styles = {}
    W = NSMAP['w']
    for style in root.findall(f'{{{W}}}style'):
        style_id = style.get(f'{{{W}}}styleId', '')
        name_el = style.find(f'{{{W}}}name')
        name = name_el.get(f'{{{W}}}val', '') if name_el is not None else ''
        styles[style_id] = name
    return styles


def write_docx(source_path: str, output_path: str, document_root: etree._Element) -> None:
    """
    Write a modified document XML back to a DOCX file.
    Copies all other ZIP entries as-is from source, replaces word/document.xml.

    Args:
        source_path: Path to the original DOCX file.
        output_path: Path for the output DOCX file.
        document_root: Modified root element of word/document.xml.
    """
    # Serialize document XML back to bytes (single-line format, no pretty-print)
    xml_bytes = etree.tostring(
        document_root,
        xml_declaration=True,
        encoding='UTF-8',
        standalone=True,
    )

    # Copy ZIP, replacing document.xml
    with zipfile.ZipFile(source_path, 'r') as zf_in:
        with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf_out:
            for item in zf_in.infolist():
                if item.filename == _DOCUMENT_XML:
                    zf_out.writestr(item, xml_bytes)
                else:
                    data = zf_in.read(item.filename)
                    zf_out.writestr(item, data)


def _debug_dump_paragraphs(docx_path: str, output_path: str) -> None:
    """
    Debug helper: write a human-readable version of document.xml with
    paragraph/run boundaries annotated for visual inspection.
    """
    root = read_docx(docx_path)
    W = NSMAP['w']

    lines = []
    body = root.find(f'{{{W}}}body')
    if body is None:
        print("No body element found.")
        return

    for i, child in enumerate(body):
        tag_local = etree.QName(child.tag).localname
        if tag_local == 'p':
            ppr = child.find(f'{{{W}}}pPr')
            style = '(none)'
            if ppr is not None:
                ps = ppr.find(f'{{{W}}}pStyle')
                if ps is not None:
                    style = ps.get(f'{{{W}}}val', '(none)')

            texts = []
            for sub in child:
                sub_tag = etree.QName(sub.tag).localname
                if sub_tag == 'r':
                    rpr = sub.find(f'{{{W}}}rPr')
                    is_sup = False
                    if rpr is not None:
                        va = rpr.find(f'{{{W}}}vertAlign')
                        is_sup = va is not None and va.get(f'{{{W}}}val') == 'superscript'

                    t_texts = []
                    for t in sub.findall(f'{{{W}}}t'):
                        t_texts.append(t.text or '')
                    run_text = ''.join(t_texts)

                    if is_sup:
                        texts.append(f'[{run_text}]')  # Mark superscript
                    else:
                        texts.append(run_text)
                elif sub_tag in ('oMath', 'oMathPara'):
                    texts.append('⟨FORMULA⟩')

            para_text = ''.join(texts)
            lines.append(f'[P{i} style={style}] {para_text}')
        elif tag_local == 'tbl':
            lines.append(f'[TABLE {i}]')
        elif tag_local == 'sectPr':
            lines.append(f'[SECT_PR]')

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n\n'.join(lines))

    print(f"Debug dump written to {output_path}: {len(lines)} items")
