"""Tests for the built-in web management UI and admin CRUD/upload endpoints."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from tts_designer.audio import encode_audio
from tts_designer.config import Settings
from tts_designer.engine import TTSEngine
from tts_designer.manager import ModelManager
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


def _make_sample_wav_bytes(duration_sec: float = 1.0, sample_rate: int = 16000) -> bytes:
    t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
    audio = (0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _make_sample_mp3_bytes(duration_sec: float = 1.0, sample_rate: int = 24000) -> bytes:
    t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
    audio = (0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    return encode_audio(audio, sample_rate, "mp3")


def _build_admin_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        history_dir=tmp_path / "history",
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
    )
    registry = VoiceRegistry(tmp_path)
    registry.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            speaker="Sohee",
            language="Korean",
            description="Korean preset",
        )
    )
    manager = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )

    def fake_transcriber(_audio_path: str, **_kwargs):
        return {"text": "안녕하세요 테스트 음성입니다."}

    engine = TTSEngine(settings, manager, registry, transcriber=fake_transcriber)
    app = create_app(settings=settings, manager=manager, registry=registry, engine=engine)
    return TestClient(app)


def test_ui_html_and_static_assets(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        # GET / is accessible without Bearer header so the browser can load the UI
        r = client.get("/")
        assert r.status_code == 200
        assert '<meta name="color-scheme" content="light dark">' in r.text
        assert "<dialog" in r.text
        assert "progress-panel" in r.text
        assert "<progress" in r.text
        assert "activity-log-list" in r.text
        assert "vf-trim-waveform" in r.text
        assert "duplicate-dialog" in r.text
        assert "dup-trim-waveform" in r.text
        assert "save-clone-dialog" in r.text
        assert "sc-trim-waveform" in r.text
        assert "result-drawer" in r.text
        assert "studio-right-rail" in r.text
        assert "btn-toggle-drawer" in r.text
        assert "btn-toggle-log" in r.text
        assert "btn-generate-label" in r.text
        assert "activity-log-section" in r.text
        assert "voice-page-size" in r.text
        assert "btn-filter-favorite" in r.text
        assert "btn-reload-voices" not in r.text
        assert "btn-close-drawer" not in r.text
        assert "voice-sort" in r.text
        assert "btn-open-clip" not in r.text
        assert "clip-dialog" not in r.text
        assert "btn-clip-result" not in r.text
        assert "btn-copy-timings" not in r.text
        assert "btn-save-as-clone" in r.text
        assert "btn-download-audio" in r.text
        assert "btn-download-timings" in r.text
        assert "aliases-list" not in r.text
        assert "btn-filter-published" in r.text
        assert "btn-card-menu-publish" in r.text
        assert "api-cat-published" in r.text
        assert "api-snippet-lifecycle" in r.text
        assert "btn-import-voice" in r.text
        assert "voice-import-file" in r.text
        assert "btn-card-menu-export" in r.text
        assert "voice-search" in r.text
        assert "pg-design-row" in r.text
        assert "pg-tab-design" in r.text
        assert "pg-tab-profile" in r.text
        assert "pg-design-lang" not in r.text
        assert "btn-clear-voice" not in r.text
        assert "voxcpm2" not in r.text.lower()
        assert "supertonic" not in r.text.lower()
        assert "data-tooltip=" in r.text
        assert "pop-tag" in r.text
        assert "voices-pagination" in r.text
        assert "result-empty" in r.text
        assert 'data-filter-group="gender"' in r.text
        assert "presets-dialog" in r.text
        assert "btn-manage-scripts" in r.text
        assert "btn-manage-designs" in r.text
        assert '<textarea id="tts-instructions"' in r.text
        assert "vf-display-name" in r.text
        assert "vf-avatar-file" in r.text
        assert "vf-mode-voxcpm2" not in r.text
        assert "vf-supertonic-section" not in r.text
        assert "tab-btn-studio" in r.text
        assert "tab-btn-history" in r.text
        assert "tab-btn-api" in r.text
        assert "tab-btn-settings" in r.text
        assert "panel-history" in r.text
        assert "hist-live-jobs" in r.text
        assert "btn-cancel-current-job" in r.text
        assert "history-detail-dialog" in r.text
        assert "panel-api" in r.text
        assert "panel-settings" in r.text
        assert "history-list" in r.text
        assert "btn-expand-right" in r.text
        assert "btn-collapse-right" not in r.text
        assert "voices-rail-count" in r.text
        assert 'data-profiles="open"' in r.text
        assert "auth-dialog" not in r.text
        assert "tts-designer" in r.text
        from html.parser import HTMLParser
        _void_tags = {
            "area", "base", "br", "col", "embed", "hr", "img",
            "input", "link", "meta", "param", "source", "track", "wbr",
        }
        class _TagChecker(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.stack: list[tuple[str, int]] = []
                self.errors: list[str] = []
            def handle_starttag(self, tag: str, attrs) -> None:
                if tag not in _void_tags:
                    self.stack.append((tag, self.getpos()[0]))
            def handle_endtag(self, tag: str) -> None:
                if tag in _void_tags:
                    return
                if not self.stack:
                    self.errors.append(f"Line {self.getpos()[0]}: unexpected </{tag}>")
                elif self.stack[-1][0] == tag:
                    self.stack.pop()
                else:
                    self.errors.append(
                        f"Line {self.getpos()[0]}: expected </{self.stack[-1][0]}> (line {self.stack[-1][1]}), got </{tag}>"
                    )
        _checker = _TagChecker()
        _checker.feed(r.text)
        assert not _checker.errors, f"HTML tag errors: {_checker.errors}"
        assert not _checker.stack, f"Unclosed HTML tags: {_checker.stack}"
        assert r.text.count('class="tab-col-stack"') == 2
        assert "https://github.com/kkskcs/tts-designer" in r.text
        assert 'href="static/app.css?v=' in r.text
        assert 'src="static/i18n.js?v=' in r.text
        assert 'src="static/app.js?v=' in r.text
        assert 'href="docs"' in r.text
        assert 'href="llms.txt"' in r.text
        assert "/static/" not in r.text
        assert 'href="/docs"' not in r.text
        assert 'href="/llms.txt"' not in r.text
        assert "set-ui-lang" in r.text
        assert "set-default-language" in r.text
        assert "btn-expand-scripts" in r.text
        assert "btn-expand-designs" in r.text
        assert "btn-refresh-voices" in r.text
        assert "btn-reset-local-storage" in r.text
        assert "pf-design-language" in r.text
        assert "tts-voice-mode" not in r.text
        assert "tts-clone-preset" in r.text
        assert "tts-pause-preset" in r.text
        assert "vf-pause-preset" in r.text
        assert "set-pause-preset" in r.text
        assert 'class="voice-select"' in r.text
        assert "<selectedcontent></selectedcontent>" in r.text
        assert "vf-avatar-drop-hint" in r.text
        assert "voice-card-skeleton" in r.text
        assert 'id="tab-btn-studio" aria-selected="true"' in r.text
        assert 'id="panel-api" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-api" hidden' in r.text

        r_api = client.get("/api")
        assert r_api.status_code == 200
        assert 'id="tab-btn-api" aria-selected="true"' in r_api.text
        assert 'id="panel-studio" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-studio" data-drawer="closed" hidden' in r_api.text

        r_settings = client.get("/settings")
        assert r_settings.status_code == 200
        assert 'id="tab-btn-settings" aria-selected="true"' in r_settings.text
        assert 'id="panel-studio" class="tab-panel" role="tabpanel" aria-labelledby="tab-btn-studio" data-drawer="closed" hidden' in r_settings.text

        from tts_designer.presets import PresetsFile
        import yaml

        defaults_path = (
            Path(__file__).resolve().parent.parent
            / "src"
            / "tts_designer"
            / "defaults"
            / "presets.yaml"
        )
        defaults_parsed = PresetsFile.model_validate(
            yaml.safe_load(defaults_path.read_text(encoding="utf-8"))
        )
        assert {s.language for s in defaults_parsed.scripts} == {
            "English",
            "Korean",
            "Japanese",
            "Chinese",
        }
        assert {d.language for d in defaults_parsed.voice_designs} == {
            "English",
            "Korean",
            "Japanese",
            "Chinese",
        }

        i18n_js = client.get("/static/i18n.js")
        assert i18n_js.status_code == 200
        assert 'fetch("/' not in i18n_js.text
        assert '"/static/' not in i18n_js.text
        en_loc = client.get("/static/locales/en.json")
        ko_loc = client.get("/static/locales/ko.json")
        assert en_loc.status_code == 200
        assert ko_loc.status_code == 200
        assert ko_loc.headers.get("cache-control") == "no-cache"
        assert set(en_loc.json().keys()) == set(ko_loc.json().keys())

        loc_list = client.get("/admin/locales")
        assert loc_list.status_code == 200
        locs = loc_list.json()["locales"]
        assert locs[0] == {"code": "en", "name": "English"}
        assert {"code": "ko", "name": "한국어"} in locs

        h = client.get("/health")
        assert h.status_code == 200
        h_json = h.json()
        assert h_json["stage"] == "idle"
        assert "detail" in h_json
        assert "progress" in h_json
        assert "elapsed_seconds" in h_json

        css = client.get("/static/app.css")
        assert css.status_code == 200
        assert '@import "./css/base.css";' in css.text

        css_modules = [
            "base",
            "history-tab",
            "studio",
            "controls",
            "activity",
            "voices",
            "dialogs",
            "api-settings",
            "responsive",
        ]
        all_css_parts: list[str] = [css.text]
        for mod_name in css_modules:
            mod_resp = client.get(f"/static/css/{mod_name}.css")
            assert mod_resp.status_code == 200
            all_css_parts.append(mod_resp.text)
        all_css = "\n".join(all_css_parts)

        assert "overscroll-behavior: contain" in all_css
        assert "appearance: base-select" in all_css
        assert "is-dragover" in all_css

        js = client.get("/static/app.js")
        assert js.status_code == 200
        assert 'import "./js/main.js";' in js.text

        js_modules = [
            "state",
            "dom",
            "core",
            "jobs",
            "trimmer",
            "voices",
            "studio",
            "history",
            "settings",
            "main",
        ]
        all_js_parts: list[str] = [js.text]
        for mod_name in js_modules:
            mod_resp = client.get(f"/static/js/{mod_name}.js")
            assert mod_resp.status_code == 200
            all_js_parts.append(mod_resp.text)
        all_js = "\n".join(all_js_parts)

        assert "speech-with-timings" in all_js
        assert "기본 지정" not in all_js
        assert "api_key" not in all_js
        assert "voxcpm2" not in all_js.lower()
        assert "supertonic" not in all_js.lower()
        assert "pushState" in all_js
        assert "popstate" in all_js
        assert "clearGenerationResult" in all_js
        assert "processAvatarFile" in all_js
        assert 'fetch("/' not in all_js
        assert 'apiFetch("/' not in all_js
        assert 'apiFetch(`/' not in all_js

        for path in (
            "/studio",
            "/studio/",
            "/history",
            "/history/",
            "/api",
            "/api/",
            "/settings",
            "/settings/",
        ):
            tab_page = client.get(path, follow_redirects=False)
            assert tab_page.status_code == 200
            assert "tab-btn-studio" in tab_page.text

        assert client.get("/admin/voices/sohee").status_code == 200
        assert client.get("/admin/activity").status_code == 200


def test_voice_crud_lifecycle_and_validation(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        # Create CustomVoice profile with gender & tags
        r = client.post(
            "/admin/voices",
            json={
                "name": "news-anchor",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
                "instruct": "차분한 톤",
                "description": "뉴스 테스트",
                "tags": ["뉴스", "고정", "뉴스"],
            },
        )
        assert r.status_code == 200
        assert r.json()["name"] == "news-anchor"
        assert r.json()["gender"] == "female"
        assert r.json()["tags"] == ["뉴스", "고정"]
        assert r.json()["ready"] is True

        # Create VoiceDesign profile and validate empty instruct rejection
        bad_vd = client.post(
            "/admin/voices",
            json={
                "name": "bad-vd",
                "mode": "voice_design",
                "gender": "male",
                "language": "Korean",
                "instruct": "",
            },
        )
        assert bad_vd.status_code == 400

        ok_vd = client.post(
            "/admin/voices",
            json={
                "name": "good-vd",
                "mode": "voice_design",
                "gender": "male",
                "language": "Korean",
                "instruct": "차분한 30대 한국인 남성",
            },
        )
        assert ok_vd.status_code == 200
        assert ok_vd.json()["gender"] == "male"
        assert ok_vd.json()["mode"] == "voice_design"
        assert ok_vd.json()["ready"] is True
        assert client.delete("/admin/voices/good-vd").status_code == 200

        # Fetch detail
        d = client.get("/admin/voices/news-anchor")
        assert d.status_code == 200
        assert d.json()["instruct"] == "차분한 톤"

        # Update description
        u = client.post(
            "/admin/voices",
            json={
                "name": "news-anchor",
                "mode": "custom_voice",
                "language": "Korean",
                "speaker": "Sohee",
                "description": "업데이트됨",
            },
        )
        assert u.status_code == 200
        assert u.json()["description"] == "업데이트됨"

        del_voice = client.delete("/admin/voices/news-anchor")
        assert del_voice.status_code == 200
        assert client.get("/admin/voices/news-anchor").status_code == 404

        h_after = client.get("/health")
        assert h_after.status_code == 200
        assert "default_voice" not in h_after.json()

        # Reject path traversal / invalid voice names
        bad = client.post(
            "/admin/voices",
            json={"name": "../evil", "mode": "custom_voice", "speaker": "Sohee"},
        )
        assert bad.status_code == 400


def test_ref_audio_upload_transcribe_and_delete_files(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        mp3_bytes = _make_sample_mp3_bytes(1.0)
        up = client.post(
            "/admin/voices/my-clone/ref-audio",
            files={"file": ("sample.mp3", mp3_bytes, "audio/mpeg")},
            data={"auto_transcribe": "true", "language": "Korean"},
        )
        assert up.status_code == 200
        up_json = up.json()
        assert up_json["ref_audio"] == "voices/my-clone/ref.wav"
        assert up_json["transcript"] == "안녕하세요 테스트 음성입니다."
        assert (tmp_path / "voices" / "my-clone" / "ref.wav").is_file()

        # Save clone profile and stream ref audio back
        saved = client.post(
            "/admin/voices",
            json={
                "name": "my-clone",
                "mode": "clone",
                "language": "Korean",
                "ref_audio": up_json["ref_audio"],
                "ref_text": up_json["transcript"],
            },
        )
        assert saved.status_code == 200
        assert saved.json()["ready"] is True
        assert saved.json()["has_ref_audio"] is True
        assert not (tmp_path / "voices" / "my-clone" / "profile.yaml").exists()
        assert (tmp_path / "tts_designer.db").is_file()
        assert client.get("/admin/voices/my-clone").status_code == 200

        stream = client.get("/admin/voices/my-clone/ref-audio")
        assert stream.status_code == 200
        assert stream.content[:4] == b"RIFF"

        # Standalone transcribe endpoint
        wav_bytes = _make_sample_wav_bytes(1.0)
        tr = client.post(
            "/admin/transcribe",
            files={"file": ("clip.wav", wav_bytes, "audio/wav")},
            data={"language": "Korean"},
        )
        assert tr.status_code == 200
        assert tr.json()["text"] == "안녕하세요 테스트 음성입니다."

        # Activity endpoint reflects recent transcribe logs and cache keys
        act = client.get("/admin/activity")
        assert act.status_code == 200
        act_json = act.json()
        assert set(act_json["cached_models"].keys()) == {
            "custom_voice",
            "base",
            "voice_design",
            "whisper",
        }
        assert any("Whisper" in entry["message"] for entry in act_json["logs"])

        # Delete profile along with saved ref.wav
        dl = client.delete("/admin/voices/my-clone?delete_files=true")
        assert dl.status_code == 200
        assert not (tmp_path / "voices" / "my-clone").exists()


def test_rename_voice_updates_default_aliases_and_ref_files(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        # 1. Rename default voice 'sohee' -> 'sohee-main'
        r1 = client.put(
            "/admin/voices/sohee",
            json={
                "name": "sohee-main",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
                "description": "Renamed default",
            },
        )
        assert r1.status_code == 200
        assert r1.json()["name"] == "sohee-main"
        assert "is_default" not in r1.json()
        assert client.get("/admin/voices/sohee").status_code == 404

        voices_resp = client.get("/v1/voices").json()
        assert "default_voice" not in voices_resp
        assert "openai_aliases" not in voices_resp

        # 2. Create clone voice with ref.wav, then rename it and verify folder moves
        mp3_bytes = _make_sample_mp3_bytes(1.0)
        up = client.post(
            "/admin/voices/clone-old/ref-audio",
            files={"file": ("sample.mp3", mp3_bytes, "audio/mpeg")},
            data={"auto_transcribe": "false"},
        )
        assert up.status_code == 200
        assert client.post(
            "/admin/voices",
            json={
                "name": "clone-old",
                "mode": "clone",
                "gender": "male",
                "language": "Korean",
                "ref_audio": up.json()["ref_audio"],
                "ref_text": "테스트 대본",
            },
        ).status_code == 200

        r2 = client.put(
            "/admin/voices/clone-old",
            json={
                "name": "clone-new",
                "mode": "clone",
                "gender": "male",
                "language": "Korean",
                "ref_audio": "voices/clone-old/ref.wav",
                "ref_text": "테스트 대본",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["ref_audio"] == "voices/clone-new/ref.wav"
        assert r2.json()["ready"] is True
        assert not (tmp_path / "voices" / "clone-old").exists()
        assert (tmp_path / "voices" / "clone-new" / "ref.wav").is_file()
        assert not (tmp_path / "voices" / "clone-new" / "profile.yaml").exists()
        assert client.get("/admin/voices/clone-new/ref-audio").status_code == 200
        assert client.get("/admin/voices/clone-old").status_code == 404

        # 3. Reject renaming onto an existing voice name
        dup = client.put(
            "/admin/voices/clone-new",
            json={
                "name": "sohee-main",
                "mode": "clone",
                "language": "Korean",
                "ref_audio": "voices/clone-new/ref.wav",
                "ref_text": "테스트 대본",
            },
        )
        assert dup.status_code == 400


def test_clip_sample_creates_new_profile(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        mp3_bytes = _make_sample_mp3_bytes(3.0)
        r1 = client.post(
            "/admin/voices/clipped-a/clip",
            files={"file": ("long.mp3", mp3_bytes, "audio/mpeg")},
            data={
                "start_sec": "0.5",
                "end_sec": "2.0",
                "mode": "clone",
                "gender": "male",
                "language": "Korean",
                "ref_text": "잘린 문장",
                "description": "1.5s clip",
                "tags": "클리핑, 저음",
            },
        )
        assert r1.status_code == 200
        j1 = r1.json()
        assert j1["name"] == "clipped-a"
        assert j1["mode"] == "clone"
        assert j1["gender"] == "male"
        assert j1["tags"] == ["클리핑", "저음"]
        assert j1["ready"] is True
        assert j1["has_ref_audio"] is True
        wav_path = tmp_path / "voices" / "clipped-a" / "ref.wav"
        assert wav_path.is_file()
        audio, sr = sf.read(wav_path, dtype="float32")
        assert sr == 24000
        assert 1.3 <= (len(audio) / sr) <= 1.7

        # Clip from existing voice into another clone profile
        r2 = client.post(
            "/admin/voices/clipped-b/clip",
            data={
                "source_voice": "clipped-a",
                "start_sec": "0.1",
                "end_sec": "1.1",
                "mode": "clone",
                "gender": "male",
                "language": "Korean",
                "auto_transcribe": "true",
            },
        )
        assert r2.status_code == 200
        j2 = r2.json()
        assert j2["name"] == "clipped-b"
        assert j2["mode"] == "clone"
        assert j2["ref_text"] == "안녕하세요 테스트 음성입니다."
        assert j2["ready"] is True

        # Reject overwriting existing profile
        dup = client.post(
            "/admin/voices/clipped-a/clip",
            data={"source_voice": "clipped-b", "start_sec": "0.0", "end_sec": "0.8"},
        )
        assert dup.status_code == 400

        # Reject invalid range
        bad_range = client.post(
            "/admin/voices/clipped-c/clip",
            data={"source_voice": "clipped-a", "start_sec": "1.2", "end_sec": "0.5"},
        )
        assert bad_range.status_code == 400


def test_presets_crud(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        # Initially empty when no presets have been added
        r0 = client.get("/admin/presets")
        assert r0.status_code == 200
        assert r0.json() == {"scripts": [], "voice_designs": []}

        # Upsert script preset
        rs = client.post(
            "/admin/presets/scripts",
            json={
                "id": "demo-script",
                "label": "데모 문장",
                "language": "Korean",
                "text": "첫 번째 테스트 문장입니다.",
            },
        )
        assert rs.status_code == 200
        assert rs.json()["id"] == "demo-script"

        # Update existing script preset
        rs_upd = client.post(
            "/admin/presets/scripts",
            json={
                "id": "demo-script",
                "label": "데모 문장 수정",
                "language": "Korean",
                "text": "수정된 테스트 문장입니다.",
            },
        )
        assert rs_upd.status_code == 200
        assert rs_upd.json()["label"] == "데모 문장 수정"

        # Upsert voice design preset (multiline instruct + language)
        rd = client.post(
            "/admin/presets/voice-designs",
            json={
                "id": "demo-design",
                "label": "데모 목소리",
                "language": "Korean",
                "gender": "male",
                "instruct": "Calm male voice\nSteady studio pace",
            },
        )
        assert rd.status_code == 200
        assert rd.json()["language"] == "Korean"
        assert "Steady studio pace" in rd.json()["instruct"]

        # Verify persisted list
        r1 = client.get("/admin/presets")
        assert r1.status_code == 200
        data = r1.json()
        assert len(data["scripts"]) == 1
        assert data["scripts"][0]["text"] == "수정된 테스트 문장입니다."
        assert len(data["voice_designs"]) == 1
        assert data["voice_designs"][0]["id"] == "demo-design"
        assert data["voice_designs"][0]["language"] == "Korean"

        # Delete script and design presets
        del_s = client.delete("/admin/presets/scripts/demo-script")
        assert del_s.status_code == 200
        del_d = client.delete("/admin/presets/voice-designs/demo-design")
        assert del_d.status_code == 200

        # Deleting missing preset returns 404
        assert client.delete("/admin/presets/scripts/missing").status_code == 404
        assert client.delete("/admin/presets/voice-designs/missing").status_code == 404

        # Verify empty again
        r2 = client.get("/admin/presets")
        assert r2.status_code == 200
        assert r2.json() == {"scripts": [], "voice_designs": []}


def test_voice_display_name_and_avatar_lifecycle(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        b"\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with client:
        r = client.post(
            "/admin/voices",
            json={
                "name": "anchor-1",
                "display_name": "뉴스 앵커",
                "mode": "custom_voice",
                "gender": "male",
                "language": "Korean",
                "speaker": "Sohee",
            },
        )
        assert r.status_code == 200
        assert r.json()["display_name"] == "뉴스 앵커"
        assert r.json()["avatar_url"] is None

        vlist = client.get("/v1/voices").json()["voices"]
        match = [v for v in vlist if v["name"] == "anchor-1"][0]
        assert match["display_name"] == "뉴스 앵커"

        # Reject invalid/SVG avatar upload
        bad_av = client.post(
            "/admin/voices/anchor-1/avatar",
            files={"file": ("evil.svg", b"<svg></svg>", "image/svg+xml")},
        )
        assert bad_av.status_code == 400

        # Upload valid PNG avatar
        up_av = client.post(
            "/admin/voices/anchor-1/avatar",
            files={"file": ("photo.png", png_bytes, "image/png")},
        )
        assert up_av.status_code == 200
        av_json = up_av.json()
        assert av_json["avatar"] == "voices/anchor-1/avatar.png"
        assert av_json["avatar_url"].startswith("/voices/anchor-1/avatar")

        img_resp = client.get("/voices/anchor-1/avatar")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"
        assert img_resp.content == png_bytes

        # Rename profile moves avatar cleanly
        ren = client.put(
            "/admin/voices/anchor-1",
            json={
                "name": "anchor-2",
                "display_name": "메인 앵커",
                "mode": "custom_voice",
                "gender": "male",
                "language": "Korean",
                "speaker": "Sohee",
                "avatar": "voices/anchor-1/avatar.png",
            },
        )
        assert ren.status_code == 200
        assert ren.json()["display_name"] == "메인 앵커"
        assert ren.json()["avatar"] == "voices/anchor-2/avatar.png"
        assert client.get("/voices/anchor-2/avatar").status_code == 200

        # Delete avatar
        del_av = client.delete("/admin/voices/anchor-2/avatar")
        assert del_av.status_code == 200
        assert client.get("/voices/anchor-2/avatar").status_code == 404


def test_history_and_clip_from_history(tmp_path: Path) -> None:
    class _FakeGenResult:
        def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
            self.audio = audio
            self.sample_rate = sample_rate

    class _FakeModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            t = np.linspace(0.0, 1.0, 24000, endpoint=False)
            yield _FakeGenResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    settings = Settings(
        _env_file=None,
        history_dir=tmp_path / "history",
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
    )
    registry = VoiceRegistry(tmp_path)
    registry.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            speaker="Sohee",
            language="Korean",
            display_name="소희",
        )
    )
    manager = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _FakeModel(),
        cache_clearer=lambda: None,
    )
    engine = TTSEngine(
        settings,
        manager,
        registry,
        transcriber=lambda _p, **_kw: {"text": "히스토리 테스트", "chunks": []},
    )
    app = create_app(settings=settings, manager=manager, registry=registry, engine=engine)

    with TestClient(app) as client:
        # Initially empty
        assert client.get("/admin/history").json()["items"] == []

        # Generate speech with save_history=True
        r1 = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": "첫 번째 기록 테스트",
                "response_format": "wav",
                "save_history": True,
            },
        )
        assert r1.status_code == 200
        hid1 = r1.headers.get("X-History-Id")
        assert hid1

        # Generate speech-with-timings with save_history=True
        r2 = client.post(
            "/v1/audio/speech-with-timings",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": "두 번째 타임스탬프 기록",
                "response_format": "mp3",
                "save_history": True,
            },
        )
        assert r2.status_code == 200
        hid2 = r2.json()["history_id"]
        assert hid2

        hist = client.get("/admin/history").json()["items"]
        assert len(hist) == 2
        assert hist[0]["id"] == hid2
        assert hist[0]["voice_label"] == "소희"
        assert hist[0]["has_timings"] is True
        assert isinstance(hist[0]["generation_time_sec"], float)
        assert hist[0]["chunk_count"] >= 1
        assert isinstance(hist[0]["request_params"], dict)
        assert hist[0]["request_params"]["response_format"] == "mp3"
        assert isinstance(hist[1]["generation_time_sec"], float)
        assert isinstance(hist[1]["request_params"], dict)

        # Audio and timings endpoints serve stored artifacts
        assert client.get(f"/history/{hid1}/audio").status_code == 200
        assert client.get(f"/admin/history/{hid2}/timings").status_code == 200
        assert client.get(f"/admin/history/{hid1}/timings").status_code == 404

        # Clip directly from history audio into a new clone profile
        clip_r = client.post(
            "/admin/voices/from-hist/clip",
            data={
                "source_history_id": hid1,
                "start_sec": "0.1",
                "end_sec": "0.8",
                "mode": "clone",
                "display_name": "히스토리 클립",
                "language": "Korean",
                "ref_text": "첫 번째 기록 테스트",
            },
        )
        assert clip_r.status_code == 200
        assert clip_r.json()["display_name"] == "히스토리 클립"
        assert clip_r.json()["ready"] is True

        # Delete single item & clear remaining
        assert client.delete(f"/admin/history/{hid1}").status_code == 200
        assert len(client.get("/admin/history").json()["items"]) == 1
        assert client.delete("/admin/history").json()["deleted"] == 1
        assert client.get("/admin/history").json()["items"] == []

        # Source separation (studio vs api) + filtering + record_external_history toggle
        studio_job = client.post(
            "/admin/jobs/speech",
            json={"input": "스튜디오 문장", "voice": "sohee", "save_history": True},
        )
        assert studio_job.status_code == 202
        studio_jid = studio_job.json()["job_id"]
        for _ in range(40):
            if client.get(f"/admin/jobs/{studio_jid}").json()["status"] == "done":
                break
        api_res = client.post(
            "/v1/audio/speech",
            json={"input": "외부 API 문장", "voice": "sohee", "response_format": "wav"},
        )
        assert api_res.status_code == 200
        all_h = client.get("/admin/history").json()
        assert all_h["counts"]["studio"] == 1
        assert all_h["counts"]["api"] == 1
        assert len(client.get("/admin/history?source=studio").json()["items"]) == 1
        assert len(client.get("/admin/history?source=api&response_format=wav").json()["items"]) == 1
        assert len(client.get("/admin/history?q=외부").json()["items"]) == 1

        # Clear only studio -> api row stays intact
        assert client.delete("/admin/history?source=studio").json()["deleted"] == 1
        after_studio_clear = client.get("/admin/history").json()
        assert after_studio_clear["counts"]["studio"] == 0
        assert after_studio_clear["counts"]["api"] == 1

        # Disable record_external_history -> external /v1/audio/speech does not persist
        assert client.put("/admin/settings", json={"record_external_history": False}).status_code == 200
        api_no_rec = client.post(
            "/v1/audio/speech",
            json={"input": "기록 안 되는 문장", "voice": "sohee"},
        )
        assert api_no_rec.status_code == 200
        assert "X-History-Id" not in api_no_rec.headers
        assert client.get("/admin/history").json()["counts"]["api"] == 1


def test_runtime_settings_get_and_update(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        r0 = client.get("/admin/settings")
        assert r0.status_code == 200
        d0 = r0.json()
        assert "environment" in d0
        assert "model_presets" in d0
        assert "tts_custom_voice_model" in d0["model_presets"]
        assert d0["default_language"] == "English"

        r1 = client.put(
            "/admin/settings",
            json={
                "idle_timeout_seconds": 120.0,
                "history_max_items": 15,
                "default_language": "Japanese",
            },
        )
        assert r1.status_code == 200
        assert r1.json()["idle_timeout_seconds"] == 120.0
        assert r1.json()["history_max_items"] == 15
        assert r1.json()["default_language"] == "Japanese"
        assert not (tmp_path / "runtime.yaml").exists()
        assert (tmp_path / "tts_designer.db").is_file()

        h = client.get("/health").json()
        assert h["idle_timeout_seconds"] == 120.0


def test_duplicate_voice_and_created_at_and_ref_audio_trim(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        b"\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    wav_bytes = _make_sample_wav_bytes(2.0)

    with client:
        up_ref = client.post(
            "/admin/voices/orig-voice/ref-audio",
            files={"file": ("sample.wav", wav_bytes, "audio/wav")},
            data={"start_sec": "0.1", "end_sec": "0.9", "auto_transcribe": "false"},
        )
        assert up_ref.status_code == 200
        assert 0.7 <= up_ref.json()["duration_sec"] <= 0.9

        r_create = client.post(
            "/admin/voices",
            json={
                "name": "orig-voice",
                "display_name": "원본 화자",
                "mode": "clone",
                "gender": "male",
                "language": "Korean",
                "ref_audio": up_ref.json()["ref_audio"],
                "ref_text": "테스트 대본",
            },
        )
        assert r_create.status_code == 200
        assert r_create.json()["created_at"]

        up_av = client.post(
            "/admin/voices/orig-voice/avatar",
            files={"file": ("a.png", png_bytes, "image/png")},
        )
        assert up_av.status_code == 200

        # Duplicate twice -> orig-voice-copy, orig-voice-copy-2
        d1 = client.post("/admin/voices/orig-voice/duplicate")
        assert d1.status_code == 200
        j1 = d1.json()
        assert j1["name"] == "orig-voice-copy"
        assert j1["display_name"] == "원본 화자 (Copy)"
        assert j1["has_ref_audio"] is True
        assert j1["avatar_url"] is not None
        assert j1["created_at"]
        assert (tmp_path / "voices" / "orig-voice-copy" / "ref.wav").is_file()
        assert (tmp_path / "voices" / "orig-voice-copy" / "avatar.png").is_file()

        d2 = client.post("/admin/voices/orig-voice/duplicate")
        assert d2.status_code == 200
        assert d2.json()["name"] == "orig-voice-copy-2"

        voices = client.get("/v1/voices").json()["voices"]
        assert any(v["name"] == "orig-voice-copy" and v["created_at"] for v in voices)


def test_duplicate_voice_with_trim_auto_transcribe_and_instruct(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        b"\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    wav_bytes = _make_sample_wav_bytes(3.0)

    with client:
        up_ref = client.post(
            "/admin/voices/clone-src/ref-audio",
            files={"file": ("sample.wav", wav_bytes, "audio/wav")},
            data={"auto_transcribe": "false"},
        )
        assert up_ref.status_code == 200
        assert client.post(
            "/admin/voices",
            json={
                "name": "clone-src",
                "display_name": "원본 클론",
                "mode": "clone",
                "gender": "female",
                "language": "Korean",
                "description": "설명 유지",
                "tags": ["뉴스", "저음"],
                "ref_audio": up_ref.json()["ref_audio"],
                "ref_text": "원본 전체 대본",
            },
        ).status_code == 200
        assert client.post(
            "/admin/voices/clone-src/avatar",
            files={"file": ("a.png", png_bytes, "image/png")},
        ).status_code == 200

        # 1. Duplicate clone with trim + auto_transcribe=True
        r1 = client.post(
            "/admin/voices/clone-src/duplicate",
            json={
                "new_name": "clone-trimmed-auto",
                "start_sec": 0.5,
                "end_sec": 1.8,
                "auto_transcribe": True,
            },
        )
        assert r1.status_code == 200
        j1 = r1.json()
        assert j1["name"] == "clone-trimmed-auto"
        assert j1["display_name"] == "원본 클론 (Copy)"
        assert j1["gender"] == "female"
        assert j1["language"] == "Korean"
        assert j1["description"] == "설명 유지"
        assert j1["tags"] == ["뉴스", "저음"]
        assert j1["ref_text"] == "안녕하세요 테스트 음성입니다."
        assert j1["avatar_url"] is not None
        trimmed_wav = tmp_path / "voices" / "clone-trimmed-auto" / "ref.wav"
        assert trimmed_wav.is_file()
        audio, sr = sf.read(trimmed_wav, dtype="float32")
        assert 1.1 <= (len(audio) / sr) <= 1.5

        # 2. Duplicate clone with trim + explicit ref_text
        r2 = client.post(
            "/admin/voices/clone-src/duplicate",
            json={
                "new_name": "clone-trimmed-manual",
                "start_sec": 0.2,
                "end_sec": 1.2,
                "auto_transcribe": False,
                "ref_text": "수동 입력 대본",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["ref_text"] == "수동 입력 대본"

        # 3. Duplicate custom_voice with new instruct
        assert client.post(
            "/admin/voices",
            json={
                "name": "custom-src",
                "display_name": "내장 원본",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
                "instruct": "기존 지시문",
                "description": "내장 설명",
                "tags": ["기본"],
            },
        ).status_code == 200
        r3 = client.post(
            "/admin/voices/custom-src/duplicate",
            json={
                "new_name": "custom-fork",
                "instruct": "새 스타일 지시문",
            },
        )
        assert r3.status_code == 200
        j3 = r3.json()
        assert j3["mode"] == "custom_voice"
        assert j3["speaker"] == "Sohee"
        assert j3["instruct"] == "새 스타일 지시문"
        assert j3["description"] == "내장 설명"
        assert j3["tags"] == ["기본"]

        # 4. Reject collision with existing voices/<id> folder on disk even if not in profiles.yaml
        (tmp_path / "voices" / "orphan-folder").mkdir(parents=True, exist_ok=True)
        r_folder_dup = client.post(
            "/admin/voices/clone-src/duplicate",
            json={"new_name": "orphan-folder"},
        )
        assert r_folder_dup.status_code == 400

        # 5. Reject existing profile name, partial trim, inverted range, and trimming custom_voice
        assert (
            client.post(
                "/admin/voices/clone-src/duplicate",
                json={"new_name": "clone-trimmed-auto"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/admin/voices/clone-src/duplicate",
                json={"new_name": "bad-partial", "start_sec": 0.5},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/admin/voices/clone-src/duplicate",
                json={"new_name": "bad-range", "start_sec": 2.0, "end_sec": 0.5},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/admin/voices/custom-src/duplicate",
                json={"new_name": "bad-custom-trim", "start_sec": 0.5, "end_sec": 1.5},
            ).status_code
            == 400
        )


def test_voice_favorite_toggle_and_persistence(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        assert client.post(
            "/admin/voices",
            json={
                "name": "fav-voice",
                "display_name": "즐겨찾기 화자",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
            },
        ).status_code == 200

        # Toggle on
        r1 = client.patch("/admin/voices/fav-voice/favorite")
        assert r1.status_code == 200
        assert r1.json()["favorite"] is True

        # Persists in /v1/voices
        voices = client.get("/v1/voices").json()["voices"]
        fav_entry = next(v for v in voices if v["name"] == "fav-voice")
        assert fav_entry["favorite"] is True

        # Preserved across PUT metadata update when favorite is omitted
        r2 = client.put(
            "/admin/voices/fav-voice",
            json={
                "name": "fav-voice",
                "display_name": "즐겨찾기 화자 수정",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
                "description": "설명 수정",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["favorite"] is True

        # Explicit false & toggle back
        r3 = client.patch("/admin/voices/fav-voice/favorite", json={"favorite": False})
        assert r3.status_code == 200
        assert r3.json()["favorite"] is False


def test_data_root_unifies_storage_and_bootstraps_fresh_dir(tmp_path: Path) -> None:
    class _FakeGenResult:
        def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
            self.audio = audio
            self.sample_rate = sample_rate

    class _FakeModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            t = np.linspace(0.0, 0.8, 19200, endpoint=False)
            yield _FakeGenResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    # Blank string DATA_ROOT falls back to None / project_root/data
    blank_cfg = Settings(data_root="   ", project_root=tmp_path)
    assert blank_cfg.data_root is None
    assert blank_cfg.effective_data_root() == (tmp_path / "data").resolve()

    custom_root = tmp_path / "custom-data"
    repo_root = Path(__file__).resolve().parents[1]
    cfg = Settings(
        data_root=custom_root,
        project_root=repo_root,
        idle_timeout_seconds=0.0,
    )
    manager = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda _mid: _FakeModel(),
        cache_clearer=lambda: None,
    )
    app = create_app(settings=cfg, manager=manager)

    assert (custom_root / "tts_designer.db").is_file()
    assert not (custom_root / "voices" / "profiles.yaml").exists()
    assert not (custom_root / "voices" / "presets.yaml").exists()
    assert not (custom_root / "voices" / "sohee" / "profile.yaml").exists()

    with TestClient(app) as client:
        voices_resp = client.get("/v1/voices")
        assert voices_resp.status_code == 200
        starter_names = [v["name"] for v in voices_resp.json()["voices"]]
        assert set(starter_names) == {"vivian", "vivian-calm", "sohee"}
        calm_detail = client.get("/admin/voices/vivian-calm").json()
        assert calm_detail["instruct"]
        assert calm_detail["display_name"] != calm_detail["speaker"]

        # Create a voice profile and update runtime settings
        r_voice = client.post(
            "/admin/voices",
            json={
                "name": "custom-1",
                "display_name": "커스텀",
                "mode": "custom_voice",
                "gender": "female",
                "language": "Korean",
                "speaker": "Sohee",
            },
        )
        assert r_voice.status_code == 200

        r_set = client.put("/admin/settings", json={"history_max_items": 10})
        assert r_set.status_code == 200
        assert not (custom_root / "voices" / "runtime.yaml").exists()

        # Synthesize with save_history=True
        r_tts = client.post(
            "/v1/audio/speech",
            json={
                "model": "qwen3-tts",
                "voice": "sohee",
                "input": "데이터 루트 테스트",
                "response_format": "wav",
                "save_history": True,
            },
        )
        assert r_tts.status_code == 200
        assert (custom_root / "tts_designer.db").is_file()
        assert not (custom_root / "history" / "index.json").exists()
        assert len(client.get("/admin/history").json()["items"]) == 1

        # Verify GET /admin/settings storage summary
        d_set = client.get("/admin/settings").json()
        storage = d_set["storage"]
        assert storage["is_custom_data_root"] is True
        assert storage["data_root"] == str(custom_root.resolve())
        assert storage["voices_dir"] == str((custom_root / "voices").resolve())
        assert storage["history_dir"] == str((custom_root / "history").resolve())
        assert storage["database_path"] == str((custom_root / "tts_designer.db").resolve())
        assert storage["database_bytes"] > 0
        assert storage["voices_bytes"] >= 0
        assert storage["history_bytes"] > 0
        assert (
            storage["total_data_bytes"]
            == storage["voices_bytes"] + storage["history_bytes"] + storage["database_bytes"]
        )


def test_live_switch_data_root_reloads_stores_and_persists(tmp_path: Path) -> None:
    class _FakeGenResult:
        def __init__(self, audio: np.ndarray, sample_rate: int = 24000) -> None:
            self.audio = audio
            self.sample_rate = sample_rate

    class _FakeModel:
        sample_rate = 24000

        def generate_custom_voice(self, **_kwargs):
            t = np.linspace(0.0, 0.6, 14400, endpoint=False)
            yield _FakeGenResult((0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32))

    # Empty tmp_path/data bootstraps automatically when starting with default data_root=None
    vault_a = tmp_path / "vault-a"
    vault_b = tmp_path / "vault-b"
    vault_c = tmp_path / "vault-c"
    state_file = tmp_path / "storage.yaml"

    def _build_vault_app(initial_root: Path | None):
        cfg = Settings(
            data_root=initial_root,
            project_root=tmp_path,
            storage_state_path=state_file,
            idle_timeout_seconds=0.0,
        )
        mgr = ModelManager(
            idle_timeout_seconds=0.0,
            model_loader=lambda _mid: _FakeModel(),
            cache_clearer=lambda: None,
        )
        return create_app(settings=cfg, manager=mgr)

    with TestClient(_build_vault_app(None)) as client:
        # Default boot uses tmp_path/data and bootstraps starter voices + presets
        init_set = client.get("/admin/settings").json()
        assert init_set["storage"]["data_root"] == str((tmp_path / "data").resolve())
        assert init_set["storage"]["is_custom_data_root"] is False
        assert (tmp_path / "data" / "tts_designer.db").is_file()
        assert not (tmp_path / "data" / "voices" / "presets.yaml").exists()
        assert not (tmp_path / "data" / "voices" / "sohee" / "profile.yaml").exists()

        # 0. Switch into vault-a
        assert (
            client.post(
                "/admin/storage/switch",
                json={"data_root": str(vault_a)},
            ).status_code
            == 200
        )

        # 1. Populate vault-a with unique voice, preset, history, and runtime setting
        assert (
            client.post(
                "/admin/voices",
                json={
                    "name": "alpha-voice",
                    "display_name": "알파",
                    "mode": "custom_voice",
                    "gender": "female",
                    "language": "Korean",
                    "speaker": "Sohee",
                },
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/admin/presets/scripts",
                json={
                    "id": "alpha-script",
                    "label": "알파 문장",
                    "language": "Korean",
                    "text": "알파 볼트 전용 대본입니다.",
                },
            ).status_code
            == 200
        )
        assert (
            client.put("/admin/settings", json={"history_max_items": 12}).status_code
            == 200
        )
        assert (
            client.post(
                "/v1/audio/speech",
                json={
                    "model": "qwen3-tts",
                    "voice": "alpha-voice",
                    "input": "알파 볼트 기록",
                    "response_format": "wav",
                    "save_history": True,
                },
            ).status_code
            == 200
        )

        # 2. Live switch to fresh vault-b -> everything reloads cleanly
        sw_b = client.post(
            "/admin/storage/switch",
            json={"data_root": str(vault_b)},
        )
        assert sw_b.status_code == 200
        b_data = sw_b.json()
        assert b_data["history_max_items"] == 100
        assert b_data["storage"]["data_root"] == str(vault_b.resolve())
        b_voices = [v["name"] for v in client.get("/v1/voices").json()["voices"]]
        assert "alpha-voice" not in b_voices
        assert "sohee" in b_voices
        assert client.get("/admin/history").json()["items"] == []
        b_scripts = [s["id"] for s in client.get("/admin/presets").json()["scripts"]]
        assert "alpha-script" not in b_scripts
        assert "ko-news" in b_scripts

        # Create beta-voice in vault-b
        assert (
            client.post(
                "/admin/voices",
                json={
                    "name": "beta-voice",
                    "display_name": "베타",
                    "mode": "custom_voice",
                    "language": "Korean",
                    "speaker": "Sohee",
                },
            ).status_code
            == 200
        )

        # 3. Switch back to vault-a -> alpha-voice, history, preset, runtime setting return immediately
        sw_a = client.post(
            "/admin/storage/switch",
            json={"data_root": str(vault_a)},
        )
        assert sw_a.status_code == 200
        assert sw_a.json()["history_max_items"] == 12
        a_voices = [v["name"] for v in client.get("/v1/voices").json()["voices"]]
        assert "alpha-voice" in a_voices
        assert "beta-voice" not in a_voices
        assert len(client.get("/admin/history").json()["items"]) == 1
        assert "alpha-script" in [
            s["id"] for s in client.get("/admin/presets").json()["scripts"]
        ]

    # 4. Simulated server restart (data_root=None in Settings) boots directly into vault-a
    with TestClient(_build_vault_app(None)) as restarted:
        r_set = restarted.get("/admin/settings").json()
        assert r_set["storage"]["data_root"] == str(vault_a.resolve())
        assert r_set["storage"]["is_custom_data_root"] is True
        assert "alpha-voice" in [
            v["name"] for v in restarted.get("/v1/voices").json()["voices"]
        ]

        # Resetting to "" returns to default tmp_path/data
        r_reset = restarted.post(
            "/admin/storage/switch",
            json={"data_root": ""},
        )
        assert r_reset.status_code == 200
        assert r_reset.json()["storage"]["data_root"] == str((tmp_path / "data").resolve())
        assert r_reset.json()["storage"]["is_custom_data_root"] is False


def test_model_cache_dir_template_and_settings_update(tmp_path: Path) -> None:
    vault_a = tmp_path / "vault-a"
    vault_b = tmp_path / "vault-b"
    state_file = tmp_path / "storage.yaml"

    # 1. Settings path resolution variants
    assert Settings(data_root=vault_a, model_cache_dir="  ", project_root=tmp_path).resolve_model_cache_dir() is None
    assert (
        Settings(
            data_root=vault_a, model_cache_dir="{data_root}/models", project_root=tmp_path
        ).resolve_model_cache_dir()
        == (vault_a / "models").resolve()
    )
    assert (
        Settings(
            data_root=vault_a, model_cache_dir="models", project_root=tmp_path
        ).resolve_model_cache_dir()
        == (vault_a / "models").resolve()
    )

    cfg = Settings(
        data_root=vault_a,
        project_root=tmp_path,
        storage_state_path=state_file,
        idle_timeout_seconds=0.0,
    )
    mgr = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=cfg, manager=mgr)) as client:
        # Default: OS cache (not custom)
        s0 = client.get("/admin/settings").json()
        assert s0["storage"]["is_custom_model_cache"] is False
        assert s0["storage"]["model_cache_dir"] == ""

        # Set {data_root}/models
        s1 = client.put(
            "/admin/settings",
            json={"model_cache_dir": "{data_root}/models"},
        )
        assert s1.status_code == 200
        d1 = s1.json()
        assert d1["storage"]["is_custom_model_cache"] is True
        assert d1["storage"]["model_cache_dir"] == "{data_root}/models"
        assert d1["storage"]["hf_cache_dir"] == str((vault_a / "models").resolve())
        assert (vault_a / "models").is_dir()
        assert not (vault_a / "voices" / "runtime.yaml").exists()

        # Switch to vault-b and set {data_root}/models -> dynamically resolves to vault-b/models
        sw = client.post(
            "/admin/storage/switch",
            json={"data_root": str(vault_b)},
        )
        assert sw.status_code == 200
        s1_b = client.put(
            "/admin/settings",
            json={"model_cache_dir": "{data_root}/models"},
        )
        assert s1_b.status_code == 200
        assert s1_b.json()["storage"]["hf_cache_dir"] == str((vault_b / "models").resolve())

        # Clear back to OS default cache
        s2 = client.put("/admin/settings", json={"model_cache_dir": ""})
        assert s2.status_code == 200
        assert s2.json()["storage"]["is_custom_model_cache"] is False
        assert s2.json()["storage"]["model_cache_dir"] == ""


def test_voice_publish_lifecycle_and_lock_protection(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        # Unready clone cannot be published
        c_unready = client.post(
            "/admin/voices",
            json={"name": "draft-clone", "mode": "clone", "language": "Korean"},
        )
        assert c_unready.status_code == 200
        bad_pub = client.patch("/admin/voices/draft-clone/publish", json={"published": True})
        assert bad_pub.status_code == 400

        # Publish ready profile 'sohee'
        pub = client.patch("/admin/voices/sohee/publish", json={"published": True})
        assert pub.status_code == 200
        assert pub.json()["published"] is True

        # Edit and delete are blocked (409) while published
        upd_blocked = client.put(
            "/admin/voices/sohee",
            json={
                "name": "sohee",
                "mode": "custom_voice",
                "speaker": "Sohee",
                "language": "Korean",
                "description": "Blocked edit",
            },
        )
        assert upd_blocked.status_code == 409

        del_blocked = client.delete("/admin/voices/sohee")
        assert del_blocked.status_code == 409

        ref_blocked = client.post(
            "/admin/voices/sohee/ref-audio",
            files={"file": ("s.mp3", _make_sample_mp3_bytes(1.0), "audio/mpeg")},
            data={"auto_transcribe": "false"},
        )
        assert ref_blocked.status_code == 409

        # Duplicating a published profile succeeds and starts unpublished
        dup = client.post("/admin/voices/sohee/duplicate", json={"new_name": "sohee-fork"})
        assert dup.status_code == 200
        assert dup.json()["published"] is False

        # Unpublish -> edit succeeds
        unpub = client.patch("/admin/voices/sohee/publish", json={"published": False})
        assert unpub.status_code == 200
        assert unpub.json()["published"] is False

        upd_ok = client.put(
            "/admin/voices/sohee",
            json={
                "name": "sohee",
                "mode": "custom_voice",
                "speaker": "Sohee",
                "language": "Korean",
                "description": "Allowed edit",
            },
        )
        assert upd_ok.status_code == 200
        assert upd_ok.json()["description"] == "Allowed edit"


def test_voice_export_and_import_roundtrip(tmp_path: Path) -> None:
    import zipfile

    settings = Settings(
        _env_file=None,
        history_dir=tmp_path / "history",
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
    )
    registry = VoiceRegistry(tmp_path)
    registry.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            speaker="Sohee",
            language="Korean",
            description="Korean preset",
        )
    )
    manager = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    app = create_app(
        settings=settings,
        manager=manager,
        registry=registry,
    )

    # Minimal valid 1x1 PNG
    tiny_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00"
        b"\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )

    with TestClient(app) as client:
        # Create clone voice with ref audio + avatar + tags
        up = client.post(
            "/admin/voices/my-clone/ref-audio",
            files={"file": ("sample.wav", _make_sample_wav_bytes(1.0), "audio/wav")},
            data={"auto_transcribe": "false"},
        )
        assert up.status_code == 200
        av = client.post(
            "/admin/voices/my-clone/avatar",
            files={"file": ("avatar.png", tiny_png, "image/png")},
        )
        assert av.status_code == 200
        c = client.post(
            "/admin/voices",
            json={
                "name": "my-clone",
                "display_name": "내 클론",
                "mode": "clone",
                "gender": "female",
                "language": "Korean",
                "ref_audio": up.json()["ref_audio"],
                "ref_text": "반갑습니다",
                "avatar": av.json()["avatar"],
                "description": "내보내기 테스트",
                "tags": ["뉴스", "차분"],
            },
        )
        assert c.status_code == 200

        # 1. Export ZIP (self-contained profile.yaml + ref.wav + avatar.png)
        exp = client.get("/admin/voices/my-clone/export")
        assert exp.status_code == 200
        assert exp.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(exp.content), "r") as zf:
            names = set(zf.namelist())
            assert {"profile.yaml", "ref.wav", "avatar.png"}.issubset(names)
            exported_yaml = zf.read("profile.yaml").decode("utf-8")
            assert "ref_audio: ref.wav" in exported_yaml
            assert "avatar: avatar.png" in exported_yaml

        # 3. Import ZIP with default on_conflict="rename" -> my-clone_import
        imp1 = client.post(
            "/admin/voices/import",
            files={"file": ("my-clone.zip", exp.content, "application/zip")},
        )
        assert imp1.status_code == 200
        assert imp1.headers.get("x-original-voice-name") == "my-clone"
        d1 = imp1.json()
        assert d1["name"] == "my-clone_import"
        assert not (tmp_path / "voices" / "my-clone_import" / "profile.yaml").exists()
        assert client.get("/admin/voices/my-clone_import").status_code == 200
        assert d1["display_name"] == "내 클론"
        assert d1["ref_text"] == "반갑습니다"
        assert d1["description"] == "내보내기 테스트"
        assert d1["tags"] == ["뉴스", "차분"]
        assert d1["has_ref_audio"] is True
        assert d1["avatar_url"] is not None
        assert d1["published"] is False

        # 4. Import Finder-style wrapped ZIP (__MACOSX + wrapped folder)
        wrapped_buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(exp.content), "r") as src_zf, zipfile.ZipFile(
            wrapped_buf, "w"
        ) as dst_zf:
            for item in src_zf.infolist():
                dst_zf.writestr(f"my-clone/{item.filename}", src_zf.read(item.filename))
            dst_zf.writestr("__MACOSX/._profile.yaml", b"junk")
        imp_wrapped = client.post(
            "/admin/voices/import",
            files={"file": ("wrapped.zip", wrapped_buf.getvalue(), "application/zip")},
            data={"new_name": "finder-wrapped"},
        )
        assert imp_wrapped.status_code == 200
        assert imp_wrapped.json()["name"] == "finder-wrapped"
        assert imp_wrapped.json()["has_ref_audio"] is True

        # 5. Import with on_conflict="error" -> 409
        imp_err = client.post(
            "/admin/voices/import",
            files={"file": ("my-clone.zip", exp.content, "application/zip")},
            data={"on_conflict": "error"},
        )
        assert imp_err.status_code == 409

        # 6. Import with explicit new_name -> imported-voice
        imp2 = client.post(
            "/admin/voices/import",
            files={"file": ("my-clone.zip", exp.content, "application/zip")},
            data={"new_name": "imported-voice"},
        )
        assert imp2.status_code == 200
        assert imp2.json()["name"] == "imported-voice"

        # 7. Invalid ZIP -> 400
        bad_zip = client.post(
            "/admin/voices/import",
            files={"file": ("bad.zip", b"not-a-zip", "application/zip")},
        )
        assert bad_zip.status_code == 400


def test_reverse_proxy_subpath_and_root_path_support(tmp_path: Path) -> None:
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        b"\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    client = _build_admin_client(tmp_path)
    with client:
        # 1. Strip-prefix proxy without X-Forwarded-Prefix
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "<base " not in r_root.text
        assert '<meta name="app-root-path" content="">' in r_root.text
        assert '<meta name="app-route" content="/">' in r_root.text

        docs_rel = client.get("/docs")
        assert docs_rel.status_code == 200
        assert "url: 'openapi.json'" in docs_rel.text

        docs_slash = client.get("/docs/")
        assert docs_slash.status_code == 200
        assert "url: '../openapi.json'" in docs_slash.text

        schema_rel = client.get("/openapi.json")
        assert schema_rel.status_code == 200
        assert schema_rel.json()["servers"] == [{"url": "."}]

        # 2. Reverse proxy with X-Forwarded-Prefix / X-Script-Name
        for hdrs in (
            {"X-Forwarded-Prefix": "/tts"},
            {"X-Forwarded-Prefix": "/tts/"},
            {"X-Forwarded-Prefix": "/tts, /tts"},
            {"X-Script-Name": "/tts"},
        ):
            r_page = client.get("/", headers=hdrs)
            assert r_page.status_code == 200
            assert '<base href="/tts/">' in r_page.text
            assert '<meta name="app-root-path" content="/tts">' in r_page.text
            assert '<meta name="app-route" content="/">' in r_page.text

        r_nested = client.get("/api/", headers={"X-Forwarded-Prefix": "/a/b/tts/"})
        assert r_nested.status_code == 200
        assert '<base href="/a/b/tts/">' in r_nested.text
        assert '<meta name="app-root-path" content="/a/b/tts">' in r_nested.text
        assert '<meta name="app-route" content="/api">' in r_nested.text

        r_history = client.get("/history", headers={"X-Forwarded-Prefix": "/tts"})
        assert r_history.status_code == 200
        assert '<meta name="app-route" content="/history">' in r_history.text

        r_settings = client.get("/settings", headers={"X-Forwarded-Prefix": "/tts"})
        assert r_settings.status_code == 200
        assert '<meta name="app-route" content="/settings">' in r_settings.text

        for doc_path in ("/docs", "/docs/"):
            r_docs = client.get(doc_path, headers={"X-Forwarded-Prefix": "/tts"})
            assert r_docs.status_code == 200
            assert "url: '/tts/openapi.json'" in r_docs.text

        r_redoc = client.get("/redoc", headers={"X-Forwarded-Prefix": "/tts"})
        assert r_redoc.status_code == 200
        assert "/tts/openapi.json" in r_redoc.text

        r_schema = client.get("/openapi.json", headers={"X-Forwarded-Prefix": "/tts"})
        assert r_schema.status_code == 200
        assert r_schema.json()["servers"][0] == {"url": "/tts"}

        # 3. Voice & avatar & history URLs include proxy prefix when forwarded
        up_av = client.post(
            "/admin/voices/sohee/avatar",
            files={"file": ("photo.png", png_bytes, "image/png")},
            headers={"X-Forwarded-Prefix": "/tts"},
        )
        assert up_av.status_code == 200
        assert up_av.json()["avatar_url"].startswith("/tts/voices/sohee/avatar")

        v_list = client.get("/v1/voices", headers={"X-Forwarded-Prefix": "/tts"})
        assert v_list.status_code == 200
        sohee_item = [v for v in v_list.json()["voices"] if v["name"] == "sohee"][0]
        assert sohee_item["avatar_url"].startswith("/tts/voices/sohee/avatar")

        # Static assets must resolve 200 behind stripped subpath proxy (X-Forwarded-Prefix)
        for asset in ("/static/app.css", "/static/app.js", "/static/i18n.js", "/static/locales/ko.json"):
            st_resp = client.get(asset, headers={"X-Forwarded-Prefix": "/tts"})
            assert st_resp.status_code == 200, f"Expected 200 for {asset} with X-Forwarded-Prefix"

        # 4. Unsafe X-Forwarded-Prefix headers are sanitized to empty
        for bad_prefix in (
            "//evil.com",
            "https://evil.com/tts",
            '/tts"><script>alert(1)</script>',
            "/../etc",
        ):
            r_bad = client.get("/", headers={"X-Forwarded-Prefix": bad_prefix})
            assert r_bad.status_code == 200
            assert "<base " not in r_bad.text
            assert '<meta name="app-root-path" content="">' in r_bad.text

    # 5. Explicit Settings(tts_root_path="/tts") supports both stripped and unstripped paths
    rt_dir = tmp_path / "rt_app"
    rt_dir.mkdir()
    settings_rt = Settings(
        _env_file=None,
        tts_root_path="/tts/",
        history_dir=rt_dir / "history",
        project_root=rt_dir,
        idle_timeout_seconds=0.0,
    )
    assert settings_rt.tts_root_path == "/tts"
    mgr_rt = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    reg_rt = VoiceRegistry(rt_dir)
    reg_rt.upsert_profile(
        VoiceProfile(
            name="sohee",
            mode="custom_voice",
            speaker="Sohee",
            language="Korean",
        )
    )
    app_rt = create_app(
        settings=settings_rt,
        manager=mgr_rt,
        registry=reg_rt,
    )
    with TestClient(app_rt) as client_rt:
        for path in (
            "/",
            "/health",
            "/v1/voices",
            "/static/app.css",
            "/static/i18n.js",
            "/tts/",
            "/tts/health",
            "/tts/v1/voices",
            "/tts/api/",
            "/tts/static/app.css",
            "/tts/static/i18n.js",
        ):
            resp = client_rt.get(path, follow_redirects=False)
            assert resp.status_code == 200, f"Unexpected status for {path}: {resp.status_code}"
        assert '<base href="/tts/">' in client_rt.get("/").text
        assert '<base href="/tts/">' in client_rt.get("/tts/api/").text


def test_voices_revision_increments_on_mutation(tmp_path: Path) -> None:
    client = _build_admin_client(tmp_path)
    with client:
        h1 = client.get("/health")
        assert h1.status_code == 200
        rev1 = h1.json()["voices_revision"]
        assert isinstance(rev1, int)

        act1 = client.get("/admin/activity")
        assert act1.status_code == 200
        assert act1.json()["voices_revision"] == rev1

        created = client.post(
            "/admin/voices",
            json={
                "name": "rev-test-voice",
                "display_name": "Rev Test",
                "mode": "custom_voice",
                "language": "English",
                "speaker": "Vivian",
            },
        )
        assert created.status_code == 200

        h2 = client.get("/health")
        assert h2.status_code == 200
        rev2 = h2.json()["voices_revision"]
        assert rev2 > rev1

        act2 = client.get("/admin/activity")
        assert act2.status_code == 200
        assert act2.json()["voices_revision"] == rev2

