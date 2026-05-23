"""AI-powered AIGC reduction pipeline for Chinese academic text.

Uses AuthorMist (3B local model) for sentence-level rewriting and DeepSeek API
for cleaning. Preserves §P{n}R{n}§ UID markers throughout the pipeline so
rewritten text can be mapped back into the original DOCX.

Three-node pipeline per sentence:
  1. AM Node: AuthorMist rewrites the sentence (temperature ramp 0.8→1.2)
  2. DS Filter: DeepSeek cleans meta-commentary, deduplicates, fixes punctuation
  3. UID Check: Verifies all ▣R▣ placeholders survived; triggers retry or FALLBACK

Usage:
    python scripts/rewrite_aigc.py --input data/output/body.txt \\
        --output data/output/rewritten.txt

    # Test mode (first 20 lines only)
    python scripts/rewrite_aigc.py --input body.txt --output out.txt --max-lines 20

    # Offline mode (skip DeepSeek API, only use AuthorMist)
    python scripts/rewrite_aigc.py --input body.txt --output out.txt --no-ds-filter
"""
import torch, re, os, sys, time, argparse
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from transformers import AutoTokenizer, AutoModelForCausalLM
    HAS_TRANSFORMERS = True
except ImportError:
    HAS_TRANSFORMERS = False

try:
    from openai import OpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

from config.model import DS_KEY, DS_MODEL, AM_MODEL

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

# ── UID masking utilities ────────────────────────────────────────────

def mask_uids(text):
    """Replace §P{n}R{n}§ markers with opaque ▣R1▣ .. ▣RN▣ placeholders.

    Returns (masked_text, mapping_dict) where mapping maps placeholder → original.
    """
    uids = re.findall(r'§[^§]+§', text)
    seen, uid_set = set(), []
    for u in uids:
        if u not in seen:
            uid_set.append(u)
            seen.add(u)
    mapping, t = {}, text
    for i, uid in enumerate(uid_set, 1):
        ph = f"▣R{i}▣"  # ▣R1▣
        mapping[ph] = uid
        t = t.replace(uid, ph, 1)
    return t, mapping


def unmask(text, mapping):
    """Restore original UID markers from placeholders."""
    text = re.sub(r'▣\s*R\s*(\d+)\s*▣', r'▣R\1▣', text)
    for ph, uid in mapping.items():
        text = text.replace(ph, uid)
    return text


def count_placeholders(text):
    """Count ▣R{n}▣ placeholders in text."""
    return len(re.findall(r'▣R\d+▣', text))


# ── GPU detection ────────────────────────────────────────────────────

def check_gpu():
    """Print GPU info and warn if VRAM is insufficient for AuthorMist (6 GB)."""
    if not torch.cuda.is_available():
        print("WARNING: No CUDA GPU found. Pipeline will run on CPU (very slow).")
        return False
    gpu_name = torch.cuda.get_device_name(0)
    vram_gb = torch.cuda.get_device_properties(0).total_memory / 1024**3
    print(f"GPU: {gpu_name} ({vram_gb:.1f} GB VRAM)")
    if vram_gb < 8:
        print(f"WARNING: Only {vram_gb:.1f} GB VRAM. "
              f"AuthorMist (3B, ~6GB FP16) may cause OOM.")
    else:
        print(f"VRAM OK ({vram_gb:.1f} GB >= 8 GB)")
    return True


# ── AuthorMist ───────────────────────────────────────────────────────

def load_am():
    """Load AuthorMist 3B model from HuggingFace cache.

    Downloads automatically on first run via HF_ENDPOINT (hf-mirror.com).
    Cached at ~/.cache/huggingface/hub/models--authormist--authormist-originality/
    """
    if not HAS_TRANSFORMERS:
        raise RuntimeError(
            "transformers not installed. Run: pip install transformers accelerate"
        )
    print("  AuthorMist: authormist/authormist-originality (3B, ~6GB FP16)")
    tok = AutoTokenizer.from_pretrained(
        AM_MODEL, local_files_only=True, trust_remote_code=True
    )
    mod = AutoModelForCausalLM.from_pretrained(
        AM_MODEL, local_files_only=True, trust_remote_code=True,
        torch_dtype=torch.float16, device_map="auto",
    )
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    return tok, mod


def am_cn(text, tok, mod, temperature=0.8):
    """Rewrite Chinese text using AuthorMist. Preserves ▣R▣ placeholders."""
    prompt = (
        f"请改写以下句子，"
        f"使其更像人类写作风格，"
        f"保留原意和所有▣R▣标记："
        f"\n\n{text}\n\n改写："
    )
    inputs = tok(prompt, return_tensors="pt", truncation=True,
                 max_length=2048).to(mod.device)
    max_tok = min(int(len(text) * 1.2), 200)
    with torch.no_grad():
        outputs = mod.generate(
            inputs.input_ids,
            attention_mask=inputs.get("attention_mask"),
            max_new_tokens=max_tok,
            temperature=temperature,
            top_p=0.9,
            do_sample=True,
            pad_token_id=tok.pad_token_id,
            eos_token_id=tok.eos_token_id,
            repetition_penalty=1.2,
        )
    result = tok.decode(outputs[0], skip_special_tokens=True)
    if "改写：" in result:
        result = result.split("改写：", 1)[1].strip()
    if "\n\n" in result:
        result = result.split("\n\n")[0].strip()
    return result


# ── Skip fixed-format ────────────────────────────────────────────────

def is_fixed_format(text):
    """Return True if text is too short or is a fixed-format line (keywords, declarations)."""
    clean = re.sub(r'▣R\d+▣', '', text)
    if len(clean) < 30:
        return True
    if "关键词" in clean and "：" in clean and len(clean) < 60:
        return True
    if "声明" in clean and len(clean) < 40:
        return True
    return False


# ── DeepSeek Filter ──────────────────────────────────────────────────

DS_SYSTEM = """你是文本清理工具。仅执行以下操作，严禁生成新文字。

输入: 1. 原始句子(含▣RN▣标记) 2. UID语义映射表 3. 一段混杂输出（改写+自我点评+重复）

【关于▣RN▣标记的语义映射】标记映射表给出了每个▣RN▣在原句中的语义上下文(前后各15字)。恢复丢失标记时:
- 在改写后句子中找到语义最接近的词或短语,把标记紧贴其后
- 如果改写后语义结构变化太大,找不到对应位置,则不要强行猜测——保留▣RN▣标记在原位，上层会触发FALLBACK回退原文

【你必须执行】
1. 删除所有元评论——判断标准:文字是否在描述"这个改写怎么样"而非学术内容本身。删除以下任何模式:
   - 向用户解释/请求/评价: "你的要求是""我已经按照""如果需要""请参考""欢迎""您是否满意""您可以"
   - 自我评价改写质量: "这个句子经过修改""更加流畅自然""改进后的版本""优化后的版本""修改建议""改写后的句子"
   - 列举修改过程: "解析：""1.将...改为""调整语言风格""首先这个句型"
   - 角色扮演/客服回复: 任何看起来像"某人回复某人关于改写的评论"而非学术文本本身的文字
   一句话判断:如果删掉这段文字后句子依然完整——它就是元评论，删掉。
2. 删除重复改写版本(第2、3...版),仅保留第一个完整版本
3. 补充缺失的标点符号(。，；)
4. 修复句子粘连

【严格禁止】
- 生成新文字 / 用自己的话改写 / 添加解释/说明/点评
- 改变技术术语(YOLOv8,DeepSORT,SAM3,ReAct)
- 翻译人名(如Liu和Wang不能变成刘洋王明)
- 遗漏任何▣RN▣标记
- 返回空字符串

【输出】仅清理后文本。所有▣RN▣标记必须出现。如果输入已干净，原样输出——绝不返回空字符串。"""


def ds_filter(original, am_raw, client):
    """Clean AuthorMist output using DeepSeek API. Falls back to raw on error."""
    user = (
        f"原始句子(包含▣RN▣标记，这是权威位置参考):\n---\n{original}\n---\n\n"
        f"混杂输出(改写模型输出，可能缺失▣RN▣标记，需要清理):\n---\n{am_raw}\n---\n\n"
        f"清理后文本(必须包含所有▣RN▣标记):"
    )
    try:
        resp = client.chat.completions.create(
            model=DS_MODEL,
            messages=[
                {"role": "system", "content": DS_SYSTEM},
                {"role": "user", "content": user},
            ],
            stream=False,
            temperature=0.1,
            max_tokens=1024,
            timeout=120,
        )
        return resp.choices[0].message.content.strip()
    except Exception:
        return am_raw


# ── Per-sentence pipeline ────────────────────────────────────────────

def process_sentence(original, idx, tok, mod, ds_client, debug_dir, use_ds_filter, temperature):
    """Rewrite one sentence: AM → DS Filter → UID Check (retry up to 3x).

    Returns (text, status, retry_count) where status is 'OK', 'SKIP', or 'FALLBACK'.
    """
    uid_count = count_placeholders(original)
    step_am = os.path.join(debug_dir, "step1_am") if debug_dir else None
    step_ds = os.path.join(debug_dir, "step2_ds") if debug_dir else None
    step_final = os.path.join(debug_dir, "step3_final") if debug_dir else None

    if is_fixed_format(original):
        if step_final:
            os.makedirs(step_final, exist_ok=True)
            with open(os.path.join(step_final, f"{idx:04d}_SKIP.txt"), "w",
                      encoding="utf-8") as f:
                f.write(f"Sentence: {idx}  SKIPPED (fixed format)\n"
                        f"UIDs: {uid_count}->{uid_count} OK\n[FINAL]:\n{original}")
        return original, "SKIP", 0

    for retry in range(3):
        temp = temperature + retry * 0.2

        # Node 1: AM
        am_raw = am_cn(original, tok, mod, temp)
        if step_am:
            os.makedirs(step_am, exist_ok=True)
            with open(os.path.join(step_am, f"{idx:04d}_r{retry}.txt"), "w",
                      encoding="utf-8") as f:
                f.write(f"Sentence: {idx}  Retry: {retry}  Temperature: {temp}\n"
                        f"[IN]  ({len(original)}c):\n{original}\n\n"
                        f"[OUT] ({len(am_raw)}c, {len(am_raw)/max(len(original),1):.2f}x):\n{am_raw}")

        # Node 2: DS Filter
        if use_ds_filter:
            am_clean = ds_filter(original, am_raw, ds_client)
            time.sleep(0.3)
        else:
            am_clean = am_raw
        if not am_clean or len(am_clean.strip()) < 10:
            am_clean = am_raw

        if step_ds:
            os.makedirs(step_ds, exist_ok=True)
            with open(os.path.join(step_ds, f"{idx:04d}_r{retry}.txt"), "w",
                      encoding="utf-8") as f:
                f.write(f"Sentence: {idx}  Retry: {retry}\n"
                        f"[IN ] ({len(am_raw)}c):\n{am_raw[:500]}\n\n"
                        f"[OUT] ({len(am_clean)}c):\n{am_clean}")

        # Node 3: UID Check
        am_clean = re.sub(r'▣\s*R\s*(\d+)\s*▣',
                          r'▣R\1▣', am_clean)
        cleaned_count = count_placeholders(am_clean)
        uid_ok = cleaned_count >= uid_count
        len_ok = len(am_clean) >= 5

        if uid_ok and len_ok:
            if step_final:
                os.makedirs(step_final, exist_ok=True)
                with open(os.path.join(step_final, f"{idx:04d}_OK_r{retry}.txt"),
                          "w", encoding="utf-8") as f:
                    f.write(f"Sentence: {idx}  Retry: {retry}  Status: OK\n"
                            f"UIDs: {uid_count}->{cleaned_count} OK\n"
                            f"Length: {len(original)}->{len(am_clean)} "
                            f"({len(am_clean)/max(len(original),1):.2f}x)\n\n"
                            f"[FINAL]:\n{am_clean}")
            return am_clean, "OK", retry
        else:
            reason = []
            if not uid_ok:
                reason.append(f"UIDs {uid_count}->{cleaned_count}")
            if not len_ok:
                reason.append(f"short ({len(am_clean)}c)")
            if step_final:
                os.makedirs(step_final, exist_ok=True)
                with open(os.path.join(step_final, f"{idx:04d}_FAIL_r{retry}.txt"),
                          "w", encoding="utf-8") as f:
                    f.write(f"Sentence: {idx}  Retry: {retry}  Status: FAIL\n"
                            f"Reason: {'; '.join(reason)}\n"
                            f"Length: {len(original)}->{len(am_clean)}\n"
                            f"Retrying...\n\n[AM_RAW]:\n{am_raw}\n\n"
                            f"[DS_CLEAN]:\n{am_clean}")

    # FALLBACK: all retries failed
    if step_final:
        os.makedirs(step_final, exist_ok=True)
        with open(os.path.join(step_final, f"{idx:04d}_FALLBACK_r2.txt"), "w",
                  encoding="utf-8") as f:
            f.write(f"Sentence: {idx}  ALL RETRIES FAILED  Status: FALLBACK\n"
                    f"Returning original text.\n")
    return original, "FALLBACK", 2


# ── Checkpoint ──────────────────────────────────────────────────────

def _update_checkpoint(line_idx, checkpoint_path):
    if checkpoint_path:
        with open(checkpoint_path, "w", encoding="utf-8") as cf:
            cf.write(str(line_idx))


# ── Main ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="AI-powered AIGC reduction pipeline for Chinese academic text"
    )
    parser.add_argument(
        "--input", "-i", required=True,
        help="Input text file with UID markers (§P{n}R{n}§)"
    )
    parser.add_argument(
        "--output", "-o", required=True,
        help="Output text file (rewritten, UIDs preserved)"
    )
    parser.add_argument(
        "--max-lines", type=int, default=None,
        help="Limit processing to first N lines (for testing)"
    )
    parser.add_argument(
        "--checkpoint",
        help="Checkpoint file for resume support"
    )
    parser.add_argument(
        "--debug-dir",
        help="Directory for per-sentence debug logs"
    )
    parser.add_argument(
        "--no-ds-filter", action="store_true",
        help="Skip DeepSeek DS Filter (offline mode, AuthorMist only)"
    )
    parser.add_argument(
        "--temperature", type=float, default=0.8,
        help="Initial AM temperature (default 0.8, ramps +0.2 per retry)"
    )
    parser.add_argument(
        "--quiet", "-q", action="store_true",
        help="Suppress progress output"
    )
    args = parser.parse_args()

    # Validate input
    if not os.path.exists(args.input):
        print(f"ERROR: Input file not found: {args.input}")
        return 1

    # GPU check
    has_gpu = check_gpu()
    if not has_gpu and not args.quiet:
        print("Continuing on CPU (expect slow processing)...")

    # Load AuthorMist
    if not args.quiet:
        print("Loading AuthorMist...", flush=True)
    tok, mod = load_am()

    # DS client
    ds_client = None
    if not args.no_ds_filter:
        if not HAS_OPENAI:
            print("WARNING: openai not installed. DS Filter disabled.")
        elif DS_KEY == "sk-your_deepseek_key":
            print("WARNING: DeepSeek key not configured. DS Filter disabled.")
            print("  Set DS_KEY in config/model.py to enable.")
        else:
            ds_client = OpenAI(api_key=DS_KEY, base_url="https://api.deepseek.com")

    # Read input
    with open(args.input, "r", encoding="utf-8") as f:
        all_lines = f.readlines()
        if args.max_lines:
            all_lines = all_lines[:args.max_lines]

    # Checkpoint resume
    checkpoint = args.checkpoint
    start_line = 0
    if checkpoint and os.path.exists(checkpoint):
        with open(checkpoint, "r", encoding="utf-8") as cf:
            v = cf.read().strip()
            if v.isdigit():
                start_line = int(v) + 1
        if not args.quiet:
            print(f"Resuming from line {start_line} (checkpoint: {checkpoint})")

    lines_to_process = all_lines[start_line:]
    if not args.quiet:
        print(f"Lines: {start_line} -> {len(all_lines)} "
              f"({len(lines_to_process)} to process)", flush=True)

    # Setup debug dirs
    if args.debug_dir:
        for sub in ("step1_am", "step2_ds", "step3_final"):
            os.makedirs(os.path.join(args.debug_dir, sub), exist_ok=True)

    stats = {"OK": 0, "SKIP": 0, "FALLBACK": 0, "retry_dist": [0, 0, 0]}
    failed_sents = []

    # Ensure output directory exists
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    with open(args.output, "w", encoding="utf-8") as fout:
        # Write existing lines (checkpoint resume prefix)
        if start_line > 0 and os.path.exists(args.output):
            with open(args.output, "r", encoding="utf-8") as ef:
                existing = ef.readlines()
            for ol in existing[:start_line]:
                fout.write(ol)

        # Process lines
        for real_line_idx, line in enumerate(lines_to_process):
            line_idx = start_line + real_line_idx
            raw = line.rstrip("\n")

            # Empty line -> keep
            if not raw.strip():
                fout.write(line if line.endswith("\n") else line + "\n")
                fout.flush()
                _update_checkpoint(line_idx, checkpoint)
                continue

            # English (>70% ASCII) -> keep unchanged
            ascii_cnt = sum(1 for c in raw if ord(c) < 128)
            if ascii_cnt / max(len(raw), 1) > 0.7:
                fout.write(line if line.endswith("\n") else line + "\n")
                fout.flush()
                _update_checkpoint(line_idx, checkpoint)
                continue

            # Process Chinese line: mask UIDs, split into sentences, rewrite
            masked, mapping = mask_uids(raw)
            sents = re.split(r'(?<=[。！？])', masked)
            sents = [s.strip() for s in sents if s.strip()]
            if not sents:
                sents = [masked]

            cleaned_parts = []
            for s in sents:
                if len(s) < 3:
                    cleaned_parts.append(s)
                    continue
                final, status, r_used = process_sentence(
                    s, len(cleaned_parts), tok, mod,
                    ds_client, args.debug_dir,
                    not args.no_ds_filter and ds_client is not None,
                    args.temperature,
                )
                cleaned_parts.append(unmask(final, mapping))
                stats[status] = stats.get(status, 0) + 1
                if status == "OK":
                    stats["retry_dist"][r_used] += 1
                elif status == "FALLBACK":
                    failed_sents.append((line_idx, len(cleaned_parts) - 1))

            cleaned_line = "".join(cleaned_parts) + "\n"
            fout.write(cleaned_line)
            fout.flush()

            _update_checkpoint(line_idx, checkpoint)

            if not args.quiet:
                pct = real_line_idx / max(len(lines_to_process), 1) * 100
                sys.stdout.write(f"\r  Line {line_idx+1}/{len(all_lines)} ({pct:.0f}%)")
                sys.stdout.flush()

    if not args.quiet:
        print()

    # Write stats
    ok = stats.get("OK", 0)
    sk = stats.get("SKIP", 0)
    fb = stats.get("FALLBACK", 0)
    total = ok + sk + fb
    if total > 0:
        if not args.quiet:
            print(f"\nStats: OK={ok} ({ok/total*100:.0f}%)  "
                  f"SKIP={sk}  FALLBACK={fb} ({fb/total*100:.0f}%)")
            print(f"Retry distribution: r0={stats['retry_dist'][0]}  "
                  f"r1={stats['retry_dist'][1]}  r2={stats['retry_dist'][2]}")
            if failed_sents and len(failed_sents) <= 10:
                for li, si in failed_sents:
                    print(f"  FALLBACK: line {li}, sentence {si}")
            print(f"Output: {args.output}")

        if args.debug_dir:
            stats_path = os.path.join(args.debug_dir, "stats.txt")
            with open(stats_path, "w", encoding="utf-8") as f:
                f.write(f"=== Stats (lines {start_line}-{len(all_lines)}) ===\n\n")
                f.write(f"Lines processed: {len(lines_to_process)}\n")
                f.write(f"OK: {ok}  SKIP: {sk}  FALLBACK: {fb}\n")
                f.write(f"Retry dist: r0={stats['retry_dist'][0]}  "
                        f"r1={stats['retry_dist'][1]}  r2={stats['retry_dist'][2]}\n")
                if failed_sents:
                    f.write(f"\nFailed: {failed_sents}\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
