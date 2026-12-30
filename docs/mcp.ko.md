# tts-designer MCP 가이드

[English](./mcp.md)

`/mcp` 경로의 Streamable HTTP MCP 서버 가이드입니다(기본값 비활성). HTTP 엔드포인트 및 SDK 예제는 [docs/api.ko.md](./api.ko.md)를 참고하세요. 영문 통합 가이드는 `GET /llms.txt`에서 제공합니다.

## 설정

1. 웹 UI **설정** 탭에서 **MCP 서버 활성화 (`/mcp`)**를 켜거나(즉시 적용) `.env`에 `MCP_ENABLED=true`를 설정하세요.
2. MCP 클라이언트에 서버 주소를 등록합니다:

```json
{
  "mcpServers": {
    "tts-designer": {
      "url": "http://127.0.0.1:8880/mcp"
    }
  }
}
```

| 환경 | 설정 |
|---|---|
| macOS Docker | `.env`에 `TTS_HOST=0.0.0.0` 설정 후 `http://host.docker.internal:8880/mcp`로 연결 |
| 서브패스 리버스 프록시 | `TTS_ROOT_PATH=/tts` 설정 또는 `X-Forwarded-Prefix: /tts` 전달 (반환 URL에 prefix 포함) |

## 도구 목록 (`POST /mcp`)

### 보이스 관리

| 도구 | 주요 파라미터 | 동작 |
|---|---|---|
| `list_voices` | `q`, `language`, `gender`, `mode`, `tags`, `favorite`, `published`, `deprecated` (`false`\|`true`\|`all`), `ready`, `sort`, `limit`, `offset` | 보이스 목록 조회, 필터링, 정렬, 페이지네이션 |
| `get_voice` | `name` | 프로필 상세 정보, `sample_audio_url`, 바인딩된 프리셋 조회 |
| `get_presets` | (없음) | `sampling_preset`, `pause_preset`, `target_lufs` 수치 및 서버 기본값 조회 |
| `design_voice` | `name`, `source_job_id` / `source_history_id` (또는 `instructions` + `sample_text`), `start_sec`, `end_sec`, `auto_transcribe`, 프리셋, `overwrite` | 오디션/생성 결과를 `clone` 프로필로 고정하거나 지시문으로 새 보이스 생성 |
| `update_voice` | `name`, `display_name`, `description`, `gender`, `language`, `tags`, `favorite`, `published`, `deprecated`, 프리셋 | 메타데이터, 태그, 프리셋, 플래그 수정 (배포된 프로필은 수정·폐기 차단) |
| `deprecate_voice` | `name`, `deprecated` (`true`/`false`) | 프로필 소프트 폐기 또는 복원 (배포 중이면 먼저 배포 해제) |
| `duplicate_voice` | `source_name`, `new_name`, `display_name`, `tags`, 프리셋, `start_sec`, `end_sec`, `auto_transcribe` | 레퍼런스 구간 자르기 및 프리셋 오버라이드로 프로필 복제 |
| `clip_voice` | `source_name`, `start_sec`, `end_sec`, `new_name`, `ref_text`, `auto_transcribe`, 프리셋, `overwrite` | `clone` 레퍼런스 오디오를 제자리에서 자르거나 새 프로필로 저장 |

### 합성, 작업 큐, 기록 및 메모리

| 도구 | 주요 파라미터 | 동작 |
|---|---|---|
| `synthesize_speech` | `text`, `voice` (또는 `'voice-design'`), `response_format`, `speed`, `language`, `instructions`, `gender`, `with_timings`, 프리셋, `save_history` | 동기 합성 후 `job_id`, `history_id`, `audio_url`, 선택형 `timings_url`/`words`, `chunk_count`, `speaker_similarity` 반환 |
| `start_speech_job` | `synthesize_speech`와 동일 | 장문 대본용 비동기 작업 시작 (`job_id` 즉시 반환) |
| `get_speech_job` | `job_id` | 작업 상태, 실시간 `stage`/`progress`, `elapsed_seconds`, 다운로드 URL 폴링 |
| `list_speech_jobs` | `include_recent`, `limit`, `ids` | 모든 채널의 활성(`running`, `cancelling`, `queued`) 및 최근 작업 목록 (`limit` `1..500`, `ids` 필터) |
| `cancel_speech_job` | `job_id` | 대기 중 또는 실행 중인 작업 취소 |
| `list_history` | `limit`, `offset`, `q`, `voice`, `source`, `status`, `response_format`, `has_timings` | Studio·API·MCP 통합 생성 기록 조회 및 검색 (읽기 전용) |
| `server_status` | (없음) | 로드된 TTS/Whisper 모델, 큐 깊이, 예정된 언로드 카운트다운 확인 |
| `unload_models` | `mode` (`now`\|`if_idle`), `grace_seconds` | 캐시된 모델을 RAM에서 즉시 또는 유휴 유예 시간 후 해제 |

## 표준 워크플로우

### 오디션, 청취 및 클론 고정

1. `synthesize_speech`를 `voice="voice-design"`, `save_history=False`로 호출합니다(성별·음역대를 맨 앞에 둔 영어 `instructions`, `"smile"`이나 숨결 표현 제외, 쉼표로 이은 12-15초 단일 문장).
2. `audio_url`을 내려받아 직접 듣고, 시작·톤·끝처리가 깔끔할 때까지 `instructions`를 조정해 재시도합니다.
3. 통과한 테이크를 `design_voice(name="...", source_job_id="<job_id>")` (또는 `list_history`의 `source_history_id`)로 고정합니다(`start_sec`/`end_sec` 자르기 시 끝 여백 확보).
4. 저장된 클론으로 `synthesize_speech`를 1회 실행해 재현 품질과 `speaker_similarity`(보통 `>= 0.80`)를 검증합니다.

### 장문 처리 및 프로필 관리

- 장문은 `start_speech_job` + `get_speech_job`으로 처리하고, 큐 제어는 `list_speech_jobs`와 `cancel_speech_job`을 사용합니다.
- 형식별 변형은 `duplicate_voice`, 잡음 구간 제거는 `clip_voice`, 미사용 프로필 정리는 `deprecate_voice` 후 웹 스튜디오에서 삭제합니다.

## 프리셋 우선순위

우선순위: `요청 프리셋 > 프로필 프리셋 > 전역 설정` (`get_presets`로 기본값 확인). 범용 프로필은 `sampling_preset`, `pause_preset`, `target_lufs`를 `null`로 비워 두고, 쇼츠(`3xs` 간격 + `-14` LUFS)나 다큐(`stable` 샘플링 + `m` 간격 + `-16` LUFS)처럼 용도가 고정된 프로필에만 바인딩하세요.
