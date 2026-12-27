"""Tests for unified SQLite (WAL + FTS5) persistence, search, timings, and backup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from tts_designer.config import Settings
from tts_designer.db import AppDatabase
from tts_designer.history import HistoryStore
from tts_designer.manager import ModelManager
from tts_designer.presets import PresetStore
from tts_designer.runtime_settings import RuntimeSettingsStore
from tts_designer.server import create_app
from tts_designer.voices import VoiceProfile, VoiceRegistry


def test_sqlite_persistence_across_restart_and_no_starter_resurrection(tmp_path: Path) -> None:
    cfg = Settings(
        data_root=tmp_path,
        project_root=tmp_path,
        idle_timeout_seconds=0.0,
    )
    mgr1 = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )

    with TestClient(create_app(settings=cfg, manager=mgr1)) as client:
        # Bootstrapped starter voices & presets live in SQLite only (no YAML files created)
        voices = client.get("/v1/voices").json()["voices"]
        assert len(voices) == 3
        presets = client.get("/admin/presets").json()
        assert len(presets["scripts"]) > 0
        assert len(presets["voice_designs"]) > 0
        assert not (tmp_path / "voices" / "profiles.yaml").exists()
        assert not (tmp_path / "voices" / "presets.yaml").exists()

        # Delete all voices intentionally & update a runtime setting
        for v in voices:
            assert client.delete(f"/admin/voices/{v['name']}").status_code == 200
        assert client.get("/v1/voices").json()["total"] == 0
        assert (
            client.put("/admin/settings", json={"default_language": "Japanese"}).status_code
            == 200
        )
        assert not (tmp_path / "voices" / "runtime.yaml").exists()

    # Second boot must NOT resurrect deleted starter voices and must retain runtime settings
    mgr2 = ModelManager(
        idle_timeout_seconds=0.0,
        model_loader=lambda mid: {"id": mid},
        cache_clearer=lambda: None,
    )
    with TestClient(create_app(settings=cfg, manager=mgr2)) as client:
        assert client.get("/v1/voices").json()["total"] == 0
        assert client.get("/admin/settings").json()["default_language"] == "Japanese"


def test_sqlite_fts5_search_filters_sorting_and_pagination(tmp_path: Path) -> None:
    db = AppDatabase(tmp_path / "tts_designer.db")
    reg = VoiceRegistry(tmp_path, db=db)

    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for idx in range(55):
        is_ko = idx % 2 == 0
        tags = ["news", "calm"] if idx % 3 == 0 else ["casual"]
        if idx == 42:
            tags = ["news", "calm", "anchor"]
        reg.upsert_profile(
            VoiceProfile(
                name=f"voice-{idx:03d}",
                display_name=f"한국어 앵커 {idx:03d}" if is_ko else f"English Host {idx:03d}",
                mode="custom_voice" if idx % 5 != 0 else "voice_design",
                gender="female" if is_ko else "male",
                language="Korean" if is_ko else "English",
                speaker="Sohee" if is_ko else "Ryan",
                instruct="Calm tone" if idx % 5 == 0 else None,
                description="심야 뉴스 라디오" if idx == 42 else f"Sample profile {idx}",
                tags=tags,
                favorite=(idx in (10, 42)),
                published=(idx == 42),
                created_at=(base_time + timedelta(minutes=idx)).isoformat(),
            )
        )

    # FTS5 trigram Korean substring search
    ko_hits, ko_total = reg.query_profiles(q="뉴스 라디오")
    assert ko_total == 1
    assert ko_hits[0].name == "voice-042"

    # Short 2-char search falls back to INSTR cleanly
    short_hits, short_total = reg.query_profiles(q="앵커")
    assert short_total == 28
    assert len(short_hits) == 28

    # Regex search still supported
    regex_hits, regex_total = reg.query_profiles(q="voice-001|voice-042", sort="name_asc")
    assert regex_total == 2
    assert [p.name for p in regex_hits] == ["voice-001", "voice-042"]

    # Multi-tag AND + gender + favorite + published
    filtered, filtered_total = reg.query_profiles(
        tags=["news", "calm"],
        gender="female",
        favorite=True,
        published=True,
    )
    assert filtered_total == 1
    assert filtered[0].name == "voice-042"

    # Pagination + sorting
    page1, total = reg.query_profiles(limit=10, offset=10, sort="newest")
    assert total == 55
    assert len(page1) == 10
    assert page1[0].name == "voice-044"

    oldest_first, _ = reg.query_profiles(limit=1, offset=0, sort="oldest")
    assert oldest_first[0].name == "voice-000"
    db.close()


def test_history_store_in_db_timings_search_pagination_and_pruning(tmp_path: Path) -> None:
    db = AppDatabase(tmp_path / "tts_designer.db")
    hist_dir = tmp_path / "history"
    store = HistoryStore(hist_dir, tmp_path, max_items=5, db=db)

    created_ids: list[str] = []
    for idx in range(7):
        timings = (
            {
                "text": "특별한 검색 키워드 문장",
                "words": [{"word": "특별한", "start": 0.0, "end": 0.5}],
            }
            if idx == 5
            else None
        )
        item = store.add_entry(
            voice="sohee" if idx % 2 == 0 else "vivian",
            voice_label="Sohee" if idx % 2 == 0 else "Vivian",
            is_voice_design=False,
            voice_design_engine=None,
            gender="female",
            language="Korean" if idx % 2 == 0 else "English",
            instructions=None,
            text=f"테스트 대본 번호 {idx} 안녕하세요" if idx != 5 else "특별한 검색 키워드 문장",
            response_format="mp3",
            duration_sec=1.0 + idx,
            sample_rate=24000,
            audio_bytes=b"ID3" + bytes([idx]),
            timings_payload=timings,
        )
        created_ids.append(item.id)

    # No index.json or timings.json files created on disk
    assert not (hist_dir / "index.json").exists()
    assert not (hist_dir / created_ids[5] / "timings.json").exists()
    assert store.get_timings(created_ids[5]) == {
        "text": "특별한 검색 키워드 문장",
        "words": [{"word": "특별한", "start": 0.0, "end": 0.5}],
    }

    # Pruned oldest 2 entries from both DB and disk
    all_items, total = store.query_items()
    assert total == 5
    assert len(all_items) == 5
    assert not (hist_dir / created_ids[0]).exists()
    assert not (hist_dir / created_ids[1]).exists()
    assert (hist_dir / created_ids[-1]).is_dir()

    # Search by Korean FTS5 phrase + voice filter + pagination
    hits, hit_total = store.query_items(q="검색 키워드")
    assert hit_total == 1
    assert hits[0].id == created_ids[5]

    sohee_items, sohee_total = store.query_items(voice="sohee", limit=2, offset=0)
    assert sohee_total == 3
    assert len(sohee_items) == 2

    # Reducing max_items prunes DB and directories immediately
    store.set_max_items(2)
    assert len(store.list_items()) == 2
    assert not (hist_dir / created_ids[4]).exists()
    db.close()


def test_sqlite_wal_safe_backup_and_storage_switch_conflict(tmp_path: Path) -> None:
    vault_a = tmp_path / "vault-a"
    vault_b = tmp_path / "vault-b"
    state_file = tmp_path / "storage.yaml"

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
        assert (
            client.post(
                "/admin/voices",
                json={
                    "name": "wal-voice",
                    "display_name": "WAL Voice",
                    "mode": "custom_voice",
                    "speaker": "Vivian",
                    "language": "English",
                },
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/admin/presets/scripts",
                json={
                    "id": "wal-script",
                    "label": "WAL Script",
                    "language": "English",
                    "text": "WAL backup test",
                },
            ).status_code
            == 200
        )

        # Backup vault-a -> vault-b using SQLite backup API, then switch into vault-b
        vault_b.mkdir(parents=True, exist_ok=True)
        src_db = AppDatabase(vault_a / "tts_designer.db")
        src_db.backup_to(vault_b / "tts_designer.db")
        src_db.close()

        sw1 = client.post(
            "/admin/storage/switch",
            json={"data_root": str(vault_b)},
        )
        assert sw1.status_code == 200
        assert (vault_b / "tts_designer.db").is_file()
        assert client.get("/v1/voices/wal-voice").status_code == 200
        assert any(s["id"] == "wal-script" for s in client.get("/admin/presets").json()["scripts"])


def test_presets_and_runtime_settings_stores_direct(tmp_path: Path) -> None:
    db = AppDatabase(tmp_path / "tts_designer.db")
    pstore = PresetStore(tmp_path, db=db)
    rtstore = RuntimeSettingsStore(tmp_path, db=db)

    assert pstore.get_all().scripts == []
    cfg = Settings(data_root=tmp_path, project_root=tmp_path)
    rtstore.update(cfg, {"default_language": "Korean", "history_max_items": 50})
    cfg2 = Settings(data_root=tmp_path, project_root=tmp_path)
    rtstore.apply_to(cfg2)
    assert cfg2.default_language == "Korean"
    assert cfg2.history_max_items == 50
    db.close()


def test_legacy_history_table_migrates_status_and_error_columns(tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE history (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            seq INTEGER NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'studio',
            voice TEXT NOT NULL,
            voice_label TEXT NOT NULL,
            is_voice_design INTEGER NOT NULL DEFAULT 0,
            voice_design_engine TEXT,
            gender TEXT,
            language TEXT NOT NULL DEFAULT 'Korean',
            instructions TEXT,
            text TEXT NOT NULL,
            response_format TEXT NOT NULL DEFAULT 'mp3',
            duration_sec REAL NOT NULL DEFAULT 0.0,
            sample_rate INTEGER NOT NULL DEFAULT 24000,
            has_timings INTEGER NOT NULL DEFAULT 0,
            timings_json TEXT,
            speaker_similarity REAL,
            generation_time_sec REAL,
            chunk_count INTEGER NOT NULL DEFAULT 1,
            request_params_json TEXT,
            audio_url TEXT NOT NULL,
            search_text TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO history (id, created_at, voice, voice_label, text, audio_url)
        VALUES ('old-1', '2026-01-01T00:00:00+00:00', 'sohee', 'Sohee', 'hello', '/history/old-1/audio');
        """
    )
    conn.commit()
    conn.close()

    db = AppDatabase(db_path)
    store = HistoryStore(tmp_path / "history", tmp_path, db=db)
    items = store.list_items()
    assert len(items) == 1
    assert items[0].id == "old-1"
    assert items[0].status == "done"
    assert items[0].error is None
    assert items[0].audio_url == "/history/old-1/audio"
    db.close()
