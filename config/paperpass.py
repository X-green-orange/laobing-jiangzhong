"""PaperPass AIGC detection report constants.

These are tied to PaperPass's specific OOXML encoding conventions.
If PaperPass changes its color scheme or UI text in a future version,
update these values here.

To obtain a PaperPass AIGC detection report:
1. Submit your paper to https://www.paperpass.com/ for AIGC detection
2. Download the AIGC detection report as PDF
3. Convert PDF to DOCX via https://smallpdf.com/cn/pdf-to-word
4. Place the resulting DOCX in data/input/
"""

# w:shd fill color → AIGC suspicion level
SHD_TO_LEVEL = {
    'FE9898': 'HIGH',    # red background  — AIGC ≥ 70%
    'FEC790': 'MEDIUM',  # orange background — AIGC 60%-70%
    'CDC7F3': 'LIGHT',   # purple background — AIGC 50%-60%
}

# w:color values for special run types
NOT_DETECTED_COLOR = 'AFAFAF'  # gray text — English/math, not detected
GHOST_TEXT_COLOR = 'FFFFFF'     # white text — PaperPass metadata ghost paragraphs

# Characters to strip from PaperPass output
ARTIFACT_CHARS = '\U0001F3A7'  # 🎧 PaperPass marker

# Keywords used to detect PaperPass report header pages (Chinese UI text)
HEADER_MARKERS = [
    '加权计算公式', '不予检测文字', '疑似度分布图',
    '提交时间', '检测版本', 'PaperPass', 'AIGC检测报告',
    '论文题目', '论文字数', '段落个数', '句子个数', '片段个数',
    '查询真伪', 'paperpass.com', '高度疑似AIGC', '中度疑似AIGC',
    '轻度疑似AIGC', 'AIGC总体疑似度', '报告编号',
]

# Regex for AI% marker paragraphs (e.g., "AI 35%")
AI_MARKER_RE = r'^\s*AI\s*\d+%\s*$'

# Regex patterns for UID markers
UID_MARKER_RE = r'§P\d+R\d+§'
ORPHAN_UID_RE = r'▣R\d+▣'
