"""AI model configuration for the AIGC rewriting pipeline.

DeepSeek API:
    Get your key at https://platform.deepseek.com/api_keys
    DS Filter uses this to clean AuthorMist output (remove meta-commentary,
    deduplicate versions, fix punctuation, restore UID placeholders).

AuthorMist:
    Local 3B model from HuggingFace. Downloads automatically on first use.
    Paper: https://arxiv.org/abs/2503.08716
    Cached at: ~/.cache/huggingface/hub/models--authormist--authormist-originality/
    VRAM: ~6 GB at FP16.
"""

# DeepSeek API (DS Filter cleaning node)
DS_KEY = "sk-your_deepseek_key"
DS_MODEL = "deepseek-v4-flash"  # or deepseek-v4-pro

# AuthorMist local model (AM rewriting node)
AM_MODEL = "authormist/authormist-originality"
