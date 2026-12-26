"""Sentence-first, word/어절-counted text chunking for long-form TTS synthesis."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

BreakKind = Literal["none", "clause", "sentence", "paragraph"]
UnspacedSegmenter = Callable[[str], list[str]]

_DOT_PLACEHOLDER = "\uE000"
_CJK_END_CHARS = frozenset("。！？，、」』）】")
_HAS_UNSPACED_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
_HAS_KANA_RE = re.compile(r"[\u3040-\u30ff]")

_DECIMAL_DOT_RE = re.compile(r"(?<=\d)\.(?=\d)")
_ABBREV_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|etc|e\.g|i\.e|Fig|No|Inc|Ltd|Co|U\.S|U\.K|a\.m|p\.m)\.",
    flags=re.IGNORECASE,
)
_INITIAL_RE = re.compile(r"(?<![A-Za-z])([A-Za-z])\.(?=\s+[A-Z])")
_SENTENCE_END_RE = re.compile(
    r"(?:[。！？]+[」』）】\"'”’)\]]*|[.!?]+[\"'”’)\]]*(?=\s+|$))"
)
_LINE_SENTENCE_END_RE = re.compile(
    r"(?:[。！？]+[」』）】\"'”’)\]]*|[.!?]+[\"'”’)\]]*)$"
)
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[,;:—–、，；：])\s*")
_PUNCT_ONLY_RE = re.compile(r"^[\s.!?。！？,;:—–、，；：\"'”’)\]」』）】]+$")


@dataclass(frozen=True)
class TextChunk:
    """Single synthesis chunk paired with the break kind following it."""

    text: str
    break_after: BreakKind = "none"


def _protect_periods(text: str) -> str:
    protected = _DECIMAL_DOT_RE.sub(_DOT_PLACEHOLDER, text)
    protected = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", _DOT_PLACEHOLDER), protected)
    protected = _INITIAL_RE.sub(lambda m: f"{m.group(1)}{_DOT_PLACEHOLDER}", protected)
    return protected


def _restore_periods(text: str) -> str:
    return text.replace(_DOT_PLACEHOLDER, ".")


@lru_cache(maxsize=2)
def _load_budoux_parser(kind: Literal["ja", "zh"]):
    try:
        import budoux
    except ImportError:
        return None
    if kind == "ja":
        return budoux.load_default_japanese_parser()
    return budoux.load_default_simplified_chinese_parser()


def default_unspaced_segmenter(token: str) -> list[str]:
    """Segment unspaced Japanese/Chinese tokens into natural phrases via budoux."""
    kind: Literal["ja", "zh"] = "ja" if _HAS_KANA_RE.search(token) else "zh"
    parser = _load_budoux_parser(kind)
    if parser is not None:
        parts = [p for p in parser.parse(token) if p]
        if len(parts) > 1:
            return parts
    return [token[i : i + 3] for i in range(0, len(token), 3)]


def split_into_words(
    text: str,
    unspaced_segmenter: UnspacedSegmenter | None = None,
) -> list[str]:
    """Split text into word/어절 tokens (and budoux phrases for unspaced JA/ZH)."""
    segmenter = unspaced_segmenter or default_unspaced_segmenter
    tokens: list[str] = []
    for tok in text.split():
        if _HAS_UNSPACED_CJK_RE.search(tok) and len(tok) > 3:
            parts = [p for p in segmenter(tok) if p]
            if parts:
                tokens.extend(parts)
                continue
            tokens.extend(tok[i : i + 3] for i in range(0, len(tok), 3))
        else:
            tokens.append(tok)
    return tokens


def count_words(
    text: str,
    unspaced_segmenter: UnspacedSegmenter | None = None,
) -> int:
    """Return word/어절 count of *text*."""
    return len(split_into_words(text, unspaced_segmenter))


def _join_units(prev: str, nxt: str) -> str:
    if not prev:
        return nxt
    if prev[-1] in _CJK_END_CHARS or (
        _HAS_UNSPACED_CJK_RE.search(prev[-1]) and _HAS_UNSPACED_CJK_RE.search(nxt[0])
    ):
        return prev + nxt
    return f"{prev} {nxt}"


def _join_word_tokens(tokens: list[str]) -> str:
    out = ""
    for tok in tokens:
        if not out:
            out = tok
        elif _HAS_UNSPACED_CJK_RE.search(out[-1]) and _HAS_UNSPACED_CJK_RE.search(tok[0]):
            out += tok
        else:
            out += " " + tok
    return out


def _split_sentences(line: str) -> list[str]:
    protected = _protect_periods(line.strip())
    if not protected:
        return []

    raw_parts: list[str] = []
    pos = 0
    for match in _SENTENCE_END_RE.finditer(protected):
        seg = protected[pos : match.end()].strip()
        if seg:
            raw_parts.append(seg)
        pos = match.end()
    tail = protected[pos:].strip()
    if tail:
        raw_parts.append(tail)

    merged: list[str] = []
    for part in raw_parts:
        restored = _restore_periods(part)
        if merged and _PUNCT_ONLY_RE.match(restored):
            merged[-1] = f"{merged[-1]}{restored}"
        else:
            merged.append(restored)
    return merged


def _split_words_balanced(
    text: str,
    max_words: int,
    unspaced_segmenter: UnspacedSegmenter | None,
) -> list[str]:
    words = split_into_words(text, unspaced_segmenter)
    if not words:
        return []
    if len(words) <= max_words:
        return [text.strip()]
    n_groups = math.ceil(len(words) / max_words)
    group_size = math.ceil(len(words) / n_groups)
    return [
        _join_word_tokens(words[i : i + group_size])
        for i in range(0, len(words), group_size)
    ]


def _split_oversized_sentence(
    sentence: str,
    max_words: int,
    unspaced_segmenter: UnspacedSegmenter | None,
) -> list[str]:
    text = sentence.strip()
    if not text:
        return []
    if count_words(text, unspaced_segmenter) <= max_words:
        return [text]

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c and c.strip()]
    if len(clauses) <= 1:
        return _split_words_balanced(text, max_words, unspaced_segmenter)

    out: list[str] = []
    cur = ""
    cur_words = 0
    for clause in clauses:
        clause_words = count_words(clause, unspaced_segmenter)
        if clause_words > max_words:
            if cur:
                out.append(cur)
                cur = ""
                cur_words = 0
            out.extend(_split_words_balanced(clause, max_words, unspaced_segmenter))
            continue
        if cur and cur_words + clause_words <= max_words:
            cur = _join_units(cur, clause)
            cur_words += clause_words
        else:
            if cur:
                out.append(cur)
            cur = clause
            cur_words = clause_words
    if cur:
        out.append(cur)
    return out


def _join_sentence_units(prev: str, nxt: str, *, new_line: bool = False) -> str:
    if not prev:
        return nxt
    if new_line:
        return f"{prev}\n{nxt}"
    return _join_units(prev, nxt)


def _split_paragraph_chunks(
    paragraph: str,
    max_words: int,
    min_words: int,
    unspaced_segmenter: UnspacedSegmenter | None,
) -> list[tuple[str, BreakKind]]:
    raw_lines = [ln.strip() for ln in paragraph.split("\n") if ln.strip()]
    if not raw_lines:
        return []

    # Merge consecutive lines when the previous line did not end with sentence-ending punctuation
    # (e.g. wrapped prose or comma-terminated lines), so mid-sentence line wraps do not create pauses.
    lines: list[str] = []
    for ln in raw_lines:
        if lines and not _LINE_SENTENCE_END_RE.search(lines[-1]):
            lines[-1] = _join_units(lines[-1], ln)
        else:
            lines.append(ln)

    raw_sentences: list[tuple[str, bool]] = []
    for line_idx, line in enumerate(lines):
        sents = _split_sentences(line)
        for s_idx, sent in enumerate(sents):
            raw_sentences.append((sent, line_idx > 0 and s_idx == 0))

    if not raw_sentences:
        return []

    merged_sents: list[str] = []
    pending_prefix = ""
    pending_words = 0

    for sent, starts_new_line in raw_sentences:
        sent_words = count_words(sent, unspaced_segmenter)
        if sent_words <= min_words:
            if merged_sents:
                prev_words = count_words(merged_sents[-1], unspaced_segmenter)
                if prev_words + sent_words <= max_words:
                    merged_sents[-1] = _join_sentence_units(
                        merged_sents[-1], sent, new_line=starts_new_line
                    )
                    continue
            if pending_prefix:
                if pending_words + sent_words <= max_words:
                    pending_prefix = _join_sentence_units(
                        pending_prefix, sent, new_line=starts_new_line
                    )
                    pending_words += sent_words
                else:
                    merged_sents.append(pending_prefix)
                    pending_prefix = sent
                    pending_words = sent_words
            else:
                pending_prefix = sent
                pending_words = sent_words
            continue

        if pending_prefix:
            if pending_words + sent_words <= max_words:
                merged_sents.append(
                    _join_sentence_units(pending_prefix, sent, new_line=starts_new_line)
                )
            else:
                merged_sents.append(pending_prefix)
                merged_sents.append(sent)
            pending_prefix = ""
            pending_words = 0
        else:
            merged_sents.append(sent)

    if pending_prefix:
        if merged_sents:
            prev_words = count_words(merged_sents[-1], unspaced_segmenter)
            if prev_words + pending_words <= max_words + min_words:
                merged_sents[-1] = _join_units(merged_sents[-1], pending_prefix)
            else:
                merged_sents.append(pending_prefix)
        else:
            merged_sents.append(pending_prefix)

    out: list[tuple[str, BreakKind]] = []
    for sent in merged_sents:
        parts = _split_oversized_sentence(sent, max_words, unspaced_segmenter)
        if not parts:
            continue
        for idx, part in enumerate(parts):
            brk: BreakKind = "clause" if idx < len(parts) - 1 else "sentence"
            out.append((part, brk))
    return out


def chunk_text(
    text: str,
    *,
    max_words: int = 25,
    min_words: int = 1,
    unspaced_segmenter: UnspacedSegmenter | None = None,
) -> list[TextChunk]:
    """Split text into sentence-level chunks bounded by ``max_words``.

    Each sentence becomes its own chunk so inter-sentence and inter-paragraph pauses
    are applied consistently, while tiny sentences (``<= min_words``) are merged with
    an adjacent sentence to keep clone voices stable. Oversized sentences split at
    clause or balanced word/어절 boundaries with ``break_after="clause"`` (0ms pause
    + crossfade).
    """
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return []

    limit = int(max_words)
    if limit <= 0:
        return [TextChunk(text=cleaned, break_after="none")]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", cleaned) if p.strip()]
    if not paragraphs:
        return [TextChunk(text=cleaned, break_after="none")]

    para_chunks: list[list[tuple[str, BreakKind]]] = []
    eff_min = max(0, int(min_words))
    for para in paragraphs:
        items = _split_paragraph_chunks(para, limit, eff_min, unspaced_segmenter)
        if items:
            para_chunks.append(items)

    if not para_chunks:
        return [TextChunk(text=cleaned, break_after="none")]

    result: list[TextChunk] = []
    total_paras = len(para_chunks)
    for p_idx, items in enumerate(para_chunks):
        is_last_para = p_idx == total_paras - 1
        for c_idx, (item, brk) in enumerate(items):
            is_last_in_para = c_idx == len(items) - 1
            if is_last_in_para:
                final_brk: BreakKind = "none" if is_last_para else "paragraph"
            else:
                final_brk = brk
            result.append(TextChunk(text=item, break_after=final_brk))
    return result
