# 설정 및 운영 가이드

[English](./configuration.md)

모델 선택, `.env` 및 설정 탭 항목, 데이터/모델 저장 구조, 16GB RAM 운영 팁, Docker/리버스 프록시 구성, UI 언어 팩 추가 방법을 다룹니다.

## 모델 ID 및 교체 동작

모든 모델은 해당 기능을 처음 사용할 때 Hugging Face에서 자동으로 다운로드됩니다. Metal GPU 동시 접근 충돌을 막기 위해 전용 MLX 워커 스레드에서 한 번에 하나의 TTS 모델만 RAM에 올리며, **설정** 탭에서 모델 ID를 바꾸면 현재 모델을 즉시 내리고 다음 요청 시 새 모델을 불러옵니다.

| `.env` 키 | 기본 Hugging Face 리포지토리 ID | 경량 리포지토리 ID |
|---|---|---|
| `TTS_VOICE_DESIGN_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | - |
| `TTS_BASE_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit` | `mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit` |
| `TTS_CUSTOM_VOICE_MODEL` | `mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit` |
| `WHISPER_MODEL` | `mlx-community/whisper-large-v3-turbo-q4` | `mlx-community/whisper-small-mlx` |

## 환경 변수 및 설정 항목

서버 바인딩과 저장 경로는 `.env`(`./scripts/setup.sh`로 생성)에서 지정합니다. 합성 옵션과 모델 정책은 웹 UI **설정** 탭에서 서버 재시작 없이 바로 바꿀 수 있습니다.

| 설정 | 기본값 | 변경 위치 | 설명 |
|---|---|---|---|
| `TTS_HOST` | `127.0.0.1` | `.env`, CLI | 기본적으로 로컬호스트에만 바인딩합니다. Docker(`host.docker.internal`)나 LAN 접속이 필요하면 `0.0.0.0`으로 설정하세요. |
| `TTS_PORT` | `8880` | `.env`, CLI | HTTP 서버 포트입니다. |
| `TTS_ROOT_PATH` | `""` (빈 값) | `.env`, CLI (`--root-path`) | 서브패스 리버스 프록시(예: `/tts`) 뒤에서 서비스할 때 쓰는 URL prefix입니다. `X-Forwarded-Prefix`와 `X-Script-Name` 헤더도 자동 인식합니다. |
| `TTS_BACKEND` | `auto` | `.env`, 설정 탭 | 활성 추론 백엔드 선택입니다. `auto`는 사용 가능한 최고 우선순위 백엔드(기본 `mlx`)를 고르며, 직접 등록한 백엔드 이름을 지정할 수 있습니다([docs/backends.ko.md](./backends.ko.md) 참고). |
| `DEFAULT_LANGUAGE` | `English` | `.env`, 설정 탭 | 요청에 `language`를 생략했을 때 사용할 기본 합성 언어(`English`, `Korean`, `Japanese`, `Chinese`, `Auto`)입니다. |
| `TTS_CUSTOM_VOICE_MODEL`, `TTS_BASE_MODEL`, `TTS_VOICE_DESIGN_MODEL`, `WHISPER_MODEL` | 8-bit / 4-bit MLX | `.env`, 설정 탭 | 각 모드의 Hugging Face 모델 ID입니다. 설정 탭에서 변경하면 현재 RAM 모델을 내리고 다음 요청 시 새 모델을 다운로드합니다. |
| `IDLE_TIMEOUT_SECONDS` | `300` | `.env`, 설정 탭 | 마지막 요청 이후 모델이 유휴 상태일 때 RAM에서 자동 해제할 대기 시간(초)입니다(`0`이면 자동 해제 안 함). |
| `HISTORY_MAX_ITEMS` | `100` | 설정 탭 | 생성 기록 최대 보관 개수입니다. |
| `MCP_ENABLED` | `false` | `.env`, 설정 탭 | 서버 내장 Streamable HTTP MCP 엔드포인트(`/mcp`) 활성화 여부입니다. |
| `NORMALIZE_TEXT`, `TEMPERATURE`, `TOP_P`, `REPETITION_PENALTY` | `true`, `0.9`, `1.0`, `1.05` | `.env`, 설정 탭 | 기본 입력 텍스트 정규화 및 샘플링 파라미터입니다(샘플링 프리셋·프로필·요청별 값으로 오버라이드 가능). |
| `TRIM_SILENCE`, `NORMALIZE_LOUDNESS`, `TARGET_LUFS` | `false`, `true`, `-16.0` | `.env`, 설정 탭 | 선택형 `ffmpeg` 앞뒤 무음 트리밍과 EBU R128 라우드니스 정규화(`-36 ~ -6 LUFS`, 요청 > 프로필 > 전역 순 적용) 설정입니다. |
| `AUTO_CHUNK`, `DYNAMIC_BATCH`, `CHUNK_MAX_WORDS`, `CHUNK_BATCH_SIZE`, `CHUNK_MAX_BATCH_SIZE`, `CROSSFADE_MS`, `SENTENCE_PAUSE_MS`, `PARAGRAPH_PAUSE_MS` | `true`, `true`, `25`, `4`, `auto`, `50`, `1000`, `2000` | `.env`, 설정 탭 | 문장 단위 분할, 길이 기반 동적 GPU 배치(RAM 기준 자동 또는 수동 상한), 경계 크로스페이드 및 문장/문단 간 간격 설정입니다(요청 > `pause_preset` > 프로필 > 전역 순 적용). |
| `DATA_ROOT` | `./data` | `.env`, 설정 탭 | `tts_designer.db`, `voices/`, `history/`가 저장되는 루트 폴더입니다. 설정 탭에서 경로를 바꾸면 재시작 없이 즉시 리로드됩니다. |
| `MODEL_CACHE_DIR` | OS 기본값 (`~/.cache/huggingface/hub`) | `.env`, 설정 탭 | Hugging Face 모델 다운로드 및 캐시 경로입니다. `{data_root}/models` 표기를 지원합니다. |

UI 언어, 테마, 플레이그라운드 선택값, 보이스 필터, 패널 배치는 브라우저 `localStorage`에 자동 저장되며, 설정 탭의 **브라우저 설정**에서 한 번에 초기화할 수 있습니다.

## 데이터 및 모델 저장 위치

보이스 프로필, 프리셋, 런타임 설정, 생성 기록 메타데이터/타임스탬프는 `./data/tts_designer.db`(SQLite WAL + FTS5 trigram 검색)에 저장되며, 바이너리 오디오·이미지는 `./data/voices/<id>/` 및 `./data/history/` 아래에 보관됩니다(모두 `.gitignore` 대상).

- 다른 경로에 데이터를 두려면 `.env`에 `DATA_ROOT=/원하는/경로`를 지정하거나 설정 탭의 **폴더 위치 지정 > 데이터 폴더**에서 경로를 변경하세요.
- `MODEL_CACHE_DIR={data_root}/models`로 지정하면 내려받은 모델 가중치도 데이터 폴더 안에 함께 보관할 수 있습니다.
- 설정 탭의 **폴더 위치 지정 > 로컬 모델 캐시**에서 모델별 캐시 여부를 바로 확인할 수 있습니다.

## 16GB RAM, Docker 및 리버스 프록시 팁

- `IDLE_TIMEOUT_SECONDS=300` 설정으로 5분간 요청이 없으면 RAM에서 모델을 자동으로 내립니다.
- 배치 작업 직후 바로 메모리를 비우려면 `uv run tts-designer unload`를 실행하거나 `POST /v1/unload` (`mode: "now"` 또는 `"if_idle"`)를 호출하세요.
- 메모리가 빠듯하거나 더 빠른 속도가 필요할 때는 설정 탭 또는 `.env`에서 `Qwen3-TTS 0.6B CustomVoice`, `Qwen3-TTS 0.6B Base`, `Whisper small`로 전환할 수 있습니다.
- `.env` 없이 직접 실행하려면:
  ```bash
  uv sync
  uv run tts-designer serve --host 127.0.0.1 --port 8880
  ```
- Docker 컨테이너나 LAN에서 접근하려면 `.env`에 `TTS_HOST=0.0.0.0`(또는 `--host 0.0.0.0`)을 설정하고, 컨테이너에서는 `http://host.docker.internal:8880`으로 연결하세요.
- 서브패스 리버스 프록시 뒤에서 운영할 때는 `TTS_ROOT_PATH=/tts`(또는 `--root-path /tts`)를 설정하거나 `X-Forwarded-Prefix` / `X-Script-Name` 헤더를 전달하세요.

## AI 코딩 에이전트 연동

HTTP 엔드포인트 전체 스펙과 OpenAI SDK·`httpx` 예제는 [docs/api.ko.md](./api.ko.md)를 참고하세요.

다른 프로젝트에서 코딩 에이전트에게 연동을 맡길 때는 `GET /llms.txt`([docs/api.md](./api.md) + [docs/mcp.md](./mcp.md) 통합 본문)와 `GET /openapi.json`을 읽히면 됩니다:

```text
http://127.0.0.1:8880/llms.txt (필요 시 http://127.0.0.1:8880/openapi.json)를 읽고
이 프로젝트에 tts-designer를 연동해 줘. 보이스 목록은 GET /v1/voices?published=true&ready=true로
조회하고, 배치 작업 후에는 POST /v1/unload {"mode":"if_idle","grace_seconds":5}를 호출해 줘.
```

## 새 UI 언어 팩 추가하기

UI 번역 파일은 `src/tts_designer/static/locales/<code>.json`에 위치하며 `GET /admin/locales`가 자동으로 인식합니다.

1. `src/tts_designer/static/locales/en.json`을 `src/tts_designer/static/locales/<code>.json`(예: `ja.json`)으로 복사합니다.
2. `"_meta": { "name": "日本語" }`처럼 표시 이름을 수정하고 나머지 키를 번역합니다.
3. 페이지를 새로고침하면 설정 탭의 **UI 언어** 드롭다운에 자동으로 추가됩니다.
