# 설정 및 운영 가이드

[English](./configuration.md)

모델 ID, `.env` 및 설정 탭 항목, 저장 경로, 16GB RAM 튜닝, Docker/프록시 구성, UI 언어 팩 추가 방법을 정리한 레퍼런스입니다.

## 모델 ID 및 교체

가중치는 처음 사용할 때 Hugging Face에서 자동 다운로드됩니다. Metal GPU 경합을 막기 위해 전용 MLX 워커 스레드에 한 번에 하나의 TTS 모델만 올리며, **설정** 탭에서 모델 ID를 바꾸면 활성 모델을 즉시 내리고 다음 요청 시 새 모델을 불러옵니다.

| `.env` 키 | 기본 Hugging Face 리포지토리 ID | 경량 리포지토리 ID |
|---|---|---|
| `TTS_VOICE_DESIGN_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | - |
| `TTS_BASE_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit` | `mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit` |
| `TTS_CUSTOM_VOICE_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit` |
| `WHISPER_MODEL` | `mlx-community/whisper-large-v3-turbo-q4` | `mlx-community/whisper-small-mlx` |

## 환경 변수 및 설정

서버 바인딩과 경로는 `.env`(`./scripts/setup.sh` 생성)에서 설정합니다. 런타임 옵션은 웹 UI **설정** 탭에서 재시작 없이 바로 바꿀 수 있습니다.

### 서버, 백엔드 및 저장 경로

| 키 | 기본값 | 변경 위치 | 동작 |
|---|---|---|---|
| `TTS_HOST` | `127.0.0.1` | `.env`, CLI | 바인딩 주소 (Docker `host.docker.internal` 또는 LAN 접속 시 `0.0.0.0`). |
| `TTS_PORT` | `8880` | `.env`, CLI | HTTP 서버 포트. |
| `TTS_ROOT_PATH` | `""` | `.env`, CLI (`--root-path`) | 서브패스 리버스 프록시 prefix (예: `/tts`); `X-Forwarded-Prefix`, `X-Script-Name` 자동 인식. |
| `TTS_BACKEND` | `auto` | `.env`, 설정 탭 | 활성 백엔드 (`auto`는 최우선 사용 가능 백엔드 예: `mlx` 선택; [docs/backends.ko.md](./backends.ko.md)). |
| `MCP_ENABLED` | `false` | `.env`, 설정 탭 | `/mcp` Streamable HTTP MCP 엔드포인트 활성화. |
| `DATA_ROOT` | `./data` | `.env`, 설정 탭 | `tts_designer.db`, `voices/`, `history/` 루트 경로 (재시작 없이 즉시 전환). |
| `MODEL_CACHE_DIR` | `~/.cache/huggingface/hub` | `.env`, 설정 탭 | Hugging Face 캐시 폴더 (`{data_root}/models` 표기 지원). |

### 합성, 청킹 및 메모리

| 키 | 기본값 | 변경 위치 | 동작 |
|---|---|---|---|
| `DEFAULT_LANGUAGE` | `English` | `.env`, 설정 탭 | 요청에 `language` 생략 시 기본 언어 (`English`, `Korean`, `Japanese`, `Chinese`, `Auto`). |
| `IDLE_TIMEOUT_SECONDS` | `300` | `.env`, 설정 탭 | 유휴 상태 이후 RAM 자동 해제 대기 초 (`0`이면 비활성). |
| `HISTORY_MAX_ITEMS` | `100` | 설정 탭 | 생성 기록 최대 보관 개수. |
| `NORMALIZE_TEXT`, `TEMPERATURE`, `TOP_P`, `REPETITION_PENALTY` | `true`, `0.9`, `1.0`, `1.05` | `.env`, 설정 탭 | 기본 텍스트 정규화 및 샘플링 파라미터. |
| `TRIM_SILENCE`, `NORMALIZE_LOUDNESS`, `TARGET_LUFS` | `false`, `true`, `-16.0` | `.env`, 설정 탭 | `ffmpeg` 무음 트리밍 및 EBU R128 라우드니스 (`-36 ~ -6 LUFS`, `요청 > 프로필 > 전역`). |
| `AUTO_CHUNK`, `DYNAMIC_BATCH`, `CHUNK_MAX_WORDS`, `CHUNK_BATCH_SIZE`, `CHUNK_MAX_BATCH_SIZE`, `CROSSFADE_MS`, `SENTENCE_PAUSE_MS`, `PARAGRAPH_PAUSE_MS` | `true`, `true`, `25`, `4`, `auto`, `50`, `1000`, `2000` | `.env`, 설정 탭 | 문장 분할, 동적 GPU 배치, 크로스페이드, 문장/문단 간격 (`요청 > pause_preset > 프로필 > 전역`). |

UI 언어, 테마, 필터, 패널 배치는 브라우저 `localStorage`에 저장되며 **설정 > 브라우저 설정**에서 초기화할 수 있습니다.

## 저장 구조

- `./data/tts_designer.db` (SQLite WAL + FTS5 trigram): 프로필, 프리셋, 런타임 설정, 생성 기록 메타데이터, 타임스탬프.
- `./data/voices/<id>/`, `./data/history/`: 레퍼런스 WAV, 아바타, 생성 오디오 (`.gitignore` 포함).
- 모델 캐시 여부는 **설정 > 폴더 위치 지정 > 로컬 모델 캐시**에서 확인합니다.

## 운영 팁 (16GB RAM, Docker, 리버스 프록시)

- `.env` 없이 실행: `uv sync && uv run tts-designer serve --host 127.0.0.1 --port 8880`.
- 배치 직후 메모리 즉시 해제: `uv run tts-designer unload` 또는 `POST /v1/unload` (`mode: "now"` 또는 `"if_idle"`).
- 메모리 절약: **설정** 탭이나 `.env`에서 `0.6B` Qwen3-TTS 모델과 `whisper-small-mlx`로 전환.
- macOS Docker 연동: `TTS_HOST=0.0.0.0` 설정 후 컨테이너에서 `http://host.docker.internal:8880` 호출.

## AI 코딩 에이전트 연동

HTTP 엔드포인트 스펙과 OpenAI SDK·`httpx` 예제는 [docs/api.ko.md](./api.ko.md)를 참고하세요. 코딩 에이전트에는 `GET /llms.txt`([docs/api.md](./api.md) + [docs/mcp.md](./mcp.md))와 `GET /openapi.json`을 연결하세요:

```text
http://127.0.0.1:8880/llms.txt (필요 시 http://127.0.0.1:8880/openapi.json)를 읽고
이 프로젝트에 tts-designer를 연동해 줘. 보이스 목록은 GET /v1/voices?published=true&ready=true로
조회하고, 배치 작업 후에는 POST /v1/unload {"mode":"if_idle","grace_seconds":5}를 호출해 줘.
```

## UI 언어 팩 추가

번역 파일은 `src/tts_designer/static/locales/<code>.json`에 두며 `GET /admin/locales`가 자동 인식합니다.

1. `en.json`을 `<code>.json` (예: `ja.json`)으로 복사합니다.
2. `"_meta": { "name": "日本語" }`를 수정하고 모든 키를 번역합니다.
3. 페이지를 새로고침하면 **설정 > UI 언어**에 새 언어가 표시됩니다.
