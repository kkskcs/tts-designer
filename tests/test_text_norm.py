"""Tests for TTS input text normalization."""

from __future__ import annotations

from tts_designer.text_norm import normalize_tts_text


def test_numeric_range_tilde_by_language() -> None:
    assert normalize_tts_text("5~10분 걸립니다.", "Korean") == "5에서 10분 걸립니다."
    assert normalize_tts_text("1.5 ~ 2.5 seconds", "English") == "1.5 to 2.5 seconds"
    assert normalize_tts_text("3～5分です。", "Japanese") == "3から5分です。"
    assert normalize_tts_text("1~3天", "Chinese") == "1到3天"


def test_expressive_tilde_emoji_markdown_and_punctuation_cleanup() -> None:
    raw = "# 제목입니다\n**정말** 멋져요~~~ 😊🎉!! [링크](https://example.com) `code`??...."
    cleaned = normalize_tts_text(raw, "Korean")
    assert cleaned == "제목입니다\n정말 멋져요! 링크 code?..."


def test_mid_sentence_tilde_and_control_chars_and_empty_fallback() -> None:
    assert normalize_tts_text("안녕\u200b하세요~ 반가워요~", "Korean") == "안녕하세요, 반가워요"
    assert normalize_tts_text("~~~", "Korean") == "~~~"
