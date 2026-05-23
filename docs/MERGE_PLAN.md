# AIGC 文本合并计划框架

## 背景

- `early_aigc_annotated.txt` — 148行标注行，HIGH:18, MEDIUM:108, LIGHT:19, LOW:3 (加权27.81%)
- `later_aigc_annotated.txt` — 167行标注行，HIGH:35, MEDIUM:84, LIGHT:45, LOW:3 (加权31.44%)
- 两份文件拥有完全相同的450个UID标记 (§P{para}R{run}§)，100%重叠
- 目标：以 early 为主体，从 later 中找出 AIGC 更低的文本片段，替换到 early 的对应位置

## AIGC 等级定义（用于比较）

```
HIGH   > MEDIUM > LIGHT > LOW
(≥70%)   (60-70%) (50-60%) (<50%)
```

只有当 later 的等级**严格低于** early 时才进行替换。

## 核心挑战

当前 AIGC 标注是**行级别**的（整行共享同一个等级），但 UID 标记是**run级别**的（一行可含多个 run）。行内不同 run 可能在 DOCX 原文中有不同的底纹颜色（不同 AIGC 等级）。需要回到 DOCX 原始数据获取 run 级别的精确 AIGC 等级。

## 方案架构

```
DOCX (earlier_1.docx)  ──→  run级别AIGC等级提取  ──→  PerSegment Level Map
                                                          │
output_earlyer.txt     ──→  UID分段文本提取        ──→  Segments (UID→text)
                                                          │
                                                          ├──→ 逐段比较 ──→ 合并文本
                                                          │
DOCX (later_1.docx)    ──→  run级别AIGC等级提取  ──→  PerSegment Level Map
                                                          │
output_later.txt       ──→  UID分段文本提取        ──→  Segments (UID→text)
```

## 详细步骤

### Step 1: Run级别AIGC等级提取

对 each DOCX，提取每个 `<w:r>` 的 AIGC 等级（从 `w:shd fill` 属性）：
- `FE9898` → HIGH
- `FEC790` → MEDIUM
- `CDC7F3` → LIGHT
- 无语底纹 → LOW（继承当前 AI% 段落标记的等级）

同时处理内联 `AI XX%` 标记作为等级切换点。

输出：`{docx_name}_run_levels.json` — 每个 run 的 (文本, 等级) 列表

### Step 2: UID分段文本提取

对 each output_*.txt：
- 按 UID 标记 `§P\d+R\d+§` 分割文本
- 每个 UID 标记后的文本段（直到下一个 UID 标记或文本末尾）归属于该 UID
- 保留 UID 标记本身作为段落结构的锚点

输出：有序列表 `[(uid_key, segment_text), ...]`

### Step 3: Run-to-Segment 等级映射

将 DOCX 的 run 级别等级映射到 UID 段：

```
DOCX Run 序列:  [R1:HIGH] [R2:MEDIUM] [R3:LOW] ...
                     ↓          ↓          ↓
UID 段:         [P45R1: "text from R1..."] [P45R2: "text from R2..."] ...
```

具体方法：
1. 从 DOCX 提取 body 文本时，同步记录每个字符所属的 run 和 AIGC 等级
2. 将 UID 段文本与 DOCX body 文本做字符级对齐（difflib.SequenceMatcher）
3. 对每个 UID 段，统计其对应 DOCX 字符中各等级的占比
4. 取**多数等级**作为该段的 AIGC 等级

输出：`{uid_key: (text, level)}` 两套（early 和 later）

### Step 4: 逐段比较与替换

```python
for uid_key in all_uids_in_order:
    early_text, early_level = early_segments[uid_key]
    later_text, later_level = later_segments[uid_key]
    
    if later_level < early_level:  # 严格更低
        merged_segments.append((uid_key, later_text, 'later'))
        stats['replaced'] += 1
    else:
        merged_segments.append((uid_key, early_text, 'early'))
        stats['kept'] += 1
```

### Step 5: 重建文本

将合并后的 segments 按 UID 顺序重新组装：
- 开头文本（第一个 UID 之前）使用 early 的版本
- 每个 UID 标记后跟对应选择的文本段
- 保留原有空行结构

输出：`merged_aigc.txt`

### Step 6: 生成差异报告

对每个替换位置记录：
- UID 标记
- early 等级 → later 等级
- 文本变化（diff）

同时统计：
- 替换前后各等级段落数变化
- 整体 AIGC 等级分布改善

输出：`merge_report.txt`

## 特殊情况处理

| 情况 | 处理方式 |
|------|----------|
| later 中存在 early 没有的 UID | 不处理（不会发生，已验证100%重叠） |
| early 中存在 later 没有的 UID | 保留 early 文本 |
| 段落等级相同 | 保留 early 文本（不做替换） |
| later 段的文本为空或过短 | 保留 early 文本 |
| "改动之处"等 later 独有元文本 | 通过 UID 对齐自动排除（early 中无对应 UID） |
| 中英文混合段落 | 正常比较，英文按相同逻辑处理 |

## 实现文件

```
merge_aigc.py          # 主合并脚本
├── extract_run_levels()    # Step 1: 从 DOCX 提取 run 级等级
├── split_by_uids()         # Step 2: 按 UID 分割文本
├── map_segment_levels()    # Step 3: Run-to-Segment 映射
├── compare_and_merge()     # Step 4: 逐段比较
├── rebuild_text()          # Step 5: 重建文本
└── generate_report()       # Step 6: 差异报告
```

## 预期效果

- 最终文本的整体 AIGC 率应**低于** early 的 27.81% 和 later 的 31.44%
- 理论上能达到两者的最低交集：每个位置都取两人中 AIGC 更低的版本
- 替换位置数取决于两版本间 AIGC 等级的交叉分布

## 风险与限制

1. **行级标注精度损失**：当前 AIGC 标注为行级，run级重提取依赖于 DOCX 底纹数据与 UID 段的对齐精度
2. **文本一致性**：两版本语义等价但措辞不同，替换后可能产生轻微的风格不一致
3. **对齐误差**：difflib 字符对齐在长文本中可能产生偏移，需设置合理的相似度阈值
