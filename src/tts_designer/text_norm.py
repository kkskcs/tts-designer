"""Input text normalization for stable TTS synthesis."""

from __future__ import annotations

import re
import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u2060\u00ad]")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U0001F600-\U0001F64F"
    "\u2600-\u27BF"
    "\ufe0e\ufe0f\u20e3"
    "]+",
    flags=re.UNICODE,
)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_CODE_RE = re.compile(r"`([^`]+)`")
_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*|__([^_]+)__")
_MD_STRIKE_RE = re.compile(r"~~([^~]+)~~")
_MD_HEADING_RE = re.compile(r"^#{1,6}\s+", flags=re.MULTILINE)
_MD_QUOTE_RE = re.compile(r"^>\s?", flags=re.MULTILINE)

_NUM_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[~～〜]\s*(\d+(?:\.\d+)?)")
_TILDE_AFTER_PUNCT_RE = re.compile(r"([!?.,。！？])\s*[~～〜]+")
_TILDE_BEFORE_PUNCT_RE = re.compile(r"[~～〜]+\s*([!?.,。！？])")
_TILDE_LINE_END_RE = re.compile(r"[~～〜]+(?=\s*$)", flags=re.MULTILINE)
_TILDE_MID_WORD_RE = re.compile(r"(?<=\S)[~～〜]+(?=\s+\S)")
_TILDE_ANY_RE = re.compile(r"[~～〜]+")

_ELLIPSIS_RE = re.compile(r"\.{4,}|…{2,}")
_MULTI_BANG_RE = re.compile(r"!{2,}")
_MULTI_QUEST_RE = re.compile(r"\?{2,}")
_MULTI_FBANG_RE = re.compile(r"！{2,}")
_MULTI_FQUEST_RE = re.compile(r"？{2,}")
_MIXED_BANG_QUEST_RE = re.compile(r"[!?]{3,}")
_HSPACE_RE = re.compile(r"[^\S\n]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")


def _strip_control_chars(text: str) -> str:
    return "".join(
        ch
        for ch in text
        if ch in ("\n", "\t") or unicodedata.category(ch) != "Cc"
    )


def _range_connector(language: str | None) -> str:
    lang = (language or "").strip().lower()
    if lang in ("korean", "ko"):
        return "에서 "
    if lang in ("japanese", "ja"):
        return "から"
    if lang in ("chinese", "zh"):
        return "到"
    return " to "


def normalize_tts_text(text: str, language: str | None = None) -> str:
    """Clean problematic symbols, markdown, emojis, and tildes before TTS synthesis."""
    if not text or not text.strip():
        return text.strip()

    out = text.replace("\r\n", "\n").replace("\r", "\n")
    out = _ZERO_WIDTH_RE.sub("", out)
    out = _strip_control_chars(out)

    # Strip markdown wrappers while keeping spoken text intact
    out = _MD_LINK_RE.sub(r"\1", out)
    out = _MD_CODE_RE.sub(r"\1", out)
    out = _MD_BOLD_RE.sub(lambda m: m.group(1) if m.group(1) is not None else m.group(2), out)
    out = _MD_STRIKE_RE.sub(r"\1", out)
    out = _MD_HEADING_RE.sub("", out)
    out = _MD_QUOTE_RE.sub("", out)

    # Strip emojis & pictographs
    out = _EMOJI_RE.sub(" ", out)

    # Normalize tildes (~, ～, 〜)
    connector = _range_connector(language)
    out = _NUM_RANGE_RE.sub(lambda m: f"{m.group(1)}{connector}{m.group(2)}", out)
    out = _TILDE_AFTER_PUNCT_RE.sub(r"\1", out)
    out = _TILDE_BEFORE_PUNCT_RE.sub(r"\1", out)
    out = _TILDE_LINE_END_RE.sub("", out)
    out = _TILDE_MID_WORD_RE.sub(",", out)
    out = _TILDE_ANY_RE.sub("", out)

    # Collapse repeated punctuation & whitespace
    out = _ELLIPSIS_RE.sub("...", out)
    out = _MIXED_BANG_QUEST_RE.sub("?!", out)
    out = _MULTI_BANG_RE.sub("!", out)
    out = _MULTI_QUEST_RE.sub("?", out)
    out = _MULTI_FBANG_RE.sub("！", out)
    out = _MULTI_FQUEST_RE.sub("？", out)

    out = _HSPACE_RE.sub(" ", out)
    out = re.sub(r" *\n *", "\n", out)
    out = _MULTI_NL_RE.sub("\n\n", out).strip()

    return out if out else text.strip()
