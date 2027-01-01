# tts-designer

Apple Silicon(MLX) 환경에서 동작하는 로컬 Voice Studio 및 OpenAI 호환 TTS 서버입니다. Qwen3-TTS로 말로 설명한 새 목소리나 녹음·오디오 기반 클론 보이스를 만들고, `mlx-whisper`로 단어별 타임스탬프까지 함께 추출해 웹 UI·HTTP API·MCP 에이전트에서 재사용할 수 있습니다.

![Platform: macOS Apple Silicon](https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon-1E293B?style=flat)
![Engine: Qwen3-TTS + mlx-whisper](https://img.shields.io/badge/Engine-Qwen3--TTS%20%2B%20mlx--whisper-0F766E?style=flat)
![API: OpenAI-Compatible](https://img.shields.io/badge/API-OpenAI--Compatible-4F46E5?style=flat)
[![License: MIT](https://img.shields.io/badge/License-MIT-334155?style=flat)](./LICENSE)

[English Documentation](./README.md)

https://github.com/user-attachments/assets/097a1302-3dfc-45b7-b989-0c4caa96afa4

## 왜 `tts-designer`인가요

- 클라우드 구독이나 API 과금 없이 로컬에서 무료로 음성을 생성합니다. 기본 내장된 Qwen3-TTS 스피커에 톤 지시문을 넣어 바로 쓰거나, 새 목소리 오디션·녹음·오디오 클로닝 후 **배포** 잠금으로 고정할 수 있습니다.
- 고정한 보이스 프로필을 웹 스튜디오뿐 아니라 OpenAI 호환 HTTP API와 MCP 에이전트에서 계속 재사용할 수 있고, `.zip` 보이스 팩과 통합 생성 기록도 함께 관리합니다.
- 긴 대본을 문장 단위로 자동 분할해 GPU 배치 합성하고, 음량 정규화와 클릭 가능한 단어별 타임스탬프를 함께 제공합니다.
- 8-bit/4-bit 양자화 MLX 모델, 단일 TTS 모델 슬롯, 유휴 시간 자동 해제, 즉시 및 지연 언로드로 16GB 맥에서도 메모리를 안정적으로 관리합니다.

## 어떻게 쓰나요

1. 기본 내장 Qwen3-TTS 스피커(`CustomVoice`)를 바로 쓰거나, 스튜디오에서 자연어 지시문으로 새 목소리를 오디션(`VoiceDesign`)하고 샘플을 잘라 클론 프로필로 고정(**배포** 잠금)한 뒤, HTTP API(`/v1/*`)와 MCP(`/mcp`)에서 계속 재사용합니다.
2. 오디션 과정 자체를 LLM 에이전트에게 맡길 수 있습니다. `/mcp`를 연결하면 에이전트가 지시문 작성, 오디션 생성, 오디오 직접 청취·검증, 클론 프로필 저장까지 스스로 반복 처리합니다.
3. 번들 스킬(`tts-voice-casting`, 음향 계측·프롬프트 추출 `tts-voice-scout`, 레퍼런스 기반 `tts-voice-street-casting`, 대본 즉시 합성 `tts-run`)을 쓰면 채팅 한 줄로 음향 프로파일링부터 보이스 캐스팅, 나레이션 생성까지 간단하게 실행할 수 있습니다.

| 사용 방식 | 추천 용도 | 진입점 |
|---|---|---|
| **Voice Studio 웹 UI** | 목소리 오디션, 레퍼런스 구간 자르기, 대본 읽기 및 단어 싱크 재생, `/history` 확인 | `http://127.0.0.1:8880/` |
| **OpenAI 호환 HTTP API** | 영상 자동화 파이프라인, 외부 앱, 배치 스크립트 (`POST /v1/audio/speech`, `/v1/audio/speech-with-timings`) | `/v1/*` · [docs/api.ko.md](./docs/api.ko.md) |
| **MCP 서버 & 에이전트 스킬** | AI 에이전트에게 목소리 오디션·청취·클론 고정·나레이션 생성을 한 번에 위임 | `/mcp` · [docs/mcp.ko.md](./docs/mcp.ko.md) |

![tts-designer Voice Production Cycle](./docs/images/cycle-en.png)

## 사용 모델

| 구분 | 기본 모델 (MLX) | 경량 옵션 | 역할 |
|---|---|---|---|
| `VoiceDesign` | `Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit` | - | 자연어 지시문으로 새 목소리 오디션 생성 |
| `Base` (클론) | `Qwen3-TTS-12Hz-1.7B-Base-8bit` | `0.6B-8bit` | 5-15초 레퍼런스 음성의 톤을 고정 복제 |
| `CustomVoice` | `Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit` | `0.6B-8bit` | 내장 스피커(`Vivian`, `Sohee`, `Ryan` 등) + 요청별 톤 지시 |
| `Whisper` | `whisper-large-v3-turbo-q4` | `whisper-small-mlx` | 단어별 타임스탬프(`words`) 추출 및 레퍼런스 대본 인식 |

RAM에는 한 번에 하나의 TTS 모델만 올라가며, 가중치는 처음 사용할 때 자동으로 다운로드됩니다. 모델 변경과 캐시 경로(`MODEL_CACHE_DIR`) 설정은 [docs/configuration.ko.md](./docs/configuration.ko.md)를 참고하세요.

## 빠른 시작

### 요구 사항

- Apple Silicon Mac (16GB RAM 이상 권장, 기타 GPU/CPU 환경은 [docs/backends.ko.md](./docs/backends.ko.md)의 `InferenceBackend` 확장 참고)
- Python 3.12 (`>=3.12,<3.13`)
- `uv` 및 `ffmpeg` (`brew install uv ffmpeg`)

### 설치 및 실행

```bash
git clone https://github.com/kkskcs/tts-designer.git
cd tts-designer
./scripts/setup.sh --defaults
./scripts/start.sh
```

브라우저에서 [http://127.0.0.1:8880/](http://127.0.0.1:8880/)에 접속하세요. 첫 음성 생성 시 필요한 모델 가중치가 Hugging Face에서 자동으로 다운로드됩니다. `.env` 세부 설정, `DATA_ROOT` 경로 변경, 16GB RAM 튜닝, Docker/LAN 접속은 [docs/configuration.ko.md](./docs/configuration.ko.md)에서 확인할 수 있습니다.

상태 확인 및 종료:

```bash
./scripts/healthcheck.sh && echo "OK"
./scripts/stop.sh
```

### 웹 UI 2분 시작 가이드

1. [http://127.0.0.1:8880/](http://127.0.0.1:8880/)을 열고 **프로필 대본 읽기**에서 기본 프로필(`English Standard`, `Calm Narrator`, `Korean Standard`)을 선택하거나, **새 목소리 오디션**에서 짧은 지시문을 입력해 **음성 생성**을 누릅니다.
2. 마음에 든 목소리를 계속 쓰려면 오른쪽 **결과 · 기록** 서랍에서 **클론 보이스로 저장**을 누르거나, **보이스 프로필 관리**의 **+ 추가** 버튼으로 12-15초 음성을 녹음·업로드합니다.
3. 외부 앱에서 사용할 준비가 되면 카드의 `⋮` 메뉴에서 **배포**를 눌러 `GET /v1/voices?published=true&ready=true`로 노출합니다.

### CLI 빠른 테스트

```bash
uv run tts-designer voices
uv run tts-designer speak "안녕하세요, 로컬 TTS 테스트입니다." --voice sohee --timings --output outputs/sample.mp3
```

## 스크린샷

![tts-designer Voice Studio](./docs/images/studio-ko.png)
*Voice Studio: 새 목소리 오디션, 프로필 대본 읽기, 태그·언어·성별 필터 기반 보이스 관리.*

![생성 결과, 단어 타임스탬프 및 생성 기록](./docs/images/result-ko.png)
*결과 · 기록 서랍: 생성 오디오와 클릭 가능한 Whisper 단어 타임스탬프 동기화 재생.*

![통합 생성 기록 및 실시간 작업 큐](./docs/images/history-ko.png)
*통합 생성 기록(`/history`): Studio · API · MCP 출력, 화자 유사도, 상세 파라미터 조회.*

## 앱 · AI 에이전트 연동

### HTTP API (OpenAI 호환)

`tts-designer`는 별도 언어 전용 SDK 대신 표준 HTTP REST API 서버를 제공하므로 `curl`, `fetch`, `httpx` 등 HTTP 요청이 가능한 모든 언어에서 호출할 수 있습니다. `POST /v1/audio/speech` 인터페이스가 [OpenAI Audio Speech API](https://platform.openai.com/docs/api-reference/audio/createSpeech) 스펙과 동일해, 아래 공식 OpenAI SDK에서 `base_url`만 `http://127.0.0.1:8880/v1`로 지정하면 그대로 동작합니다: [Python](https://github.com/openai/openai-python) · [Node.js / TypeScript](https://github.com/openai/openai-node) · [Go](https://github.com/openai/openai-go) · [Java](https://github.com/openai/openai-java) · [.NET](https://github.com/openai/openai-dotnet).

```bash
curl -s http://127.0.0.1:8880/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen3-tts","voice":"sohee","input":"안녕하세요, 로컬 TTS 테스트입니다.","response_format":"mp3"}' \
  --output narration.mp3
```

단어 타임스탬프가 필요하면 `POST /v1/audio/speech-with-timings`를 호출하세요. Python SDK·`httpx` 예제는 [docs/api.ko.md](./docs/api.ko.md), Swagger UI는 `http://127.0.0.1:8880/docs`, 통합 LLM 가이드는 `GET /llms.txt`에서 제공합니다.

### MCP 서버 및 기본 스킬

웹 UI **설정** 탭에서 **MCP 서버 활성화 (`/mcp`)**를 켜거나(`.env`에 `MCP_ENABLED=true`), 사용 중인 MCP 클라이언트에 아래 주소를 등록하세요:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

에이전트 요청 예시:

```text
tts-designer MCP로 차분한 30대 남성 다큐 내레이터 목소리를 오디션하고, 숨소리나 잡음이 없을 때까지 직접 들어보며 다듬어 클론 프로필로 저장한 뒤 20초 대본으로 테스트해 줘.
```

| 스킬 | 역할 | 문서 |
|---|---|---|
| `tts-voice-casting` | 자연어 뉘앙스 기반 오디션, 직접 청취, 클론 프로필 저장 | [skills/tts-voice-casting/SKILL.md](./skills/tts-voice-casting/SKILL.md) |
| `tts-voice-scout` | 레퍼런스 영상·오디오의 음향 수치(`ref_profile.json`) 및 `VoiceDesign` 프롬프트 추출 (단독 실행) | [skills/tts-voice-scout/SKILL.md](./skills/tts-voice-scout/SKILL.md) |
| `tts-voice-street-casting` | 레퍼런스 음향 계측 후 수치·청취 하이브리드 오디션으로 새 오리지널 프로필 캐스팅 | [skills/tts-voice-street-casting/SKILL.md](./skills/tts-voice-street-casting/SKILL.md) |
| `tts-run` | 대본과 프로필 ID(또는 목소리 묘사)로 완성 오디오·타임스탬프 즉시 생성 | [skills/tts-run/SKILL.md](./skills/tts-run/SKILL.md) |

## 상세 문서

| 문서 | 다루는 내용 |
|---|---|
| [docs/configuration.ko.md](./docs/configuration.ko.md) | 모델 구성, `.env` · 설정 표, 데이터/모델 저장 경로, 16GB RAM 팁, Docker/프록시, UI 언어 팩 추가 |
| [docs/api.ko.md](./docs/api.ko.md) | HTTP API 전체 레퍼런스 (28개 엔드포인트) |
| [docs/mcp.ko.md](./docs/mcp.ko.md) | MCP 서버 및 16개 도구 레퍼런스 |
| [docs/backends.ko.md](./docs/backends.ko.md) | 커스텀 `InferenceBackend` 구현 가이드 (CUDA / ROCm / CPU) |
| [skills/README.ko.md](./skills/README.ko.md) | Antigravity · Claude Code · Codex용 전역 스킬 설치 안내 |

## 윤리적 사용 및 주의사항

> [!WARNING]
> 당사자의 명시적인 동의 없이 타인의 목소리를 무단으로 복제하거나 업로드하지 마세요. 텍스트 프롬프트나 스타일 캐스팅(`VoiceDesign`, `tts-voice-casting`, `tts-voice-street-casting`)으로 비슷한 느낌의 새 목소리를 생성하더라도, 특정 실존 인물을 사칭하거나 실제 인물의 녹음인 것처럼 오인하게 만드는 용도로 사용해서는 안 됩니다.

생성한 음성을 공개하거나 배포할 때는 관련 법령, 퍼블리시티권, 각 플랫폼의 AI 생성물 표기 정책을 반드시 확인해야 합니다. 업스트림 모델의 안내와 라이선스는 [Qwen3-TTS GitHub](https://github.com/QwenLM/Qwen3-TTS)와 [Qwen3-TTS-12Hz-1.7B-Base Hugging Face](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base)에서 확인할 수 있습니다.

## 라이선스

소스코드는 [MIT License](./LICENSE)로 배포됩니다. 런타임에 내려받는 모델과 외부 바이너리는 각각의 라이선스를 따릅니다: Qwen3-TTS 및 `budoux` (Apache-2.0), Whisper / MLX / `mlx-audio` / `mlx-whisper` (MIT), `ffmpeg` (LGPL / GPL).
