"""Unit tests for TTSEngine parameter resolution precedence."""

from __future__ import annotations

from pathlib import Path

from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.schemas import SpeechRequest
from tts_designer.voices import VoiceProfile, VoiceRegistry


def _make_engine(tmp_path: Path, **setting_overrides) -> TTSEngine:
    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
        **setting_overrides,
    )
    reg = VoiceRegistry(tmp_path)
    mgr = ModelManager(idle_timeout_seconds=0.0)
    return TTSEngine(settings, mgr, reg)


def test_resolve_synth_params_sampling_and_pause_precedence(tmp_path: Path) -> None:
    eng = _make_engine(
        tmp_path,
        temperature=0.9,
        top_p=1.0,
        repetition_penalty=1.05,
        sentence_pause_ms=1000,
        paragraph_pause_ms=2000,
    )
    profile = VoiceProfile(
        name="docu",
        mode="custom_voice",
        speaker="Ryan",
        language="English",
        sampling_preset="stable",  # 0.7 / 0.9 / 1.15
        pause_preset="xs",  # 600 / 1200
        target_lufs=-19.0,
    )

    # Profile presets override global settings when request omits them
    p_profile = eng._resolve_synth_params(
        SpeechRequest(input="Hello world", voice="docu"),
        profile,
    )
    assert p_profile.temperature == 0.7
    assert p_profile.top_p == 0.9
    assert p_profile.repetition_penalty == 1.15
    assert p_profile.eff_sent_ms == 600
    assert p_profile.eff_para_ms == 1200
    assert p_profile.eff_lufs == -19.0
    assert p_profile.eff_loudnorm is True

    # Request presets override profile presets, and explicit numerics override request presets
    p_req = eng._resolve_synth_params(
        SpeechRequest(
            input="Hello world",
            voice="docu",
            sampling_preset="strict",  # 0.4 / 0.8 / 1.22
            temperature=0.55,
            pause_preset="2xs",  # 400 / 800
            sentence_pause_ms=250,
            target_lufs=-14.0,
        ),
        profile,
    )
    assert p_req.temperature == 0.55
    assert p_req.top_p == 0.8
    assert p_req.repetition_penalty == 1.22
    assert p_req.eff_sent_ms == 250
    assert p_req.eff_para_ms == 800
    assert p_req.eff_lufs == -14.0
    assert p_req.eff_loudnorm is True


def test_resolve_synth_params_target_lufs_loudnorm_interaction(tmp_path: Path) -> None:
    eng = _make_engine(tmp_path, normalize_loudness=False, target_lufs=-16.0)
    profile = VoiceProfile(name="sohee", mode="custom_voice", speaker="Sohee", language="Korean")

    # Global normalize_loudness=False stays False when request omits both
    p_default = eng._resolve_synth_params(
        SpeechRequest(input="안녕하세요", voice="sohee"),
        profile,
    )
    assert p_default.eff_loudnorm is False

    # Explicit request target_lufs enables loudnorm unless normalize_loudness=False
    p_auto_on = eng._resolve_synth_params(
        SpeechRequest(input="안녕하세요", voice="sohee", target_lufs=-14.0),
        profile,
    )
    assert p_auto_on.eff_loudnorm is True
    assert p_auto_on.eff_lufs == -14.0

    # Explicit normalize_loudness=False wins even when target_lufs is provided
    p_explicit_off = eng._resolve_synth_params(
        SpeechRequest(
            input="안녕하세요",
            voice="sohee",
            target_lufs=-14.0,
            normalize_loudness=False,
        ),
        profile,
    )
    assert p_explicit_off.eff_loudnorm is False
