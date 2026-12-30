"""Unit tests for shared VoiceService domain operations."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.schemas import VoiceClipRequest, VoiceDuplicateRequest, VoicePatchRequest
from tts_designer.voice_service import VoiceService
from tts_designer.voices import VoiceConfigurationError, VoiceProfile, VoiceRegistry


def _make_service(tmp_path: Path) -> tuple[VoiceService, VoiceRegistry]:
    ref_wav = tmp_path / "ref.wav"
    sf.write(ref_wav, np.full(24000 * 3, 0.2, dtype=np.float32), 24000, subtype="PCM_16")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="clone-src",
            display_name="Clone Source",
            mode="clone",
            gender="male",
            language="English",
            ref_audio="ref.wav",
            ref_text="Original reference text.",
            tags=["docu"],
        )
    )
    mgr = ModelManager(idle_timeout_seconds=0.0)
    eng = TTSEngine(settings, mgr, reg)
    return VoiceService(reg, mgr, eng, settings), reg


def test_patch_voice_enforces_publish_and_deprecate_guards(tmp_path: Path) -> None:
    svc, _reg = _make_service(tmp_path)

    published = svc.patch_voice("clone-src", VoicePatchRequest(published=True))
    assert published.published is True

    with pytest.raises(VoiceConfigurationError, match="published"):
        svc.patch_voice("clone-src", VoicePatchRequest(display_name="Changed"))

    with pytest.raises(VoiceConfigurationError, match="both published and deprecated"):
        svc.patch_voice("clone-src", VoicePatchRequest(deprecated=True))


@pytest.mark.asyncio
async def test_clip_and_duplicate_voice_guards_and_overrides(tmp_path: Path) -> None:
    svc, _reg = _make_service(tmp_path)

    clipped, dur = await svc.clip_voice(
        "clone-src",
        VoiceClipRequest(start_sec=0.0, end_sec=1.5, new_name="clone-clip", tags=["#clipped"]),
    )
    assert clipped.name == "clone-clip"
    assert clipped.tags == ["clipped"]
    assert 0.5 <= dur <= 2.0

    with pytest.raises(VoiceConfigurationError, match="already exists"):
        await svc.clip_voice(
            "clone-src",
            VoiceClipRequest(start_sec=0.0, end_sec=1.5, new_name="clone-clip"),
        )

    with pytest.raises(VoiceConfigurationError, match="start_sec and end_sec"):
        await svc.duplicate_voice(
            "clone-src",
            VoiceDuplicateRequest(new_name="clone-dup", start_sec=0.5),
        )

    dup = await svc.duplicate_voice(
        "clone-src",
        VoiceDuplicateRequest(new_name="clone-dup"),
        display_name="Duplicated",
        sampling_preset="stable",
        target_lufs=-14.0,
    )
    assert dup.name == "clone-dup"
    assert dup.display_name == "Duplicated"
    assert dup.sampling_preset == "stable"
    assert dup.target_lufs == -14.0
