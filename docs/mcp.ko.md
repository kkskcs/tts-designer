# tts-designer MCP 가이드

[English](./mcp.md)

HTTP 엔드포인트, 쿼리 파라미터, OpenAI SDK 예제는 [HTTP API 가이드](./api.ko.md)를 참고하세요. 영문 API·MCP 가이드는 `GET /llms.txt`에서 통합 제공됩니다.

## 설정 및 연결

`tts-designer`는 `/mcp` 경로에 Streamable HTTP MCP 서버를 내장하고 있습니다(기본값 비활성).

1. 웹 UI **설정** 탭에서 **MCP 서버 활성화 (`/mcp`)** 토글을 켜거나 `.env`에 `MCP_ENABLED=true`를 설정하세요(설정 탭 토글은 재시작 없이 즉시 적용).
2. 사용 중인 MCP 클라이언트에 서버 URL을 등록합니다:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

- macOS Docker 컨테이너에서 연결할 때는 `.env`에 `TTS_HOST=0.0.0.0`을 설정하고 `http://host.docker.internal:8880/mcp` 주소를 사용하세요.
- 서브패스 리버스 프록시 뒤에서 운영할 때는 `TTS_ROOT_PATH=/tts`를 설정하거나 `X-Forwarded-Prefix: /tts` 헤더를 전달해야 반환되는 `audio_url` / `timings_url` / `sample_audio_url`에 prefix가 포함됩니다.

## 권장 워크플로우

### 1. 오디션, 청취 및 클론 저장

VoiceDesign 합성은 실행마다 톤이 달라질 수 있으므로 프로필을 미리 만들지 말고 오디션으로 먼저 들어본 뒤, 통과한 테이크 그대로 `clone` 프로필로 고정하세요.

1. 오디션: `synthesize_speech`를 `voice="voice-design"`, `save_history=False`로 호출합니다. `instructions`는 영어로 성별과 음역대를 맨 앞에 적고(예: `"Young adult Korean male, resonant baritone-tenor, bright upbeat delivery, zero laughter or sighs"`), 웃음소리·한숨을 유발할 수 있는 `"smile"`이나 숨결 표현은 피하세요.
   - 문장 경계 숨소리를 막으려면 마침표 대신 쉼표로 이어진 12-15초(최대 ~18초) 단일 문장으로 작성하세요.
2. 청취 및 다듬기: 반환된 `audio_url`을 내려받아 직접 재생해 보고, 원하는 톤과 깔끔한 시작·끝처리가 나올 때까지 `instructions`를 조정해 재시도합니다.
3. 통과한 오디오를 클론으로 고정: 다시 합성하지 말고 `design_voice(name="...", source_job_id="<job_id>")` (또는 `list_history`로 찾은 `source_history_id`)로 그대로 저장합니다.
   - `start_sec`/`end_sec`로 구간을 자를 때(`auto_transcribe=True` 선택)는 마지막 음절에 너무 바짝 붙이지 말고 자연스러운 끝 여백을 남겨야 생성 청크 앞머리가 뭉개지지 않습니다.
4. 검증: 저장한 클론 프로필로 짧은 `synthesize_speech` 테스트를 한 번 돌려 재현 품질과 `speaker_similarity`(보통 `>= 0.80`)를 확인합니다.

### 2. 장문 합성 및 작업 큐 관리

- 단문·중문 대본: `synthesize_speech`를 호출하면 `job_id`, `history_id`, `audio_url`, 선택형 `timings_url` / `words`, `chunk_count`, 클론 보이스의 `speaker_similarity`를 바로 반환합니다.
- 장문 대본: `start_speech_job`으로 즉시 `job_id`를 받은 뒤 `get_speech_job`을 폴링해 실시간 `stage`, `progress`, `elapsed_seconds`를 확인합니다.
- Studio·API·MCP 전체의 실행 중·대기 중 작업은 `list_speech_jobs`와 `cancel_speech_job`으로 조회하거나 취소할 수 있습니다.

### 3. 미세 조정, 변형 생성 및 안전한 폐기

- `update_voice`로 메타데이터, `tags`, `favorite`, `published`, 프리셋(`sampling_preset`, `pause_preset`, `target_lufs`)을 수정합니다.
- 쇼츠용·오디오북용처럼 프리셋이 다른 변형이 필요하면 `duplicate_voice`를 쓰고, 레퍼런스 오디오의 잡음 구간을 잘라내려면 `clip_voice`를 사용하세요.
- 더 이상 쓰지 않는 보이스는 `deprecate_voice(name, deprecated=True)`로 소프트 폐기하세요(배포된 보이스는 먼저 배포 해제 필요). 폐기된 프로필은 기본 목록에서 숨겨지며, 웹 스튜디오에서 검토 후 영구 삭제할 수 있습니다.

## MCP 도구 목록 (`POST /mcp`)

| 도구 | 주요 파라미터 | 용도 |
|---|---|---|
| `list_voices` | `q`, `language`, `gender`, `mode`, `tags`, `favorite`, `published`, `deprecated` (`false`\|`true`\|`all`), `ready`, `sort`, `limit`, `offset` | 보이스 프로필 목록 조회, 필터링, 정렬, 페이지네이션 |
| `get_voice` | `name` | 단일 보이스의 상세 정보, `sample_audio_url`, 프리셋 바인딩 조회 |
| `get_presets` | (없음) | 내장 `sampling_preset`, `pause_preset`, `target_lufs` 수치 및 서버 전역 기본값 조회 |
| `design_voice` | `name`, `source_job_id` / `source_history_id` (또는 `instructions` + `sample_text`), `start_sec`, `end_sec`, `auto_transcribe`, 프리셋, `overwrite` | 오디션/생성 결과를 `clone` 프로필로 직접 저장하거나 지시문으로 새 보이스 생성 |
| `update_voice` | `name`, `display_name`, `description`, `gender`, `language`, `tags`, `favorite`, `published`, `deprecated`, 프리셋 | 메타데이터, 태그, 프리셋, 플래그 수정 (배포된 프로필은 수정·폐기 차단) |
| `deprecate_voice` | `name`, `deprecated` (`true`/`false`) | 보이스 프로필 소프트 폐기 또는 복원 |
| `duplicate_voice` | `source_name`, `new_name`, `display_name`, `tags`, 프리셋, `start_sec`, `end_sec`, `auto_transcribe` | 레퍼런스 자르기 및 프리셋 오버라이드를 적용해 프로필 복제 |
| `clip_voice` | `source_name`, `start_sec`, `end_sec`, `new_name`, `ref_text`, `auto_transcribe`, 프리셋, `overwrite` | `clone` 보이스의 레퍼런스 오디오를 제자리에서 자르거나 새 프로필로 저장 |
| `list_history` | `limit`, `offset`, `q`, `voice`, `source`, `status`, `response_format`, `has_timings` | Studio·API·MCP 통합 생성 기록 조회 및 검색 (읽기 전용) |
| `synthesize_speech` | `text`, `voice` (또는 `'voice-design'`), `response_format`, `speed`, `language`, `instructions`, `gender`, `with_timings`, 프리셋, `save_history` | 동기 음성 합성 후 `job_id`, `history_id`, `audio_url`, 선택형 `timings_url`/`words` 반환 |
| `start_speech_job` | `synthesize_speech`와 동일 | 장문 대본용 비동기 음성 합성 작업 시작 (`job_id` 반환) |
| `get_speech_job` | `job_id` | 비동기 작업 상태, 실시간 `stage`/`progress`, 다운로드 URL 폴링 |
| `list_speech_jobs` | `include_recent`, `limit`, `ids` | 모든 채널의 활성(`running`, `cancelling`, `queued`) 및 최근 작업 목록 조회 (`limit` `1..500`, `ids` 필터) |
| `cancel_speech_job` | `job_id` | 대기 중이거나 실행 중인 작업 취소 |
| `server_status` | (없음) | 현재 로드된 TTS/Whisper 모델, 큐 깊이, 예정된 언로드 카운트다운 확인 |
| `unload_models` | `mode` (`now`\|`if_idle`), `grace_seconds` | 캐시된 모델을 RAM에서 즉시 또는 유휴 유예 시간 후 해제 |

## 프리셋 중심 합성 설계

MCP 합성 도구도 웹 스튜디오와 동일한 프리셋(`sampling_preset`, `pause_preset`, `target_lufs`)을 지원합니다. `get_presets`로 정확한 수치와 서버 기본값을 확인할 수 있으며, 적용 우선순위는 `요청 프리셋 > 프로필 프리셋 > 전역 설정`입니다.

- 범용 프로필에서는 `sampling_preset`, `pause_preset`, `target_lufs`를 비워 두고(`null`) 호출하는 쪽에서 요청마다 상황에 맞는 프리셋을 지정하는 것을 권장합니다.
- 쇼츠(`3xs` 간격 + `-14 LUFS`)나 다큐(`stable` 샘플링 + `m` 간격 + `-16 LUFS`)처럼 용도가 고정된 프로필에만 프리셋을 바인딩하세요.
