"""Tests for SQLite-backed VoiceRegistry CRUD, readiness, rename/duplicate/delete, and sharing."""

from __future__ import annotations

from pathlib import Path

import pytest

from tts_designer.voices import VoiceNotFoundError, VoiceProfile, VoiceRegistry


def _seed_defaults(reg: VoiceRegistry) -> None:
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            speaker="Sohee",
            language="Korean",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="ryan",
            mode="custom_voice",
            speaker="Ryan",
            language="English",
        )
    )


def test_resolve_profile_case_insensitive_and_unknown_raises(tmp_path: Path) -> None:
    reg = VoiceRegistry(tmp_path)
    _seed_defaults(reg)

    assert (tmp_path / "tts_designer.db").is_file()
    assert reg.resolve("SOHEE").speaker == "Sohee"
    assert reg.resolve("Ryan").name == "ryan"

    with pytest.raises(VoiceNotFoundError):
        reg.resolve(None)
    with pytest.raises(VoiceNotFoundError):
        reg.resolve("nonexistent")
    reg.close()


def test_clone_voice_readiness(tmp_path: Path) -> None:
    ref_wav = tmp_path / "ref.wav"
    ref_wav.write_bytes(b"RIFF....")
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="clone_ready",
            mode="clone",
            ref_audio="ref.wav",
            ref_text="안녕하세요",
            language="Korean",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="clone_missing_file",
            mode="clone",
            ref_audio="missing.wav",
            ref_text="안녕하세요",
            language="Korean",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="clone_missing_text",
            mode="clone",
            ref_audio="ref.wav",
            language="Korean",
        )
    )

    assert reg.is_ready(reg.resolve("clone_ready")) == (True, None)
    ready_file, err_file = reg.is_ready(reg.resolve("clone_missing_file"))
    assert not ready_file and "not found" in (err_file or "")
    ready_text, err_text = reg.is_ready(reg.resolve("clone_missing_text"))
    assert not ready_text and "ref_text" in (err_text or "")
    reg.close()


def test_cross_instance_sqlite_visibility(tmp_path: Path) -> None:
    reg1 = VoiceRegistry(tmp_path)
    _seed_defaults(reg1)
    reg2 = VoiceRegistry(tmp_path)

    with pytest.raises(VoiceNotFoundError):
        reg2.resolve("new_voice")

    reg1.upsert_profile(
        VoiceProfile(
            name="new_voice",
            mode="custom_voice",
            speaker="Vivian",
            language="English",
        )
    )

    assert reg2.resolve("new_voice").speaker == "Vivian"
    reg1.close()
    reg2.close()


def test_rename_duplicate_and_delete_profile(tmp_path: Path) -> None:
    reg = VoiceRegistry(tmp_path)
    ref_rel = reg.save_reference_audio("src-voice", b"RIFF....")
    av_rel = reg.save_avatar_image("src-voice", b"\x89PNG\r\n\x1a\n")
    reg.upsert_profile(
        VoiceProfile(
            name="src-voice",
            display_name="Source",
            mode="clone",
            language="Korean",
            ref_audio=ref_rel,
            ref_text="안녕하세요",
            avatar=av_rel,
            tags=["warm", "calm"],
        )
    )

    dup = reg.duplicate_profile("src-voice", new_name="dup-voice")
    assert dup.ref_audio == "voices/dup-voice/ref.wav"
    assert dup.avatar == "voices/dup-voice/avatar.png"
    assert (tmp_path / "voices" / "dup-voice" / "ref.wav").is_file()

    renamed = reg.rename_profile("dup-voice", "renamed-voice")
    assert renamed.ref_audio == "voices/renamed-voice/ref.wav"
    assert (tmp_path / "voices" / "renamed-voice" / "ref.wav").is_file()
    assert not (tmp_path / "voices" / "dup-voice").exists()

    assert reg.delete_profile("renamed-voice") is True
    assert not (tmp_path / "voices" / "renamed-voice").exists()
    with pytest.raises(VoiceNotFoundError):
        reg.get_profile("renamed-voice")
    reg.close()
