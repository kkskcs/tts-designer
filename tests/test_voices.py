"""Tests for VoiceRegistry loading, profile resolution, readiness, and hot-reload."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tts_designer.voices import VoiceNotFoundError, VoiceRegistry


def _write_profiles(path: Path, extra_voices: str = "") -> None:
    content = f"""
default_voice: sohee
openai_aliases:
  alloy: sohee
voices:
  sohee:
    mode: custom_voice
    speaker: Sohee
    language: Korean
  ryan:
    mode: custom_voice
    speaker: Ryan
    language: English
{extra_voices}
"""
    path.write_text(content.strip() + "\n", encoding="utf-8")


def test_resolve_profile_and_legacy_yaml_compatibility(tmp_path: Path) -> None:
    cfg = tmp_path / "profiles.yaml"
    _write_profiles(cfg)
    reg = VoiceRegistry(cfg, tmp_path)

    assert cfg.is_file()
    assert not (tmp_path / "voices" / "sohee" / "profile.yaml").exists()
    assert not (tmp_path / "voices" / "ryan" / "profile.yaml").exists()

    assert reg.resolve("SOHEE").speaker == "Sohee"
    assert reg.resolve("Ryan").name == "ryan"
    with pytest.raises(VoiceNotFoundError):
        reg.resolve(None)
    with pytest.raises(VoiceNotFoundError):
        reg.resolve("alloy")


def test_unknown_voice_raises(tmp_path: Path) -> None:
    cfg = tmp_path / "profiles.yaml"
    _write_profiles(cfg)
    reg = VoiceRegistry(cfg, tmp_path)

    with pytest.raises(VoiceNotFoundError):
        reg.resolve("nonexistent")


def test_clone_voice_readiness(tmp_path: Path) -> None:
    ref_wav = tmp_path / "ref.wav"
    ref_wav.write_bytes(b"RIFF....")
    cfg = tmp_path / "profiles.yaml"
    _write_profiles(
        cfg,
        extra_voices="""
  clone_ready:
    mode: clone
    ref_audio: ref.wav
    ref_text: "안녕하세요"
    language: Korean
  clone_missing_file:
    mode: clone
    ref_audio: missing.wav
    ref_text: "안녕하세요"
  clone_missing_text:
    mode: clone
    ref_audio: ref.wav
""",
    )
    reg = VoiceRegistry(cfg, tmp_path)

    assert reg.is_ready(reg.resolve("clone_ready")) == (True, None)
    ready_file, err_file = reg.is_ready(reg.resolve("clone_missing_file"))
    assert not ready_file and "not found" in (err_file or "")
    ready_text, err_text = reg.is_ready(reg.resolve("clone_missing_text"))
    assert not ready_text and "ref_text" in (err_text or "")


def test_hot_reload_on_mtime_change(tmp_path: Path) -> None:
    cfg = tmp_path / "profiles.yaml"
    _write_profiles(cfg)
    reg = VoiceRegistry(cfg, tmp_path)

    with pytest.raises(VoiceNotFoundError):
        reg.resolve("new_voice")

    _write_profiles(
        cfg,
        extra_voices="""
  new_voice:
    mode: custom_voice
    speaker: Vivian
    language: English
""",
    )
    stat = cfg.stat()
    os.utime(cfg, (stat.st_atime + 2, stat.st_mtime + 2))

    assert reg.resolve("new_voice").speaker == "Vivian"


def test_auto_migrates_per_folder_profile_yaml_into_single_file(tmp_path: Path) -> None:
    sohee_dir = tmp_path / "voices" / "sohee"
    sohee_dir.mkdir(parents=True, exist_ok=True)
    (sohee_dir / "profile.yaml").write_text(
        "name: sohee\nmode: custom_voice\nspeaker: Sohee\nlanguage: Korean\n",
        encoding="utf-8",
    )

    clone_dir = tmp_path / "voices" / "my-clone"
    clone_dir.mkdir(parents=True, exist_ok=True)
    (clone_dir / "ref.wav").write_bytes(b"RIFF....")
    (clone_dir / "avatar.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (clone_dir / "profile.yaml").write_text(
        "name: my-clone\nmode: clone\nlanguage: Korean\nref_audio: ref.wav\nref_text: 안녕하세요\navatar: avatar.png\nfavorite: true\n",
        encoding="utf-8",
    )

    cfg = tmp_path / "voices" / "profiles.yaml"
    reg = VoiceRegistry(cfg, tmp_path)

    assert cfg.is_file()
    assert not (sohee_dir / "profile.yaml").exists()
    assert not sohee_dir.exists()
    assert not (clone_dir / "profile.yaml").exists()
    assert (clone_dir / "ref.wav").is_file()
    assert (clone_dir / "avatar.png").is_file()

    my_clone = reg.resolve("my-clone")
    assert my_clone.ref_audio == "voices/my-clone/ref.wav"
    assert my_clone.avatar == "voices/my-clone/avatar.png"
    assert my_clone.favorite is True
    assert reg.is_ready(my_clone) == (True, None)
    assert reg.resolve("sohee").speaker == "Sohee"
