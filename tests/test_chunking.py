"""Tests for sentence-first word/어절-counted chunking, stitching, and API integration."""

from __future__ import annotations

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from tts_designer.audio import stitch_audio_chunks
from tts_designer.chunking import chunk_text, count_words, split_into_words
from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


def test_chunk_text_short_passthrough_and_empty() -> None:
    assert chunk_text("   \n\n  ") == []
    # Two normal (> 1 word) sentences split into 2 chunks even when total words <= max_words
    chunks = chunk_text("Hello world. Nice to meet you.", max_words=25)
    assert len(chunks) == 2
    assert chunks[0].break_after == "sentence"
    assert chunks[1].break_after == "none"

    two_sents = chunk_text("안녕하세요 여러분. 오늘 날씨가 참 맑습니다.", max_words=25)
    assert len(two_sents) == 2
    assert two_sents[0].break_after == "sentence"
    assert two_sents[1].break_after == "none"

    # Comma-terminated single newlines stay inside the same sentence (no mid-sentence pause)
    wrapped_comma = (
        "찬 바람이 불고 거리에 캐럴이 들리는 12월이 오면,\n"
        "주식 시장에서도 매년 빠지지 않고 나오는 말이 있습니다.\n"
        "바로 산타 랠리입니다."
    )
    wrapped_chunks = chunk_text(wrapped_comma, max_words=25)
    assert len(wrapped_chunks) == 2
    assert wrapped_chunks[0].text == (
        "찬 바람이 불고 거리에 캐럴이 들리는 12월이 오면, "
        "주식 시장에서도 매년 빠지지 않고 나오는 말이 있습니다."
    )
    assert wrapped_chunks[0].break_after == "sentence"
    assert wrapped_chunks[1].text == "바로 산타 랠리입니다."
    assert wrapped_chunks[1].break_after == "none"


def test_chunk_text_merges_short_sentences_and_balances_oversized() -> None:
    # Short trailing sentence (<= min_words) merges with previous sentence instead of stranding
    text = (
        "오늘 아침 서울은 아주 맑고 선선한 날씨를 보이고 있습니다. "
        "오후부터는 구름이 조금씩 많아지겠지만 비 소식은 없겠습니다. "
        "좋네요."
    )
    chunks = chunk_text(text, max_words=25, min_words=3)
    assert len(chunks) == 2
    assert chunks[0].break_after == "sentence"
    assert chunks[-1].text.endswith("좋네요.")
    assert chunks[-1].break_after == "none"

    # Oversized 40-word sentence without punctuation splits evenly (20 + 20) with break_after="clause"
    words_40 = [f"어절{i}" for i in range(40)]
    long_sent = " ".join(words_40)
    bal_chunks = chunk_text(long_sent, max_words=25)
    assert len(bal_chunks) == 2
    assert bal_chunks[0].break_after == "clause"
    assert bal_chunks[1].break_after == "none"
    assert count_words(bal_chunks[0].text) == 20
    assert count_words(bal_chunks[1].text) == 20
    assert " ".join(c.text for c in bal_chunks) == long_sent


def test_chunk_text_unspaced_cjk_segmenter_hook() -> None:
    # Real budoux segmentation on unspaced Japanese & Chinese (no fixed 3-char cuts)
    ja_sent = "今朝のソウルは晴れて爽やかな天気になっています"
    ja_words = split_into_words(ja_sent)
    assert "ソウルは" in ja_words
    ja_chunks = chunk_text(ja_sent, max_words=3, min_words=1)
    assert len(ja_chunks) >= 2
    assert "".join(c.text for c in ja_chunks) == ja_sent
    assert all(" " not in c.text for c in ja_chunks)

    zh_sent = "今天早上首尔天气晴朗凉爽非常适合外出活动"
    zh_words = split_into_words(zh_sent)
    assert "天气晴朗" in zh_words
    zh_chunks = chunk_text(zh_sent, max_words=5, min_words=1)
    assert len(zh_chunks) >= 2
    assert "".join(c.text for c in zh_chunks) == zh_sent
    assert all(" " not in c.text for c in zh_chunks)

    # Explicit custom segmenter override still works
    unspaced = "日本語のテスト文節ごとに分割されるべき長い文字列です"
    chunks = chunk_text(
        unspaced,
        max_words=4,
        min_words=1,
        unspaced_segmenter=lambda s: [s[i : i + 3] for i in range(0, len(s), 3)],
    )
    assert len(chunks) >= 2
    assert "".join(c.text for c in chunks) == unspaced
    assert all(" " not in c.text for c in chunks)


def test_chunk_text_paragraphs_and_multilingual_boundaries() -> None:
    text = (
        "첫 번째 문장입니다. 두 번째 문장도 이어집니다! 세 번째 문장인가요?\n\n"
        "これは日本語のテストです。次の文も続きます！\n\n"
        'Dr. Smith said "3.14 is pi," e.g. in the U.S. geometry class. Another sentence follows.'
    )
    chunks = chunk_text(text, max_words=8, min_words=2)
    assert len(chunks) >= 4
    assert chunks[-1].break_after == "none"
    assert any(c.break_after == "paragraph" for c in chunks[:-1])
    assert any(c.break_after == "sentence" for c in chunks[:-1])

    joined = "\n".join(c.text for c in chunks)
    assert "3.14" in joined
    assert "Dr. Smith" in joined
    assert "e.g." in joined
    assert "U.S." in joined


def test_chunk_text_japanese_weighting_and_traditional_chinese() -> None:
    ja_long = (
        "何百年ものあいだ、梅雨の湿気や冬の乾燥、さらには度重なる地震に耐えながら"
        "立ち続けてきた建物には、自然と対立するのではなく、その変化を受け入れて"
        "しなやかに受け流す知恵が込められています。"
    )
    ja_long_chunks = chunk_text(ja_long, max_words=25)
    assert len(ja_long_chunks) >= 2
    assert ja_long_chunks[0].break_after == "clause"
    assert "".join(c.text for c in ja_long_chunks) == ja_long
    assert all(" " not in c.text for c in ja_long_chunks)

    ja_normal = "やがて時代が進み、効率や均質さが求められる現代においても、この伝統的な技術は新しい形で受け継がれています。"
    assert len(chunk_text(ja_normal, max_words=25)) == 1

    zh_trad = "在這些繁華的綠洲市集裡，來自東方的造紙術與指南針遇見了西方的玻璃工藝與天文曆法。"
    zh_trad_words = split_into_words(zh_trad)
    assert "市集" in zh_trad_words
    assert "指南針" in zh_trad_words

    zh_quotes = "《絲綢之路》寫道：“真正的連接從來不只是距離的縮短。”這句話令人深思。"
    zh_quote_chunks = chunk_text(zh_quotes, max_words=10, min_words=1)
    assert "".join(c.text for c in zh_quote_chunks) == zh_quotes
    assert all(" " not in c.text for c in zh_quote_chunks)


def test_stitch_audio_chunks_crossfade_pauses_and_outer_edges() -> None:
    sr = 24000
    tone_a = (0.3 * np.sin(2.0 * np.pi * 220.0 * np.arange(sr // 4) / sr)).astype(np.float32)
    tone_b = (0.3 * np.sin(2.0 * np.pi * 330.0 * np.arange(sr // 4) / sr)).astype(np.float32)

    single = stitch_audio_chunks([tone_a], sr)
    assert np.allclose(single, tone_a, atol=1e-5)

    direct = stitch_audio_chunks(
        [tone_a, tone_b],
        sr,
        break_kinds=["none"],
        crossfade_sec=0.05,
        trim_internal_silence=False,
    )
    clause_stitched = stitch_audio_chunks(
        [tone_a, tone_b],
        sr,
        break_kinds=["clause"],
        crossfade_sec=0.05,
        sentence_pause_sec=0.30,
        trim_internal_silence=False,
    )
    xfade_samples = int(round(sr * 0.05))
    assert len(direct) == len(tone_a) + len(tone_b) - xfade_samples
    assert len(clause_stitched) == len(direct)

    sent_stitched = stitch_audio_chunks(
        [tone_a, tone_b],
        sr,
        break_kinds=["sentence"],
        crossfade_sec=0.02,
        sentence_pause_sec=0.14,
        paragraph_pause_sec=0.38,
        trim_internal_silence=False,
    )
    para_stitched = stitch_audio_chunks(
        [tone_a, tone_b],
        sr,
        break_kinds=["paragraph"],
        crossfade_sec=0.02,
        sentence_pause_sec=0.14,
        paragraph_pause_sec=0.38,
        trim_internal_silence=False,
    )
    assert len(para_stitched) > len(sent_stitched)

    pad = np.zeros(int(sr * 0.25), dtype=np.float32)
    chunk1 = np.concatenate([pad, tone_a, pad])
    chunk2 = np.concatenate([pad, tone_b, pad])
    trimmed = stitch_audio_chunks(
        [chunk1, chunk2],
        sr,
        break_kinds=["sentence"],
        sentence_pause_sec=0.10,
        trim_internal_silence=True,
    )
    assert len(trimmed) < len(chunk1) + len(chunk2)
    assert np.max(np.abs(trimmed[: int(sr * 0.20)])) < 1e-4
    assert np.max(np.abs(trimmed[-int(sr * 0.20) :])) < 1e-4


class _FakeChunkResult:
    def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
        self.audio = audio
        self.sample_rate = sample_rate


class _FakeChunkCloneModel:
    sample_rate = 24000

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.embed_calls = 0

    def extract_speaker_embedding(self, audio: np.ndarray, sr: int = 24000) -> np.ndarray:
        assert sr == 24000
        self.embed_calls += 1
        arr = np.asarray(audio, dtype=np.float32).reshape(-1)
        mean_val = float(arr.mean()) if arr.size else 0.0
        if mean_val >= 0.0:
            return np.array([1.0, 0.0, 0.0], dtype=np.float32)
        return np.array([0.0, 1.0, 0.0], dtype=np.float32)

    def generate_custom_voice(self, **kwargs):
        self.calls.append({"mode": "custom_voice", **kwargs})
        t = np.linspace(0.0, 0.15, int(24000 * 0.15), endpoint=False)
        yield _FakeChunkResult((0.25 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    def generate(self, **kwargs):
        self.calls.append({"mode": "clone", **kwargs})
        yield _FakeChunkResult(np.full(int(24000 * 0.15), 0.2, dtype=np.float32))


def test_long_text_api_chunking_and_timings(tmp_path) -> None:
    ref_wav = tmp_path / "ref.wav"
    sf.write(ref_wav, np.full(24000, 0.2, dtype=np.float32), 24000, subtype="PCM_16")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="my-clone",
            mode="clone",
            gender="female",
            language="Korean",
            ref_audio="ref.wav",
            ref_text="안녕하세요",
        )
    )

    model = _FakeChunkCloneModel()
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: model,
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(
        settings,
        mgr,
        reg,
        transcriber=lambda _path, **_kw: {
            "text": "장문 테스트",
            "segments": [{"words": [{"word": "장문", "start": 0.0, "end": 0.15}]}],
        },
    )

    long_text = (
        "첫 번째 문단입니다. 이 문단은 충분히 길어서 여러 청크로 나뉘어야 합니다.\n\n"
        "두 번째 문단입니다. 장문 합성에서도 끊김 없이 자연스럽게 이어져야 합니다."
    )

    with TestClient(create_app(settings=settings, manager=mgr, registry=reg, engine=eng)) as client:
        # 1. Multi-chunk synthesis via chunk_max_words
        r1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": long_text,
                "chunk_max_words": 8,
                "response_format": "wav",
            },
        )
        assert r1.status_code == 200
        assert int(r1.headers["X-Chunk-Count"]) >= 2
        assert len(model.calls) == int(r1.headers["X-Chunk-Count"])

        # 2. auto_chunk=false forces a single synthesis call
        model.calls.clear()
        r2 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": long_text,
                "auto_chunk": False,
                "chunk_max_words": 8,
                "response_format": "wav",
            },
        )
        assert r2.status_code == 200
        assert r2.headers["X-Chunk-Count"] == "1"
        assert len(model.calls) == 1

        # 3. Clone multi-chunk computes weighted similarity & caches ref embedding
        model.calls.clear()
        r3 = client.post(
            "/v1/audio/speech-with-timings",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": long_text,
                "chunk_max_words": 8,
                "response_format": "wav",
            },
        )
        assert r3.status_code == 200
        body = r3.json()
        assert body["chunk_count"] >= 2
        assert body["speaker_similarity"] == 1.0
        assert len(body["words"]) == 1
        assert model.embed_calls == 1 + body["chunk_count"]


class _FakeBatchItem:
    def __init__(self, audio: np.ndarray, sequence_idx: int, sample_rate: int = 24000) -> None:
        self.audio = audio
        self.sequence_idx = sequence_idx
        self.sample_rate = sample_rate


class _FakeBatchModel:
    sample_rate = 24000

    def __init__(self) -> None:
        self.batch_calls: list[dict] = []
        self.single_calls: list[dict] = []

    def supports_tts_batch(self, **_kwargs) -> bool:
        return True

    def extract_speaker_embedding(self, audio: np.ndarray, sr: int = 24000) -> np.ndarray:
        assert sr == 24000
        return np.array([1.0, 0.0, 0.0], dtype=np.float32)

    def generate_custom_voice(self, **kwargs):
        self.single_calls.append(kwargs)
        yield _FakeChunkResult(np.full(2400, 0.5, dtype=np.float32))

    def generate_voice_design(self, **kwargs):
        self.single_calls.append(kwargs)
        yield _FakeChunkResult(np.full(2400, 0.3, dtype=np.float32))

    def generate(self, **kwargs):
        self.single_calls.append(kwargs)
        yield _FakeChunkResult(np.full(2400, 0.4, dtype=np.float32))

    def batch_generate(self, *, texts: list[str], **_kwargs):
        self.batch_calls.append({"texts": list(texts)})
        # Yield in REVERSE sequence_idx order to verify out-of-order reassembly
        for idx in range(len(texts) - 1, -1, -1):
            amp = 0.1 * (idx + 1)
            yield _FakeBatchItem(np.full(2400, amp, dtype=np.float32), sequence_idx=idx)


def test_batched_chunk_synthesis_and_voice_design_limit(tmp_path) -> None:
    ref_wav = tmp_path / "ref.wav"
    sf.write(ref_wav, np.full(24000, 0.2, dtype=np.float32), 24000, subtype="PCM_16")

    settings = Settings(
        _env_file=None,
        project_root=tmp_path,
        history_dir=tmp_path / "history",
        idle_timeout_seconds=0.0,
    )
    reg = VoiceRegistry(tmp_path)
    reg.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            gender="female",
            speaker="Sohee",
            language="Korean",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="my-clone",
            mode="clone",
            gender="female",
            language="Korean",
            ref_audio="ref.wav",
            ref_text="안녕하세요",
        )
    )
    reg.upsert_profile(
        VoiceProfile(
            name="vd-test",
            mode="voice_design",
            gender="female",
            instruct="차분한 한국어 여성",
            language="Korean",
        )
    )

    model = _FakeBatchModel()
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: model,
        cache_clearer=lambda: None,
    )
    eng = TTSEngine(settings, mgr, reg)

    script_5_chunks = (
        "첫째 문장입니다 둘째 문장입니다 셋째 문장입니다 넷째. "
        "다섯째 문장입니다 여섯째 문장입니다 일곱째 문장입니다 여덟. "
        "아홉째 문장입니다 열째 문장입니다 열한째 문장입니다 열둘."
    )

    with TestClient(create_app(settings=settings, manager=mgr, registry=reg, engine=eng)) as client:
        # 1. CustomVoice batched in fixed groups of 2 (5+ chunks)
        r1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "chunk_batch_size": 2,
                "dynamic_batch": False,
                "response_format": "wav",
            },
        )
        assert r1.status_code == 200
        assert int(r1.headers["X-Chunk-Count"]) >= 3
        assert len(model.batch_calls) >= 1
        assert all(len(c["texts"]) == 2 for c in model.batch_calls)

        # 2. Clone batched + similarity preserved
        model.batch_calls.clear()
        model.single_calls.clear()
        r2 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "my-clone",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "chunk_batch_size": 4,
                "response_format": "wav",
            },
        )
        assert r2.status_code == 200
        assert float(r2.headers["X-Speaker-Similarity"]) == 1.0
        assert len(model.batch_calls) >= 1

        # 3. VoiceDesign short audition succeeds, long script (> 40 words) is blocked (400)
        r_vd_ok = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "vd-test",
                "input": "안녕하세요. 보이스 디자인 오디션 테스트입니다.",
                "response_format": "wav",
            },
        )
        assert r_vd_ok.status_code == 200
        assert r_vd_ok.headers["X-Chunk-Count"] == "1"

        long_vd = " ".join(f"단어{i}" for i in range(45))
        assert long_vd
        r_vd_err = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "vd-test",
                "input": long_vd,
                "response_format": "wav",
            },
        )
        assert r_vd_err.status_code == 400
        assert "40" in r_vd_err.json()["detail"]

        # 4. sentence_pause_ms and paragraph_pause_ms adjust total output duration
        r_short_pause = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "sentence_pause_ms": 0,
                "paragraph_pause_ms": 0,
                "response_format": "wav",
            },
        )
        r_long_pause = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "sentence_pause_ms": 400,
                "paragraph_pause_ms": 800,
                "response_format": "wav",
            },
        )
        assert r_short_pause.status_code == 200
        assert r_long_pause.status_code == 200
        assert float(r_long_pause.headers["X-Audio-Duration"]) > float(
            r_short_pause.headers["X-Audio-Duration"]
        )

        # 5. Pause preset cascade: explicit ms > request pause_preset > profile pause_preset > global default
        up_resp = client.put(
            "/admin/voices/sohee",
            json={
                "name": "sohee",
                "mode": "custom_voice",
                "speaker": "Sohee",
                "language": "Korean",
                "pause_preset": "2xl",
            },
        )
        assert up_resp.status_code == 200
        assert up_resp.json()["pause_preset"] == "2xl"

        r_profile_slow = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "response_format": "wav",
            },
        )
        r_req_tight = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "pause_preset": "3xs",
                "response_format": "wav",
            },
        )
        r_explicit_override = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": script_5_chunks,
                "chunk_max_words": 5,
                "pause_preset": "3xs",
                "sentence_pause_ms": 2400,
                "paragraph_pause_ms": 4800,
                "response_format": "wav",
            },
        )
        assert r_profile_slow.status_code == 200
        assert r_req_tight.status_code == 200
        assert r_explicit_override.status_code == 200
        dur_slow = float(r_profile_slow.headers["X-Audio-Duration"])
        dur_tight = float(r_req_tight.headers["X-Audio-Duration"])
        dur_explicit = float(r_explicit_override.headers["X-Audio-Duration"])
        assert dur_slow > dur_tight
        assert dur_explicit > dur_slow

        # 6. Length-bucketed batching: fixed (dynamic_batch=false) vs dynamic word-budgeted (dynamic_batch=true)
        model.batch_calls.clear()
        model.single_calls.clear()
        mixed_len_script = (
            "하나 둘 셋 넷 다섯 여섯 일곱 여덟 아홉 열. "
            "짧은 네 어절 문장. "
            "또 다른 긴 문장 열하나 열둘 열셋 열넷 열다섯 열여섯. "
            "다시 짧은 네 어절."
        )
        r_bucket = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": mixed_len_script,
                "chunk_max_words": 25,
                "chunk_batch_size": 2,
                "dynamic_batch": False,
                "sentence_pause_ms": 0,
                "crossfade_ms": 0,
                "normalize_loudness": False,
                "response_format": "wav",
            },
        )
        assert r_bucket.status_code == 200
        assert r_bucket.headers["X-Chunk-Count"] == "4"
        assert len(model.batch_calls) == 2
        # Fixed batch_size=2: Batch 1 gets [4, 4]; Batch 2 gets [10, 10]
        assert [count_words(t) for t in model.batch_calls[0]["texts"]] == [4, 4]
        assert [count_words(t) for t in model.batch_calls[1]["texts"]] == [10, 10]
        # Stitched WAV still preserves original order: [chunk0(0.1), chunk1(0.1), chunk2(0.2), chunk3(0.2)]
        import io
        stitched_wav, _ = sf.read(io.BytesIO(r_bucket.content), dtype="float32")
        assert float(np.max(np.abs(stitched_wav[:2000]))) < float(
            np.max(np.abs(stitched_wav[5200:6800]))
        )

        # dynamic_batch=True packs short 4-word chunks together (> chunk_batch_size=2) within 2*25=50 word budget
        model.batch_calls.clear()
        short_6_sents = " ".join(["짧은 네 어절 문장." for _ in range(6)])
        r_dyn = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": short_6_sents,
                "chunk_max_words": 25,
                "chunk_batch_size": 2,
                "dynamic_batch": True,
                "response_format": "wav",
            },
        )
        assert r_dyn.status_code == 200
        assert r_dyn.headers["X-Chunk-Count"] == "6"
        assert len(model.batch_calls) == 1
        assert len(model.batch_calls[0]["texts"]) == 6

        # 7. Dynamic max batch cap (`chunk_max_batch_size`) caps dynamic batches + settings persistence
        model.batch_calls.clear()
        r_dyn_cap = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": short_6_sents,
                "chunk_max_words": 25,
                "chunk_batch_size": 2,
                "chunk_max_batch_size": 3,
                "dynamic_batch": True,
                "response_format": "wav",
            },
        )
        assert r_dyn_cap.status_code == 200
        assert r_dyn_cap.headers["X-Chunk-Count"] == "6"
        assert len(model.batch_calls) == 2
        assert [len(c["texts"]) for c in model.batch_calls] == [3, 3]

        # Settings CRUD: set chunk_max_batch_size=6, partial PUT preserves 6, null resets to Auto (None)
        r_get_init = client.get("/admin/settings")
        assert r_get_init.status_code == 200
        assert r_get_init.json()["chunk_max_batch_size"] is None
        assert r_get_init.json()["recommended_max_batch_size"] in (8, 12, 16)

        r_put_cap = client.put("/admin/settings", json={"chunk_max_batch_size": 6})
        assert r_put_cap.status_code == 200
        assert r_put_cap.json()["chunk_max_batch_size"] == 6

        r_put_other = client.put("/admin/settings", json={"chunk_batch_size": 3})
        assert r_put_other.status_code == 200
        assert r_put_other.json()["chunk_batch_size"] == 3
        assert r_put_other.json()["chunk_max_batch_size"] == 6

        r_put_auto = client.put("/admin/settings", json={"chunk_max_batch_size": None})
        assert r_put_auto.status_code == 200
        assert r_put_auto.json()["chunk_max_batch_size"] is None


def test_recommended_max_batch_size_and_build_chunk_batches_cap() -> None:
    from tts_designer.chunking import TextChunk
    from tts_designer.engine import _build_chunk_batches
    from tts_designer.runtime_settings import recommended_max_batch_size

    assert recommended_max_batch_size(16.0) == 8
    assert recommended_max_batch_size(32.0) == 12
    assert recommended_max_batch_size(64.0) == 16

    chunks = [TextChunk(text="짧은 네 어절 문장.", break_after="sentence") for _ in range(10)]
    batches = _build_chunk_batches(
        chunks,
        batch_size=2,
        max_words=25,
        dynamic_batch=True,
        max_batch_size=4,
    )
    assert [len(b) for b in batches] == [4, 4, 2]
