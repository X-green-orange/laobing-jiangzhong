# 老兵降重

将一篇"AI味"的 `.docx` 论文变成一篇"人话"论文，**完全保留原文档格式**（字体、字号、上标引用、数学公式、表格等）。修改后的 `.docx` 与原始文件除了正文内容不同外，格式完全一致。

## 核心原理

整个流水线围绕一个关键设计展开：**UID 锚点标记系统**。

```
原始DOCX → 抽取出"纯文本 + UID位置标记" → AI改写（保留UID标记）
  → 提交PaperPass AIGC检测 → 按UID映射回文本 → 择优融合 → 回填DOCX
```

1. **UID 标记**（`§P{n}R{n}§` 格式）记录每个文本片段在 DOCX 中的精确位置
2. **小兵降重**（AuthorMist 3B 本地模型 + DeepSeek API）对文本进行 AI 改写，UID 标记被替换为模型安全的占位符再复原
3. **PaperPass AIGC 检测**给出每个文本片段的 AI 疑似度等级
4. **融合引擎**：对同一段文本的多个改写版本，按 AIGC 等级更低的选取，类似"遗传算法"迭代优化
5. **DOCX 回填**：UID 标记确保改写后的文本精确映射回原始 DOCX 的对应位置

实测在 PaperPass 中可以稳定达到低于 30% 的 AIGC 率。

## 架构概览

```
                            原始论文 DOCX
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
     ┌────────▼────────┐ ┌───────▼────────┐ ┌──────▼───────────┐
     │ docx_framework   │ │ rewrite_aigc   │ │ 外部AI改写工具    │
     │ extract          │ │ .py (小兵降重) │ │ (可选替代方案)    │
     │ → body.txt       │ │ → rewritten    │ │ → output_early   │
     │ → index.json     │ │   _body.txt    │ │ → output_later   │
     └────────┬────────┘ └───────┬────────┘ └──────┬───────────┘
              │                  │                  │
              │           ┌──────▼──────┐           │
              │           │ 去除UID标记  │           │
              │           │ 提交PaperPass│           │
              │           └──────┬──────┘           │
              │                  │                  │
              │    ┌─────────────┼──────────────────┘
              │    │             │
              │    │  PaperPass AIGC检测 → 下载PDF
              │    │  smallpdf转DOCX
              │    │
     ┌────────▼────▼───────────────────────────┐
     │ extract_aigc.py                         │
     │ 提取 AIGC 等级 → 标注到 UID 文本        │
     │ → early_annotated.txt                   │
     │ → later_annotated.txt                   │
     └────────┬────────────────────────────────┘
              │
     ┌────────▼────────┐
     │ merge_aigc.py   │
     │ 逐行择优融合     │
     │ → merged.txt    │
     └────────┬────────┘
              │
     ┌────────▼──────────────────────┐
     │ docx_framework replace        │
     │ UID映射回填 → 低AIGC论文DOCX  │
     └───────────────────────────────┘
```

### 两个关键子系统

| 子系统 | 文件名 | 功能 |
|--------|--------|------|
| **老兵降重** | `aigc_project/` 整体 | DOCX↔文本转换、AIGC报告解析、多版本融合 |
| **小兵降重** | `scripts/rewrite_aigc.py` | 本地3B模型逐句改写、UID保留、DeepSeek清洗 |

---

## 快速开始

### 1. 安装基础依赖

```bash
pip install lxml
```

### 2. 安装 AI 改写依赖（需要 GPU）

```bash
# PyTorch（根据 CUDA 版本选择，此处以 CUDA 12.8 为例）
pip install --pre torch torchvision torchaudio --index-url https://download.pytorch.org/whl/nightly/cu128

# HuggingFace + DeepSeek API
pip install transformers accelerate openai

# 国内用户设置 HuggingFace 镜像
set HF_ENDPOINT=https://hf-mirror.com
```

### 3. 配置 API Key

编辑 `config/model.py`：

```python
DS_KEY = "sk-your_deepseek_key"   # 从 https://platform.deepseek.com/api_keys 获取
```

### 4. 运行完整流水线

```bash
# Step 1: 从 DOCX 提取正文（带 UID 标记）
python -m docx_framework extract 你的论文.docx \
  --txt data/output/body.txt \
  --json data/output/index.json

# Step 2: AI 改写降重（先试跑 20 行）
python scripts/rewrite_aigc.py \
  --input data/output/body.txt \
  --output data/output/rewritten.txt \
  --max-lines 20

# Step 3: 去除 UID，提交 PaperPass AIGC 检测
# python -c "import re; t=open('data/output/rewritten.txt').read(); open('out_no_uid.txt','w').write(re.sub(r'§[^§]+§','',t))"

# Step 4: 下载 PaperPass AIGC 报告 PDF → smallpdf 转 DOCX → 放入 data/input/

# Step 5: 提取 AIGC 等级
python scripts/extract_aigc.py \
  --docx data/input/paperpass_report.docx \
  --uid data/output/rewritten.txt \
  --output data/output/annotated.txt

# Step 6: 如果有多个版本的 AIGC 报告，合并取最低
python scripts/merge_aigc.py \
  --early data/output/annotated_v1.txt \
  --later data/output/annotated_v2.txt \
  --output data/output/merged.txt

# Step 7: 回填到 DOCX
python -m docx_framework replace 你的论文.docx \
  data/output/merged.txt data/output/index.json \
  --output 降重后论文.docx
```

### 运行测试样例（无需 GPU）

```bash
# 1. 生成测试数据
python scripts/generate_test_data.py

# 2. 从模拟 PaperPass DOCX 提取 AIGC 等级
python scripts/extract_aigc.py \
  --docx tests/test_aigc_early.docx \
  --uid tests/test_uid_early.txt \
  --output /tmp/early_annotated.txt

# 3. 合并两个版本
python scripts/merge_aigc.py \
  --early tests/test_early_annotated.txt \
  --later tests/test_later_annotated.txt \
  --output /tmp/merged.txt

# 4. DOCX 提取 → 回填 → 往返验证
python -m docx_framework extract tests/test_source.docx \
  --txt /tmp/body.txt --json /tmp/index.json

python -m docx_framework replace tests/test_source.docx \
  /tmp/body.txt /tmp/index.json --output /tmp/out.docx

python -m docx_framework roundtrip tests/test_source.docx

# 5. UID 修复
python scripts/fix_uids.py --gold tests/test_uid_body.txt \
  --target tests/test_uid_later.txt --output /tmp/fixed.txt

# 6. 标记对比
python scripts/compare_markers.py --gold tests/test_uid_body.txt \
  --file-a tests/test_uid_early.txt --file-b tests/test_uid_later.txt
```

---

## 准备 PaperPass AIGC 检测报告

1. 将你的论文提交至 [PaperPass](https://www.paperpass.com/) 进行 AIGC 检测
2. 检测完成后，下载 **AIGC 检测报告（PDF 版本）**
3. 访问 [Smallpdf PDF 转 Word](https://smallpdf.com/cn/pdf-to-word) 将 PDF 转为 DOCX
4. 将转换后的 DOCX 文件放入 `data/input/` 目录
5. 运行 AIGC 提取脚本

PaperPass 使用 `w:shd` 背景填充色标记 AIGC 等级：

| 填充色 | 等级 | 含义 |
|--------|------|------|
| FE9898（红色） | HIGH | AIGC 疑似度 ≥ 70% |
| FEC790（橙色） | MEDIUM | AIGC 疑似度 60%-70% |
| CDC7F3（紫色） | LIGHT | AIGC 疑似度 50%-60% |
| 无填充 | LOW | AIGC 疑似度 < 50% |
| AFAFAF（灰色） | NOT_DETECTED | 未检测（英文/公式） |

---

## AI 改写降重：小兵降重 (rewrite_aigc.py)

> 论文：AuthorMist [https://arxiv.org/abs/2503.08716]

使用本地 AuthorMist 3B 模型 + 云端 DeepSeek API 对带 UID 标记的文本进行降 AIGC 改写。

### 硬件要求

| 配置 | 最低 | 推荐 |
|------|------|------|
| GPU 显存 | 6 GB | 12 GB+ |
| 系统内存 | 16 GB | 32 GB |
| 磁盘空间 | 15 GB（模型缓存） | 20 GB |

AuthorMist 模型（3B 参数）以 FP16 精度加载约占用 6 GB 显存。首次运行时自动从 HuggingFace 下载（~11.5 GB），国内用户通过 `hf-mirror.com` 镜像加速。

### 使用

```bash
# 测试模式（前 20 行，不消耗 API）
python scripts/rewrite_aigc.py \
  --input data/output/body.txt \
  --output data/output/rewritten.txt \
  --max-lines 20

# 完整运行（支持断点续跑）
python scripts/rewrite_aigc.py \
  --input data/output/body.txt \
  --output data/output/rewritten.txt \
  --checkpoint data/output/checkpoint.txt \
  --debug-dir data/output/rewrite_logs

# 离线模式（仅用 AuthorMist，跳过 DeepSeek API）
python scripts/rewrite_aigc.py \
  --input data/output/body.txt \
  --output data/output/rewritten.txt \
  --no-ds-filter
```

### 三节点流水线

```
原始句子 → UID掩码(▣R1▣) → AM改写 → DS清洗 → UID校验 → 输出
                              ↑_______________↓
                              重试×3 (升温)
                              失败 → FALLBACK原文
```

| 节点 | 模型 | 作用 |
|------|------|------|
| AM Node | `authormist/authormist-originality` (3B) | 逐句中文改写，温度递增(0.8→1.0→1.2) |
| DS Filter | `deepseek-v4-flash` (API) | 删除元评语、去多版本、补标点、恢复 UID |
| UID Check | 纯 Python | 占位符计数 → 触发 retry 或 FALLBACK 回退原文 |

### UID 保留机制

```
原文: 检测器§P83R3§或定点摄像头§P83R5§
  ↓ mask_uids()
掩码: 检测器▣R1▣或定点摄像头▣R2▣    ← AM 只能看到简单的 ▣R1▣
  ↓ AM改写 + DS清洗
清洗: 检测设备▣R1▣或固定监控点▣R2▣
  ↓ unmask()
还原: 检测设备§P83R3§或固定监控点§P83R5§  ← UID 恢复，可回填 DOCX
```

改写率约 93.9%，UID 保留率 99.8%，FALLBACK 率约 16.5%（句子级别）。

### 生成无 UID 版本（提交 AIGC 检测用）

```python
import re
text = open('data/output/rewritten.txt', 'r', encoding='utf-8').read()
text = re.sub(r'§[^§]+§', '', text)
open('data/output/rewritten_no_uid.txt', 'w', encoding='utf-8').write(text)
```

---

## 遗传迭代策略

单次改写后的文档通常无法达到最佳效果——DS Filter 无法为所有 UID 匹配正确位置时，部分句子会回退到原文。解决方案是**多版本择优融合**：

1. 运行 `rewrite_aigc.py` 多次（或使用不同温度参数），生成多个改写版本
2. 每个版本分别提交 PaperPass 检测，获得 AIGC 等级标注
3. 用 `merge_aigc.py` 对每个位置的文本块选择 AIGC 等级最低的版本
4. 回填得到 AIGC 更低的新文档
5. 可重复迭代，直到 AIGC 率收敛

这正是"老兵降重"名称的由来——通过遗传算法式的迭代优化，逐步将 AIGC 疑似度"磨"到可用水平。

---

## 项目结构

```
aigc_project/
├── config/                    # 集中配置
│   ├── settings.py            #   项目路径、LEVEL_ORDER
│   ├── paperpass.py           #   PaperPass 颜色编码、表头检测
│   ├── styles.py              #   DOCX 段落样式规则
│   └── model.py               #   DeepSeek/AuthorMist 模型配置
├── scripts/                   # 核心脚本（均可独立运行)
│   ├── rewrite_aigc.py        #   AI 改写降重流水线（小兵降重）
│   ├── extract_aigc.py        #   PaperPass AIGC 等级提取
│   ├── merge_aigc.py          #   多版本 AIGC 择优融合
│   ├── fix_uids.py            #   UID 标记修复（孤儿检测）
│   ├── compare_markers.py     #   UID 标记对比
│   └── generate_test_data.py  #   测试数据生成
├── docx_framework/            # DOCX 提取-清洗-回填框架
│   ├── cli.py                 #   命令行入口
│   ├── pipeline.py            #   流水线编排
│   ├── extractor.py           #   正文提取 + 索引构建
│   ├── replacer.py            #   按 UID 回填文本
│   ├── redistributor.py       #   文本按比例重新分配
│   ├── models.py              #   数据模型定义
│   ├── xml_utils.py           #   XML 工具
│   ├── docx_io.py             #   DOCX ZIP 读写
│   └── cjk_utils.py           #   CJK 字符判断
├── tests/                     # 测试样例（中性主题，零个人信息）
├── data/
│   ├── input/                 # 用户放入：论文 DOCX、PaperPass 报告
│   └── output/                # 输出文件
│       └── rewrite_logs/      #   改写调试日志
└── docs/                      # 参考文档
```

---

## 配置

### 段落样式

`config/styles.py` 中的 `DEFAULT_SKIP_STYLES` 和 `DEFAULT_BODY_STYLES` 定义了哪些 `w:pStyle` 段落应跳过或提取。如果你的论文模板使用不同的样式 ID，可通过 CLI 覆盖：

```bash
python -m docx_framework extract source.docx \
  --txt body.txt --skip-styles "2,3,4,9" --body-styles "25,27"
```

### DeepSeek API Key

编辑 `config/model.py`：

```python
DS_KEY = "sk-your_deepseek_key"
DS_MODEL = "deepseek-v4-flash"   # 或 deepseek-v4-pro
```

---

## UID 标记格式

```
§P{段落序号}R{运行序号}§
```

三种出现形式：
- **段首 UID** — 行首 `§P10R1§`：标记段落起始位置
- **内联 UID** — 贴附短语后 `检测器§P83R3§`：标记引用或特定词组位置
- **公式 UID** — 用于数学表达式 `表明§X1§的情况`

UID 标记由 `docx_framework extract` 自动生成，贯穿整个流水线，最终由 `docx_framework replace` 用于定位回填。**禁止在手动编辑文本时修改或删除 UID 标记。**

---

## 使用须知

1. **推荐使用 AI IDE**（如 Claude Code）来处理环境适配问题，项目较赶工，可能存在路径或编码兼容问题
2. **安装 Adeu MCP**（https://github.com/dealfluence/adeu）到 Claude Code 中，让智能体探索你的文档结构并对当前项目进行对齐——每个人的 `.docx` 格式不完全一样
3. **硬件要求**：显存 ≥ 6 GB 的 GPU，以及一个不眠的夜晚

---

## 依赖

- Python 3.9+
- [lxml](https://lxml.de/) — OOXML 解析
- [PyTorch](https://pytorch.org/) — 模型推理
- [transformers](https://huggingface.co/docs/transformers) — AuthorMist 模型加载
- [openai](https://pypi.org/project/openai/) — DeepSeek API 调用
- 其余为标准库模块

---

## 许可

仅供学术研究和教育用途。
