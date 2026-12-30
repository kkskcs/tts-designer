# tts-designer API 가이드

[English](./api.md)

- 기본 URL: `http://127.0.0.1:8880` (macOS Docker: `.env`에 `TTS_HOST=0.0.0.0` 설정 후 `http://host.docker.internal:8880` 사용)
- OpenAPI JSON: `GET /openapi.json` (공개 `TTS API` 라우트 전용)
- Swagger UI: `GET /docs`
- 통합 LLM 가이드: `GET /llms.txt` (`docs/api.md` + `docs/mcp.md`)
- MCP 가이드: [docs/mcp.ko.md](./mcp.ko.md)

## 엔드포인트

### 상태 및 프리셋

| 메서드 및 경로 | 용도 |
|---|---|
| `GET /v1/status` (`GET /health`) | 서버 상태, 로드된 모델, 대기 큐 길이, 예정된 언로드 카운트다운 |
| `GET /v1/models` | 사용 가능한 모델 식별자 목록 (`qwen3-tts`, HF 리포지토리 ID) |
| `GET /v1/presets` | 내장 샘플링·간격·라우드니스 프리셋 수치 및 서버 기본값 |
| `POST /v1/unload` | 모델 메모리 해제 (`mode`: `"if_idle"` \| `"now"`, `grace_seconds`: `0..300`) |

### 보이스 관리

| 메서드 및 경로 | 용도 |
|---|---|
| `GET /v1/voices` | 프로필 목록 조회, 필터링, 정렬, 페이지네이션 (`{total, limit, offset, has_more, voices}`) |
| `GET /v1/voices/{name}` | 단일 `VoiceInfo` 프로필 조회 |
| `POST /v1/voices/from-generation` | 생성 작업 또는 히스토리 항목을 `clone` 프로필로 저장 (구간 자르기·Whisper 전사 선택) |
| `POST /v1/voices/from-audio` | 오디오 업로드(`multipart/form-data`)로 `clone` 프로필 생성 (구간 자르기·Whisper 전사 선택) |
| `PATCH /v1/voices/{name}` | 메타데이터, `tags`, 프리셋, `favorite`, `published`, `deprecated` 수정 |
| `PATCH /v1/voices/{name}/publish` | 준비된 프로필 배포 또는 배포 해제 |
| `PATCH /v1/voices/{name}/deprecate` | 프로필 소프트 폐기 또는 복원 (배포된 보이스는 먼저 배포 해제 필요) |
| `POST /v1/voices/{name}/duplicate` | 레퍼런스 구간 자르기 및 프리셋 오버라이드로 프로필 복제 |
| `POST /v1/voices/{name}/clip` | `clone` 레퍼런스를 `[start_sec, end_sec]`로 덮어쓰기 또는 새 프로필로 저장 |
| `GET /voices/{name}/sample` | 레퍼런스 샘플 WAV 오디오 스트리밍 |
| `GET /voices/{name}/avatar` | 프로필 아바타 이미지 조회 |

### 음성 합성 및 작업 큐

| 메서드 및 경로 | 용도 |
|---|---|
| `POST /v1/audio/speech` | 음성 합성 오디오 스트림 반환 (OpenAI 호환) |
| `POST /v1/audio/speech-with-timings` | 음성 합성 + `mlx-whisper` 단어별 타임스탬프 JSON 반환 |
| `GET /v1/jobs` | Studio·API·MCP 전체 활성(`running`, `cancelling`, `queued`) 및 최근 작업 목록 (`include_recent`, `limit` `1..500`, `ids`) |
| `POST /v1/jobs/speech` | 비동기 음성 합성 작업 시작 (`202`, `job_id` 반환) |
| `GET /v1/jobs/{job_id}` | 비동기 작업 상태, 실시간 `stage`/`progress`, 다운로드 URL 폴링 |
| `POST /v1/jobs/{job_id}/cancel` | 대기 중 또는 실행 중인 작업 취소 (`DELETE /v1/jobs/{job_id}` 별칭) |
| `GET /v1/jobs/{job_id}/audio` | 완료된 비동기 작업 오디오 다운로드 |
| `GET /v1/jobs/{job_id}/timings` | 완료된 비동기 작업 단어 타임스탬프 JSON (`speaker_similarity` 포함) |

### 생성 기록 및 MCP

| 메서드 및 경로 | 용도 |
|---|---|
| `GET /v1/history` | Studio·API·MCP 통합 생성 기록 조회 및 검색 (읽기 전용) |
| `GET /v1/history/{item_id}` | 단일 생성 기록 조회 |
| `GET /v1/history/{item_id}/audio` | 생성 기록 오디오 다운로드 |
| `GET /v1/history/{item_id}/timings` | 단어 타임스탬프 JSON 조회 (`speaker_similarity` 포함) |
| `POST /mcp` | Streamable HTTP MCP 엔드포인트 (`MCP_ENABLED=true` 또는 설정 탭에서 활성화; [docs/mcp.ko.md](./mcp.ko.md)) |

## 쿼리 파라미터

### `GET /v1/voices`

| 파라미터 | 값 | 기본값 |
|---|---|---|
| `limit`, `offset`, `all` | `limit`: `1..200`, `offset`: `>= 0`, `all`: `bool` | `20`, `0`, `false` |
| `sort` | `newest` \| `oldest` \| `name_asc` \| `name_desc` | `newest` |
| `q` | `name`, `display_name`, `description`, `language`, `speaker`, `tags` 대상 정규식/부분 일치 검색 | - |
| `gender`, `language`, `mode` | `gender`: `male`\|`female`\|`neutral`; `mode`: `custom_voice`\|`clone`\|`voice_design` | - |
| `tag` | 반복 지정 또는 쉼표 구분 태그 (AND 조건) | - |
| `favorite`, `published`, `ready` | `true` \| `false` | - |
| `deprecated` | `false` (활성만) \| `true` (폐기만) \| `all` | `false` |
| `force_reload` | `true` \| `false` (SQLite DB에서 목록 재로드) | `false` |

### `GET /v1/history`

`q`, `voice`, `source` (`studio`\|`api`\|`mcp`), `status` (`done`\|`error`\|`cancelled`), `response_format`, `has_timings` (`true`\|`false`), `limit`, `offset` 필터를 지원합니다.

## 합성 파라미터 (`POST /v1/audio/speech` & `/v1/audio/speech-with-timings`)

| 필드 | 타입 / 범위 | 기본값 | 동작 |
|---|---|---|---|
| `save_history` | `bool` | 설정값 (`true`) | `false` 지정 시 `/history`에 저장하지 않습니다(`HISTORY_MAX_ITEMS=100`). |
| `normalize_text` | `bool` | `true` | 마크다운 기호, 이모지, 제어 문자, 물결표(`5~10`), 반복 문장부호를 정리합니다. |
| `sampling_preset` | `expressive` \| `native` \| `balanced` \| `stable` \| `strict` | - | 모든 모드에 샘플링 `temperature`, `top_p`, `repetition_penalty` 프리셋을 적용합니다. |
| `temperature`, `top_p`, `repetition_penalty` | `0.05..2.0`, `0.1..1.0`, `1.0..2.0` | `0.9`, `1.0`, `1.05` | 요청별 샘플링 수치 직접 지정. |
| `trim_silence` | `bool` | `false` | Whisper 정렬 전 `ffmpeg` 앞뒤 무음 트리밍 적용 여부. |
| `normalize_loudness`, `target_lufs` | `bool`, `-36.0..-6.0` | `true`, `-16.0` | Whisper 정렬 전 EBU R128 라우드니스 정규화. |
| `auto_chunk`, `dynamic_batch` | `bool`, `bool` | `true`, `true` | 문장/문단 단위 분할 및 `clone`/`custom_voice` 길이 기반 GPU `batch_generate` 병렬 합성. |
| `chunk_max_words`, `chunk_batch_size`, `chunk_max_batch_size` | `5..200`, `1..16`, `1..32`\|`null` | `25`, `4`, `null` | `null`은 RAM 기준 자동 상한 적용 (`<=18GB` `8`, `<=36GB` `12`, `>36GB` `16`). |
| `crossfade_ms` | `0..500` | `50` | 청크 경계 크로스페이드 (긴 문장 내부 분할 시 `0ms`). |
| `pause_preset`, `sentence_pause_ms`, `paragraph_pause_ms` | 프리셋 \| `0..5000`, `0..8000` | `-`, `1000`, `2000` | 문장 간 및 문단 간 간격(ms). |

### 프리셋 및 우선순위

| 프리셋 그룹 | 값 (`GET /v1/presets`) |
|---|---|
| `sampling_preset` | `expressive` (`1.15/1.0/1.05`), `native` (`0.9/1.0/1.05`), `balanced` (`0.8/0.95/1.1`), `stable` (`0.7/0.9/1.15`), `strict` (`0.4/0.8/1.22`) |
| `pause_preset` (`문장`/`문단` ms) | `4xs` (`100/200`), `3xs` (`200/400`), `2xs` (`400/800`), `xs` (`600/1200`), `s` (`800/1600`), `m` (`1000/2000`), `l` (`1200/2400`), `xl` (`1500/3000`), `2xl` (`1800/3600`), `3xl` (`2100/4200`), `4xl` (`2400/4800`) |
| `target_lufs` | `-14` (유튜브/쇼츠), `-16` (팟캐스트), `-19` (오디오북), `-23` (방송) |

적용 우선순위: `직접 지정한 숫자 필드 > 요청 프리셋 > 프로필 프리셋 > 전역 설정`.

### 응답 헤더 및 런타임 동작

- `POST /v1/audio/speech` 헤더: `X-Audio-Duration`, `X-Audio-Sample-Rate`, `X-Resolved-Voice`, `X-Job-Id`, `X-Chunk-Count`, `X-Generation-Time` (클론 보이스는 `X-Speaker-Similarity` 포함).
- `POST /v1/audio/speech-with-timings` JSON 필드: `audio_base64`, `job_id`, `duration_sec`, `generation_time_sec`, `chunk_count`, `request_params`, `speaker_similarity` (클론 보이스 `0.0..1.0`), `words: [{word, start, end}]`.
- `duration_sec`와 `X-Audio-Duration`은 `mp3`, `opus`, `aac`의 경우 `ffprobe`로 실제 인코딩 길이를 측정합니다 (`wav`/`flac`은 PCM 길이).
- `voice_design` 오디션은 `auto_chunk=False`로 실행되며 40가중 어절을 초과할 수 없습니다(장문은 `clone` 프로필로 저장 후 사용).
- 동기·비동기·MCP 요청은 하나의 작업 레지스트리(`GET /v1/jobs`)를 공유합니다. 대기 작업은 즉시 취소되며 실행 중인 작업은 현재 단계 직후 중단됩니다(동기 요청은 HTTP `499` 반환). 실패·취소된 작업도 오디오 없이 `/history`에 기록됩니다.
- Whisper 정렬은 `condition_on_previous_text=False`, `hallucination_silence_threshold=1.5`로 실행하며 마지막 가청 프레임 이후 환각 단어를 잘라냅니다.

## 표준 워크플로우

### 배포된 보이스 소비

1. 준비·배포된 보이스 조회: `GET /v1/voices?published=true&ready=true` (`sample_audio_url`, `avatar_url` 활용).
2. `POST /v1/audio/speech` 또는 `POST /v1/audio/speech-with-timings`로 합성.
3. 배치 종료 후 `POST /v1/unload` (`{"mode": "if_idle", "grace_seconds": 5}`) 호출 (새 요청이 오면 자동 취소, 상태 확인은 `GET /v1/status`).

### 오디션, 청취 및 클론 저장

1. `POST /v1/audio/speech`로 오디션 (`voice: "voice-design"`, `save_history: false`, 성별·음역대를 맨 앞에 둔 영어 `instructions`, 쉼표로 이은 12-15초 단일 문장).
2. 반환된 오디오를 들어보고 깔끔할 때까지 `instructions`를 조정해 재시도.
3. 재합성 없이 `POST /v1/voices/from-generation` (`{"name": "...", "source_job_id": "<job_id>"}`)으로 클론 프로필 고정 (범용 프로필은 프리셋을 `null`로 유지).
4. `PATCH /v1/voices/{name}`으로 수정, `POST /v1/voices/{name}/duplicate`로 변형 생성, `PATCH /v1/voices/{name}/deprecate`로 소프트 폐기 후 Voice Studio에서 최종 삭제 검토.

## 호출 예제

### 배포된 보이스 조회 (`curl`)

```bash
curl -s "http://127.0.0.1:8880/v1/voices?published=true&ready=true"
```

### OpenAI Python SDK (`POST /v1/audio/speech`)

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8880/v1", api_key="local-unused")

with client.audio.speech.with_streaming_response.create(
    model="qwen3-tts",
    voice="sohee",
    input="안녕하세요, 로컬 TTS 테스트입니다.",
    response_format="mp3",
) as response:
    response.stream_to_file("output.mp3")
```

### 단어 타임스탬프 및 작업 후 지연 언로드 (`httpx`)

```python
import base64
import httpx

base = "http://127.0.0.1:8880"
res = httpx.post(
    f"{base}/v1/audio/speech-with-timings",
    json={
        "model": "qwen3-tts",
        "voice": "sohee",
        "input": "오늘 주요 지표가 상승세로 마감했습니다.",
        "response_format": "mp3",
    },
    timeout=120.0,
)
res.raise_for_status()
data = res.json()
open("output.mp3", "wb").write(base64.b64decode(data["audio_base64"]))
print(data["words"])  # [{"word": "오늘", "start": 0.12, "end": 0.38}, ...]

httpx.post(f"{base}/v1/unload", json={"mode": "if_idle", "grace_seconds": 5.0})
```
