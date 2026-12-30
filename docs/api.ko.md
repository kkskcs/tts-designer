# tts-designer API 가이드

[English](./api.md)

함께 보면 좋은 문서:
- OpenAPI JSON: `GET /openapi.json` (공개 `TTS API` 라우트 전용)
- Swagger UI: `GET /docs`
- MCP 가이드 (도구 16개 및 오디션-클론 워크플로우): [docs/mcp.ko.md](./mcp.ko.md)
- 통합 LLM 텍스트 가이드: `GET /llms.txt` (`docs/api.md` + `docs/mcp.md`)

기본 로컬 주소는 `http://127.0.0.1:8880`입니다(macOS Docker 컨테이너에서 호출 시 `.env`에 `TTS_HOST=0.0.0.0`을 설정하고 `http://host.docker.internal:8880`으로 연결).

## 권장 워크플로우

### 1. 배포된 보이스 소비 (외부 앱)

1. `GET /v1/voices?published=true&ready=true`로 배포 완료 및 사용 가능한 보이스 목록을 조회합니다.
   외부 앱에는 `published: true`이고 `ready: true`인 보이스만 노출하는 것을 권장합니다(`deprecated` 프로필은 `deprecated=true` 또는 `deprecated=all` 지정 시에만 표시). 보이스 선택 UI에는 `sample_audio_url`(예: `/voices/{name}/sample`)과 `avatar_url`을 사용하세요.
2. 음성을 합성합니다.
   OpenAI 호환 오디오 스트림만 필요하면 `POST /v1/audio/speech`를 호출하고(응답 헤더 `X-Audio-Duration`, `X-Audio-Sample-Rate`, `X-Resolved-Voice`, `X-Job-Id`, `X-Chunk-Count`, `X-Generation-Time`, 클론 보이스는 `X-Speaker-Similarity` 포함), 단어 타임스탬프까지 필요하면 `POST /v1/audio/speech-with-timings`를 호출하세요(`audio_base64`, `job_id`, `duration_sec`, `generation_time_sec`, `chunk_count`, `request_params`, `speaker_similarity`, `words: [{word, start, end}]` 반환).
3. 배치 작업이 끝나면 `POST /v1/unload` (`{"mode": "if_idle", "grace_seconds": 5}`)로 RAM을 정리합니다.
   현재 실행 중이거나 대기 중인 합성이 모두 끝난 뒤 유예 시간 이후에 언로드되며, 그 사이에 새 요청이 들어오면 자동 취소됩니다. 큐와 언로드 상태는 `GET /v1/status` (`queued_requests`, `unload_pending`, `unload_in_seconds`)에서 언제든 확인할 수 있습니다.

### 2. 오디션, 청취 및 클론 저장

VoiceDesign 합성은 실행마다 톤이 조금씩 달라질 수 있으므로, 프로필을 바로 만들지 않고 먼저 오디션해 들어본 뒤 통과한 테이크만 `clone` 프로필로 고정하는 흐름을 권장합니다.

1. 오디션: `POST /v1/audio/speech` (또는 MCP `synthesize_speech`)를 `voice: "voice-design"`, `save_history: false`로 호출합니다. `instructions`는 영어로 성별과 음역대를 맨 앞에 적고(예: `"Young adult Korean male, resonant baritone-tenor, bright upbeat delivery, zero laughter or sighs"`), 문장 경계 숨소리를 줄이려면 마침표 대신 쉼표로 이어진 12-15초(최대 ~18초) 단일 문장을 사용하세요.
2. 청취 및 다듬기: 반환된 오디오(`X-Job-Id` / `job_id` 또는 `audio_url`)를 들어보고, 깔끔한 톤이 나올 때까지 `instructions`를 조정해 재시도합니다.
3. 통과한 오디오를 클론으로 고정: 다시 합성하지 않고 `POST /v1/voices/from-generation` (`{"name": "...", "source_job_id": "<job_id>"}`) 또는 MCP `design_voice(name="...", source_job_id="<job_id>")`로 해당 테이크를 그대로 저장합니다(`source_history_id` 및 `start_sec`/`end_sec` 자르기 지원; 마지막 음절에 너무 바짝 붙여서 자르지 마세요). 범용 프로필은 호출마다 톤을 바꿀 수 있도록 `sampling_preset`, `pause_preset`, `target_lufs`를 비워 두고(`null`), 쇼츠·다큐 등 용도가 고정된 프로필에만 프리셋을 묶은 뒤 짧은 대본으로 검증하세요.
4. 관리 및 폐기: `PATCH /v1/voices/{name}` (MCP `update_voice`)로 태그·즐겨찾기·프리셋을 수정하고, `POST /v1/voices/{name}/duplicate` (MCP `duplicate_voice`)로 프리셋 변형을 만들며, 안 쓰는 보이스는 `PATCH /v1/voices/{name}/deprecate` (MCP `deprecate_voice`)로 소프트 폐기해 스튜디오에서 검토 후 삭제하도록 합니다.

## 공개 `TTS API` 엔드포인트

| 메서드 및 경로 | 용도 |
|---|---|
| `GET /v1/status` (`GET /health` 별칭) | 서버 상태, 로드된 모델, 대기 큐 길이, 예정된 언로드 카운트다운 조회 |
| `GET /v1/models` | 사용 가능한 모델 식별자 목록 (`qwen3-tts`, HF 리포지토리 ID) |
| `GET /v1/presets` | 내장 샘플링·간격·라우드니스 프리셋 수치 및 서버 기본값 조회 |
| `GET /v1/voices` | 보이스 프로필 목록 조회, 필터링, 정렬, 페이지네이션 (`{total, limit, offset, has_more, voices}`) |
| `GET /v1/voices/{name}` | ID로 단일 `VoiceInfo` 프로필 조회 |
| `POST /v1/voices/from-generation` | 생성 작업 또는 히스토리 항목을 `clone` 보이스 프로필로 저장 (구간 자르기·자동 전사 선택) |
| `POST /v1/voices/from-audio` | 오디오 파일(`multipart/form-data`)을 업로드해 `clone` 보이스 프로필 생성 (구간 자르기·자동 전사 선택) |
| `PATCH /v1/voices/{name}` | 메타데이터, `tags`, 프리셋, `favorite`, `published`, `deprecated` 수정 |
| `PATCH /v1/voices/{name}/publish` | 준비된 보이스 프로필 배포 또는 배포 해제 |
| `PATCH /v1/voices/{name}/deprecate` | 보이스 프로필 소프트 폐기 또는 복원 (배포된 프로필은 먼저 배포 해제 필요) |
| `POST /v1/voices/{name}/duplicate` | 레퍼런스 구간 자르기 및 프리셋 오버라이드를 포함해 보이스 프로필 복제 |
| `POST /v1/voices/{name}/clip` | `clone` 보이스의 레퍼런스 오디오를 `[start_sec, end_sec]`로 덮어쓰기 또는 새 프로필로 저장 |
| `GET /voices/{name}/sample` | 보이스 레퍼런스 샘플 WAV 오디오 스트리밍 |
| `GET /voices/{name}/avatar` | 보이스 아바타 이미지 조회 |
| `GET /v1/history` | Studio·API·MCP 전체 생성 기록 조회 및 검색 (읽기 전용; `q`, `voice`, `source`, `status` `done`\|`error`\|`cancelled`, `response_format`, `has_timings`) |
| `GET /v1/history/{item_id}` | 단일 생성 기록 상세 조회 |
| `GET /v1/history/{item_id}/audio` | 생성 기록 오디오 다운로드 |
| `GET /v1/history/{item_id}/timings` | 생성 기록 단어 타임스탬프 JSON(클론 보이스는 `speaker_similarity` 포함) 조회 |
| `POST /v1/audio/speech` | 음성 합성 오디오 스트림 반환 (OpenAI 호환) |
| `POST /v1/audio/speech-with-timings` | 음성 합성 + `mlx-whisper` 단어별 타임스탬프 JSON 반환 |
| `GET /v1/jobs` | Studio·API·MCP 전체 활성(`running`, `cancelling`, `queued`) 및 최근 작업 목록 조회 (`include_recent`, `limit` `1..500`, `ids` 필터) |
| `POST /v1/jobs/speech` | 비동기 음성 합성 작업 시작 (`202`, `job_id` 반환) |
| `GET /v1/jobs/{job_id}` | 비동기 작업 상태, 실시간 `stage`/`progress`, 다운로드 URL 폴링 |
| `POST /v1/jobs/{job_id}/cancel` | 대기 중이거나 실행 중인 작업 취소 (`DELETE /v1/jobs/{job_id}` 별칭) |
| `GET /v1/jobs/{job_id}/audio` | 완료된 비동기 작업 오디오 다운로드 |
| `GET /v1/jobs/{job_id}/timings` | 완료된 비동기 작업 단어 타임스탬프 JSON(`speaker_similarity` 포함) 다운로드 |
| `POST /v1/unload` | 모델 메모리 해제 (`mode: "if_idle" \| "now"`, `grace_seconds: 0..300`) |
| `POST /mcp` | 서버 내장 Streamable HTTP MCP 엔드포인트; 도구 16개 목록은 [docs/mcp.ko.md](./mcp.ko.md) 참고 (`MCP_ENABLED=true` 또는 설정 탭에서 활성화) |

### `GET /v1/voices` 쿼리 파라미터

- `limit` (`1..200`, 기본 `20`), `offset` (`>= 0`, 기본 `0`), `all` (`bool`, 기본 `false`)
- `sort`: `newest` | `oldest` | `name_asc` | `name_desc`
- `q`: `name`, `display_name`, `description`, `language`, `speaker`, `tags` 대상 대소문자 무시 정규식 또는 부분 일치 검색
- `gender`: `male` | `female` | `neutral`
- `language`: 예: `Korean`, `English`, `Japanese`, `Chinese`
- `mode`: `custom_voice` | `clone` | `voice_design`
- `tag`: 반복 지정 또는 쉼표 구분 태그 (AND 조건)
- `favorite`, `published`, `ready`: `true` | `false`
- `deprecated`: `false` (기본값, 활성 프로필만) | `true` (폐기된 프로필만) | `all`
- `force_reload`: `true` 지정 시 SQLite DB에서 보이스 목록 즉시 재로드

### 음성 합성 옵션 (`POST /v1/audio/speech` & `/v1/audio/speech-with-timings`)

- `save_history` (`bool`, 선택, 기본값은 설정의 `record_external_history` = `true`): 외부 HTTP API·MCP 합성을 통합 생성 기록(`/history`, `HISTORY_MAX_ITEMS=100`)에 저장합니다. 디스크에 남기지 않으려면 `false`를 전달하세요.
- `normalize_text` (`bool`, 선택, 기본 `true`): 합성 전 마크다운 기호, 이모지, 제어 문자, 물결표(`5~10` -> `5에서 10`), 반복 문장부호를 정리합니다.
- `sampling_preset` (`expressive` | `native` | `balanced` | `stable` | `strict`, 선택): 모든 합성 모드에 샘플링 프리셋을 적용합니다(`temperature` / `top_p` / `repetition_penalty`: `expressive` `1.15/1.0/1.05`, `native` `0.9/1.0/1.05`, `balanced` `0.8/0.95/1.1`, `stable` `0.7/0.9/1.15`, `strict` `0.4/0.8/1.22`). `GET /v1/presets`에서도 조회 가능합니다.
- `temperature` (`0.05..2.0`), `top_p` (`0.1..1.0`), `repetition_penalty` (`1.0..2.0`): 요청별 샘플링 수치 직접 지정.
- `trim_silence` (`bool`, 선택, 기본 `false`), `normalize_loudness` (`bool`, 선택, 기본 `true`), `target_lufs` (`-36.0..-6.0`, 선택, 기본 `-16.0`; 주요 프리셋: `-14` 유튜브/쇼츠, `-16` 팟캐스트, `-19` 오디오북, `-23` 방송): Whisper 타임스탬프 정렬 전에 적용되는 선택형 `ffmpeg` 후처리입니다(`요청 target_lufs > 프로필 target_lufs > 전역 설정` 순 적용).
- `auto_chunk` (`bool`, 기본 `true`), `dynamic_batch` (`bool`, 기본 `true`), `chunk_max_words` (`5..200`, 기본 `25` 어절), `chunk_batch_size` (`1..16`, 기본 `4`), `chunk_max_batch_size` (`1..32` | `null`, 기본 `null` = RAM 기준 자동 상한: `<=18GB` `8`, `<=36GB` `12`, `>36GB` `16`), `crossfade_ms` (`0..500`, 기본 `50`), `pause_preset` (`4xs` 100/200 | `3xs` 200/400 | `2xs` 400/800 | `xs` 600/1200 | `s` 800/1600 | `m` 1000/2000 | `l` 1200/2400 | `xl` 1500/3000 | `2xl` 1800/3600 | `3xl` 2100/4200 | `4xl` 2400/4800), `sentence_pause_ms` (`0..5000`, 기본 `1000`), `paragraph_pause_ms` (`0..8000`, 기본 `2000`): 문장/문단 단위로 자동 분할해 `batch_generate` GPU 배치로 병렬 합성한 뒤 크로스페이드와 간격을 넣어 이어붙입니다(간격 우선순위: `직접 지정 > 요청 pause_preset > 프로필 pause_preset > 전역 설정`). `voice_design` 오디션은 최대 `40`가중 어절로 제한됩니다.
- 샘플링 우선순위: `직접 지정 수치 > 요청 sampling_preset > 프로필 sampling_preset > 전역 설정`.
- `clone` 보이스는 `X-Speaker-Similarity` 헤더와 `speaker_similarity` JSON 필드(`/v1/jobs/{job_id}/timings`, `/v1/history/{item_id}/timings` 포함)로 레퍼런스 대비 보정된 `0.0..1.0` 화자 유사도를 반환합니다.
- `duration_sec` 및 `X-Audio-Duration`은 `mp3`, `opus`, `aac`의 경우 `ffprobe`로 실제 인코딩된 컨테이너 길이를 측정해 반환합니다.
- 통합 큐 및 취소: 동기(`/v1/audio/speech`, `/v1/audio/speech-with-timings`, MCP `synthesize_speech`)와 비동기(`/v1/jobs/speech`, Studio, MCP `start_speech_job`) 요청은 하나의 작업 레지스트리(`GET /v1/jobs`)를 공유합니다. 대기 중인 작업은 즉시 취소되며, 실행 중인 작업은 현재 청크/정렬 단계 직후 협력적으로 중단됩니다(동기 요청은 HTTP `499` 반환). 실패·취소된 작업도 오디오 없이 `status="error"` / `"cancelled"`로 생성 기록에 남습니다.
- Whisper 정렬 필터링: `condition_on_previous_text=False`, `hallucination_silence_threshold=1.5`로 실행하며, 신뢰도가 낮거나 무음 구간에 걸친 환각 단어 타임스탬프를 자동으로 제거합니다.

## 호출 예제

### 1. 배포된 보이스 조회 (`curl`)

```bash
curl -s "http://127.0.0.1:8880/v1/voices?published=true&ready=true"
```

### 2. OpenAI Python SDK (`POST /v1/audio/speech`)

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

### 3. 단어 타임스탬프 및 작업 후 지연 언로드 (`httpx`)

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
