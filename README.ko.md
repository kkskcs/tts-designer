# tts-designer

Apple Silicon(MLX) 환경에서 동작하는 로컬 Voice Studio 및 OpenAI 호환 TTS 서버입니다. Qwen3-TTS (`mlx-audio`)로 즉석 Voice Design, 기본 스피커(`CustomVoice`), 클론 보이스(`Base`) 음성을 생성하고, `mlx-whisper`로 단어별 타임스탬프까지 함께 추출합니다.

![Platform: macOS Apple Silicon](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-1E293B?style=flat)
![Engine: Qwen3-TTS + mlx-whisper](https://img.shields.io/badge/Engine-Qwen3--TTS%20%2B%20mlx--whisper-0F766E?style=flat)
![API: OpenAI-Compatible](https://img.shields.io/badge/API-OpenAI--Compatible-4F46E5?style=flat)
[![License: MIT](https://img.shields.io/badge/License-MIT-334155?style=flat)](./LICENSE)

[English Documentation](./README.md)

https://github.com/user-attachments/assets/097a1302-3dfc-45b7-b989-0c4caa96afa4

## 핵심 특징

`tts-designer`는 로컬 Voice Studio와 OpenAI 호환 TTS 서버를 함께 제공해, 일상적인 대본 읽기부터 영상 자동화·에이전트 연동까지 무거운 데스크톱 앱 없이 내 Mac에서 바로 쓸 수 있습니다.

- 자연어 지시문으로 새 목소리를 오디션(`Voice Design : 새 목소리 오디션`)하거나, 마이크 녹음·오디오 업로드 후 듀얼 핸들 파형 트리밍과 `mlx-whisper` 대본 인식을 거쳐 클론 보이스 프로필로 저장할 수 있습니다.
- 저장한 보이스로 대본을 읽히고(`Profile Voice : 대본 읽기`), 단어별 클릭 재생, 생성 기록 관리, 검색·필터·태그, 샘플링 프리셋, `.zip` 내보내기/가져오기를 한 화면에서 처리합니다.
- 자막 싱크와 영상 파이프라인에는 음성 + 단어 타임스탬프 API(`POST /v1/audio/speech-with-timings`)와 OpenAI 호환 `POST /v1/audio/speech`를 쓰고, 외부 앱에는 배포 잠금된 보이스(`GET /v1/voices?published=true&ready=true`)만 노출합니다.
- 16GB Apple Silicon 환경에 맞춰 단일 TTS 모델 슬롯, `IDLE_TIMEOUT_SECONDS` 자동 해제, 새 요청 시 취소되는 `POST /v1/unload` (`mode="if_idle"`) 지연 언로드, `DATA_ROOT` 기반 SQLite DB(`tts_designer.db` WAL + FTS5 trigram) + 미디어 폴더 구조, 에이전트용 `/openapi.json`과 `/llms.txt`를 제공합니다.

## 동작 사이클 (오디션, 클론 고정, TTS 자동화)

단독 TTS 엔진만으로는 일회성 오디오 파일만 얻을 수 있지만, Voice Studio(`/`)와 OpenAI 호환 HTTP API(`/v1/*`), MCP 서버(`/mcp`)를 묶어두면 일관된 보이스 자산을 만들고 자동화까지 연결하는 제작 파이프라인이 됩니다. 원하는 목소리 뉘앙스를 지시해 프로필 오염 없이 오디션을 돌리고, 직접 들어보며 고른 12~15초 테이크를 `clone` 프로필로 고정한 뒤, OpenAI 호환 API로 장문 분할 합성·음량 통일(`LUFS`)·단어 타임스탬프 추출을 자동화할 수 있습니다. 사람이 웹 스튜디오에서 직접 다룰 수도 있고, AI 에이전트에게 MCP로 위임한 뒤 통합 `/history`와 스튜디오에서 결과를 검증·재활용할 수도 있습니다.

![tts-designer Voice Production Cycle](./docs/images/cycle-en.png)

<details>
<summary>Mermaid 다이어그램 (텍스트 소스)</summary>

```mermaid
flowchart TD
    subgraph Control["사람 · AI 제어 창구"]
        Human["사람 · Web Studio (/)"]
        Agent["AI 에이전트 · MCP (/mcp)"]
    end

    A["1. 오디션 — VoiceDesign 지시문 (12~15초) 또는 녹음·업로드"]
    B["2. 청취 및 검증 — 직접 재생 · 파형 트리밍 · Whisper 전사"]
    C["3. 클론 프로필 고정 — 24kHz ref WAV · 선택형 프리셋 · 배포 잠금"]
    D["4. TTS API 자동화 — /v1/audio/speech · speech-with-timings · /v1/jobs"]
    E["5. 결과 및 회고 — 오디오 + 단어 타임스탬프 · 유사도 · /history"]

    Human --> A
    Agent --> A
    A -->|"임시 오디션 (job_id)"| B
    B -->|"지시문 다듬어 재시도"| A
    B -->|"통과 테이크 (source_job_id / 자르기)"| C
    C -->|"배포된 보이스 ID"| D
    D -->|"청크 배치 + LUFS + Whisper"| E
    E -->|"검증 · 재테스트 · 기록에서 클론"| B
    E -.->|"미사용 보이스 소프트 폐기 (deprecate)"| C
```

</details>

## 주요 기능

내장 Voice Studio 웹 UI(`/`)에서 보이스 오디션, 프로필 관리, 대본 읽기를 처리합니다.
- 자연어 지시문(`instructions`)으로 목소리를 오디션(`40어절` 이하, 장문은 클론 프로필로 저장)하거나, 마이크 녹음·오디오 업로드·생성된 음성에서 듀얼 핸들 파형 트리밍과 `mlx-whisper` 자동 전사로 클론 보이스 프로필을 만듭니다. 클론 레퍼런스 WAV 저장 시 앞뒤 무음 트리밍과 선형 RMS 음량 평탄화(`-18 dBFS` 목표, `-1.5 dBFS` 피크 상한)가 자동 적용됩니다.
- 배포 잠금(`published`)으로 외부 앱에 노출할 프로필(`GET /v1/voices?published=true&ready=true`)을 편집·삭제로부터 보호하고, 레퍼런스 음성과 아바타가 포함된 `.zip` 아카이브로 프로필을 내보내거나 가져옵니다.
- 샘플링 프리셋(`표현형`, `원본`, `균형형`, `안정형`, `기계적`), 텍스트 정규화, 선택형 `ffmpeg` 후처리(앞뒤 무음 트리밍 + EBU R128 라우드니스 정규화, `target_lufs` 요청 > 프로필 > 전역 설정 우선순위), 클론 화자 유사도(`X-Speaker-Similarity` / `speaker_similarity`) 검증을 지원합니다.
- 긴 대본은 문장·어절(일본어·중국어는 `budoux` 문절) 기준으로 자동 분할하고, `clone`·`custom_voice`는 `batch_generate` GPU 배치로 병렬 합성한 뒤 크로스페이드와 문장/문단 간격으로 이어붙입니다. 웹 스튜디오는 비동기 Job 폴링으로 동작해 Cloudflare 등 프록시 환경에서도 100초 타임아웃 없이 장문을 생성합니다.
- `Studio` · `API` · `MCP` 전 채널의 생성 결과를 모으는 `/history` 탭(기본 100개 보관, 실패·취소된 작업의 오류 메시지와 상태 필터 포함)에서 적용 파라미터·소요 시간·단어 타임스탬프 상세 확인, 스튜디오 원클릭 재테스트, 실시간 진행/대기 큐 조회 및 취소를 제공합니다.
- `src/tts_designer/static/locales/`에 JSON 언어 파일을 추가하면 새 UI 언어를 바로 적용할 수 있습니다(영어·한국어 기본 포함, [새 UI 언어 팩 추가하기](#새-ui-언어-팩-추가하기) 참고).

![tts-designer Voice Studio](./docs/images/studio-ko.png)

![생성 결과, 단어 타임스탬프 및 생성 기록](./docs/images/result-ko.png)

![통합 생성 기록 및 실시간 작업 큐](./docs/images/history-ko.png)

외부 앱 및 AI 에이전트 연동용 인터페이스는 역할별로 분리된 문서에서 확인할 수 있습니다.
- HTTP API ([docs/api.md](./docs/api.md)): 28개 공개 엔드포인트 (OpenAI 호환 음성 `POST /v1/audio/speech`, 단어 타임스탬프 `POST /v1/audio/speech-with-timings`, 보이스 클론·수정·폐기·복제·클립, 읽기 전용 생성 기록 `GET /v1/history`, 프리셋 `GET /v1/presets`, 통합 작업 큐 `GET /v1/jobs` · 취소, `POST /v1/unload`)
- MCP 서버 ([docs/mcp.md](./docs/mcp.md)): `/mcp` Streamable HTTP 도구 16개 (오디션·클론 저장, 프로필 관리, 합성, 작업 제어, 생성 기록 조회, RAM 관리)
- 추론 백엔드 ([docs/backends.md](./docs/backends.md)): `InferenceBackend` 인터페이스 (Apple Silicon `MLXBackend` 기본 내장, CUDA/ROCm/CPU용 백엔드 확장 가이드)

16GB Apple Silicon 환경을 기준으로 8-bit/4-bit 양자화 모델(`Qwen3-TTS-12Hz-1.7B-*-8bit`, `whisper-large-v3-turbo-q4`)을 기본 사용하며, 단일 TTS 모델 슬롯과 전용 MLX 워커 스레드로 Metal GPU 동시 접근 충돌을 막고 유휴 시간(`IDLE_TIMEOUT_SECONDS`, 기본 300초) 경과 시 RAM에서 모델을 자동으로 내립니다.

## 요구 사항

- 기본 내장 런타임: macOS (Apple Silicon), 16GB RAM 이상 권장 (`MLXBackend`)
- 기타 환경 (NVIDIA CUDA, Linux ROCm, CPU 등): 웹 UI, HTTP API, MCP 서버, 청킹·후처리, `.zip` 보이스 팩은 공통 코어입니다. [docs/backends.md](./docs/backends.md) 안내에 따라 `InferenceBackend` 필수 메서드 3개와 모델 기본값만 구현해 연결하면 그대로 동작합니다.
- Python 3.12 (`>=3.12,<3.13`)
- [uv](https://docs.astral.sh/uv/) 및 ffmpeg (`brew install uv ffmpeg`)

## 빠른 시작

### 1. 설치 및 초기 설정

```bash
git clone https://github.com/kkskcs/tts-designer.git
cd tts-designer
./scripts/setup.sh            # 대화형 설정 (의존성 설치 + .env 생성)
# 기본값으로 바로 설치하려면:
# ./scripts/setup.sh --defaults
```

### 2. 서버 기동 및 헬스체크

```bash
./scripts/start.sh
./scripts/healthcheck.sh && echo "OK"
```

서버가 켜지면 브라우저에서 [http://127.0.0.1:8880/](http://127.0.0.1:8880/)에 접속해 Voice Studio, TTS API, 설정 화면을 사용할 수 있습니다.

`.env` 없이 CLI로 직접 실행할 수도 있습니다:

```bash
uv sync
uv run tts-designer serve --host 127.0.0.1 --port 8880
# Docker / LAN 접속 허용 시:
# uv run tts-designer serve --host 0.0.0.0 --port 8880
```

종료할 때:

```bash
./scripts/stop.sh
```

> 첫 합성 요청 시 Hugging Face에서 모델 가중치가 자동으로 다운로드됩니다.

### 3. 웹 UI 3단계 시작 가이드

1. Voice Studio(`/`)에서 `Profile Voice : 대본 읽기`의 기본 프로필(`English Standard`, `Calm Narrator`, `Korean Standard`)을 바로 눌러 테스트하거나, `Voice Design : 새 목소리 오디션`에서 언어와 예시를 골라 음성 생성을 누릅니다. 처음 쓰는 모델은 이 시점에 자동으로 다운로드됩니다.
2. 마음에 드는 톤을 고정해 계속 쓰고 싶다면 오른쪽 `결과 · 기록` 드로어를 열어 `클론 보이스로 저장`(구간 자르기 지원)을 누르거나, 보이스 프로필의 추가 버튼으로 12~15초(최대 18초) 레퍼런스 음성을 녹음·업로드합니다.
3. 외부 앱에서 쓸 보이스가 준비되면 카드 메뉴에서 배포하기를 눌러 편집·삭제를 잠그고 `GET /v1/voices?published=true&ready=true`로 노출합니다. TTS API 탭에서 해당 보이스용 `curl`과 Python 예제를 바로 복사할 수 있습니다.

### 4. CLI로 테스트

```bash
# 등록된 보이스 목록 확인
uv run tts-designer voices

# 기본 한국어 스피커(sohee)로 MP3 생성
uv run tts-designer speak "안녕하세요, 로컬 TTS 테스트입니다." --voice sohee --output outputs/sample.mp3

# 단어 타임스탬프까지 함께 생성
uv run tts-designer speak "안녕하세요, 로컬 TTS 테스트입니다." --voice sohee --timings --output outputs/sample.mp3
```

## 모델 구성과 용도

기본 설정은 품질 기준의 권장 모델(1.7B 8-bit Qwen3-TTS, `whisper-large-v3-turbo-q4`)입니다. 모든 모델은 해당 기능을 처음 실행할 때만 다운로드되며, RAM에는 한 번에 하나의 TTS 모델만 올라갑니다.

| 모델 | 용도 | 권장 기본값 | 고속 / 경량 옵션 |
|---|---|---|---|
| `CustomVoice` | 내장 스피커(`Vivian`, `Sohee`, `Ryan` 등)를 사용하며 요청마다 `instructions`로 감정·톤 조절 가능 | `Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit` |
| `Base` (클론 보이스) | 5~15초 레퍼런스 음성 샘플의 톤을 그대로 복제(`instructions` 미적용, 일관된 고정 톤에 적합) | `Qwen3-TTS-12Hz-1.7B-Base-8bit` | `Qwen3-TTS-12Hz-0.6B-Base-8bit` |
| `VoiceDesign` | 자연어 지시문(`instructions`)으로 새 목소리를 오디션해 들어본 뒤 클론 보이스 프로필로 저장할 때 사용 | `Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | 없음 (1.7B 단일) |
| `Whisper` | 생성 음성의 단어별 타임스탬프(`words`) 추출 및 레퍼런스 음성 대본 자동 인식 | `whisper-large-v3-turbo-q4` | `whisper-small-mlx` |

## 설정 및 UI 언어 팩

### 설정 항목

서버 바인딩과 저장 경로는 `.env`(`./scripts/setup.sh`로 생성)에서 설정하며, 합성 및 모델 정책은 웹 UI 설정 탭에서 재시작 없이 바로 바꿀 수 있습니다.

| 설정 | 기본값 | 변경 위치 | 설명 |
|---|---|---|---|
| `TTS_HOST` | `127.0.0.1` | `.env`, CLI | 기본적으로 로컬호스트에만 바인딩됩니다. Docker(`host.docker.internal`)나 LAN 접속이 필요하면 `0.0.0.0`으로 설정합니다. |
| `TTS_PORT` | `8880` | `.env`, CLI | HTTP 서버 포트입니다. |
| `TTS_ROOT_PATH` | `""` (빈 값) | `.env`, CLI (`--root-path`) | 서브패스 리버스 프록시(예: `/tts`) 뒤에서 서비스할 때 사용하는 선택형 URL prefix입니다. `X-Forwarded-Prefix` / `X-Script-Name` 헤더도 자동 인식합니다. |
| `TTS_BACKEND` | `auto` | `.env`, 설정 탭 | 활성 추론 백엔드 선택(`auto`는 사용 가능한 최고 우선순위 백엔드인 기본 `mlx`를 선택하며, 직접 등록한 백엔드 이름으로 지정 가능, [docs/backends.md](./docs/backends.md) 참고). |
| `DEFAULT_LANGUAGE` | `English` | `.env`, 설정 탭 | 요청에 `language`를 생략했을 때 사용할 기본 합성 언어(`English`, `Korean`, `Japanese`, `Chinese`, `Auto`)입니다. |
| `TTS_CUSTOM_VOICE_MODEL`, `TTS_BASE_MODEL`, `TTS_VOICE_DESIGN_MODEL`, `WHISPER_MODEL` | 8-bit / 4-bit MLX | `.env`, 설정 탭 | CustomVoice, 클론 보이스, VoiceDesign, Whisper에 사용할 Hugging Face 모델 ID입니다. 설정 탭에서 모델을 바꾸면 현재 RAM 모델을 내리고 다음 요청 시 새 모델을 받습니다. |
| `IDLE_TIMEOUT_SECONDS` | `300` | `.env`, 설정 탭 | 마지막 요청 이후 모델이 유휴 상태일 때 RAM에서 자동 해제할 대기 시간(초)입니다(`0`이면 자동 해제 안 함). |
| `HISTORY_MAX_ITEMS` | `100` | 설정 탭 | 생성 기록 최대 보관 개수입니다. |
| `MCP_ENABLED` | `false` | `.env`, 설정 탭 | 서버 내장 Streamable HTTP MCP 엔드포인트(`/mcp`) 활성화 여부입니다. |
| `NORMALIZE_TEXT`, `TEMPERATURE`, `TOP_P`, `REPETITION_PENALTY` | `true`, `0.9`, `1.0`, `1.05` | `.env`, 설정 탭 | 기본 입력 텍스트 정규화 및 샘플링 파라미터입니다(샘플링 프리셋·프로필·요청별 값으로 오버라이드 가능). |
| `TRIM_SILENCE`, `NORMALIZE_LOUDNESS`, `TARGET_LUFS` | `false`, `true`, `-16.0` | `.env`, 설정 탭 | 선택형 `ffmpeg` 앞뒤 무음 트리밍과 EBU R128 라우드니스 정규화(`-36 ~ -6 LUFS`, 요청 > 프로필 > 전역 순 적용) 설정입니다. |
| `AUTO_CHUNK`, `DYNAMIC_BATCH`, `CHUNK_MAX_WORDS`, `CHUNK_BATCH_SIZE`, `CHUNK_MAX_BATCH_SIZE`, `CROSSFADE_MS`, `SENTENCE_PAUSE_MS`, `PARAGRAPH_PAUSE_MS` | `true`, `true`, `25`, `4`, `auto`, `50`, `1000`, `2000` | `.env`, 설정 탭 | 문장 단위 분할, 길이 기반 동적 GPU 배치(RAM 기준 자동 또는 수동 상한), 경계 크로스페이드 및 문장/문단 간 간격 설정입니다(요청 > `pause_preset` > 프로필 > 전역 순 적용). |
| `DATA_ROOT` | `./data` | `.env`, 설정 탭 | `tts_designer.db`, `voices/`, `history/`가 저장되는 루트 폴더입니다. 설정 탭에서 경로를 바꾸면 재시작 없이 즉시 리로드됩니다. |
| `MODEL_CACHE_DIR` | OS 기본값 (`~/.cache/huggingface/hub`) | `.env`, 설정 탭 | Hugging Face 모델 다운로드 및 캐시 경로입니다. `{data_root}/models` 표기를 지원합니다. |

UI 언어, 테마, 플레이그라운드 선택값, 보이스 필터, 패널 배치는 브라우저 `localStorage`에 자동 저장되며, 설정 탭의 브라우저 설정에서 한 번에 초기화할 수 있습니다.

### 새 UI 언어 팩 추가하기

UI 번역 파일은 `src/tts_designer/static/locales/<code>.json`에 위치하며 `GET /admin/locales`가 자동으로 인식합니다.

1. `src/tts_designer/static/locales/en.json`을 `<code>.json`(예: `ja.json`)으로 복사합니다.
2. `"_meta": { "name": "日本語" }`처럼 표시 이름을 수정하고 나머지 키를 번역합니다.
3. 페이지를 새로고침하면 설정 탭의 UI 언어 드롭다운에 자동으로 추가됩니다.

## API 문서 및 AI 연동 가이드

- Swagger UI: [http://127.0.0.1:8880/docs](http://127.0.0.1:8880/docs) (공개 `TTS API` 엔드포인트 전용)
- OpenAPI JSON: [http://127.0.0.1:8880/openapi.json](http://127.0.0.1:8880/openapi.json)
- HTTP API 레퍼런스: [docs/api.md](./docs/api.md)
- MCP 가이드 (도구 16개): [docs/mcp.md](./docs/mcp.md)
- 통합 LLM 가이드: `GET /llms.txt` (`docs/api.md` + `docs/mcp.md`)

Docker 컨테이너 안에서 호스트 Mac의 `tts-designer`를 호출할 때는 `.env`에 `TTS_HOST=0.0.0.0`을 설정하고 `http://host.docker.internal:8880` 주소를 사용하면 됩니다.

### AI 코딩 에이전트에 연동 맡기기

다른 프로젝트에서 코딩 에이전트에게 연동을 맡길 때는 `GET /llms.txt`(핵심 흐름·예제)와 `GET /openapi.json`(정확한 스키마)을 읽히면 됩니다:

```text
http://127.0.0.1:8880/llms.txt (필요 시 http://127.0.0.1:8880/openapi.json)를 읽고
이 프로젝트에 tts-designer를 연동해 줘. 보이스 목록은 GET /v1/voices?published=true&ready=true로
조회하고, 배치 작업 후에는 POST /v1/unload {"mode":"if_idle","grace_seconds":5}를 호출해 줘.
```

### MCP 서버 (`/mcp` Streamable HTTP)

`tts-designer`는 `/mcp` 경로에 Streamable HTTP MCP 서버를 내장하고 있습니다(기본값 비활성; 설정 탭의 **MCP 서버 활성화 (`/mcp`)** 토글 또는 `.env`의 `MCP_ENABLED=true`로 즉시 활성화). 클라이언트 PC에 별도 패키지를 설치할 필요 없이 URL만으로 연결할 수 있습니다:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

오디션, 청취, 클론 고정 워크플로우, 프로필 수정·소프트 폐기(`deprecate`)·복제·클립, 프리셋 조회, 생성 기록 검색, 비동기 합성·취소, RAM 해제까지 16개 도구를 제공합니다. 전체 도구 목록과 지침 작성 팁은 [docs/mcp.md](./docs/mcp.md)를 참고하세요.

MCP로 AI 에이전트에게 보이스 생성·검증을 맡기는 예시:

```text
tts-designer MCP로 유튜브 다큐 스타일에 어울리는 중후하고 신뢰감 있는 한국인 남성 보이스 2개를
만들어 줘(묵직한 내레이터형 1개, 또렷한 해설형 1개). 오디션 결과를 직접 들어보며 숨소리·잡음이
없을 때까지 다듬은 뒤 통과한 테이크 그대로 클론 프로필로 저장하고, 같은 대본으로 비교 테스트해 줘.
```

### 기본 제공 에이전트 스킬 (`skills/`)

이 레포 안에서는 `.agents/skills/`가 상대 심볼릭 링크로 미리 연결돼 있어 바로 인식됩니다. 다른 프로젝트에서도 전역으로 쓰려면 [skills/README.md](./skills/README.md)의 하네스별 설치 명령어(Antigravity · Claude Code · Codex)를 참고하세요:

| 스킬 | 역할 | 문서 |
|---|---|---|
| `tts-voice-casting` | 자연어 뉘앙스·인터뷰 기반 오디션, 직접 청취, 클론 프로필 저장 | [skills/tts-voice-casting/SKILL.md](./skills/tts-voice-casting/SKILL.md) |
| `tts-voice-street-casting` | 레퍼런스 영상·오디오·URL 5축 음향 분석, 반복 A/B 오디션, 원본 복제 없는 새 프로필 캐스팅 | [skills/tts-voice-street-casting/SKILL.md](./skills/tts-voice-street-casting/SKILL.md) |
| `tts-run` | 대본과 프로필 ID(또는 목소리 묘사)로 완성 오디오(MP3 등, 선택 타임스탬프) 즉시 생성 | [skills/tts-run/SKILL.md](./skills/tts-run/SKILL.md) |

### OpenAI Python SDK (`POST /v1/audio/speech`)

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8880/v1",
    api_key="local-unused",
)

with client.audio.speech.with_streaming_response.create(
    model="qwen3-tts",
    voice="sohee",
    input="안녕하세요, 로컬 TTS 테스트입니다.",
    response_format="mp3",
) as response:
    response.stream_to_file("narration.mp3")
```

### 단어 타임스탬프와 작업 후 지연 언로드 (`httpx`)

```python
import base64
import httpx

base = "http://127.0.0.1:8880"
resp = httpx.post(
    f"{base}/v1/audio/speech-with-timings",
    json={
        "model": "qwen3-tts",
        "voice": "sohee",
        "input": "오늘 주요 지표가 상승세로 마감했습니다.",
        "response_format": "mp3",
        "speed": 1.0,
    },
    timeout=120.0,
)
resp.raise_for_status()
data = resp.json()

with open("narration.mp3", "wb") as f:
    f.write(base64.b64decode(data["audio_base64"]))
words = data["words"]  # [{"word": "오늘", "start": 0.12, "end": 0.38}, ...]

# 대기 중인 요청이 모두 끝난 뒤 5초 후 RAM에서 모델 해제 (새 요청이 오면 자동 취소)
httpx.post(f"{base}/v1/unload", json={"mode": "if_idle", "grace_seconds": 5.0})
```

## 데이터 및 모델 저장 위치

기본 데이터 폴더는 프로젝트 내 `./data/`이며, `tts_designer.db`(프로필·프리셋·설정·생성 기록 및 타임스탬프를 관리하는 SQLite WAL + FTS5 trigram DB)와 바이너리 미디어(`voices/<id>/`, `history/`) 구조로 관리됩니다(`.gitignore` 포함). 외부 경로를 쓰려면 `.env`에 `DATA_ROOT=/원하는/경로`를 설정하거나 웹 UI 설정 탭의 폴더 위치 지정 > 데이터 폴더에서 경로를 바꾸면 서버 재시작 없이 즉시 리로드됩니다.

모델 가중치는 설치 단계에서 미리 내려받지 않고, 각 모델을 사용하는 첫 음성 합성 또는 대본 인식 요청 시 Hugging Face에서 자동으로 다운로드됩니다. `MODEL_CACHE_DIR`를 비워두면 OS 기본 캐시(`~/.cache/huggingface/hub`)를 쓰며, `{data_root}/models`로 지정하면 데이터 폴더 안에 모델 가중치를 함께 보관할 수 있습니다. 설정 탭의 폴더 위치 지정 > 로컬 모델 캐시에서 모델별 캐시 여부도 바로 확인할 수 있습니다.

## 16GB RAM 운영 팁

- 평소에는 `IDLE_TIMEOUT_SECONDS=300` 설정으로 5분간 요청이 없으면 RAM에서 모델을 자동으로 내립니다.
- 작업 직후 바로 메모리를 비우고 싶다면 `uv run tts-designer unload` 또는 `POST /v1/unload` (`mode: "now"` / `"if_idle"`)를 호출하세요.
- 메모리가 빠듯하거나 더 빠른 생성 속도가 필요할 때는 설정 탭이나 `.env`에서 `Qwen3-TTS 0.6B CustomVoice`, `Qwen3-TTS 0.6B Base`, `Whisper small`로 전환할 수 있습니다.

## 라이선스 및 서드파티 고지

`tts-designer` 소스코드는 [MIT License](LICENSE)로 배포됩니다. 본 저장소에는 모델 가중치나 외부 바이너리가 포함되지 않으며, 런타임에 다운로드·호출되는 모델과 도구는 각각의 라이선스를 따릅니다:
- Qwen3-TTS (`CustomVoice`, `Base`, `VoiceDesign` 및 MLX 양자화 체크포인트): Apache-2.0
- Whisper (`whisper-large-v3-turbo-q4`, `whisper-small-mlx`): MIT
- MLX, `mlx-audio`, `mlx-whisper`: MIT
- `budoux`: Apache-2.0
- `ffmpeg`: LGPL / GPL (사용자 환경에 별도 설치 후 외부 프로세스로 호출)
